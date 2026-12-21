"""Administrative audit event read contracts."""
import uuid
from datetime import datetime

from backend.app.models.enums import AuditOutcome
from backend.app.schemas.common import ReadModel


class AuditEventRead(ReadModel):
    id: uuid.UUID
    occurred_at: datetime
    actor: str
    actor_user_id: uuid.UUID | None
    action: str
    entity_type: str
    entity_id: str
    outcome: AuditOutcome
    details: dict
    reason: str | None
    request_id: str | None
    is_demo: bool
