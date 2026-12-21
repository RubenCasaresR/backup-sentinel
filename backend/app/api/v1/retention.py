"""Non-destructive retention planning endpoint."""
from fastapi import APIRouter, Request

from backend.app.api.deps import PrincipalDep, RequestIdDep, SessionDep
from backend.app.schemas.retention import RetentionPlanRead, RetentionPreviewRequest
from backend.app.services.storage_engine import RetentionEngine

router = APIRouter(tags=['retention'])


@router.post('/api/v1/retention/preview', response_model=RetentionPlanRead)
def preview_retention(
    payload: RetentionPreviewRequest,
    request: Request,
    session: SessionDep,
    principal: PrincipalDep,
    request_id: RequestIdDep,
):
    return RetentionEngine(session, request.app.state.settings).preview(
        payload.system_id,
        payload.policy_id,
        principal,
        request_id,
        dry_run=payload.dry_run,
    )
