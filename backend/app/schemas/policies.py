"""Backup policy contracts."""
import uuid
from datetime import datetime

from pydantic import Field, field_validator

from backend.app.models.enums import Frequency, JobType
from backend.app.schemas.common import CreateModel, ReadModel
from backend.app.security import validation


class BackupPolicyCreate(CreateModel):
    system_id: uuid.UUID
    name: str = Field(min_length=1, max_length=160)
    frequency: Frequency = Frequency.DAILY
    backup_type: JobType = JobType.FULL
    retention_days: int = Field(default=30, ge=1, le=3650)
    retention_copies: int = Field(default=10, ge=1, le=1000)
    weekly_retention_weeks: int = Field(default=8, ge=1, le=260)
    monthly_retention_months: int = Field(default=12, ge=1, le=120)
    minimum_copies: int = Field(default=1, ge=1, le=1000)
    protect_pinned: bool = True
    max_jobs: int = Field(default=4, ge=1, le=100)
    storage_budget_bytes: int = Field(gt=0)
    allowed_window: dict = Field(default_factory=lambda: {'start': '01:00', 'end': '05:00', 'timezone': 'UTC'})
    enabled: bool = True

    @field_validator('name')
    @classmethod
    def _name(cls, value):
        return validation.safe_name(value)

    @field_validator('allowed_window')
    @classmethod
    def _window(cls, value):
        return validation.allowed_window(value)


class BackupPolicyRead(ReadModel):
    id: uuid.UUID
    system_id: uuid.UUID
    name: str
    frequency: Frequency
    backup_type: JobType
    retention_days: int
    retention_copies: int
    weekly_retention_weeks: int
    monthly_retention_months: int
    minimum_copies: int
    protect_pinned: bool
    max_jobs: int
    storage_budget_bytes: int
    allowed_window: dict
    enabled: bool
    created_at: datetime
    updated_at: datetime
    is_demo: bool
