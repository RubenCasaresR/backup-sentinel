"""FastAPI application for the local central management API.

The application is local-only, simulation-only and never starts a real backup,
transfer or restore engine. Running uvicorn is intentionally left to the
operator and is not part of the automated test suite.
"""
import logging
import secrets

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException as StarletteHTTPException

from backend.app.api.v1.router import router
from backend.app.core.config import Settings
from backend.app.core.errors import APIError
from backend.app.db.session import (
    create_engine_for,
    create_session_factory,
    ensure_sqlite_parent,
)
from backend.app.schemas.errors import ErrorEnvelope
from backend.app.security.middleware import enforce as enforce_security
from backend.app.security.middleware import validate_route_coverage

LOGGER = logging.getLogger('backup_sentinel.admin')
LOCAL_CLIENTS = {'127.0.0.1', '::1', 'localhost', 'testclient', 'testserver'}
OPENAPI_TAGS = [
    {'name': 'health', 'description': 'Service and database health.'},
    {'name': 'dashboard', 'description': 'Simulated operational summary for the future frontend.'},
    {'name': 'hosting accounts', 'description': 'NEUBOX hosting account metadata.'},
    {'name': 'systems', 'description': 'Backed-up systems and authorized metadata.'},
    {'name': 'agents', 'description': 'Registered backup agents.'},
    {'name': 'policies', 'description': 'Backup policies.'},
    {'name': 'jobs', 'description': 'Administrative backup jobs and deterministic simulations.'},
    {'name': 'backups', 'description': 'Encrypted artifact and secondary-copy metadata.'},
    {'name': 'retention', 'description': 'Non-destructive retention planning previews.'},
    {'name': 'storage', 'description': 'Local storage locations, capacity, health and reconciliation.'},
    {'name': 'alerts', 'description': 'Operational alerts and evidence-based lifecycle changes.'},
    {'name': 'audit', 'description': 'Append-only administrative audit trail.'},
    {'name': 'restorations', 'description': 'Restore requests and simulated recovery.'},
    {'name': 'automation', 'description': 'Persistent schedules, queue history and explicit simulated ticks.'},
    {'name': 'monitoring', 'description': 'Local component health, RPO evidence and monitoring summaries.'},
    {'name': 'notifications', 'description': 'In-application notifications; no external delivery channels.'},
    {'name': 'auth', 'description': 'Administrative login, session and password lifecycle.'},
    {'name': 'users', 'description': 'Administrative users and role assignments.'},
    {'name': 'security', 'description': 'Security center, sessions and authentication events.'},
    {'name': 'approvals', 'description': 'Sensitive-operation approvals; approved actions remain non-executable.'},
    {'name': 'neubox', 'description': 'Verified NEUBOX pilot repository consumption, local verification and controlled restore preparation.'},
]
ERROR_SCHEMA_REF = {'$ref': '#/components/schemas/ErrorEnvelope'}
ERROR_RESPONSE = {
    'description': 'Canonical error envelope',
    'content': {'application/json': {'schema': ERROR_SCHEMA_REF}},
}


def _error(status, code, message, request_id=None, details=None):
    body = {'error': {'code': code, 'message': message}}
    if details is not None:
        body['error']['details'] = details
    if request_id:
        body['request_id'] = request_id
    return JSONResponse(status_code=status, content=body)


def create_app(settings=None, engine=None, session_factory=None):
    settings = settings or Settings()
    if engine is None:
        ensure_sqlite_parent(settings.database_url)
        engine = create_engine_for(settings.database_url, settings.sql_echo)
    if session_factory is None:
        session_factory = create_session_factory(engine)
    app = FastAPI(
        title=settings.app_name,
        version=settings.version,
        description=(
            'Local, simulation-only administrative API for Backup Sentinel. '
            'Real operations are disabled. Do not expose this service to a public network.'
        ),
        docs_url='/docs' if settings.environment != 'production' else None,
        redoc_url=None,
        openapi_tags=OPENAPI_TAGS,
    )
    app.state.settings = settings
    app.state.engine = engine
    app.state.session_factory = session_factory

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=True,
        allow_methods=['GET', 'POST', 'PATCH', 'DELETE', 'OPTIONS'],
        allow_headers=['Content-Type', 'X-CSRF-Token'],
    )

    def harden(response, request_id, origin=None):
        response.headers['X-Request-ID'] = request_id
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['X-Frame-Options'] = 'DENY'
        response.headers['Cache-Control'] = 'no-store'
        response.headers['Referrer-Policy'] = 'no-referrer'
        response.headers['Permissions-Policy'] = 'camera=(), microphone=(), geolocation=()'
        if origin in settings.cors_origins:
            response.headers['Access-Control-Allow-Origin'] = origin
            response.headers['Access-Control-Allow-Credentials'] = 'true'
            response.headers['Vary'] = 'Origin'
        return response

    @app.middleware('http')
    async def local_guard_and_headers(request: Request, call_next):
        request_id = secrets.token_hex(8)
        request.state.request_id = request_id
        client = request.client.host if request.client else None
        origin = request.headers.get('origin')
        if settings.local_only and client not in LOCAL_CLIENTS and client is not None:
            return harden(_error(403, 'local_only', 'The administrative API is restricted to the local machine', request_id), request_id, origin)
        try:
            await enforce_security(request, settings)
            response = await call_next(request)
        except APIError as error:
            response = _error(error.status_code, error.code, error.message, request_id, error.details)
        except SQLAlchemyError:
            LOGGER.exception('database error request_id=%s', request_id)
            response = _error(503, 'database_unavailable', 'The administrative database is unavailable', request_id)
        return harden(response, request_id, origin)

    @app.exception_handler(APIError)
    async def api_error_handler(request: Request, error: APIError):
        return _error(error.status_code, error.code, error.message, getattr(request.state, 'request_id', None), error.details)

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(request: Request, error: RequestValidationError):
        details = [
            {'loc': list(item.get('loc', [])), 'msg': item.get('msg', 'invalid value'), 'type': item.get('type', 'value_error')}
            for item in error.errors()
        ]
        return _error(422, 'validation_error', 'Request validation failed', getattr(request.state, 'request_id', None), details)

    @app.exception_handler(StarletteHTTPException)
    async def http_error_handler(request: Request, error: StarletteHTTPException):
        if error.status_code == 404:
            return _error(404, 'not_found', 'Resource not found', getattr(request.state, 'request_id', None))
        return _error(error.status_code, 'http_error', 'Request failed', getattr(request.state, 'request_id', None))

    @app.exception_handler(SQLAlchemyError)
    async def database_error_handler(request: Request, error: SQLAlchemyError):
        LOGGER.exception('database error request_id=%s', getattr(request.state, 'request_id', None))
        return _error(503, 'database_unavailable', 'The administrative database is unavailable', getattr(request.state, 'request_id', None))

    @app.exception_handler(Exception)
    async def unexpected_error_handler(request: Request, error: Exception):
        LOGGER.exception('unexpected error request_id=%s', getattr(request.state, 'request_id', None))
        return _error(500, 'internal_error', 'An unexpected error occurred', getattr(request.state, 'request_id', None))

    app.include_router(router)

    def custom_openapi():
        if app.openapi_schema:
            return app.openapi_schema
        schema = get_openapi(
            title=app.title,
            version=app.version,
            description=app.description,
            routes=app.routes,
            tags=OPENAPI_TAGS,
        )
        components = schema.setdefault('components', {})
        component_schemas = components.setdefault('schemas', {})
        error_schema = ErrorEnvelope.model_json_schema(ref_template='#/components/schemas/{model}')
        component_schemas.update(error_schema.pop('$defs', {}))
        component_schemas['ErrorEnvelope'] = error_schema
        components['securitySchemes'] = {
            'cookieSession': {
                'type': 'apiKey', 'in': 'cookie', 'name': settings.session_cookie_name,
                'description': 'HttpOnly opaque session cookie.',
            },
            'csrfToken': {
                'type': 'apiKey', 'in': 'header', 'name': 'X-CSRF-Token',
                'description': 'CSRF synchronizer token required for mutations.',
            },
        }
        public_operations = {
            ('/health', 'get'),
            ('/api/v1/auth/csrf', 'get'),
            ('/api/v1/auth/login', 'post'),
        }
        for path, path_item in schema.get('paths', {}).items():
            for method, operation in path_item.items():
                if method not in {'get', 'post', 'put', 'patch', 'delete', 'options', 'head', 'trace'}:
                    continue
                if (path, method) not in public_operations:
                    if method in {'post', 'put', 'patch', 'delete'}:
                        operation['security'] = [{'cookieSession': [], 'csrfToken': []}]
                    else:
                        operation['security'] = [{'cookieSession': []}]
                responses = operation.setdefault('responses', {})
                if '422' in responses:
                    responses['422'] = {
                        'description': 'Validation error',
                        'content': {'application/json': {'schema': ERROR_SCHEMA_REF}},
                    }
                responses.setdefault('default', ERROR_RESPONSE)
        app.openapi_schema = schema
        return schema

    app.openapi = custom_openapi
    validate_route_coverage(app)
    return app


app = create_app()
