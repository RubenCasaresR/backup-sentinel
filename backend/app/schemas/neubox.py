"""Contracts for the verified NEUBOX pilot repository integration."""
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, field_validator, model_validator

from backend.app.models.enums import (
    AuditOutcome,
    AutomationTaskType,
    CatalogStatus,
    ExecutionMode,
    JobStatus,
    JobType,
    RecoveryStatus,
    RestoreStatus,
    RestoreVerification,
    ScheduleKind,
    VerificationStatus,
)
from backend.app.schemas.automation import (
    LOCAL_TIME_PATTERN,
    ScheduleRead,
    validate_schedule_definition,
)
from backend.app.schemas.common import CreateModel, ReadModel
from backend.app.security import validation


class NeuboxOperationLimits(ReadModel):
    remote_generation_enabled: bool
    remote_delete_enabled: bool
    remote_cron_enabled: bool
    restore_execution_enabled: bool
    decryption_enabled: bool
    database_execution_enabled: bool
    read_only_repository: bool


class NeuboxGapRead(ReadModel):
    site_id: str
    source_id: str
    agent_id: str
    max_verified_sequence: int
    missing_sequences: list[int]


class NeuboxAccountRead(ReadModel):
    id: str
    site_id: str
    source_id: str
    agent_id: str
    signing_key_ids: list[str]


class NeuboxArtifactRead(ReadModel):
    name: str
    ciphertext_size_bytes: int
    ciphertext_sha256: str
    plaintext_size_bytes: int
    received_bytes: int
    state: str


class NeuboxEventRead(ReadModel):
    id: uuid.UUID
    actor: str
    action: str
    entity_type: str
    entity_id: str
    outcome: AuditOutcome
    details: dict
    created_at: datetime


class NeuboxPackageRead(ReadModel):
    backup_id: str
    account_id: str
    site_id: str
    source_id: str
    agent_id: str
    sequence_number: int
    backup_type: JobType
    state: str
    manifest_sha256: str
    signature_sha256: str
    manifest_size_bytes: int
    package_bytes: int
    content_bytes: int
    received_at: datetime | None
    verified_at: datetime | None
    artifacts: list[NeuboxArtifactRead]
    package_reference: str | None
    ack_reference: str | None
    error_code: str | None
    receipt_id: str | None = None
    registered: bool = False
    artifact_id: uuid.UUID | None = None
    verification_status: VerificationStatus | None = None
    catalog_status: CatalogStatus | None = None
    recovery_status: RecoveryStatus | None = None
    job_status: JobStatus | None = None
    execution_mode: ExecutionMode | None = None
    restore_request_id: uuid.UUID | None = None
    restore_status: RestoreStatus | None = None
    restore_failure_code: str | None = None
    ready_for_restore_preparation: bool = False


class NeuboxOverviewRead(ReadModel):
    configured: bool
    status: str
    execution_mode: ExecutionMode
    simulated: bool
    runtime_mode: str
    repository_initialized: bool
    volume_bound: bool
    volume_id: str | None
    journal_available: bool
    gaps: list[NeuboxGapRead]
    accounts: list[NeuboxAccountRead]
    package_count: int
    verified_package_count: int
    pending_package_count: int
    failed_package_count: int
    registered_artifact_count: int
    repository_package_bytes: int
    sandbox_artifact_bytes: int
    last_verified_at: datetime | None
    last_sync_at: datetime | None
    restore_request_count: int
    blocked_restore_request_count: int
    schedules: list[ScheduleRead]
    recent_events: list[NeuboxEventRead]
    limits: NeuboxOperationLimits
    notes: list[str]
    error_code: str | None = None


class NeuboxBackupListRead(ReadModel):
    configured: bool
    status: str
    execution_mode: ExecutionMode
    simulated: bool
    items: list[NeuboxPackageRead]
    total: int
    gaps: list[NeuboxGapRead]
    limits: NeuboxOperationLimits
    notes: list[str]
    error_code: str | None = None


class NeuboxSyncIssueRead(ReadModel):
    backup_id: str
    error_code: str


class NeuboxSyncRead(ReadModel):
    status: str
    execution_mode: ExecutionMode
    simulated: bool
    remote_operations_enabled: bool
    generated_at: datetime
    total_jobs: int
    registered_count: int
    reused_count: int
    failed_count: int
    skipped_count: int
    packages: list[NeuboxPackageRead]
    issues: list[NeuboxSyncIssueRead]
    gaps: list[NeuboxGapRead]
    limits: NeuboxOperationLimits


class NeuboxVerifyRead(ReadModel):
    backup_id: str
    status: str
    verified: bool
    execution_mode: ExecutionMode
    simulated: bool
    error_code: str | None = None
    artifact_id: uuid.UUID | None = None
    artifact_updated: bool = False
    receipt_id: str | None = None
    manifest_sha256: str | None = None
    signature_sha256: str | None = None
    manifest_size_bytes: int | None = None
    package_bytes: int | None = None
    artifacts: list[NeuboxArtifactRead] = Field(default_factory=list)
    verified_at: datetime | None = None


class NeuboxRestorePreparationRead(ReadModel):
    backup_id: str
    restore_request_id: uuid.UUID
    artifact_id: uuid.UUID
    backup_type: JobType
    status: RestoreStatus
    verification_result: RestoreVerification
    execution_mode: ExecutionMode
    provenance: str
    failure_code: str | None
    result: str | None
    authorized_destination: str
    created: bool
    reused: bool
    restore_execution_enabled: bool
    database_execution_enabled: bool
    decryption_enabled: bool
    limitations: list[str]


class NeuboxScheduleCreate(CreateModel):
    system_id: uuid.UUID | None = None
    name: str = Field(default='NEUBOX sync and verify', min_length=1, max_length=160)
    kind: ScheduleKind = ScheduleKind.INTERVAL
    timezone: str = Field(default='UTC', min_length=1, max_length=64)
    local_time: str | None = Field(default=None, pattern=LOCAL_TIME_PATTERN)
    weekday: int | None = Field(default=None, ge=0, le=6)
    day_of_month: int | None = Field(default=None, ge=1, le=31)
    interval_minutes: int | None = Field(default=60, ge=1, le=525600)
    task_type: AutomationTaskType = AutomationTaskType.DOWNLOAD_BACKUP
    priority: int = Field(default=50, ge=0, le=100)
    enabled: bool = True
    max_attempts: int = Field(default=3, ge=1, le=10)
    retry_backoff_seconds: int = Field(default=60, ge=0, le=86400)
    catch_up_grace_minutes: int = Field(default=60, ge=0, le=10080)

    @field_validator('name')
    @classmethod
    def _name(cls, value):
        return validation.safe_name(value, 'name', 160)

    @field_validator('timezone')
    @classmethod
    def _timezone(cls, value):
        value = value.strip()
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as error:
            raise ValueError('timezone must be a valid IANA timezone') from error
        return value

    @model_validator(mode='after')
    def _definition(self):
        validate_schedule_definition(
            self.kind,
            self.timezone,
            self.local_time,
            self.weekday,
            self.day_of_month,
            self.interval_minutes,
        )
        if self.task_type not in {AutomationTaskType.DOWNLOAD_BACKUP, AutomationTaskType.VERIFY_BACKUP}:
            raise ValueError('NEUBOX pilot schedules only support local synchronization or verification')
        return self
