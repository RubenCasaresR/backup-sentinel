"""Storage location, capacity, health and reconciliation endpoints."""
import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Request

from backend.app.api.deps import (
    PaginationDep,
    PrincipalDep,
    RequestIdDep,
    SessionDep,
)
from backend.app.models.enums import (
    AlertSeverity,
    AlertStatus,
    StorageHealthScenario,
    StorageStatus,
    StorageType,
)
from backend.app.schemas.alerts import AlertRead
from backend.app.schemas.common import Page
from backend.app.schemas.storage import (
    ReconciliationReportRead,
    ReconciliationRequest,
    StorageCapacityRead,
    StorageHealthRead,
    StorageLocationCreate,
    StorageLocationPatch,
    StorageLocationRead,
    StorageSummaryRead,
    UsageBySystemResponse,
)
from backend.app.services.storage_engine import (
    StorageAlertService,
    StorageReconciliationService,
    StorageService,
)

router = APIRouter(tags=['storage'])


@router.get('/api/v1/storage', response_model=Page[StorageLocationRead])
def list_storage(
    request: Request,
    session: SessionDep,
    params: PaginationDep,
    storage_type: Annotated[StorageType | None, Query()] = None,
    status: Annotated[StorageStatus | None, Query()] = None,
    is_primary: Annotated[bool | None, Query()] = None,
    root_alias: Annotated[str | None, Query(max_length=64)] = None,
):
    return StorageService(session, request.app.state.settings).list(params, storage_type, status, is_primary, root_alias)


@router.post('/api/v1/storage', response_model=StorageLocationRead, status_code=201)
def create_storage(
    payload: StorageLocationCreate,
    request: Request,
    session: SessionDep,
    principal: PrincipalDep,
    request_id: RequestIdDep,
):
    return StorageService(session, request.app.state.settings).create(payload, principal, request_id)


@router.get('/api/v1/storage/summary', response_model=StorageSummaryRead)
def storage_summary(request: Request, session: SessionDep):
    return StorageService(session, request.app.state.settings).summary()


@router.get('/api/v1/storage/usage-by-system', response_model=UsageBySystemResponse)
def storage_usage_by_system(request: Request, session: SessionDep):
    return StorageService(session, request.app.state.settings).usage_by_system()


@router.get('/api/v1/storage/alerts', response_model=Page[AlertRead])
def storage_alerts(
    session: SessionDep,
    params: PaginationDep,
    status: Annotated[AlertStatus | None, Query()] = None,
    severity: Annotated[AlertSeverity | None, Query()] = None,
    storage_location_id: Annotated[uuid.UUID | None, Query()] = None,
):
    return StorageAlertService(session).list(params, status, severity, storage_location_id)


@router.post('/api/v1/storage/reconciliation/preview', response_model=ReconciliationReportRead, status_code=201)
def reconcile_storage(
    payload: ReconciliationRequest,
    request: Request,
    session: SessionDep,
    principal: PrincipalDep,
    request_id: RequestIdDep,
):
    return StorageReconciliationService(session, request.app.state.settings).preview(payload, principal, request_id)


@router.get('/api/v1/storage/{location_id}', response_model=StorageLocationRead)
def get_storage(location_id: uuid.UUID, request: Request, session: SessionDep):
    return StorageService(session, request.app.state.settings).get(location_id)


@router.patch('/api/v1/storage/{location_id}', response_model=StorageLocationRead)
def update_storage(
    location_id: uuid.UUID,
    payload: StorageLocationPatch,
    request: Request,
    session: SessionDep,
    principal: PrincipalDep,
    request_id: RequestIdDep,
):
    return StorageService(session, request.app.state.settings).update(location_id, payload, principal, request_id)


@router.get('/api/v1/storage/{location_id}/capacity', response_model=StorageCapacityRead)
def storage_capacity(location_id: uuid.UUID, request: Request, session: SessionDep):
    return StorageService(session, request.app.state.settings).capacity(location_id)


@router.get('/api/v1/storage/{location_id}/health', response_model=StorageHealthRead)
def storage_health(
    location_id: uuid.UUID,
    request: Request,
    session: SessionDep,
    scenario: Annotated[StorageHealthScenario | None, Query()] = None,
):
    return StorageService(session, request.app.state.settings).health(location_id, scenario)
