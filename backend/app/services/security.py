"""Authentication, sessions, RBAC and account-security services."""
import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.core.errors import APIError
from backend.app.core.time import as_utc
from backend.app.models.entities import (
    ApprovalRequest,
    AuditEvent,
    AuthAttempt,
    AuthSession,
    Permission,
    Role,
    RolePermission,
    User,
    UserRole,
)
from backend.app.models.enums import (
    ApprovalStatus,
    AuditOutcome,
    SessionStatus,
    UserStatus,
)
from backend.app.security.auth import Principal, token_digest
from backend.app.security.passwords import (
    HASHER,
    hash_password,
    needs_rehash,
    verify_password,
)
from backend.app.security.rbac import PERMISSIONS, ROLE_DEFINITIONS
from backend.app.services import audit

MAX_FAILED_ATTEMPTS = 5
ATTEMPT_WINDOW = timedelta(minutes=15)
LOCKOUT_DURATION = timedelta(minutes=15)
SESSION_ABSOLUTE = timedelta(hours=12)
SESSION_IDLE = timedelta(minutes=30)
DUMMY_HASH = HASHER.hash('dummy-only-timing-equalizer')


def utcnow():
    return datetime.now(UTC)


def ensure_rbac(session: Session):
    existing_permissions = {
        item.code: item for item in session.scalars(select(Permission)).all()
    }
    for code, description in PERMISSIONS.items():
        if code not in existing_permissions:
            item = Permission(code=code, description=description)
            session.add(item)
            existing_permissions[code] = item
    session.flush()

    roles = {item.name: item for item in session.scalars(select(Role)).all()}
    for name, definition in ROLE_DEFINITIONS.items():
        if name not in roles:
            item = Role(name=name, description=definition['description'], is_system=True)
            session.add(item)
            roles[name] = item
    session.flush()

    current = set(
        session.execute(select(RolePermission.role_id, RolePermission.permission_id)).all()
    )
    for name, definition in ROLE_DEFINITIONS.items():
        role = roles[name]
        for code in definition['permissions']:
            permission = existing_permissions[code]
            if (role.id, permission.id) not in current:
                session.add(RolePermission(role_id=role.id, permission_id=permission.id))
    session.flush()


def role_names(session: Session, user_id):
    return sorted(
        session.execute(
            select(Role.name)
            .join(UserRole, UserRole.role_id == Role.id)
            .where(UserRole.user_id == user_id)
        ).scalars().all()
    )


def permission_codes(session: Session, user_id):
    return sorted(set(
        session.execute(
            select(Permission.code)
            .join(RolePermission, RolePermission.permission_id == Permission.id)
            .join(UserRole, UserRole.role_id == RolePermission.role_id)
            .where(UserRole.user_id == user_id)
        ).scalars().all()
    ))


def user_payload(session: Session, user: User):
    return {
        'id': user.id,
        'name': user.name,
        'username': user.username,
        'email': user.email,
        'status': user.status,
        'roles': role_names(session, user.id),
        'last_login_at': user.last_login_at,
        'password_changed_at': user.password_changed_at,
        'must_change_password': user.must_change_password,
        'security_version': user.security_version,
        'created_at': user.created_at,
        'updated_at': user.updated_at,
        'is_demo': user.is_demo,
    }


def principal_for(session: Session, user: User, auth_session: AuthSession):
    return Principal(
        actor=user.username,
        roles=tuple(role_names(session, user.id)),
        user_id=user.id,
        permissions=frozenset(permission_codes(session, user.id)),
        session_id=auth_session.id,
        must_change_password=user.must_change_password,
        security_version=user.security_version,
    )


def find_user(session: Session, username: str):
    return session.scalar(select(User).where(User.username == username.strip().lower()))


def _rate_window_start():
    return utcnow() - ATTEMPT_WINDOW


def _recent_failures(session: Session, username: str):
    return session.scalar(
        select(func.count(AuthAttempt.id)).where(
            AuthAttempt.username == username,
            AuthAttempt.succeeded.is_(False),
            AuthAttempt.attempted_at >= _rate_window_start(),
        )
    ) or 0


def record_attempt(session: Session, username, succeeded, reason=None, user_id=None, request_id=None):
    session.add(AuthAttempt(
        user_id=user_id,
        username=username[:64],
        succeeded=succeeded,
        reason=(reason or '')[:80] or None,
        attempted_at=utcnow(),
        request_id=request_id,
    ))


def authenticate(session: Session, username, password, request_id=None):
    username = username.strip().lower()
    if _recent_failures(session, username) >= MAX_FAILED_ATTEMPTS:
        record_attempt(session, username, False, 'rate_limited', request_id=request_id)
        session.commit()
        raise APIError(429, 'too_many_login_attempts', 'Too many failed login attempts. Try again later.', {'retry_after_seconds': 900})

    user = find_user(session, username)
    password_hash = user.password_hash if user is not None else DUMMY_HASH
    verified = verify_password(password_hash, password)
    now = utcnow()

    if user is not None and user.status == UserStatus.LOCKED and user.locked_until and as_utc(user.locked_until) > now:
        verified = False
    if user is not None and user.status == UserStatus.DISABLED:
        verified = False
    if not verified:
        if user is not None and user.status == UserStatus.ACTIVE:
            user.failed_login_count += 1
            if user.failed_login_count >= MAX_FAILED_ATTEMPTS:
                user.status = UserStatus.LOCKED
                user.locked_until = now + LOCKOUT_DURATION
        record_attempt(session, username, False, 'invalid_credentials', user.id if user else None, request_id)
        session.commit()
        raise APIError(401, 'invalid_credentials', 'Invalid username or password')

    if user.status == UserStatus.LOCKED and (user.locked_until is None or as_utc(user.locked_until) <= now):
        user.status = UserStatus.ACTIVE
        user.locked_until = None
        user.failed_login_count = 0
    if not verified or user.status not in {UserStatus.ACTIVE, UserStatus.PENDING_PASSWORD_CHANGE}:
        record_attempt(session, username, False, 'invalid_credentials', user.id, request_id)
        session.commit()
        raise APIError(401, 'invalid_credentials', 'Invalid username or password')

    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
    user.failed_login_count = 0
    user.locked_until = None
    user.last_login_at = now
    if user.must_change_password:
        user.status = UserStatus.PENDING_PASSWORD_CHANGE
    elif user.status == UserStatus.PENDING_PASSWORD_CHANGE:
        user.status = UserStatus.ACTIVE
    record_attempt(session, username, True, None, user.id, request_id)
    auth_session, token, csrf_token = create_session(session, user)
    audit.record(
        session,
        Principal(actor=user.username, roles=tuple(role_names(session, user.id)), user_id=user.id),
        'auth.login',
        'user',
        user.id,
        request_id,
        AuditOutcome.SUCCESS,
        {'session_id': str(auth_session.id)},
        user.is_demo,
    )
    session.commit()
    return user, auth_session, token, csrf_token


def create_session(session: Session, user: User):
    now = utcnow()
    token = secrets.token_urlsafe(32)
    csrf_token = secrets.token_urlsafe(32)
    auth_session = AuthSession(
        user_id=user.id,
        token_hash=token_digest(token),
        csrf_hash=token_digest(csrf_token),
        status=SessionStatus.ACTIVE,
        security_version=user.security_version,
        created_at=now,
        last_seen_at=now,
        expires_at=now + SESSION_ABSOLUTE,
        idle_expires_at=now + SESSION_IDLE,
    )
    session.add(auth_session)
    session.flush()
    return auth_session, token, csrf_token


def resolve_session(session: Session, token: str):
    digest = token_digest(token)
    auth_session = session.scalar(select(AuthSession).where(AuthSession.token_hash == digest))
    if auth_session is None:
        return None
    now = utcnow()
    expired = (
        auth_session.status != SessionStatus.ACTIVE
        or as_utc(auth_session.expires_at) <= now
        or as_utc(auth_session.idle_expires_at) <= now
    )
    if expired:
        if auth_session.status == SessionStatus.ACTIVE:
            auth_session.status = SessionStatus.EXPIRED
            auth_session.revoked_at = now
            auth_session.revoke_reason = 'expired'
            session.commit()
        return None
    user = session.get(User, auth_session.user_id)
    if user is None or user.status not in {UserStatus.ACTIVE, UserStatus.PENDING_PASSWORD_CHANGE}:
        auth_session.status = SessionStatus.REVOKED
        auth_session.revoked_at = now
        auth_session.revoke_reason = 'user_inactive'
        session.commit()
        return None
    if auth_session.security_version != user.security_version:
        auth_session.status = SessionStatus.REVOKED
        auth_session.revoked_at = now
        auth_session.revoke_reason = 'security_version_changed'
        session.commit()
        return None
    auth_session.last_seen_at = now
    auth_session.idle_expires_at = now + SESSION_IDLE
    session.commit()
    return user, auth_session


def logout(session: Session, auth_session_id, user_id, request_id=None, username='system'):
    auth_session = session.get(AuthSession, auth_session_id)
    if auth_session and auth_session.status == SessionStatus.ACTIVE:
        auth_session.status = SessionStatus.REVOKED
        auth_session.revoked_at = utcnow()
        auth_session.revoke_reason = 'logout'
        audit.record(
            session,
            Principal(actor=username, user_id=user_id),
            'auth.logout',
            'auth_session',
            auth_session.id,
            request_id,
            AuditOutcome.SUCCESS,
        )
    session.commit()


def revoke_user_sessions(session: Session, user: User, reason, except_id=None):
    now = utcnow()
    sessions = session.scalars(
        select(AuthSession).where(
            AuthSession.user_id == user.id,
            AuthSession.status == SessionStatus.ACTIVE,
        )
    ).all()
    for auth_session in sessions:
        if except_id is not None and auth_session.id == except_id:
            continue
        auth_session.status = SessionStatus.REVOKED
        auth_session.revoked_at = now
        auth_session.revoke_reason = reason[:120]


def change_password(session: Session, user: User, current_password, new_password, request_id=None):
    if not verify_password(user.password_hash, current_password):
        raise APIError(401, 'invalid_current_password', 'The current password is invalid')
    user.password_hash = hash_password(new_password)
    user.password_changed_at = utcnow()
    user.must_change_password = False
    user.security_version += 1
    if user.status == UserStatus.PENDING_PASSWORD_CHANGE:
        user.status = UserStatus.ACTIVE
    revoke_user_sessions(session, user, 'password_changed')
    audit.record(
        session,
        Principal(actor=user.username, user_id=user.id),
        'auth.password_change',
        'user',
        user.id,
        request_id,
        AuditOutcome.SUCCESS,
    )
    session.commit()


def reset_password(session: Session, user: User, new_password, request_id=None, actor=None, reason=None):
    user.password_hash = hash_password(new_password)
    user.must_change_password = True
    user.password_changed_at = utcnow()
    if user.status != UserStatus.DISABLED:
        user.status = UserStatus.PENDING_PASSWORD_CHANGE
    user.security_version += 1
    revoke_user_sessions(session, user, 'password_reset')
    audit.record(
        session,
        actor or Principal(actor='system'),
        'user.password_reset',
        'user',
        user.id,
        request_id,
        AuditOutcome.SUCCESS,
        {},
        user.is_demo,
        reason=reason,
    )
    session.commit()


def list_roles(session: Session):
    roles = session.scalars(select(Role).order_by(Role.name)).all()
    permissions = session.scalars(select(Permission).order_by(Permission.code)).all()
    by_permission = {item.id: item for item in permissions}
    links = session.execute(select(RolePermission.role_id, RolePermission.permission_id)).all()
    grouped = {}
    for role_id, permission_id in links:
        permission = by_permission.get(permission_id)
        if permission is not None:
            grouped.setdefault(role_id, []).append({
                'id': permission.id,
                'code': permission.code,
                'description': permission.description,
            })
    return [
        {
            'id': role.id,
            'name': role.name,
            'description': role.description,
            'is_system': role.is_system,
            'permissions': sorted(grouped.get(role.id, []), key=lambda item: item['code']),
        }
        for role in roles
    ]


def validate_role_names(role_names_input):
    names = []
    for name in role_names_input:
        normalized = str(name).strip().upper()
        if normalized not in ROLE_DEFINITIONS:
            raise APIError(422, 'invalid_role', 'Unknown role requested')
        if normalized not in names:
            names.append(normalized)
    if not names:
        raise APIError(422, 'invalid_role', 'At least one role is required')
    return names


def set_user_roles(session: Session, user: User, names):
    names = validate_role_names(names)
    roles = session.scalars(select(Role).where(Role.name.in_(names))).all()
    if len(roles) != len(names):
        ensure_rbac(session)
        roles = session.scalars(select(Role).where(Role.name.in_(names))).all()
    session.execute(delete(UserRole).where(UserRole.user_id == user.id))
    for role in roles:
        session.add(UserRole(user_id=user.id, role_id=role.id))
    session.flush()


def create_user(session: Session, data, request_id=None, actor=None, must_change_password=None):
    ensure_rbac(session)
    role_names_input = validate_role_names(data.roles)
    must_change = data.must_change_password if must_change_password is None else must_change_password
    user = User(
        name=data.name,
        username=data.username,
        email=data.email,
        password_hash=hash_password(data.password),
        status=UserStatus.PENDING_PASSWORD_CHANGE if must_change else UserStatus.ACTIVE,
        must_change_password=must_change,
        password_changed_at=None,
    )
    session.add(user)
    try:
        session.flush()
        set_user_roles(session, user, role_names_input)
    except IntegrityError as error:
        session.rollback()
        raise APIError(409, 'duplicate_username', 'A user with that username or email already exists') from error
    audit.record(
        session,
        actor or Principal(actor='system'),
        'user.create',
        'user',
        user.id,
        request_id,
        AuditOutcome.SUCCESS,
        {'roles': role_names_input},
        user.is_demo,
    )
    session.commit()
    return user


def user_has_role(session: Session, user_id, role_name):
    return role_name in role_names(session, user_id)


def active_admin_count(session: Session, exclude_user_id=None):
    statement = (
        select(func.count(func.distinct(User.id)))
        .join(UserRole, UserRole.user_id == User.id)
        .join(Role, Role.id == UserRole.role_id)
        .where(Role.name == 'ADMIN', User.status.in_([UserStatus.ACTIVE, UserStatus.PENDING_PASSWORD_CHANGE]))
    )
    if exclude_user_id is not None:
        statement = statement.where(User.id != exclude_user_id)
    return session.scalar(statement) or 0


def approve(session: Session, approval: ApprovalRequest, approver_id, decision, reason, request_id=None):
    if approval.status != ApprovalStatus.PENDING:
        raise APIError(409, 'approval_not_pending', 'Only pending approvals can be decided')
    if as_utc(approval.expires_at) <= utcnow():
        approval.status = ApprovalStatus.EXPIRED
        session.commit()
        raise APIError(409, 'approval_expired', 'The approval request has expired')
    if approval.requester_id == approver_id:
        raise APIError(403, 'self_approval_forbidden', 'A requester cannot decide their own approval request')
    approval.status = ApprovalStatus.APPROVED if decision.value == 'APPROVE' else ApprovalStatus.REJECTED
    approval.decision = decision
    approval.approver_id = approver_id
    approval.decision_reason = reason
    approval.decided_at = utcnow()
    session.flush()
    return approval


def approval_payload(session: Session, approval: ApprovalRequest):
    requester = session.get(User, approval.requester_id)
    approver = session.get(User, approval.approver_id) if approval.approver_id else None
    expired = approval.status == ApprovalStatus.PENDING and as_utc(approval.expires_at) <= utcnow()
    if expired:
        approval.status = ApprovalStatus.EXPIRED
        session.commit()
    blocked = 'effective_simulation_only' if approval.status == ApprovalStatus.APPROVED else 'approval_not_granted'
    return {
        'id': approval.id,
        'requester_id': approval.requester_id,
        'requester_username': requester.username if requester else 'unknown',
        'approver_id': approval.approver_id,
        'approver_username': approver.username if approver else None,
        'operation': approval.operation,
        'resource_type': approval.resource_type,
        'resource_id': approval.resource_id,
        'reason': approval.reason,
        'status': approval.status,
        'decision': approval.decision,
        'decision_reason': approval.decision_reason,
        'decided_at': approval.decided_at,
        'expires_at': approval.expires_at,
        'created_at': approval.created_at,
        'updated_at': approval.updated_at,
        'execution_allowed': False,
        'blocked_reason': blocked,
        'is_demo': approval.is_demo,
    }


def security_summary(session: Session):
    now = utcnow()
    since = now - timedelta(hours=24)
    return {
        'users_total': session.scalar(select(func.count(User.id))) or 0,
        'users_active': session.scalar(select(func.count(User.id)).where(User.status.in_([UserStatus.ACTIVE, UserStatus.PENDING_PASSWORD_CHANGE]))) or 0,
        'users_locked': session.scalar(select(func.count(User.id)).where(User.status == UserStatus.LOCKED)) or 0,
        'sessions_active': session.scalar(select(func.count(AuthSession.id)).where(AuthSession.status == SessionStatus.ACTIVE, AuthSession.expires_at > now, AuthSession.idle_expires_at > now)) or 0,
        'failed_logins_24h': session.scalar(select(func.count(AuthAttempt.id)).where(AuthAttempt.succeeded.is_(False), AuthAttempt.attempted_at >= since)) or 0,
        'successful_logins_24h': session.scalar(select(func.count(AuthAttempt.id)).where(AuthAttempt.succeeded.is_(True), AuthAttempt.attempted_at >= since)) or 0,
        'audit_events_24h': session.scalar(select(func.count(AuditEvent.id)).where(AuditEvent.occurred_at >= since)) or 0,
        'pending_approvals': session.scalar(select(func.count(ApprovalRequest.id)).where(ApprovalRequest.status == ApprovalStatus.PENDING, ApprovalRequest.expires_at > now)) or 0,
        'real_operations_enabled': False,
        'simulation_only': True,
        'generated_at': now,
    }


def security_events(session: Session, limit=100):
    attempts = session.scalars(
        select(AuthAttempt).order_by(AuthAttempt.attempted_at.desc()).limit(limit)
    ).all()
    events = [
        {
            'id': f'auth:{attempt.id}',
            'occurred_at': attempt.attempted_at,
            'category': 'authentication',
            'action': 'auth.login_succeeded' if attempt.succeeded else 'auth.login_failed',
            'actor': attempt.username,
            'outcome': 'SUCCESS' if attempt.succeeded else 'FAILURE',
            'request_id': attempt.request_id,
            'details': {'reason': attempt.reason} if attempt.reason else {},
        }
        for attempt in attempts
    ]
    audits = session.scalars(
        select(AuditEvent)
        .where(or_(
            AuditEvent.action.like('auth.%'),
            AuditEvent.action.like('user.%'),
            AuditEvent.action.like('approval.%'),
            AuditEvent.action.like('session.%'),
        ))
        .order_by(AuditEvent.occurred_at.desc())
        .limit(limit)
    ).all()
    events.extend({
        'id': f'audit:{event.id}',
        'occurred_at': event.occurred_at,
        'category': event.action.split('.', 1)[0],
        'action': event.action,
        'actor': event.actor,
        'outcome': event.outcome.value,
        'request_id': event.request_id,
        'details': event.details,
    } for event in audits)
    events.sort(key=lambda item: item['occurred_at'], reverse=True)
    return events[:limit]

