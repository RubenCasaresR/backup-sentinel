"""Phase 6 monitoring, RPO, alert and notification tests."""
from datetime import UTC, datetime

from sqlalchemy import func, select

from backend.app.core.time import utcnow
from backend.app.models.entities import (
    Alert,
    AuditEvent,
    ComponentHealthSnapshot,
    Notification,
)
from backend.app.models.enums import (
    AlertStatus,
    AutomationTaskType,
    ComponentHealth,
    ComponentKind,
    QueueJobStatus,
    RPOStatus,
)
from backend.app.schemas.alerts import AlertUpdate
from backend.app.security.auth import Principal
from backend.app.services.alert_engine import AlertEngine
from backend.app.services.metrics import MetricsService
from backend.app.services.monitoring import HealthMonitor, MonitoringService
from backend.app.services.queue import JobQueueService
from backend.app.services.rpo import RPOMonitor

NOW = datetime(2026, 1, 15, 12, 0, tzinfo=UTC)


def _rpo_by_name(report):
    return {item.system_name: item for item in report.items}


def test_rpo_classifies_healthy_breached_unknown_and_no_backup(seeded_session, settings):
    report = RPOMonitor(seeded_session, settings).report(utcnow())
    items = _rpo_by_name(report)
    assert items['Sede Demo'].status is RPOStatus.HEALTHY
    assert items['Negocio Demo'].status is RPOStatus.BREACHED
    assert items['HelpDesk'].status is RPOStatus.UNKNOWN
    assert items['Sistema empresarial Demo'].status is RPOStatus.BREACHED
    assert items['Sitio web Demo'].status is RPOStatus.NO_BACKUP
    assert report.overall_status is RPOStatus.BREACHED
    assert report.simulated is True
    assert report.threshold_hours == settings.rpo_hours


def test_unverified_artifact_is_not_recoverable_for_rpo(seeded_session, settings):
    report = RPOMonitor(seeded_session, settings).report(utcnow())
    helpdesk = _rpo_by_name(report)['HelpDesk']
    assert helpdesk.status is RPOStatus.UNKNOWN
    assert 'none is recoverable' in helpdesk.reason


def test_health_check_persists_all_components_and_unknown_is_visible(seeded_session, settings):
    monitor = HealthMonitor(seeded_session, settings)
    items = monitor.check(NOW)
    seeded_session.commit()
    assert len(items) == len(ComponentKind)
    statuses = {item.component: item.status for item in items}
    assert statuses[ComponentKind.API] is ComponentHealth.HEALTHY
    assert statuses[ComponentKind.DATABASE] is ComponentHealth.HEALTHY
    assert statuses[ComponentKind.NEUBOX] is ComponentHealth.UNKNOWN
    persisted = seeded_session.scalar(
        select(func.count()).select_from(ComponentHealthSnapshot)
    )
    assert persisted == len(ComponentKind)
    latest = monitor.latest()
    assert len(latest) == len(ComponentKind)
    assert all(item.checked_at == NOW for item in latest)


def test_missing_component_remains_unknown(seeded_session, settings):
    items = HealthMonitor(seeded_session, settings).latest()
    assert len(items) == len(ComponentKind)
    assert all(item.status is ComponentHealth.UNKNOWN for item in items)
    assert all(item.checked_at is None for item in items)


def test_monitoring_summary_never_claims_production_health(seeded_session, settings):
    HealthMonitor(seeded_session, settings).check(utcnow())
    seeded_session.commit()
    summary = MonitoringService(seeded_session, settings).summary(utcnow())
    assert summary.simulated is True
    assert summary.rpo.overall_status is RPOStatus.BREACHED
    assert summary.overall_component_status in {ComponentHealth.UNKNOWN, ComponentHealth.DEGRADED}
    assert sum(summary.component_counts.values()) == len(ComponentKind)
    assert 'This summary does not assert production health or real recovery capability.' in summary.notes


def test_metrics_count_only_persisted_records(seeded_session):
    metrics = MetricsService(seeded_session).snapshot()
    assert metrics.systems_total == 5
    assert metrics.systems_active == 5
    assert metrics.jobs_total == 5
    assert metrics.jobs_completed == 2
    assert metrics.jobs_failed == 1
    assert metrics.artifacts_total == 4
    assert metrics.artifacts_verified == 3
    assert metrics.alerts_open == 2
    assert metrics.queue_total == 1
    assert metrics.schedules_enabled == 3
    assert metrics.simulated is True


def test_alert_engine_deduplicates_and_creates_in_app_notifications(seeded_session, settings):
    engine = AlertEngine(seeded_session, settings)
    first = engine.evaluate(utcnow())
    seeded_session.expire_all()
    first_count = seeded_session.scalar(select(func.count()).select_from(Alert))
    notification_count = seeded_session.scalar(select(func.count()).select_from(Notification))
    second = engine.evaluate(utcnow())
    seeded_session.expire_all()
    second_count = seeded_session.scalar(select(func.count()).select_from(Alert))
    assert len(first) == 3
    assert second == []
    assert first_count == second_count
    assert notification_count == len(first)
    rpo_alerts = seeded_session.scalar(
        select(func.count()).select_from(Alert).where(Alert.category == 'automation_rpo')
    )
    assert rpo_alerts == 3


def test_queue_failures_trigger_dead_letter_alert(seeded_session, settings):
    queue = JobQueueService(seeded_session, settings)
    item = queue.enqueue(AutomationTaskType.AGENT_CHECK, 'alert-dead-letter', available_at=NOW)
    seeded_session.commit()
    claimed = queue.claim_next(NOW)
    queue.fail(claimed.id, claimed.lease_token, 'signature_invalid', 'invalid signature', NOW)
    seeded_session.commit()
    created = AlertEngine(seeded_session, settings).evaluate(NOW)
    assert any(alert.category == 'automation_queue' for alert in created)
    assert item.status is QueueJobStatus.DEAD_LETTER


def test_alert_api_requires_evidence_and_resolves_once(seeded_client):
    alerts = seeded_client.get('/api/v1/alerts', params={'status': 'OPEN'}).json()['items']
    alert = next(item for item in alerts if item['title'] == 'Respaldo pendiente de verificación')
    short = seeded_client.patch(
        f"/api/v1/alerts/{alert['id']}",
        json={'action': 'RESOLVE', 'evidence': 'no'},
    )
    assert short.status_code == 422
    acknowledged = seeded_client.patch(
        f"/api/v1/alerts/{alert['id']}",
        json={'action': 'ACKNOWLEDGE'},
    )
    assert acknowledged.status_code == 200
    assert acknowledged.json()['status'] == 'ACKNOWLEDGED'
    resolved = seeded_client.patch(
        f"/api/v1/alerts/{alert['id']}",
        json={'action': 'RESOLVE', 'evidence': 'Verified by local simulated check.'},
    )
    assert resolved.status_code == 200, resolved.text
    assert resolved.json()['status'] == 'RESOLVED'
    again = seeded_client.patch(
        f"/api/v1/alerts/{alert['id']}",
        json={'action': 'RESOLVE', 'evidence': 'Verified by local simulated check.'},
    )
    assert again.status_code == 409


def test_monitoring_check_api_creates_alerts_notifications_and_metric(seeded_client):
    response = seeded_client.post('/api/v1/monitoring/check')
    assert response.status_code == 200, response.text
    body = response.json()
    assert body['checked'] == len(ComponentKind)
    assert body['alerts_created'] == 3
    assert body['notifications_created'] == 3
    notifications = seeded_client.get('/api/v1/notifications', params={'unread_only': True})
    assert notifications.status_code == 200
    assert notifications.json()['total'] == 3
    summary = seeded_client.get('/api/v1/monitoring/summary')
    assert summary.status_code == 200
    assert summary.json()['simulated'] is True
    assert summary.json()['metrics']['notifications_unread'] == 3


def test_notification_api_marks_read_and_keeps_local_delivery(seeded_client):
    seeded_client.post('/api/v1/monitoring/check')
    items = seeded_client.get('/api/v1/notifications').json()['items']
    assert items
    assert all(item['channel'] == 'IN_APP' and item['delivery_status'] == 'STORED_LOCAL' for item in items)
    first = items[0]
    marked = seeded_client.patch(f"/api/v1/notifications/{first['id']}/read")
    assert marked.status_code == 200, marked.text
    assert marked.json()['status'] == 'READ'
    assert marked.json()['read_at'] is not None
    unread = seeded_client.get('/api/v1/notifications', params={'unread_only': True}).json()
    assert unread['total'] == len(items) - 1
    repeated = seeded_client.patch(f"/api/v1/notifications/{first['id']}/read")
    assert repeated.status_code == 200
    assert repeated.json()['status'] == 'READ'


def test_monitoring_components_api_is_honest_before_any_check(seeded_client):
    response = seeded_client.get('/api/v1/monitoring/components')
    assert response.status_code == 200
    body = response.json()
    assert body['simulated'] is True
    assert len(body['items']) == len(ComponentKind)
    assert body['counts'] == {'UNKNOWN': len(ComponentKind)}
    assert all(item['checked_at'] is None for item in body['items'])
    rpo = seeded_client.get('/api/v1/monitoring/rpo')
    assert rpo.status_code == 200
    assert rpo.json()['overall_status'] == 'BREACHED'
    assert rpo.json()['simulated'] is True


def test_monitoring_check_api_does_not_contact_real_services(seeded_client):
    response = seeded_client.post('/api/v1/monitoring/check')
    assert response.status_code == 200
    assert 'do not contact NEUBOX' in response.json()['notes'][0]
    items = response.json()['items']
    simulated = [item for item in items if item['simulated']]
    assert len(simulated) == len(items) - 2
    assert {item['component'] for item in items if item['status'] == 'HEALTHY'} == {'API', 'DATABASE'}


def test_alert_resolution_is_audited(seeded_session, settings):
    seeded_session.expire_all()
    alert = seeded_session.scalar(select(Alert).where(Alert.title == 'Respaldo pendiente de verificación'))
    AlertEngine(seeded_session, settings).update(
        alert.id,
        AlertUpdate(action='RESOLVE', evidence='Evidence collected locally.'),
        Principal('tester', ()),
    )
    actions = {event.action for event in seeded_session.scalars(select(AuditEvent)).all()}
    assert 'alert.resolve' in actions
    assert alert.status is AlertStatus.RESOLVED
