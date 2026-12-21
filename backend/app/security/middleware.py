"""Session, CSRF, Origin and route-permission enforcement.

The route map is deny-by-default for /api/v1. Public routes are a small explicit
allowlist. Every other route requires a valid server-side session.
"""
from backend.app.core.errors import APIError
from backend.app.security.auth import constant_time_equal, token_digest
from backend.app.security.rbac import MUTATING_METHODS, required_permission
from backend.app.services import security as security_service

PASSWORD_CHANGE_ALLOWED = {
    '/api/v1/auth/me',
    '/api/v1/auth/change-password',
    '/api/v1/auth/logout',
}
UNMAPPED = '__unmapped__'


def validate_route_coverage(app):
    """Fail application startup if an API operation has no permission declaration."""
    schema = app.openapi()
    for path, path_item in schema.get('paths', {}).items():
        if not path.startswith('/api/v1/'):
            continue
        for method in path_item:
            if method not in {'get', 'post', 'put', 'patch', 'delete'}:
                continue
            _, permission = required_permission(method, path)
            if permission == UNMAPPED:
                raise RuntimeError(f'route_permission_not_configured: {method.upper()} {path}')


def _check_csrf(request, settings):
    if request.method.upper() not in MUTATING_METHODS:
        return None
    origin = request.headers.get('origin')
    if origin and origin not in settings.cors_origins:
        raise APIError(403, 'origin_not_allowed', 'The request origin is not allowed')
    cookie_token = request.cookies.get(settings.csrf_cookie_name)
    header_token = request.headers.get('x-csrf-token')
    if not cookie_token or not header_token or not constant_time_equal(cookie_token, header_token):
        raise APIError(403, 'csrf_validation_failed', 'CSRF validation failed')
    return header_token


async def enforce(request, settings):
    path = request.url.path
    if request.method.upper() == 'OPTIONS':
        return
    public, permission = required_permission(request.method, path)
    if public:
        _check_csrf(request, settings)
        return

    token = request.cookies.get(settings.session_cookie_name)
    if not token:
        raise APIError(401, 'authentication_required', 'A valid administrative session is required')

    session = request.app.state.session_factory()
    try:
        resolved = security_service.resolve_session(session, token)
        if resolved is None:
            raise APIError(401, 'authentication_required', 'A valid administrative session is required')
        user, auth_session = resolved
        csrf_token = _check_csrf(request, settings)
        if csrf_token is not None and token_digest(csrf_token) != auth_session.csrf_hash:
            raise APIError(403, 'csrf_validation_failed', 'CSRF validation failed')
        principal = security_service.principal_for(session, user, auth_session)
        if principal.must_change_password and path.rstrip('/') not in PASSWORD_CHANGE_ALLOWED:
            raise APIError(403, 'password_change_required', 'The password must be changed before using the application')
        if permission is not None and permission != UNMAPPED and not principal.can(permission):
            raise APIError(403, 'forbidden', 'The current principal lacks the required permission')
        request.state.principal = principal
    finally:
        session.close()
