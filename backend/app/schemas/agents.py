"""Agent read contracts (agents are registered by the future agent channel)."""
import uuid
from datetime import datetime

from backend.app.models.enums import AgentStatus
from backend.app.schemas.common import ReadModel


class AgentRead(ReadModel):
    id: uuid.UUID
    hosting_account_id: uuid.UUID
    name: str
    version: str
    capability_profile: dict
    status: AgentStatus
    last_communication_at: datetime | None
    public_key_ids: list[str]
    created_at: datetime
    updated_at: datetime
    is_demo: bool
