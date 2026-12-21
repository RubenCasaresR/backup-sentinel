"""Sensitive-operation approval requests. Approval never executes the operation."""
import uuid
from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import func, select

from backend.app.api.deps import PaginationDep, PrincipalDep, RequestIdDep, SessionDep
from backend.app.core.errors import APIError
from backend.app.models.entities import ApprovalRequest
from backend.app.models.enums import ApprovalStatus, AuditOutcome, SensitiveOperation
from backend.app.schemas.approvals import (
    ApprovalCreate,
    ApprovalDecisionRequest,
    ApprovalRead,
)
from backend.app.schemas.common import Page
from backend.app.services import audit
from backend.app.services import security as security_service
from backend.app.services.common import page

router = APIRouter(tags=['approvals'])


@router.get('/api/v1/approvals', response_model=Page[ApprovalRead])
def list_approvals(
    session: SessionDep,
    params: PaginationDep,
    status: Annotated[ApprovalStatus | None, Query()] = None,
    operation: Annotated[SensitiveOperation | None, Query()] = None,
):
    statement = select(ApprovalRequest)
    if status is not None:
        statement = statement.where(ApprovalRequest.status == status)
    if operation is not None:
        statement = statement.where(ApprovalRequest.operation == operation)
    total = session.scalar(select(func.count()).select_from(statement.subquery())) or 0
    rows = session.scalars(
        statement.order_by(ApprovalRequest.created_at.desc())
        .offset((params.page - 1) * params.page_size)
        .limit(params.page_size)
    ).all()
    items = [security_service.approval_payload(session, approval) for approval in rows]
    return page(items, total, params)


@router.post('/api/v1/approvals', response_model=ApprovalRead, status_code=201)
def create_approval(
    payload: ApprovalCreate,
    session: SessionDep,
    principal: PrincipalDep,
    request_id: RequestIdDep,
):
    now = security_service.utcnow()
    approval = ApprovalRequest(
        requester_id=principal.user_id,
        operation=payload.operation,
        resource_type=payload.resource_type,
        resource_id=payload.resource_id,
        reason=payload.reason,
        status=ApprovalStatus.PENDING,
        expires_at=now + timedelta(hours=payload.ttl_hours),
        is_demo=False,
    )
    session.add(approval)
    session.flush()
    audit.record(
        session, principal, 'approval.request', 'approval_request', approval.id,
        request_id, AuditOutcome.SUCCESS,
        {'operation': payload.operation.value, 'resource_type': payload.resource_type},
        reason=payload.reason,
    )
    session.commit()
    return security_service.approval_payload(session, approval)


@router.post('/api/v1/approvals/{approval_id}/decision', response_model=ApprovalRead)
def decide_approval(
    approval_id: uuid.UUID,
    payload: ApprovalDecisionRequest,
    session: SessionDep,
    principal: PrincipalDep,
    request_id: RequestIdDep,
):
    approval = session.get(ApprovalRequest, approval_id)
    if approval is None:
        raise APIError(404, 'not_found', 'Approval request not found')
    security_service.approve(
        session, approval, principal.user_id, payload.decision, payload.reason, request_id
    )
    audit.record(
        session, principal, 'approval.decision', 'approval_request', approval.id,
        request_id, AuditOutcome.SUCCESS,
        {'decision': payload.decision.value, 'operation': approval.operation.value},
        reason=payload.reason,
    )
    session.commit()
    return security_service.approval_payload(session, approval)
