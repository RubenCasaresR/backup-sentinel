"""Backup job endpoints and explicitly simulated execution."""
import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Request

from backend.app.api.deps import PaginationDep, PrincipalDep, RequestIdDep, SessionDep
from backend.app.models.enums import JobStatus, JobType
from backend.app.schemas.common import Page
from backend.app.schemas.jobs import (
    BackupJobCreate,
    BackupJobRead,
    JobSimulationRequest,
    JobSimulationResponse,
)
from backend.app.services.jobs import BackupJobService
from backend.app.services.simulation import SimulationService

router = APIRouter(tags=['jobs'])


@router.get('/api/v1/jobs', response_model=Page[BackupJobRead])
def list_jobs(
    session: SessionDep,
    params: PaginationDep,
    system_id: Annotated[uuid.UUID | None, Query()] = None,
    status: Annotated[JobStatus | None, Query()] = None,
    job_type: Annotated[JobType | None, Query()] = None,
):
    return BackupJobService(session).list(params, system_id, status, job_type)


@router.post('/api/v1/jobs', response_model=BackupJobRead, status_code=201)
def create_job(payload: BackupJobCreate, session: SessionDep, principal: PrincipalDep, request_id: RequestIdDep):
    return BackupJobService(session).create(payload, principal, request_id)


@router.get('/api/v1/jobs/{job_id}', response_model=BackupJobRead)
def get_job(job_id: uuid.UUID, session: SessionDep):
    return BackupJobService(session).get(job_id)


@router.post('/api/v1/jobs/{job_id}/simulate', response_model=JobSimulationResponse)
def simulate_job(job_id: uuid.UUID, payload: JobSimulationRequest, request: Request, session: SessionDep, principal: PrincipalDep, request_id: RequestIdDep):
    return SimulationService(session, request.app.state.settings).simulate_job(job_id, payload.scenario, payload.artifact_size_bytes, principal, request_id)
