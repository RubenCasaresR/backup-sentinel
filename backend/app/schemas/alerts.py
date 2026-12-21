"""Alert contracts."""
import uuid
from datetime import datetime
from typing import Literal

from pydantic import Field, field_validator, model_validator

from backend.app.models.enums import AlertSeverity, AlertStatus
from backend.app.schemas.common import CreateModel, ReadModel
from backend.app.security import validation


class AlertCreate(CreateModel):
    system_id: uuid.UUID | None = None
    severity: AlertSeverity
    category: str = Field(min_length=1, max_length=80)
    title: str = Field(min_length=1, max_length=200)
    message: str = Field(min_length=1, max_length=2000)

    @field_validator('category')
    @classmethod
    def _category(cls, value):
        return validation.safe_name(value, 'category', 80)

    @field_validator('title')
    @classmethod
    def _title(cls, value):
        return validation.safe_name(value, 'title', 200)

    @field_validator('message')
    @classmethod
    def _message(cls, value):
        value = value.strip()
        if not value or len(value) > 2000 or '\x00' in value:
            raise ValueError('message is invalid')
        return value


class AlertUpdate(CreateModel):
    action: Literal['ACKNOWLEDGE', 'RESOLVE']
    evidence: str | None = Field(default=None, max_length=1000)

    @field_validator('evidence')
    @classmethod
    def _evidence(cls, value):
        if value is None:
            return value
        value = value.strip()
        if not value or '\x00' in value:
            raise ValueError('evidence is invalid')
        return value

    @model_validator(mode='after')
    def _resolve_evidence(self):
        if self.action == 'RESOLVE' and (self.evidence is None or len(self.evidence) < 5):
            raise ValueError('evidence is required to resolve an alert')
        return self


class AlertRead(ReadModel):
    id: uuid.UUID
    system_id: uuid.UUID | None
    storage_location_id: uuid.UUID | None
    severity: AlertSeverity
    status: AlertStatus
    category: str
    title: str
    message: str
    resolved_at: datetime | None
    created_at: datetime
    updated_at: datetime
    is_demo: bool
