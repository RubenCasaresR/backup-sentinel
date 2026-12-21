"""System endpoints."""
import uuid
from typing import Annotated

from fastapi import APIRouter, Query

from backend.app.api.deps import PaginationDep, PrincipalDep, RequestIdDep, SessionDep
from backend.app.models.enums import Criticality, SystemStatus, SystemType
from backend.app.schemas.common import Page
from backend.app.schemas.systems import SystemCreate, SystemPatch, SystemRead
from backend.app.services.systems import SystemService

router = APIRouter(tags=['systems'])


@router.get('/api/v1/systems', response_model=Page[SystemRead])
def list_systems(
    session: SessionDep,
    params: PaginationDep,
    hosting_account_id: Annotated[uuid.UUID | None, Query()] = None,
    status: Annotated[SystemStatus | None, Query()] = None,
    criticality: Annotated[Criticality | None, Query()] = None,
    system_type: Annotated[SystemType | None, Query()] = None,
):
    return SystemService(session).list(params, hosting_account_id, status, criticality, system_type)


@router.post('/api/v1/systems', response_model=SystemRead, status_code=201)
def create_system(payload: SystemCreate, session: SessionDep, principal: PrincipalDep, request_id: RequestIdDep):
    return SystemService(session).create(payload, principal, request_id)


@router.get('/api/v1/systems/{system_id}', response_model=SystemRead)
def get_system(system_id: uuid.UUID, session: SessionDep):
    return SystemService(session).get(system_id)


@router.patch('/api/v1/systems/{system_id}', response_model=SystemRead)
def update_system(system_id: uuid.UUID, payload: SystemPatch, session: SessionDep, principal: PrincipalDep, request_id: RequestIdDep):
    return SystemService(session).update(system_id, payload, principal, request_id)
