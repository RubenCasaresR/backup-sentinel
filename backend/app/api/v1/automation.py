"""Persistent schedules and explicit automation ticks."""
import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Request

from backend.app.api.deps import PaginationDep, PrincipalDep, RequestIdDep, SessionDep
from backend.app.models.enums import (
    AutomationTaskType,
    QueueJobStatus,
    ScheduleKind,
    ScheduleOccurrenceStatus,
)
from backend.app.schemas.automation import (
    AutomationHistoryItem,
    AutomationRunResponse,
    AutomationSummary,
    QueueJobRead,
    ScheduleCreate,
    SchedulePreviewRequest,
    SchedulePreviewResponse,
    ScheduleRead,
    ScheduleUpdate,
)
from backend.app.schemas.common import Page
from backend.app.services import audit
from backend.app.services.automation import AutomationService
from backend.app.services.common import commit
from backend.app.services.scheduler import SchedulerService

router = APIRouter(tags=['automation'])


@router.get('/api/v1/schedules', response_model=Page[ScheduleRead])
def list_schedules(
    session: SessionDep,
    params: PaginationDep,
    system_id: Annotated[uuid.UUID | None, Query()] = None,
    enabled: Annotated[bool | None, Query()] = None,
    kind: Annotated[ScheduleKind | None, Query()] = None,
):
    return SchedulerService(session, None).list(params, system_id, enabled, kind)


@router.post('/api/v1/schedules', response_model=ScheduleRead, status_code=201)
def create_schedule(payload: ScheduleCreate, request: Request, session: SessionDep, principal: PrincipalDep, request_id: RequestIdDep):
    return SchedulerService(session, request.app.state.settings).create(payload, principal, request_id)


@router.get('/api/v1/schedules/upcoming', response_model=list[ScheduleRead])
def upcoming_schedules(session: SessionDep, limit: Annotated[int, Query(ge=1, le=50)] = 10):
    return SchedulerService(session, None).upcoming(limit)


@router.post('/api/v1/schedules/preview', response_model=SchedulePreviewResponse)
def preview_schedule(payload: SchedulePreviewRequest, request: Request, session: SessionDep):
    return SchedulerService(session, request.app.state.settings).preview(payload)


@router.get('/api/v1/schedules/{schedule_id}', response_model=ScheduleRead)
def get_schedule(schedule_id: uuid.UUID, session: SessionDep):
    return SchedulerService(session, None).get(schedule_id)


@router.patch('/api/v1/schedules/{schedule_id}', response_model=ScheduleRead)
def update_schedule(
    schedule_id: uuid.UUID,
    payload: ScheduleUpdate,
    request: Request,
    session: SessionDep,
    principal: PrincipalDep,
    request_id: RequestIdDep,
):
    return SchedulerService(session, request.app.state.settings).update(schedule_id, payload, principal, request_id)


@router.get('/api/v1/automation/summary', response_model=AutomationSummary)
def automation_summary(request: Request, session: SessionDep):
    return AutomationService(session, request.app.state.settings).summary()


@router.get('/api/v1/automation/history', response_model=Page[AutomationHistoryItem])
def automation_history(
    request: Request,
    session: SessionDep,
    params: PaginationDep,
    schedule_id: Annotated[uuid.UUID | None, Query()] = None,
    status: Annotated[ScheduleOccurrenceStatus | None, Query()] = None,
    queue_status: Annotated[QueueJobStatus | None, Query()] = None,
):
    return AutomationService(session, request.app.state.settings).history(params, schedule_id, status, queue_status)


@router.get('/api/v1/automation/jobs', response_model=Page[QueueJobRead])
def automation_jobs(
    request: Request,
    session: SessionDep,
    params: PaginationDep,
    status: Annotated[QueueJobStatus | None, Query()] = None,
    task_type: Annotated[AutomationTaskType | None, Query()] = None,
    system_id: Annotated[uuid.UUID | None, Query()] = None,
):
    return AutomationService(session, request.app.state.settings).jobs(params, status, task_type, system_id)


@router.post('/api/v1/automation/run', response_model=AutomationRunResponse)
def run_automation_once(request: Request, session: SessionDep, principal: PrincipalDep, request_id: RequestIdDep):
    result = AutomationService(session, request.app.state.settings).run_once()
    audit.record(
        session, principal, 'automation.run', 'automation', 'manual-tick',
        request_id=request_id,
        details={
            'enqueued': result.enqueued,
            'missed': result.missed,
            'processed': result.processed,
            'mode': 'SIMULATED',
        },
    )
    commit(session)
    return result
