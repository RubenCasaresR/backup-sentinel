"""Health endpoint."""
from fastapi import APIRouter, Request
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from backend.app.api.deps import SessionDep
from backend.app.core.time import utcnow
from backend.app.schemas.health import HealthResponse

router = APIRouter(tags=['health'])


@router.get('/health', response_model=HealthResponse)
def health(request: Request, session: SessionDep):
    settings = request.app.state.settings
    database_ok = True
    try:
        session.execute(text('SELECT 1'))
    except SQLAlchemyError:
        database_ok = False
    return HealthResponse(
        status='ok' if database_ok else 'degraded',
        service=settings.app_name,
        version=settings.version,
        environment=settings.environment,
        mode='SIMULATED',
        simulated_only=settings.simulated_only,
        real_operations_enabled=False,
        database_ok=database_ok,
        database_dialect=request.app.state.engine.dialect.name,
        generated_at=utcnow(),
    )
