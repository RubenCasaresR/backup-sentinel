"""Administrative authentication and session lifecycle endpoints."""
import secrets

from fastapi import APIRouter, Request, Response

from backend.app.api.deps import PrincipalDep, RequestIdDep, SessionDep
from backend.app.core.errors import APIError
from backend.app.models.entities import AuthSession, User
from backend.app.schemas.security import (
    ChangePasswordRequest,
    CsrfResponse,
    CurrentUserResponse,
    LoginRequest,
    LoginResponse,
)
from backend.app.services import security as security_service

router = APIRouter(tags=['auth'])


def _cookie_kwargs(settings):
    return {
        'path': '/',
        'secure': settings.session_cookie_secure,
        'samesite': 'lax',
    }


def _set_session_cookie(response, settings, token):
    response.set_cookie(
        settings.session_cookie_name,
        token,
        httponly=True,
        max_age=int(security_service.SESSION_ABSOLUTE.total_seconds()),
        **_cookie_kwargs(settings),
    )


def _set_csrf_cookie(response, settings, token):
    response.set_cookie(
        settings.csrf_cookie_name,
        token,
        httponly=False,
        max_age=int(security_service.SESSION_ABSOLUTE.total_seconds()),
        **_cookie_kwargs(settings),
    )


def _clear_auth_cookies(response, settings):
    response.delete_cookie(settings.session_cookie_name, path='/')
    response.delete_cookie(settings.csrf_cookie_name, path='/')


def _current_payload(session, user, auth_session, permissions, csrf_token=None):
    return {
        'user': security_service.user_payload(session, user),
        'session_id': auth_session.id,
        'csrf_token': csrf_token,
        'expires_at': auth_session.expires_at,
        'permissions': sorted(permissions),
    }


@router.get('/api/v1/auth/csrf', response_model=CsrfResponse)
def issue_csrf(request: Request, response: Response):
    settings = request.app.state.settings
    token = request.cookies.get(settings.csrf_cookie_name) or secrets.token_urlsafe(32)
    _set_csrf_cookie(response, settings, token)
    return {'csrf_token': token, 'header_name': 'X-CSRF-Token'}


@router.post('/api/v1/auth/login', response_model=LoginResponse)
def login(payload: LoginRequest, request: Request, response: Response, session: SessionDep, request_id: RequestIdDep):
    settings = request.app.state.settings
    user, auth_session, token, csrf_token = security_service.authenticate(
        session, payload.username, payload.password, request_id
    )
    _set_session_cookie(response, settings, token)
    _set_csrf_cookie(response, settings, csrf_token)
    permissions = security_service.permission_codes(session, user.id)
    return _current_payload(session, user, auth_session, permissions, csrf_token)


@router.get('/api/v1/auth/me', response_model=CurrentUserResponse)
def current_user(request: Request, session: SessionDep, principal: PrincipalDep):
    auth_session = session.get(AuthSession, principal.session_id)
    user = session.get(User, principal.user_id)
    if auth_session is None or user is None:
        raise APIError(401, 'authentication_required', 'A valid administrative session is required')
    return _current_payload(session, user, auth_session, principal.permissions)


@router.post('/api/v1/auth/change-password', status_code=204)
def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    session: SessionDep,
    principal: PrincipalDep,
    request_id: RequestIdDep,
):
    settings = request.app.state.settings
    user = session.get(User, principal.user_id)
    security_service.change_password(
        session, user, payload.current_password, payload.new_password, request_id
    )
    response = Response(status_code=204)
    _clear_auth_cookies(response, settings)
    return response


@router.post('/api/v1/auth/logout', status_code=204)
def logout(request: Request, session: SessionDep, principal: PrincipalDep, request_id: RequestIdDep):
    settings = request.app.state.settings
    security_service.logout(
        session, principal.session_id, principal.user_id, request_id, principal.actor
    )
    response = Response(status_code=204)
    _clear_auth_cookies(response, settings)
    return response
