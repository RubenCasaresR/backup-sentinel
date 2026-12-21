"""Monitoring, component health and RPO endpoints."""
from fastapi import APIRouter, Request

from backend.app.api.deps import PrincipalDep, RequestIdDep, SessionDep
from backend.app.core.time import utcnow
from backend.app.schemas.monitoring import (
    HealthCheckResponse,
    MonitoringComponentsResponse,
    MonitoringSummary,
    RPOReport,
)
from backend.app.services import audit
from backend.app.services.alert_engine import AlertEngine
from backend.app.services.common import commit
from backend.app.services.monitoring import HealthMonitor, MonitoringService
from backend.app.services.rpo import RPOMonitor

router = APIRouter(tags=['monitoring'])


@router.get('/api/v1/monitoring/components', response_model=MonitoringComponentsResponse)
def monitoring_components(request: Request, session: SessionDep):
    return HealthMonitor(session, request.app.state.settings).components_response()


@router.get('/api/v1/monitoring/summary', response_model=MonitoringSummary)
def monitoring_summary(request: Request, session: SessionDep):
    return MonitoringService(session, request.app.state.settings).summary()


@router.get('/api/v1/monitoring/rpo', response_model=RPOReport)
def monitoring_rpo(request: Request, session: SessionDep):
    return RPOMonitor(session, request.app.state.settings).report()


@router.post('/api/v1/monitoring/check', response_model=HealthCheckResponse)
def monitoring_check(request: Request, session: SessionDep, principal: PrincipalDep, request_id: RequestIdDep):
    now = utcnow()
    monitor = HealthMonitor(session, request.app.state.settings)
    items = monitor.check(now)
    alerts = AlertEngine(session, request.app.state.settings).evaluate(now)
    audit.record(
        session, principal, 'monitoring.check', 'monitoring', 'local-check',
        request_id=request_id,
        details={'checked': len(items), 'alerts_created': len(alerts), 'mode': 'SIMULATED'},
    )
    commit(session)
    return HealthCheckResponse(
        generated_at=now,
        mode='SIMULATED',
        simulated=True,
        checked=len(items),
        alerts_created=len(alerts),
        notifications_created=len(alerts),
        items=items,
        notes=[
            'Health checks are local and do not contact NEUBOX, disks, agents or real restore targets.',
            'Unknown or simulated components are not equivalent to healthy components.',
        ],
    )
