"""Agent endpoints (read-only until the future registration channel exists)."""
import uuid
from typing import Annotated

from fastapi import APIRouter, Query

from backend.app.api.deps import PaginationDep, SessionDep
from backend.app.models.enums import AgentStatus
from backend.app.schemas.agents import AgentRead
from backend.app.schemas.common import Page
from backend.app.services.catalog import AgentService

router = APIRouter(tags=['agents'])


@router.get('/api/v1/agents', response_model=Page[AgentRead])
def list_agents(
    session: SessionDep,
    params: PaginationDep,
    hosting_account_id: Annotated[uuid.UUID | None, Query()] = None,
    status: Annotated[AgentStatus | None, Query()] = None,
):
    return AgentService(session).list(params, hosting_account_id, status)


@router.get('/api/v1/agents/{agent_id}', response_model=AgentRead)
def get_agent(agent_id: uuid.UUID, session: SessionDep):
    return AgentService(session).get(agent_id)
