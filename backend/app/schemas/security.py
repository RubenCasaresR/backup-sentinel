"""User, role, session, authentication and security-center contracts."""
import re
import uuid
from datetime import datetime

from pydantic import Field, field_validator

from backend.app.models.enums import SessionStatus, UserStatus
from backend.app.schemas.common import CreateModel, PatchModel, ReadModel
from backend.app.security.passwords import PasswordPolicyError, validate_password
from backend.app.security.validation import safe_name

USERNAME = re.compile(r'^[a-z0-9][a-z0-9._-]{2,63}$')
EMAIL = re.compile(r'^[^@\s<>]{1,64}@[^@\s<>]{1,190}\.[A-Za-z]{2,24}$')


def _username(value):
    value = str(value).strip().lower()
    if not USERNAME.fullmatch(value) or '..' in value:
        raise ValueError('username must use 3-64 lowercase letters, digits, dots, underscores or hyphens')
    return value


def _email(value):
    if value is None:
        return None
    value = str(value).strip().lower()
    if len(value) > 254 or not EMAIL.fullmatch(value):
        raise ValueError('email is invalid')
    return value


def _password(value):
    try:
        return validate_password(value)
    except PasswordPolicyError as error:
        raise ValueError(str(error)) from error


class LoginRequest(CreateModel):
    username: str = Field(min_length=3, max_length=64)
    password: str = Field(min_length=1, max_length=1024)

    @field_validator('username')
    @classmethod
    def _login_username(cls, value):
        return value.strip().lower()


class CsrfResponse(ReadModel):
    csrf_token: str
    header_name: str = 'X-CSRF-Token'


class UserRead(ReadModel):
    id: uuid.UUID
    name: str
    username: str
    email: str | None
    status: UserStatus
    roles: list[str]
    last_login_at: datetime | None
    password_changed_at: datetime | None
    must_change_password: bool
    security_version: int
    created_at: datetime
    updated_at: datetime
    is_demo: bool


class UserCreate(CreateModel):
    name: str = Field(min_length=1, max_length=160)
    username: str = Field(min_length=3, max_length=64)
    email: str | None = Field(default=None, max_length=254)
    password: str = Field(min_length=12, max_length=1024)
    roles: list[str] = Field(default_factory=lambda: ['VIEWER'], min_length=1, max_length=4)
    must_change_password: bool = True

    @field_validator('name')
    @classmethod
    def _name(cls, value):
        return safe_name(value, 'name', 160)

    @field_validator('username')
    @classmethod
    def _username(cls, value):
        return _username(value)

    @field_validator('email')
    @classmethod
    def _email(cls, value):
        return _email(value)

    @field_validator('password')
    @classmethod
    def _password(cls, value):
        return _password(value)


class UserPatch(PatchModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    email: str | None = Field(default=None, max_length=254)
    status: UserStatus | None = None
    roles: list[str] | None = Field(default=None, min_length=1, max_length=4)

    @field_validator('name')
    @classmethod
    def _name(cls, value):
        return safe_name(value, 'name', 160) if value is not None else value

    @field_validator('email')
    @classmethod
    def _email(cls, value):
        return _email(value)


class PasswordResetRequest(CreateModel):
    new_password: str = Field(min_length=12, max_length=1024)
    reason: str | None = Field(default=None, max_length=300)

    @field_validator('new_password')
    @classmethod
    def _password(cls, value):
        return _password(value)


class ChangePasswordRequest(CreateModel):
    current_password: str = Field(min_length=1, max_length=1024)
    new_password: str = Field(min_length=12, max_length=1024)

    @field_validator('new_password')
    @classmethod
    def _password(cls, value):
        return _password(value)


class PermissionRead(ReadModel):
    id: uuid.UUID
    code: str
    description: str


class RoleRead(ReadModel):
    id: uuid.UUID
    name: str
    description: str
    is_system: bool
    permissions: list[PermissionRead]


class SessionRead(ReadModel):
    id: uuid.UUID
    user_id: uuid.UUID
    username: str
    status: SessionStatus
    created_at: datetime
    last_seen_at: datetime
    expires_at: datetime
    idle_expires_at: datetime
    revoked_at: datetime | None
    revoke_reason: str | None
    current: bool = False


class CurrentUserResponse(ReadModel):
    user: UserRead
    session_id: uuid.UUID
    csrf_token: str | None = None
    expires_at: datetime
    permissions: list[str]


class LoginResponse(CurrentUserResponse):
    csrf_token: str


class AuthAttemptRead(ReadModel):
    id: uuid.UUID
    username: str
    succeeded: bool
    reason: str | None
    attempted_at: datetime
    request_id: str | None


class SecurityEventRead(ReadModel):
    id: str
    occurred_at: datetime
    category: str
    action: str
    actor: str
    outcome: str
    request_id: str | None
    details: dict


class SecuritySummaryRead(ReadModel):
    users_total: int
    users_active: int
    users_locked: int
    sessions_active: int
    failed_logins_24h: int
    successful_logins_24h: int
    audit_events_24h: int
    pending_approvals: int
    real_operations_enabled: bool
    simulation_only: bool
    generated_at: datetime
