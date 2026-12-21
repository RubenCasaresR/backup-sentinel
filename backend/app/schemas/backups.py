"""Backup artifact and secondary-copy read contracts."""
import uuid
from datetime import datetime

from backend.app.models.enums import (
    AuthenticityStatus,
    CatalogStatus,
    CopyStatus,
    EncryptionStatus,
    ExecutionMode,
    JobType,
    RecoveryStatus,
    VerificationStatus,
)
from backend.app.schemas.common import ReadModel


class BackupArtifactRead(ReadModel):
    id: uuid.UUID
    system_id: uuid.UUID
    hosting_account_id: uuid.UUID | None
    retention_policy_id: uuid.UUID | None
    storage_location_id: uuid.UUID
    backup_type: JobType
    agent_identity: str | None
    size_bytes: int
    sha256: str
    encryption_status: EncryptionStatus
    authenticity_status: AuthenticityStatus
    verification_status: VerificationStatus
    catalog_status: CatalogStatus
    recovery_status: RecoveryStatus
    storage_reference: str
    manifest_version: str
    manifest_valid: bool
    physical_expected: bool
    is_pinned: bool
    pin_reason: str | None
    key_id: str
    last_verified_at: datetime | None
    execution_mode: ExecutionMode
    created_at: datetime
    updated_at: datetime
    is_demo: bool


class BackupCopyRead(ReadModel):
    id: uuid.UUID
    artifact_id: uuid.UUID
    storage_location_id: uuid.UUID
    size_bytes: int
    sha256: str
    storage_reference: str
    status: CopyStatus
    attempts: int
    last_error: str | None
    verified_at: datetime | None
    created_at: datetime
    updated_at: datetime
    is_demo: bool
