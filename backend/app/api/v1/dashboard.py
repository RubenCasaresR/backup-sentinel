"""Dashboard summary endpoint."""
from fastapi import APIRouter, Request

from backend.app.api.deps import SessionDep
from backend.app.schemas.dashboard import DashboardSummary
from backend.app.services.dashboard import DashboardService

router = APIRouter(tags=['dashboard'])


@router.get('/api/v1/dashboard/summary', response_model=DashboardSummary)
def summary(request: Request, session: SessionDep):
    return DashboardService(session, request.app.state.settings).summary()
