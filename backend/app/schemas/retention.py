"""Non-destructive retention-planning contracts."""
import uuid
from datetime import datetime

from backend.app.schemas.common import CreateModel, ReadModel


class RetentionPreviewRequest(CreateModel):
    system_id: uuid.UUID | None = None
    policy_id: uuid.UUID | None = None
    dry_run: bool = True


class RetentionCandidate(ReadModel):
    artifact_id: uuid.UUID
    system_id: uuid.UUID
    policy_id: uuid.UUID | None
    created_at: datetime
    age_days: int
    size_bytes: int
    reason: str
    protected: bool
    protected_reasons: list[str]
    reclaimable: bool


class RetentionPlanRead(ReadModel):
    generated_at: datetime
    dry_run: bool
    execution_enabled: bool
    deletion_performed: bool
    system_id: uuid.UUID | None
    policy_ids: list[uuid.UUID]
    total_artifacts: int
    candidates: list[RetentionCandidate]
    retained: list[RetentionCandidate]
    reclaimable_bytes: int
    warnings: list[str]
    notes: list[str]


class RetentionConfigRead(ReadModel):
    policy_id: uuid.UUID
    daily_days: int
    weekly_weeks: int
    monthly_months: int
    minimum_copies: int
    protect_pinned: bool
