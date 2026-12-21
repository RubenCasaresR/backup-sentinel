"""Alert endpoints."""
import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Request

from backend.app.api.deps import PaginationDep, PrincipalDep, RequestIdDep, SessionDep
from backend.app.models.enums import AlertSeverity, AlertStatus
from backend.app.schemas.alerts import AlertCreate, AlertRead, AlertUpdate
from backend.app.schemas.common import Page
from backend.app.services.alert_engine import AlertEngine
from backend.app.services.alerts import AlertService

router = APIRouter(tags=['alerts'])


@router.get('/api/v1/alerts', response_model=Page[AlertRead])
def list_alerts(
    session: SessionDep,
    params: PaginationDep,
    status: Annotated[AlertStatus | None, Query()] = None,
    severity: Annotated[AlertSeverity | None, Query()] = None,
    system_id: Annotated[uuid.UUID | None, Query()] = None,
):
    return AlertService(session).list(params, status, severity, system_id)


@router.post('/api/v1/alerts', response_model=AlertRead, status_code=201)
def create_alert(payload: AlertCreate, session: SessionDep, principal: PrincipalDep, request_id: RequestIdDep):
    return AlertService(session).create(payload, principal, request_id)


@router.get('/api/v1/alerts/{alert_id}', response_model=AlertRead)
def get_alert(alert_id: uuid.UUID, session: SessionDep):
    return AlertService(session).get(alert_id)


@router.patch('/api/v1/alerts/{alert_id}', response_model=AlertRead)
def update_alert(
    alert_id: uuid.UUID,
    payload: AlertUpdate,
    request: Request,
    session: SessionDep,
    principal: PrincipalDep,
    request_id: RequestIdDep,
):
    return AlertEngine(session, request.app.state.settings).update(alert_id, payload, principal, request_id)
