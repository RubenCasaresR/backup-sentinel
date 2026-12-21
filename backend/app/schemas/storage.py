"""Storage location, capacity, health and reconciliation contracts."""
import uuid
from datetime import datetime

from pydantic import Field, field_validator, model_validator

from backend.app.models.enums import (
    CapacitySource,
    ExecutionMode,
    ReconciliationStatus,
    StorageStatus,
    StorageType,
)
from backend.app.schemas.common import CreateModel, PatchModel, ReadModel
from backend.app.security import validation


class StorageLocationCreate(CreateModel):
    name: str = Field(min_length=1, max_length=160)
    storage_type: StorageType
    root_alias: str = Field(default='primary', min_length=1, max_length=64)
    location_reference: str = Field(min_length=1, max_length=255)
    configured_capacity_bytes: int | None = Field(default=None, ge=0)
    total_bytes: int | None = Field(default=None, ge=0)
    available_bytes: int | None = Field(default=None, ge=0)
    reserved_bytes: int = Field(default=0, ge=0)
    minimum_free_bytes: int = Field(default=0, ge=0)
    warning_percent: int = Field(default=75, ge=1, le=100)
    critical_percent: int = Field(default=90, ge=1, le=100)
    block_percent: int = Field(default=95, ge=1, le=100)
    is_primary: bool = False
    read_only: bool = False
    device_identity: str | None = Field(default=None, max_length=160)
    device_identity_verified: bool = False
    operation_mode: ExecutionMode = ExecutionMode.SIMULATED

    @field_validator('name')
    @classmethod
    def _name(cls, value):
        return validation.safe_name(value)

    @field_validator('root_alias')
    @classmethod
    def _root_alias(cls, value):
        value = value.strip()
        if not value or len(value) > 64 or not value.replace('_', '').replace('-', '').isalnum():
            raise ValueError('root_alias is invalid')
        return value

    @field_validator('location_reference')
    @classmethod
    def _reference(cls, value):
        return validation.relative_reference(value, 'location_reference', 255)

    @field_validator('device_identity')
    @classmethod
    def _device_identity(cls, value):
        if value is None:
            return None
        value = value.strip()
        if not value or len(value) > 160 or validation.CONTROL.search(value):
            raise ValueError('device_identity is invalid')
        return value

    @model_validator(mode='after')
    def _thresholds(self):
        if self.warning_percent >= self.critical_percent:
            raise ValueError('warning_percent must be lower than critical_percent')
        if self.critical_percent >= self.block_percent:
            raise ValueError('critical_percent must be lower than block_percent')
        if self.available_bytes is not None and self.configured_capacity_bytes is not None and self.available_bytes > self.configured_capacity_bytes:
            raise ValueError('available_bytes cannot exceed configured_capacity_bytes')
        if self.available_bytes is not None and self.total_bytes is not None and self.available_bytes > self.total_bytes:
            raise ValueError('available_bytes cannot exceed total_bytes')
        return self


class StorageLocationPatch(PatchModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    configured_capacity_bytes: int | None = Field(default=None, ge=0)
    total_bytes: int | None = Field(default=None, ge=0)
    available_bytes: int | None = Field(default=None, ge=0)
    reserved_bytes: int | None = Field(default=None, ge=0)
    minimum_free_bytes: int | None = Field(default=None, ge=0)
    warning_percent: int | None = Field(default=None, ge=1, le=100)
    critical_percent: int | None = Field(default=None, ge=1, le=100)
    block_percent: int | None = Field(default=None, ge=1, le=100)
    is_primary: bool | None = None
    read_only: bool | None = None
    device_identity: str | None = Field(default=None, max_length=160)
    device_identity_verified: bool | None = None

    @field_validator('name')
    @classmethod
    def _name(cls, value):
        return validation.safe_name(value) if value is not None else value

    @field_validator('device_identity')
    @classmethod
    def _device_identity(cls, value):
        if value is None:
            return None
        value = value.strip()
        if not value or len(value) > 160 or validation.CONTROL.search(value):
            raise ValueError('device_identity is invalid')
        return value


class StorageLocationRead(ReadModel):
    id: uuid.UUID
    name: str
    storage_type: StorageType
    root_alias: str
    location_reference: str
    configured_capacity_bytes: int | None
    total_bytes: int | None
    available_bytes: int | None
    used_bytes: int | None
    backup_bytes: int
    reserved_bytes: int
    minimum_free_bytes: int
    warning_percent: int
    critical_percent: int
    block_percent: int
    capacity_verified: bool
    status: StorageStatus
    is_primary: bool
    read_only: bool
    device_identity: str | None
    device_identity_verified: bool
    operation_mode: ExecutionMode
    last_checked_at: datetime | None
    last_capacity_at: datetime | None
    last_error: str | None
    created_at: datetime
    updated_at: datetime
    is_demo: bool


class StorageCapacityRead(ReadModel):
    storage_location_id: uuid.UUID
    total_bytes: int | None
    available_bytes: int | None
    used_bytes: int | None
    backup_bytes: int
    reserved_bytes: int
    minimum_free_bytes: int
    usage_percent: float
    warning_percent: int
    critical_percent: int
    block_percent: int
    level: str
    status: StorageStatus
    writes_allowed: bool
    capacity_verified: bool
    source: CapacitySource
    simulated: bool
    observed_at: datetime
    note: str


class StorageHealthRead(ReadModel):
    storage_location_id: uuid.UUID
    name: str
    status: StorageStatus
    level: str
    total_bytes: int | None
    available_bytes: int | None
    used_bytes: int | None
    backup_bytes: int
    reserved_bytes: int
    minimum_free_bytes: int
    usage_percent: float
    connected: bool
    mounted: bool
    read_only: bool
    device_identity: str | None
    device_identity_verified: bool
    writes_allowed: bool
    capacity_verified: bool
    simulated: bool
    scenario: str | None
    checked_at: datetime
    reasons: list[str]
    notes: list[str]


class StorageLocationSummary(ReadModel):
    id: uuid.UUID
    name: str
    status: StorageStatus
    total_bytes: int | None
    available_bytes: int | None
    used_bytes: int | None
    backup_bytes: int
    usage_percent: float
    capacity_verified: bool
    is_primary: bool
    simulated: bool


class StorageSummaryRead(ReadModel):
    generated_at: datetime
    mode: str
    simulated: bool
    locations_total: int
    locations_available: int
    capacity_total_bytes: int
    available_bytes: int
    used_bytes: int
    backup_bytes: int
    reserved_bytes: int
    usage_percent: float
    capacity_verified: bool
    backups_total: int
    copies_total: int
    verified_copies: int
    pending_verification: int
    corrupt_backups: int
    disconnected_locations: int
    open_alerts: int
    retention_candidates: int
    reclaimable_bytes: int
    locations: list[StorageLocationSummary]
    notes: list[str]


class UsageBySystemRead(ReadModel):
    system_id: uuid.UUID
    system_name: str
    backups_count: int
    verified_backups: int
    primary_bytes: int
    copy_bytes: int
    total_bytes: int
    last_backup_at: datetime | None
    simulated: bool


class UsageBySystemResponse(ReadModel):
    generated_at: datetime
    mode: str
    simulated: bool
    items: list[UsageBySystemRead]
    total_bytes: int


class ReconciliationRequest(CreateModel):
    storage_location_id: uuid.UUID | None = None
    include_orphans: bool = True
    max_files: int = Field(default=1000, ge=1, le=2000)


class ReconciliationIssue(ReadModel):
    type: str
    severity: str
    storage_location_id: uuid.UUID | None
    artifact_id: uuid.UUID | None
    reference: str | None
    message: str
    expected: str | None = None
    actual: str | None = None
    simulated: bool


class ReconciliationReportRead(ReadModel):
    id: uuid.UUID
    created_at: datetime
    storage_location_id: uuid.UUID | None
    status: ReconciliationStatus
    summary: dict
    issues: list[ReconciliationIssue]
    simulated: bool
