"""Deterministic alert rules, deduplication and evidence-based resolution."""
from datetime import timedelta

from sqlalchemy import func, select

from backend.app.core.errors import conflict, not_found
from backend.app.core.time import utcnow
from backend.app.models.entities import Alert, JobQueueItem, ScheduleOccurrence
from backend.app.models.enums import (
    AlertSeverity,
    AlertStatus,
    ComponentHealth,
    QueueJobStatus,
    RPOStatus,
    ScheduleOccurrenceStatus,
)
from backend.app.schemas.alerts import AlertUpdate
from backend.app.services import audit
from backend.app.services.common import commit
from backend.app.services.monitoring import HealthMonitor
from backend.app.services.notifications import NotificationService
from backend.app.services.rpo import RPOMonitor


class AlertEngine:
    def __init__(self, session, settings):
        self.session = session
        self.settings = settings

    def _existing(self, category, title, system_id=None):
        statement = select(Alert).where(
            Alert.category == category,
            Alert.title == title,
            Alert.status != AlertStatus.RESOLVED,
        )
        if system_id is None:
            statement = statement.where(Alert.system_id.is_(None))
        else:
            statement = statement.where(Alert.system_id == system_id)
        return self.session.scalar(statement.order_by(Alert.created_at.desc()).limit(1))

    def _create(self, category, title, message, severity, system_id=None, is_demo=False):
        existing = self._existing(category, title, system_id)
        if existing is not None:
            return None
        alert = Alert(
            system_id=system_id,
            severity=severity,
            status=AlertStatus.OPEN,
            category=category,
            title=title[:200],
            message=message[:2000],
            is_demo=is_demo,
        )
        self.session.add(alert)
        self.session.flush()
        NotificationService(self.session).for_alert(alert)
        return alert

    def evaluate(self, now=None):
        now = utcnow() if now is None else now
        created = []
        rpo = RPOMonitor(self.session, self.settings).report(now)
        for item in rpo.items:
            severity = None
            if item.status in {RPOStatus.BREACHED, RPOStatus.NO_BACKUP}:
                severity = AlertSeverity.HIGH
            elif item.status is RPOStatus.AT_RISK:
                severity = AlertSeverity.MEDIUM
            if severity is None:
                continue
            alert = self._create(
                'automation_rpo',
                f'RPO risk: {item.system_name}',
                item.reason,
                severity,
                item.system_id,
            )
            if alert is not None:
                created.append(alert)
        for item in HealthMonitor(self.session, self.settings).latest():
            if item.status is ComponentHealth.UNAVAILABLE:
                alert = self._create(
                    'monitoring_component',
                    f'Component unavailable: {item.component.value}',
                    item.reason,
                    AlertSeverity.HIGH,
                )
                if alert is not None:
                    created.append(alert)
            elif item.status is ComponentHealth.DEGRADED:
                alert = self._create(
                    'monitoring_component',
                    f'Component degraded: {item.component.value}',
                    item.reason,
                    AlertSeverity.MEDIUM,
                )
                if alert is not None:
                    created.append(alert)
        dead = self.session.scalar(
            select(func.count()).select_from(JobQueueItem).where(JobQueueItem.status == QueueJobStatus.DEAD_LETTER)
        ) or 0
        if dead:
            alert = self._create(
                'automation_queue',
                'Automation dead-letter jobs require review',
                f'{dead} simulated automation job(s) reached the dead-letter state after bounded retries.',
                AlertSeverity.HIGH,
            )
            if alert is not None:
                created.append(alert)
        missed = self.session.scalar(
            select(func.count()).select_from(ScheduleOccurrence).where(
                ScheduleOccurrence.status == ScheduleOccurrenceStatus.MISSED,
                ScheduleOccurrence.created_at >= now - timedelta(hours=24),
            )
        ) or 0
        if missed:
            alert = self._create(
                'automation_scheduler',
                'Automation occurrences missed',
                f'{missed} scheduled occurrence(s) were outside the catch-up window in the last 24 hours.',
                AlertSeverity.MEDIUM,
            )
            if alert is not None:
                created.append(alert)
        commit(self.session)
        return created

    def update(self, alert_id, payload: AlertUpdate, principal, request_id=None):
        alert = self.session.get(Alert, alert_id)
        if alert is None:
            raise not_found('alert')
        if alert.status is AlertStatus.RESOLVED:
            raise conflict('alert_already_resolved', 'The alert is already resolved')
        if payload.action == 'ACKNOWLEDGE':
            if alert.status is AlertStatus.OPEN:
                alert.status = AlertStatus.ACKNOWLEDGED
            action = 'alert.acknowledge'
        else:
            if payload.evidence is None:
                raise conflict('evidence_required', 'Evidence is required to resolve an alert')
            alert.status = AlertStatus.RESOLVED
            alert.resolved_at = utcnow()
            action = 'alert.resolve'
        audit.record(
            self.session, principal, action, 'alert', alert.id,
            request_id=request_id,
            details={'status': alert.status.value, 'evidence': payload.evidence},
            is_demo=alert.is_demo,
        )
        commit(self.session)
        self.session.refresh(alert)
        return alert
