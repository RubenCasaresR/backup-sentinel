"""Local component health checks and monitoring summaries."""
import time

from sqlalchemy import func, select, text

from backend.app.adapters.factory import build_adapters
from backend.app.core.time import as_utc, utcnow
from backend.app.models.entities import (
    Agent,
    BackupSchedule,
    ComponentHealthSnapshot,
    JobQueueItem,
    RestoreRequest,
    StorageLocation,
)
from backend.app.models.enums import (
    AgentStatus,
    ComponentHealth,
    ComponentKind,
    ExecutionMode,
    QueueJobStatus,
    RestoreStatus,
    RPOStatus,
    StorageStatus,
)
from backend.app.schemas.monitoring import (
    ComponentHealthRead,
    MonitoringComponentsResponse,
    MonitoringSummary,
)
from backend.app.services.metrics import MetricsService
from backend.app.services.rpo import RPOMonitor

SEVERITY_ORDER = {
    ComponentHealth.HEALTHY: 0,
    ComponentHealth.SIMULATED: 1,
    ComponentHealth.DISABLED: 2,
    ComponentHealth.UNKNOWN: 3,
    ComponentHealth.DEGRADED: 4,
    ComponentHealth.UNAVAILABLE: 5,
}


def _worst(values):
    return max(values, key=lambda value: SEVERITY_ORDER[value])


class HealthMonitor:
    def __init__(self, session, settings):
        self.session = session
        self.settings = settings

    def _storage_status(self, locations):
        if not locations:
            return ComponentHealth.UNKNOWN, 'No storage location is configured for this role.'
        statuses = {location.status for location in locations}
        if statuses & {StorageStatus.OFFLINE, StorageStatus.UNAVAILABLE, StorageStatus.ERROR, StorageStatus.FULL}:
            return ComponentHealth.UNAVAILABLE, 'At least one configured storage location is unavailable or full.'
        if statuses & {StorageStatus.LOW_SPACE, StorageStatus.DEGRADED, StorageStatus.READ_ONLY}:
            return ComponentHealth.DEGRADED, 'At least one configured storage location is degraded or read-only.'
        if all(location.capacity_verified for location in locations):
            return ComponentHealth.HEALTHY, 'Configured metadata reports verified capacity for every location.'
        return ComponentHealth.SIMULATED, 'Storage state is based on administrative metadata and has not been re-measured.'

    def check(self, now=None, persist=True):
        now = as_utc(now) or utcnow()
        results = []

        def add(component, status, source, reason, simulated=True, latency_ms=None, details=None):
            snapshot_id = None
            if persist:
                snapshot = ComponentHealthSnapshot(
                    component=component,
                    status=status,
                    source=source,
                    reason=reason,
                    latency_ms=latency_ms,
                    simulated=simulated,
                    checked_at=now,
                    details=details or {},
                )
                self.session.add(snapshot)
                self.session.flush()
                snapshot_id = snapshot.id
            results.append(
                ComponentHealthRead(
                    id=snapshot_id,
                    component=component,
                    status=status,
                    source=source,
                    reason=reason,
                    latency_ms=latency_ms,
                    simulated=simulated,
                    checked_at=now,
                    details=details or {},
                )
            )

        add(
            ComponentKind.API,
            ComponentHealth.HEALTHY,
            'LOCAL_ADMIN',
            'The local administrative API is responding.',
            simulated=False,
            latency_ms=0,
            details={'version': self.settings.version, 'local_only': self.settings.local_only},
        )
        started = time.perf_counter()
        try:
            self.session.execute(text('SELECT 1'))
            add(
                ComponentKind.DATABASE,
                ComponentHealth.HEALTHY,
                'LOCAL_DATABASE',
                'A local database round-trip succeeded.',
                simulated=False,
                latency_ms=max(0, int((time.perf_counter() - started) * 1000)),
                details={'dialect': self.session.bind.dialect.name if self.session.bind is not None else 'unknown'},
            )
        except Exception:  # noqa: BLE001 - health checks must persist an unavailable result instead of crashing
            self.session.rollback()
            add(
                ComponentKind.DATABASE,
                ComponentHealth.UNAVAILABLE,
                'LOCAL_DATABASE',
                'The local database round-trip failed.',
                simulated=False,
            )

        schedules = self.session.scalar(
            select(func.count()).select_from(BackupSchedule).where(BackupSchedule.enabled.is_(True))
        ) or 0
        add(
            ComponentKind.SCHEDULER,
            ComponentHealth.SIMULATED if schedules else ComponentHealth.UNKNOWN,
            'PERSISTED_METADATA',
            'Schedules are persisted and advanced only by explicit ticks; no daemon is running.' if schedules else 'No enabled schedule is configured.',
            details={'enabled_schedules': schedules},
        )
        dead = self.session.scalar(
            select(func.count()).select_from(JobQueueItem).where(JobQueueItem.status == QueueJobStatus.DEAD_LETTER)
        ) or 0
        failed = self.session.scalar(
            select(func.count()).select_from(JobQueueItem).where(JobQueueItem.status == QueueJobStatus.FAILED)
        ) or 0
        add(
            ComponentKind.QUEUE,
            ComponentHealth.DEGRADED if (dead or failed) else ComponentHealth.SIMULATED,
            'PERSISTED_QUEUE',
            'The queue contains terminal failures.' if (dead or failed) else 'The queue is persisted; draining is manual and single-slot.',
            details={'dead_letter': dead, 'failed': failed},
        )

        build_adapters(ExecutionMode.SIMULATED)
        for component in (
            ComponentKind.BACKUP_ENGINE,
            ComponentKind.TRANSFER_ENGINE,
            ComponentKind.VERIFICATION_ENGINE,
            ComponentKind.RESTORE_ENGINE,
        ):
            add(
                component,
                ComponentHealth.SIMULATED,
                'SIMULATOR',
                'Only deterministic simulated adapters are available; no real engine was invoked.',
            )

        locations = list(self.session.scalars(select(StorageLocation)).all())
        primary = [location for location in locations if location.is_primary]
        secondary = [location for location in locations if not location.is_primary]
        status, reason = self._storage_status(primary)
        add(ComponentKind.PRIMARY_STORAGE, status, 'PERSISTED_METADATA', reason, details={'locations': len(primary)})
        status, reason = self._storage_status(secondary)
        add(ComponentKind.SECONDARY_STORAGE, status, 'PERSISTED_METADATA', reason, details={'locations': len(secondary)})

        agents = list(self.session.scalars(select(Agent)).all())
        if not agents:
            agent_status = ComponentHealth.UNKNOWN
            agent_reason = 'No agent is registered.'
        elif any(agent.status is AgentStatus.ONLINE for agent in agents):
            agent_status = ComponentHealth.SIMULATED
            agent_reason = 'Agent status comes from stored metadata; no agent heartbeat was contacted.'
        elif any(agent.status is AgentStatus.STALE for agent in agents):
            agent_status = ComponentHealth.DEGRADED
            agent_reason = 'At least one registered agent is stale.'
        else:
            agent_status = ComponentHealth.UNAVAILABLE
            agent_reason = 'No registered agent is online.'
        add(ComponentKind.AGENT, agent_status, 'PERSISTED_METADATA', agent_reason, details={'agents': len(agents)})

        add(
            ComponentKind.NEUBOX,
            ComponentHealth.UNKNOWN,
            'NOT_CONFIGURED',
            'NEUBOX connectivity, credentials and account state have not been verified.',
        )
        completed_restores = self.session.scalar(
            select(func.count()).select_from(RestoreRequest).where(RestoreRequest.status == RestoreStatus.COMPLETED)
        ) or 0
        add(
            ComponentKind.RESTORE_VERIFICATION,
            ComponentHealth.SIMULATED if completed_restores else ComponentHealth.UNKNOWN,
            'PERSISTED_METADATA',
            'Restore verification is simulated metadata; no real recovery was performed.' if completed_restores else 'No completed restore verification is recorded.',
            details={'completed_restores': completed_restores},
        )
        return results

    def latest(self):
        snapshots = list(
            self.session.scalars(
                select(ComponentHealthSnapshot)
                .order_by(ComponentHealthSnapshot.checked_at.desc(), ComponentHealthSnapshot.id)
            ).all()
        )
        latest = {}
        for snapshot in snapshots:
            latest.setdefault(snapshot.component, snapshot)
        items = []
        for component in ComponentKind:
            snapshot = latest.get(component)
            if snapshot is None:
                items.append(
                    ComponentHealthRead(
                        id=None,
                        component=component,
                        status=ComponentHealth.UNKNOWN,
                        source='NOT_CHECKED',
                        reason='No health check has been persisted for this component.',
                        latency_ms=None,
                        simulated=True,
                        checked_at=None,
                        details={},
                    )
                )
            else:
                items.append(ComponentHealthRead.model_validate(snapshot))
        return items

    def components_response(self):
        items = self.latest()
        counts = {}
        for item in items:
            counts[item.status.value] = counts.get(item.status.value, 0) + 1
        return MonitoringComponentsResponse(
            generated_at=utcnow(),
            mode='SIMULATED',
            simulated=True,
            items=items,
            counts=counts,
            notes=[
                'A missing or UNKNOWN component is not healthy.',
                'API and database status are local checks; operational components are simulated or metadata-only.',
            ],
        )


class MonitoringService:
    def __init__(self, session, settings):
        self.session = session
        self.settings = settings
        self.health = HealthMonitor(session, settings)
        self.rpo = RPOMonitor(session, settings)
        self.metrics = MetricsService(session)

    def summary(self, now=None):
        now = as_utc(now) or utcnow()
        items = self.health.latest()
        counts = {}
        for item in items:
            counts[item.status.value] = counts.get(item.status.value, 0) + 1
        rpo = self.rpo.report(now)
        metrics = self.metrics.snapshot()
        component_status = ComponentHealth.UNKNOWN
        if any(item.status is not ComponentHealth.UNKNOWN or item.checked_at is not None for item in items):
            component_status = _worst([item.status for item in items])
        if rpo.overall_status is RPOStatus.BREACHED and SEVERITY_ORDER[component_status] < SEVERITY_ORDER[ComponentHealth.DEGRADED]:
            component_status = ComponentHealth.DEGRADED
        return MonitoringSummary(
            generated_at=now,
            mode='SIMULATED',
            simulated=True,
            component_counts=counts,
            overall_component_status=component_status,
            components=items,
            rpo=rpo,
            metrics=metrics,
            notes=[
                'This summary does not assert production health or real recovery capability.',
                'Unknown components remain visible and are not treated as healthy.',
                'Metrics are counts from local persisted records.',
            ],
        )
