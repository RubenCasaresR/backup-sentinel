"""Sensitive operation approval contracts. Approval never enables execution."""
import uuid
from datetime import datetime

from pydantic import Field, field_validator

from backend.app.models.enums import (
    ApprovalDecision,
    ApprovalStatus,
    SensitiveOperation,
)
from backend.app.schemas.common import CreateModel, ReadModel
from backend.app.security.validation import safe_name


class ApprovalCreate(CreateModel):
    operation: SensitiveOperation
    resource_type: str = Field(min_length=2, max_length=80)
    resource_id: str | None = Field(default=None, max_length=64)
    reason: str = Field(min_length=5, max_length=300)
    ttl_hours: int = Field(default=24, ge=1, le=168)

    @field_validator('resource_type')
    @classmethod
    def _resource_type(cls, value):
        return safe_name(value, 'resource_type', 80)

    @field_validator('resource_id')
    @classmethod
    def _resource_id(cls, value):
        if value is None:
            return None
        return safe_name(value, 'resource_id', 64)

    @field_validator('reason')
    @classmethod
    def _reason(cls, value):
        return safe_name(value, 'reason', 300)


class ApprovalDecisionRequest(CreateModel):
    decision: ApprovalDecision
    reason: str = Field(min_length=5, max_length=300)

    @field_validator('reason')
    @classmethod
    def _reason(cls, value):
        return safe_name(value, 'reason', 300)


class ApprovalRead(ReadModel):
    id: uuid.UUID
    requester_id: uuid.UUID
    requester_username: str
    approver_id: uuid.UUID | None
    approver_username: str | None
    operation: SensitiveOperation
    resource_type: str
    resource_id: str | None
    reason: str
    status: ApprovalStatus
    decision: ApprovalDecision | None
    decision_reason: str | None
    decided_at: datetime | None
    expires_at: datetime
    created_at: datetime
    updated_at: datetime
    execution_allowed: bool
    blocked_reason: str
    is_demo: bool
