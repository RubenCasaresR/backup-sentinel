"""Administrative audit read endpoint. Audit rows are append-only in the API."""
from typing import Annotated

from fastapi import APIRouter, Query

from backend.app.api.deps import PaginationDep, SessionDep
from backend.app.models.enums import AuditOutcome
from backend.app.repositories.admin import AuditEventRepository
from backend.app.schemas.audit import AuditEventRead
from backend.app.schemas.common import Page
from backend.app.services.common import page

router = APIRouter(tags=['audit'])


@router.get('/api/v1/audit-events', response_model=Page[AuditEventRead])
def list_audit_events(
    session: SessionDep,
    params: PaginationDep,
    action: Annotated[str | None, Query(max_length=120)] = None,
    entity_type: Annotated[str | None, Query(max_length=80)] = None,
    outcome: Annotated[AuditOutcome | None, Query()] = None,
    actor: Annotated[str | None, Query(max_length=120)] = None,
):
    items, total = AuditEventRepository(session).list(params, action, entity_type, outcome, actor)
    return page(items, total, params)
