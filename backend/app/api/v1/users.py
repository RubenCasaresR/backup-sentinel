"""User administration and role assignment endpoints."""
import uuid
from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from backend.app.api.deps import PaginationDep, PrincipalDep, RequestIdDep, SessionDep
from backend.app.core.errors import APIError
from backend.app.models.entities import User
from backend.app.models.enums import AuditOutcome, UserStatus
from backend.app.schemas.common import Page
from backend.app.schemas.security import (
    PasswordResetRequest,
    UserCreate,
    UserPatch,
    UserRead,
)
from backend.app.services import audit
from backend.app.services import security as security_service
from backend.app.services.common import page

router = APIRouter(tags=['users'])
MANAGED_STATUSES = {UserStatus.ACTIVE, UserStatus.DISABLED}


def _get_user(session, user_id):
    user = session.get(User, user_id)
    if user is None:
        raise APIError(404, 'not_found', 'User not found')
    return user


@router.get('/api/v1/users', response_model=Page[UserRead])
def list_users(
    session: SessionDep,
    params: PaginationDep,
    status: Annotated[UserStatus | None, Query()] = None,
):
    statement = select(User)
    if status is not None:
        statement = statement.where(User.status == status)
    if params.search:
        needle = f"%{params.search.lower()}%"
        statement = statement.where(func.lower(User.name).like(needle) | func.lower(User.username).like(needle))
    total = session.scalar(select(func.count()).select_from(statement.subquery())) or 0
    rows = session.scalars(
        statement.order_by(User.created_at.desc()).offset((params.page - 1) * params.page_size).limit(params.page_size)
    ).all()
    items = [security_service.user_payload(session, user) for user in rows]
    return page(items, total, params)


@router.get('/api/v1/users/{user_id}', response_model=UserRead)
def get_user(user_id: uuid.UUID, session: SessionDep):
    return security_service.user_payload(session, _get_user(session, user_id))


@router.post('/api/v1/users', response_model=UserRead, status_code=201)
def create_user(payload: UserCreate, session: SessionDep, principal: PrincipalDep, request_id: RequestIdDep):
    user = security_service.create_user(session, payload, request_id, principal)
    return security_service.user_payload(session, user)


@router.patch('/api/v1/users/{user_id}', response_model=UserRead)
def update_user(
    user_id: uuid.UUID,
    payload: UserPatch,
    session: SessionDep,
    principal: PrincipalDep,
    request_id: RequestIdDep,
):
    user = _get_user(session, user_id)
    changes = payload.model_dump(exclude_unset=True)
    current_roles = security_service.role_names(session, user.id)
    requested_roles = changes.get('roles')
    if requested_roles is not None:
        requested_roles = security_service.validate_role_names(requested_roles)

    if principal.user_id == user.id:
        if requested_roles is not None and set(requested_roles) != set(current_roles):
            raise APIError(409, 'self_role_change_forbidden', 'A user cannot change their own role assignments')
        if changes.get('status') in {UserStatus.DISABLED, UserStatus.LOCKED}:
            raise APIError(409, 'self_disable_forbidden', 'A user cannot disable their own account')

    new_status = changes.get('status')
    if new_status is not None and new_status not in MANAGED_STATUSES:
        raise APIError(422, 'invalid_status', 'Only ACTIVE and DISABLED can be assigned administratively')

    loses_admin = (
        requested_roles is not None and 'ADMIN' in current_roles and 'ADMIN' not in requested_roles
    ) or (
        new_status is not None and new_status != UserStatus.ACTIVE and 'ADMIN' in current_roles
    )
    if loses_admin and security_service.active_admin_count(session, exclude_user_id=user.id) == 0:
        raise APIError(409, 'last_admin_protected', 'The last active administrator cannot lose access')

    for field in ('name', 'email', 'status'):
        if field in changes:
            setattr(user, field, changes[field])
    if requested_roles is not None:
        security_service.set_user_roles(session, user, requested_roles)
    if requested_roles is not None or new_status is not None:
        user.security_version += 1
        security_service.revoke_user_sessions(session, user, 'administrative_change')
    try:
        session.flush()
    except IntegrityError as error:
        session.rollback()
        raise APIError(409, 'duplicate_email', 'A user with that email already exists') from error
    audit.record(
        session, principal, 'user.update', 'user', user.id, request_id,
        AuditOutcome.SUCCESS, {'fields': sorted(changes)}, user.is_demo,
    )
    session.commit()
    return security_service.user_payload(session, user)


@router.post('/api/v1/users/{user_id}/reset-password', status_code=204)
def reset_password(
    user_id: uuid.UUID,
    payload: PasswordResetRequest,
    session: SessionDep,
    principal: PrincipalDep,
    request_id: RequestIdDep,
):
    user = _get_user(session, user_id)
    security_service.reset_password(
        session, user, payload.new_password, request_id, principal, payload.reason
    )
