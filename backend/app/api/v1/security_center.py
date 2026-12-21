"""Security center, role catalog and session administration endpoints."""
import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Request, Response
from sqlalchemy import func, select

from backend.app.api.deps import PaginationDep, PrincipalDep, RequestIdDep, SessionDep
from backend.app.core.errors import APIError
from backend.app.models.entities import AuthSession, Permission, User
from backend.app.models.enums import AuditOutcome, SessionStatus
from backend.app.schemas.common import Page
from backend.app.schemas.security import (
    PermissionRead,
    RoleRead,
    SecurityEventRead,
    SecuritySummaryRead,
    SessionRead,
)
from backend.app.services import audit
from backend.app.services import security as security_service
from backend.app.services.common import page

router = APIRouter(tags=['security'])


@router.get('/api/v1/security/summary', response_model=SecuritySummaryRead)
def summary(session: SessionDep):
    return security_service.security_summary(session)


@router.get('/api/v1/security/events', response_model=list[SecurityEventRead])
def events(
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
):
    return security_service.security_events(session, limit)


@router.get('/api/v1/security/sessions', response_model=Page[SessionRead])
def list_sessions(
    session: SessionDep,
    params: PaginationDep,
    principal: PrincipalDep,
    status: Annotated[SessionStatus | None, Query()] = None,
):
    statement = select(AuthSession, User.username).join(User, User.id == AuthSession.user_id)
    if status is not None:
        statement = statement.where(AuthSession.status == status)
    total = session.scalar(select(func.count()).select_from(statement.subquery())) or 0
    rows = session.execute(
        statement.order_by(AuthSession.last_seen_at.desc())
        .offset((params.page - 1) * params.page_size)
        .limit(params.page_size)
    ).all()
    items = [
        {
            'id': auth_session.id,
            'user_id': auth_session.user_id,
            'username': username,
            'status': auth_session.status,
            'created_at': auth_session.created_at,
            'last_seen_at': auth_session.last_seen_at,
            'expires_at': auth_session.expires_at,
            'idle_expires_at': auth_session.idle_expires_at,
            'revoked_at': auth_session.revoked_at,
            'revoke_reason': auth_session.revoke_reason,
            'current': auth_session.id == principal.session_id,
        }
        for auth_session, username in rows
    ]
    return page(items, total, params)


@router.delete('/api/v1/security/sessions/{session_id}', status_code=204)
def revoke_session(
    session_id: uuid.UUID,
    request: Request,
    session: SessionDep,
    principal: PrincipalDep,
    request_id: RequestIdDep,
):
    auth_session = session.get(AuthSession, session_id)
    if auth_session is None:
        raise APIError(404, 'not_found', 'Session not found')
    if auth_session.status == SessionStatus.ACTIVE:
        auth_session.status = SessionStatus.REVOKED
        auth_session.revoked_at = security_service.utcnow()
        auth_session.revoke_reason = f'revoked_by:{principal.actor}'[:120]
        audit.record(
            session, principal, 'session.revoke', 'auth_session', auth_session.id,
            request_id, AuditOutcome.SUCCESS,
        )
        session.commit()
    response = Response(status_code=204)
    if auth_session.id == principal.session_id:
        settings = request.app.state.settings
        response.delete_cookie(settings.session_cookie_name, path='/')
        response.delete_cookie(settings.csrf_cookie_name, path='/')
    return response


@router.get('/api/v1/roles', response_model=list[RoleRead])
def roles(session: SessionDep):
    return security_service.list_roles(session)


@router.get('/api/v1/permissions', response_model=list[PermissionRead])
def permissions(session: SessionDep):
    return session.scalars(select(Permission).order_by(Permission.code)).all()
