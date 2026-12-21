"""Principal model and permission dependencies.

Session resolution happens in the application middleware. Route dependencies
never trust a client-supplied identity; they only consume the principal attached
by the server after validating the opaque session cookie.
"""
import hmac
from dataclasses import dataclass, field
from enum import Enum

from fastapi import Request

from backend.app.core.errors import APIError


class Role(str, Enum):
    VIEWER = 'VIEWER'
    AUDITOR = 'AUDITOR'
    OPERATOR = 'OPERATOR'
    ADMIN = 'ADMIN'


@dataclass(frozen=True)
class Principal:
    actor: str
    roles: tuple = ()
    user_id: object | None = None
    permissions: frozenset = field(default_factory=frozenset)
    session_id: object | None = None
    must_change_password: bool = False
    security_version: int | None = None

    def has_role(self, role):
        expected = role.value if hasattr(role, 'value') else str(role)
        return expected in {item.value if hasattr(item, 'value') else str(item) for item in self.roles}

    def can(self, permission):
        return permission in self.permissions


def token_digest(value):
    import hashlib
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def constant_time_equal(left, right):
    return hmac.compare_digest(str(left), str(right))


async def get_principal(request: Request):
    principal = getattr(request.state, 'principal', None)
    if principal is None:
        raise APIError(401, 'authentication_required', 'A valid administrative session is required')
    return principal


def require_permission(permission):
    async def dependency(request: Request):
        principal = await get_principal(request)
        if not principal.can(permission):
            raise APIError(403, 'forbidden', 'The current principal lacks the required permission')
        return principal
    return dependency


def require_roles(*roles):
    async def dependency(request: Request):
        principal = await get_principal(request)
        if roles and not any(principal.has_role(role) for role in roles):
            raise APIError(403, 'forbidden', 'The current principal is not authorized')
        return principal
    return dependency
