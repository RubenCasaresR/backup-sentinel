"""Verified NEUBOX pilot repository API."""
import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Request

from backend.app.api.deps import PrincipalDep, RequestIdDep, SessionDep
from backend.app.schemas.automation import ScheduleRead
from backend.app.schemas.neubox import (
    NeuboxBackupListRead,
    NeuboxEventRead,
    NeuboxOverviewRead,
    NeuboxRestorePreparationRead,
    NeuboxScheduleCreate,
    NeuboxSyncRead,
    NeuboxVerifyRead,
)
from backend.app.services.neubox import NeuboxIntegrationService

router = APIRouter(tags=['neubox'])


@router.get('/api/v1/neubox/overview', response_model=NeuboxOverviewRead)
def neubox_overview(request: Request, session: SessionDep):
    return NeuboxIntegrationService(session, request.app.state.settings).overview()


@router.get('/api/v1/neubox/backups', response_model=NeuboxBackupListRead)
def neubox_backups(request: Request, session: SessionDep):
    return NeuboxIntegrationService(session, request.app.state.settings).list_packages()


@router.get('/api/v1/neubox/events', response_model=list[NeuboxEventRead])
def neubox_events(
    request: Request,
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
):
    return NeuboxIntegrationService(session, request.app.state.settings).events(limit)


@router.post('/api/v1/neubox/sync', response_model=NeuboxSyncRead)
def neubox_sync(
    request: Request,
    session: SessionDep,
    principal: PrincipalDep,
    request_id: RequestIdDep,
):
    return NeuboxIntegrationService(session, request.app.state.settings).sync(
        principal, request_id=request_id
    )


@router.post('/api/v1/neubox/backups/{backup_id}/verify', response_model=NeuboxVerifyRead)
def neubox_verify(
    backup_id: uuid.UUID,
    request: Request,
    session: SessionDep,
    principal: PrincipalDep,
    request_id: RequestIdDep,
):
    return NeuboxIntegrationService(session, request.app.state.settings).verify_backup(
        backup_id, principal, request_id=request_id
    )


@router.post(
    '/api/v1/neubox/backups/{backup_id}/restore-preparation',
    response_model=NeuboxRestorePreparationRead,
)
def neubox_restore_preparation(
    backup_id: uuid.UUID,
    request: Request,
    session: SessionDep,
    principal: PrincipalDep,
    request_id: RequestIdDep,
):
    return NeuboxIntegrationService(session, request.app.state.settings).prepare_restore(
        backup_id, principal, request_id=request_id
    )


@router.post('/api/v1/neubox/schedules', response_model=ScheduleRead, status_code=201)
def neubox_create_schedule(
    payload: NeuboxScheduleCreate,
    request: Request,
    session: SessionDep,
    principal: PrincipalDep,
    request_id: RequestIdDep,
):
    return NeuboxIntegrationService(session, request.app.state.settings).create_schedule(
        payload, principal, request_id=request_id
    )
