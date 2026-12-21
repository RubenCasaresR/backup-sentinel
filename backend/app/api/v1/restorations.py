"""Restore request endpoints and explicitly simulated recovery."""
import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Request

from backend.app.api.deps import PaginationDep, PrincipalDep, RequestIdDep, SessionDep
from backend.app.models.enums import RestoreStatus
from backend.app.schemas.common import Page
from backend.app.schemas.restorations import (
    RestoreRequestCreate,
    RestoreRequestRead,
    RestoreSimulationRequest,
    RestoreSimulationResponse,
)
from backend.app.services.restorations import RestoreService
from backend.app.services.simulation import SimulationService

router = APIRouter(tags=['restorations'])


@router.get('/api/v1/restorations', response_model=Page[RestoreRequestRead])
def list_restorations(
    session: SessionDep,
    params: PaginationDep,
    status: Annotated[RestoreStatus | None, Query()] = None,
    artifact_id: Annotated[uuid.UUID | None, Query()] = None,
):
    return RestoreService(session).list(params, status, artifact_id)


@router.post('/api/v1/restorations', response_model=RestoreRequestRead, status_code=201)
def create_restoration(payload: RestoreRequestCreate, session: SessionDep, principal: PrincipalDep, request_id: RequestIdDep):
    return RestoreService(session).create(payload, principal, request_id)


@router.get('/api/v1/restorations/{restore_id}', response_model=RestoreRequestRead)
def get_restoration(restore_id: uuid.UUID, session: SessionDep):
    return RestoreService(session).get(restore_id)


@router.post('/api/v1/restorations/{restore_id}/simulate', response_model=RestoreSimulationResponse)
def simulate_restoration(restore_id: uuid.UUID, payload: RestoreSimulationRequest, request: Request, session: SessionDep, principal: PrincipalDep, request_id: RequestIdDep):
    return SimulationService(session, request.app.state.settings).simulate_restore(restore_id, payload.scenario, principal, request_id)
