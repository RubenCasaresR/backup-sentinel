"""Administrative entities. Portable types only: Uuid, JSON, DateTime and
non-native Enum work on SQLite and PostgreSQL."""
import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    false,
    func,
    true,
)
from sqlalchemy import (
    Enum as SAEnum,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.core.time import utcnow
from backend.app.db.base import Base
from backend.app.models.enums import (
    AccountStatus,
    AgentStatus,
    AlertSeverity,
    AlertStatus,
    ApprovalDecision,
    ApprovalStatus,
    AuditOutcome,
    AuthenticityStatus,
    AutomationTaskType,
    CapacitySource,
    CatalogStatus,
    ComponentHealth,
    ComponentKind,
    ConnectionProtocol,
    CopyStatus,
    Criticality,
    EncryptionStatus,
    ExecutionMode,
    Frequency,
    JobStatus,
    JobType,
    NotificationStatus,
    QueueJobStatus,
    ReconciliationStatus,
    RecoveryStatus,
    RestoreStatus,
    RestoreVerification,
    ScheduleKind,
    ScheduleOccurrenceStatus,
    SensitiveOperation,
    SessionStatus,
    StorageStatus,
    StorageType,
    SystemStatus,
    SystemType,
    UserStatus,
    VerificationStatus,
)


def enum_type(enum_class, name):
    return SAEnum(enum_class, native_enum=False, length=32, validate_strings=True, name=name)


class UUIDMixin:
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow, server_default=func.now())


class DemoMixin:
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false(), index=True)


class HostingAccount(UUIDMixin, TimestampMixin, DemoMixin, Base):
    __tablename__ = 'hosting_accounts'
    __table_args__ = (
        UniqueConstraint('name', name='uq_hosting_accounts_name'),
        Index('ix_hosting_accounts_status', 'status'),
    )

    name: Mapped[str] = mapped_column(String(160), nullable=False)
    provider: Mapped[str] = mapped_column(String(80), nullable=False, default='NEUBOX')
    host: Mapped[str] = mapped_column(String(253), nullable=False)
    connection_protocol: Mapped[ConnectionProtocol] = mapped_column(enum_type(ConnectionProtocol, 'connection_protocol_enum'), nullable=False)
    credentials_reference: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[AccountStatus] = mapped_column(enum_type(AccountStatus, 'account_status_enum'), nullable=False, default=AccountStatus.UNVERIFIED)
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    systems: Mapped[list['System']] = relationship(back_populates='hosting_account')
    agents: Mapped[list['Agent']] = relationship(back_populates='hosting_account')

    @property
    def credentials_configured(self):
        return bool(self.credentials_reference)


class System(UUIDMixin, TimestampMixin, DemoMixin, Base):
    __tablename__ = 'systems'
    __table_args__ = (
        UniqueConstraint('hosting_account_id', 'name', name='uq_systems_account_name'),
        UniqueConstraint('hosting_account_id', 'domain', name='uq_systems_account_domain'),
        Index('ix_systems_status', 'status'),
        Index('ix_systems_criticality', 'criticality'),
    )

    hosting_account_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('hosting_accounts.id', ondelete='RESTRICT'), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    domain: Mapped[str] = mapped_column(String(253), nullable=False)
    system_type: Mapped[SystemType] = mapped_column(enum_type(SystemType, 'system_type_enum'), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    authorized_directories: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    database_references: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    criticality: Mapped[Criticality] = mapped_column(enum_type(Criticality, 'criticality_enum'), nullable=False, default=Criticality.MEDIUM)
    status: Mapped[SystemStatus] = mapped_column(enum_type(SystemStatus, 'system_status_enum'), nullable=False, default=SystemStatus.ACTIVE)

    hosting_account: Mapped[HostingAccount] = relationship(back_populates='systems')
    policies: Mapped[list['BackupPolicy']] = relationship(back_populates='system')
    jobs: Mapped[list['BackupJob']] = relationship(back_populates='system')
    artifacts: Mapped[list['BackupArtifact']] = relationship(back_populates='system')
    alerts: Mapped[list['Alert']] = relationship(back_populates='system')


class Agent(UUIDMixin, TimestampMixin, DemoMixin, Base):
    __tablename__ = 'agents'
    __table_args__ = (
        UniqueConstraint('hosting_account_id', 'name', name='uq_agents_account_name'),
        Index('ix_agents_status', 'status'),
    )

    hosting_account_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('hosting_accounts.id', ondelete='RESTRICT'), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    version: Mapped[str] = mapped_column(String(40), nullable=False)
    capability_profile: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    status: Mapped[AgentStatus] = mapped_column(enum_type(AgentStatus, 'agent_status_enum'), nullable=False, default=AgentStatus.OFFLINE)
    last_communication_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    public_key_ids: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)

    hosting_account: Mapped[HostingAccount] = relationship(back_populates='agents')


class BackupPolicy(UUIDMixin, TimestampMixin, DemoMixin, Base):
    __tablename__ = 'backup_policies'
    __table_args__ = (
        UniqueConstraint('system_id', 'name', name='uq_backup_policies_system_name'),
        CheckConstraint('retention_days > 0', name='retention_days_positive'),
        CheckConstraint('retention_copies > 0', name='retention_copies_positive'),
        CheckConstraint('max_jobs > 0 AND max_jobs <= 100', name='max_jobs_range'),
        CheckConstraint('storage_budget_bytes > 0', name='storage_budget_positive'),
        Index('ix_backup_policies_enabled', 'enabled'),
    )

    system_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('systems.id', ondelete='RESTRICT'), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    frequency: Mapped[Frequency] = mapped_column(enum_type(Frequency, 'frequency_enum'), nullable=False)
    backup_type: Mapped[JobType] = mapped_column(enum_type(JobType, 'policy_backup_type_enum'), nullable=False)
    retention_days: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    retention_copies: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    weekly_retention_weeks: Mapped[int] = mapped_column(Integer, nullable=False, default=8, server_default='8')
    monthly_retention_months: Mapped[int] = mapped_column(Integer, nullable=False, default=12, server_default='12')
    minimum_copies: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default='1')
    protect_pinned: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=true())
    max_jobs: Mapped[int] = mapped_column(Integer, nullable=False, default=4)
    storage_budget_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    allowed_window: Mapped[dict] = mapped_column(JSON, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    system: Mapped[System] = relationship(back_populates='policies')
    jobs: Mapped[list['BackupJob']] = relationship(back_populates='policy')


class BackupJob(UUIDMixin, TimestampMixin, DemoMixin, Base):
    __tablename__ = 'backup_jobs'
    __table_args__ = (
        CheckConstraint('priority >= 0 AND priority <= 100', name='priority_range'),
        CheckConstraint('attempts >= 0', name='attempts_nonnegative'),
        Index('ix_backup_jobs_status', 'status'),
        Index('ix_backup_jobs_requested_at', 'requested_at'),
    )

    system_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('systems.id', ondelete='RESTRICT'), nullable=False, index=True)
    policy_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey('backup_policies.id', ondelete='RESTRICT'), nullable=True, index=True)
    backup_artifact_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey('backup_artifacts.id', ondelete='RESTRICT'), nullable=True, index=True)
    job_type: Mapped[JobType] = mapped_column(enum_type(JobType, 'job_type_enum'), nullable=False)
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    status: Mapped[JobStatus] = mapped_column(enum_type(JobStatus, 'job_status_enum'), nullable=False, default=JobStatus.REQUESTED)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=50)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    result: Mapped[str | None] = mapped_column(String(500), nullable=True)
    execution_mode: Mapped[ExecutionMode] = mapped_column(enum_type(ExecutionMode, 'job_execution_mode_enum'), nullable=False, default=ExecutionMode.SIMULATED)

    system: Mapped[System] = relationship(back_populates='jobs')
    policy: Mapped[BackupPolicy | None] = relationship(back_populates='jobs')
    artifact: Mapped['BackupArtifact | None'] = relationship(foreign_keys=[backup_artifact_id])


class StorageLocation(UUIDMixin, TimestampMixin, DemoMixin, Base):
    __tablename__ = 'storage_locations'
    __table_args__ = (
        UniqueConstraint('name', name='uq_storage_locations_name'),
        UniqueConstraint('root_alias', 'location_reference', name='uq_storage_locations_root_reference'),
        CheckConstraint('configured_capacity_bytes IS NULL OR configured_capacity_bytes >= 0', name='capacity_nonnegative'),
        CheckConstraint('available_bytes IS NULL OR available_bytes >= 0', name='available_nonnegative'),
        CheckConstraint('used_bytes IS NULL OR used_bytes >= 0', name='used_nonnegative'),
        CheckConstraint('backup_bytes >= 0', name='backup_bytes_nonnegative'),
        CheckConstraint('reserved_bytes >= 0', name='reserved_nonnegative'),
        CheckConstraint('minimum_free_bytes >= 0', name='minimum_free_nonnegative'),
        CheckConstraint('warning_percent >= 1 AND warning_percent <= 100', name='warning_percent_range'),
        CheckConstraint('critical_percent >= 1 AND critical_percent <= 100', name='critical_percent_range'),
        CheckConstraint('block_percent >= 1 AND block_percent <= 100', name='block_percent_range'),
        CheckConstraint('available_bytes IS NULL OR configured_capacity_bytes IS NULL OR available_bytes <= configured_capacity_bytes', name='available_within_capacity'),
        CheckConstraint('total_bytes IS NULL OR used_bytes IS NULL OR used_bytes <= total_bytes', name='used_within_total'),
        Index('ix_storage_locations_status', 'status'),
    )

    name: Mapped[str] = mapped_column(String(160), nullable=False)
    storage_type: Mapped[StorageType] = mapped_column(enum_type(StorageType, 'storage_type_enum'), nullable=False)
    root_alias: Mapped[str] = mapped_column(String(64), nullable=False, default='primary', server_default='primary')
    location_reference: Mapped[str] = mapped_column(String(255), nullable=False)
    configured_capacity_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    total_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    available_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    used_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    backup_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0, server_default='0')
    reserved_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0, server_default='0')
    minimum_free_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0, server_default='0')
    warning_percent: Mapped[int] = mapped_column(Integer, nullable=False, default=75, server_default='75')
    critical_percent: Mapped[int] = mapped_column(Integer, nullable=False, default=90, server_default='90')
    block_percent: Mapped[int] = mapped_column(Integer, nullable=False, default=95, server_default='95')
    capacity_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    status: Mapped[StorageStatus] = mapped_column(enum_type(StorageStatus, 'storage_status_enum'), nullable=False, default=StorageStatus.UNVERIFIED)
    is_primary: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    read_only: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())
    device_identity: Mapped[str | None] = mapped_column(String(160), nullable=True)
    device_identity_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())
    operation_mode: Mapped[ExecutionMode] = mapped_column(enum_type(ExecutionMode, 'storage_execution_mode_enum'), nullable=False, default=ExecutionMode.SIMULATED, server_default='SIMULATED')
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_capacity_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(String(500), nullable=True)

    artifacts: Mapped[list['BackupArtifact']] = relationship(back_populates='storage_location')
    copies: Mapped[list['BackupCopy']] = relationship(back_populates='storage_location')
    capacity_snapshots: Mapped[list['StorageCapacitySnapshot']] = relationship(back_populates='storage_location')
    alerts: Mapped[list['Alert']] = relationship(back_populates='storage_location')


class BackupArtifact(UUIDMixin, TimestampMixin, DemoMixin, Base):
    __tablename__ = 'backup_artifacts'
    __table_args__ = (
        UniqueConstraint('storage_location_id', 'storage_reference', name='uq_backup_artifacts_location_reference'),
        CheckConstraint('size_bytes >= 0', name='size_nonnegative'),
        Index('ix_backup_artifacts_verification', 'verification_status'),
        Index('ix_backup_artifacts_created_at', 'created_at'),
    )

    system_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('systems.id', ondelete='RESTRICT'), nullable=False, index=True)
    hosting_account_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey('hosting_accounts.id', ondelete='RESTRICT'), nullable=True, index=True)
    retention_policy_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey('backup_policies.id', ondelete='RESTRICT'), nullable=True, index=True)
    storage_location_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('storage_locations.id', ondelete='RESTRICT'), nullable=False, index=True)
    backup_type: Mapped[JobType] = mapped_column(enum_type(JobType, 'artifact_backup_type_enum'), nullable=False, default=JobType.FULL, server_default='FULL')
    agent_identity: Mapped[str | None] = mapped_column(String(160), nullable=True)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    encryption_status: Mapped[EncryptionStatus] = mapped_column(enum_type(EncryptionStatus, 'encryption_status_enum'), nullable=False)
    authenticity_status: Mapped[AuthenticityStatus] = mapped_column(enum_type(AuthenticityStatus, 'authenticity_status_enum'), nullable=False)
    verification_status: Mapped[VerificationStatus] = mapped_column(enum_type(VerificationStatus, 'verification_status_enum'), nullable=False)
    catalog_status: Mapped[CatalogStatus] = mapped_column(enum_type(CatalogStatus, 'catalog_status_enum'), nullable=False, default=CatalogStatus.CATALOGED, server_default='CATALOGED')
    recovery_status: Mapped[RecoveryStatus] = mapped_column(enum_type(RecoveryStatus, 'recovery_status_enum'), nullable=False, default=RecoveryStatus.NOT_REQUESTED, server_default='NOT_REQUESTED')
    storage_reference: Mapped[str] = mapped_column(String(255), nullable=False)
    manifest_version: Mapped[str] = mapped_column(String(20), nullable=False, default='1')
    key_id: Mapped[str] = mapped_column(String(128), nullable=False)
    manifest_valid: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=true())
    physical_expected: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())
    is_pinned: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())
    pin_reason: Mapped[str | None] = mapped_column(String(200), nullable=True)
    last_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    execution_mode: Mapped[ExecutionMode] = mapped_column(enum_type(ExecutionMode, 'artifact_execution_mode_enum'), nullable=False, default=ExecutionMode.SIMULATED)

    system: Mapped[System] = relationship(back_populates='artifacts')
    storage_location: Mapped[StorageLocation] = relationship(back_populates='artifacts')
    retention_policy: Mapped[BackupPolicy | None] = relationship(foreign_keys=[retention_policy_id])
    restore_requests: Mapped[list['RestoreRequest']] = relationship(back_populates='artifact')
    copies: Mapped[list['BackupCopy']] = relationship(back_populates='artifact')
    database_metadata: Mapped['DatabaseBackupMetadata | None'] = relationship(back_populates='artifact', uselist=False)


class BackupCopy(UUIDMixin, TimestampMixin, DemoMixin, Base):
    __tablename__ = 'backup_copies'
    __table_args__ = (
        UniqueConstraint('artifact_id', 'storage_location_id', name='uq_backup_copies_artifact_location'),
        UniqueConstraint('storage_location_id', 'storage_reference', name='uq_backup_copies_location_reference'),
        CheckConstraint('size_bytes >= 0', name='size_nonnegative'),
        CheckConstraint('attempts >= 0', name='attempts_nonnegative'),
        Index('ix_backup_copies_status', 'status'),
    )

    artifact_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('backup_artifacts.id', ondelete='RESTRICT'), nullable=False, index=True)
    storage_location_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('storage_locations.id', ondelete='RESTRICT'), nullable=False, index=True)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    storage_reference: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[CopyStatus] = mapped_column(enum_type(CopyStatus, 'copy_status_enum'), nullable=False, default=CopyStatus.PENDING)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default='0')
    last_error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    artifact: Mapped[BackupArtifact] = relationship(back_populates='copies')
    storage_location: Mapped[StorageLocation] = relationship(back_populates='copies')


class StorageCapacitySnapshot(UUIDMixin, Base):
    __tablename__ = 'storage_capacity_snapshots'
    __table_args__ = (
        Index('ix_storage_capacity_snapshots_observed_at', 'observed_at'),
    )

    storage_location_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('storage_locations.id', ondelete='RESTRICT'), nullable=False, index=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    total_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    available_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    used_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    backup_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    reserved_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    source: Mapped[CapacitySource] = mapped_column(enum_type(CapacitySource, 'capacity_source_enum'), nullable=False)
    simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    storage_location: Mapped[StorageLocation] = relationship(back_populates='capacity_snapshots')


class StorageReconciliationReport(UUIDMixin, DemoMixin, Base):
    __tablename__ = 'storage_reconciliation_reports'
    __table_args__ = (
        Index('ix_storage_reconciliation_reports_created_at', 'created_at'),
        Index('ix_storage_reconciliation_reports_status', 'status'),
    )

    storage_location_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey('storage_locations.id', ondelete='RESTRICT'), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    status: Mapped[ReconciliationStatus] = mapped_column(enum_type(ReconciliationStatus, 'reconciliation_status_enum'), nullable=False)
    summary: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    issues: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=true())


class RestoreRequest(UUIDMixin, TimestampMixin, DemoMixin, Base):
    __tablename__ = 'restore_requests'
    __table_args__ = (
        Index('ix_restore_requests_status', 'status'),
        Index('ix_restore_requests_requested_at', 'requested_at'),
    )

    backup_artifact_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('backup_artifacts.id', ondelete='RESTRICT'), nullable=False, index=True)
    authorized_destination: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[RestoreStatus] = mapped_column(enum_type(RestoreStatus, 'restore_status_enum'), nullable=False, default=RestoreStatus.REQUESTED)
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    verification_result: Mapped[RestoreVerification] = mapped_column(enum_type(RestoreVerification, 'restore_verification_enum'), nullable=False, default=RestoreVerification.PENDING)
    recovery_report_reference: Mapped[str | None] = mapped_column(String(255), nullable=True)
    result: Mapped[str | None] = mapped_column(String(500), nullable=True)
    failure_code: Mapped[str | None] = mapped_column(String(80), nullable=True)
    files_restored: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default='0')
    bytes_restored: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0, server_default='0')
    provenance: Mapped[str] = mapped_column(String(40), nullable=False, default='SIMULATED', server_default='SIMULATED')
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    execution_mode: Mapped[ExecutionMode] = mapped_column(enum_type(ExecutionMode, 'restore_execution_mode_enum'), nullable=False, default=ExecutionMode.SIMULATED)

    artifact: Mapped[BackupArtifact] = relationship(back_populates='restore_requests')
    database_recovery: Mapped['DatabaseRecoveryMetadata | None'] = relationship(back_populates='request', uselist=False)


class DatabaseBackupMetadata(UUIDMixin, TimestampMixin, DemoMixin, Base):
    __tablename__ = 'database_backup_metadata'
    __table_args__ = (
        UniqueConstraint('artifact_id', name='uq_database_backup_metadata_artifact'),
        CheckConstraint('tables >= 0', name='database_tables_nonnegative'),
        CheckConstraint('rows >= 0', name='database_rows_nonnegative'),
        CheckConstraint('dump_size_bytes >= 0', name='database_dump_size_nonnegative'),
    )

    artifact_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('backup_artifacts.id', ondelete='RESTRICT'), nullable=False, index=True)
    engine: Mapped[str] = mapped_column(String(40), nullable=False, default='MariaDB')
    engine_version: Mapped[str] = mapped_column(String(80), nullable=False)
    logical_database_name: Mapped[str] = mapped_column(String(64), nullable=False)
    export_format: Mapped[str] = mapped_column(String(80), nullable=False)
    consistency_method: Mapped[str] = mapped_column(String(80), nullable=False)
    source_instance_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    dump_size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    dump_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    dump_uncompressed_size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    dump_uncompressed_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    inventory_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    tables: Mapped[int] = mapped_column(Integer, nullable=False)
    rows: Mapped[int] = mapped_column(BigInteger, nullable=False)
    objects: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    manifest_reference: Mapped[str] = mapped_column(String(255), nullable=False)

    artifact: Mapped[BackupArtifact] = relationship(back_populates='database_metadata')


class DatabaseRecoveryMetadata(UUIDMixin, TimestampMixin, DemoMixin, Base):
    __tablename__ = 'database_recovery_metadata'
    __table_args__ = (
        UniqueConstraint('request_id', name='uq_database_recovery_metadata_request'),
        CheckConstraint('tables_restored >= 0', name='database_recovery_tables_nonnegative'),
        CheckConstraint('rows_restored >= 0', name='database_recovery_rows_nonnegative'),
    )

    request_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('restore_requests.id', ondelete='RESTRICT'), nullable=False, index=True)
    destination_database: Mapped[str] = mapped_column(String(64), nullable=False)
    destination_instance_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    engine_version: Mapped[str] = mapped_column(String(80), nullable=False)
    tables_restored: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rows_restored: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    inventory_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    functional_checks_passed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    import_completed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())
    partial_database_retained: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())
    report_reference: Mapped[str | None] = mapped_column(String(255), nullable=True)

    request: Mapped[RestoreRequest] = relationship(back_populates='database_recovery')


class Alert(UUIDMixin, TimestampMixin, DemoMixin, Base):
    __tablename__ = 'alerts'
    __table_args__ = (
        Index('ix_alerts_status', 'status'),
        Index('ix_alerts_severity', 'severity'),
    )

    system_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey('systems.id', ondelete='RESTRICT'), nullable=True, index=True)
    storage_location_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey('storage_locations.id', ondelete='RESTRICT'), nullable=True, index=True)
    severity: Mapped[AlertSeverity] = mapped_column(enum_type(AlertSeverity, 'alert_severity_enum'), nullable=False)
    status: Mapped[AlertStatus] = mapped_column(enum_type(AlertStatus, 'alert_status_enum'), nullable=False, default=AlertStatus.OPEN)
    category: Mapped[str] = mapped_column(String(80), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    system: Mapped[System | None] = relationship(back_populates='alerts')
    storage_location: Mapped[StorageLocation | None] = relationship(back_populates='alerts')


class User(UUIDMixin, TimestampMixin, DemoMixin, Base):
    __tablename__ = 'users'
    __table_args__ = (
        UniqueConstraint('username', name='uq_users_username'),
        UniqueConstraint('email', name='uq_users_email'),
        CheckConstraint('security_version >= 1', name='security_version_positive'),
        CheckConstraint('failed_login_count >= 0', name='failed_login_count_nonnegative'),
        Index('ix_users_status', 'status'),
    )

    name: Mapped[str] = mapped_column(String(160), nullable=False)
    username: Mapped[str] = mapped_column(String(64), nullable=False)
    email: Mapped[str | None] = mapped_column(String(254), nullable=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[UserStatus] = mapped_column(enum_type(UserStatus, 'user_status_enum'), nullable=False, default=UserStatus.ACTIVE)
    security_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    failed_login_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    password_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    must_change_password: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())


class Role(UUIDMixin, Base):
    __tablename__ = 'roles'
    __table_args__ = (
        UniqueConstraint('name', name='uq_roles_name'),
    )

    name: Mapped[str] = mapped_column(String(32), nullable=False)
    description: Mapped[str] = mapped_column(String(200), nullable=False)
    is_system: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=true())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now())


class Permission(UUIDMixin, Base):
    __tablename__ = 'permissions'
    __table_args__ = (
        UniqueConstraint('code', name='uq_permissions_code'),
    )

    code: Mapped[str] = mapped_column(String(80), nullable=False)
    description: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now())


class UserRole(Base):
    __tablename__ = 'user_roles'

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('users.id', ondelete='CASCADE'), primary_key=True)
    role_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('roles.id', ondelete='CASCADE'), primary_key=True)
    assigned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now())


class RolePermission(Base):
    __tablename__ = 'role_permissions'

    role_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('roles.id', ondelete='CASCADE'), primary_key=True)
    permission_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('permissions.id', ondelete='CASCADE'), primary_key=True)


class AuthSession(UUIDMixin, Base):
    __tablename__ = 'auth_sessions'
    __table_args__ = (
        UniqueConstraint('token_hash', name='uq_auth_sessions_token_hash'),
        CheckConstraint('security_version >= 1', name='security_version_positive'),
        Index('ix_auth_sessions_user_id', 'user_id'),
        Index('ix_auth_sessions_status', 'status'),
        Index('ix_auth_sessions_expires_at', 'expires_at'),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('users.id', ondelete='CASCADE'), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    csrf_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[SessionStatus] = mapped_column(enum_type(SessionStatus, 'session_status_enum'), nullable=False, default=SessionStatus.ACTIVE)
    security_version: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now())
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    idle_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoke_reason: Mapped[str | None] = mapped_column(String(120), nullable=True)


class AuthAttempt(UUIDMixin, Base):
    __tablename__ = 'auth_attempts'
    __table_args__ = (
        Index('ix_auth_attempts_username', 'username'),
        Index('ix_auth_attempts_attempted_at', 'attempted_at'),
    )

    user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey('users.id', ondelete='SET NULL'), nullable=True)
    username: Mapped[str] = mapped_column(String(64), nullable=False)
    succeeded: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())
    reason: Mapped[str | None] = mapped_column(String(80), nullable=True)
    attempted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now())
    request_id: Mapped[str | None] = mapped_column(String(64), nullable=True)


class ApprovalRequest(UUIDMixin, TimestampMixin, DemoMixin, Base):
    __tablename__ = 'approval_requests'
    __table_args__ = (
        CheckConstraint("length(reason) >= 5", name='reason_minimum'),
        Index('ix_approval_requests_status', 'status'),
        Index('ix_approval_requests_requester_id', 'requester_id'),
        Index('ix_approval_requests_expires_at', 'expires_at'),
    )

    requester_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('users.id', ondelete='RESTRICT'), nullable=False)
    approver_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey('users.id', ondelete='RESTRICT'), nullable=True)
    operation: Mapped[SensitiveOperation] = mapped_column(enum_type(SensitiveOperation, 'sensitive_operation_enum'), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(80), nullable=False)
    resource_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reason: Mapped[str] = mapped_column(String(300), nullable=False)
    status: Mapped[ApprovalStatus] = mapped_column(enum_type(ApprovalStatus, 'approval_status_enum'), nullable=False, default=ApprovalStatus.PENDING)
    decision: Mapped[ApprovalDecision | None] = mapped_column(enum_type(ApprovalDecision, 'approval_decision_enum'), nullable=True)
    decision_reason: Mapped[str | None] = mapped_column(String(300), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class AuditEvent(UUIDMixin, DemoMixin, Base):
    __tablename__ = 'audit_events'
    __table_args__ = (
        Index('ix_audit_events_occurred_at', 'occurred_at'),
        Index('ix_audit_events_action', 'action'),
        Index('ix_audit_events_outcome', 'outcome'),
        Index('ix_audit_events_actor_user_id', 'actor_user_id'),
    )

    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    actor: Mapped[str] = mapped_column(String(120), nullable=False)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey('users.id', ondelete='SET NULL'), nullable=True)
    action: Mapped[str] = mapped_column(String(120), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(80), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(64), nullable=False)
    outcome: Mapped[AuditOutcome] = mapped_column(enum_type(AuditOutcome, 'audit_outcome_enum'), nullable=False)
    details: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    reason: Mapped[str | None] = mapped_column(String(300), nullable=True)
    request_id: Mapped[str | None] = mapped_column(String(64), nullable=True)


class DemoSeed(Base):
    __tablename__ = 'demo_seeds'

    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    version: Mapped[str] = mapped_column(String(40), nullable=False)
    applied_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    details: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)


class BackupSchedule(UUIDMixin, TimestampMixin, DemoMixin, Base):
    __tablename__ = 'backup_schedules'
    __table_args__ = (
        UniqueConstraint('system_id', 'name', name='uq_backup_schedules_system_name'),
        CheckConstraint('priority >= 0 AND priority <= 100', name='priority_range'),
        CheckConstraint('max_attempts >= 1 AND max_attempts <= 10', name='max_attempts_range'),
        CheckConstraint('retry_backoff_seconds >= 0 AND retry_backoff_seconds <= 86400', name='retry_backoff_range'),
        CheckConstraint('catch_up_grace_minutes >= 0 AND catch_up_grace_minutes <= 10080', name='catch_up_grace_range'),
        CheckConstraint('interval_minutes IS NULL OR interval_minutes > 0', name='interval_positive'),
        Index('ix_backup_schedules_enabled', 'enabled'),
        Index('ix_backup_schedules_next_run_at', 'next_run_at'),
    )

    system_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('systems.id', ondelete='RESTRICT'), nullable=False, index=True)
    policy_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey('backup_policies.id', ondelete='RESTRICT'), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    kind: Mapped[ScheduleKind] = mapped_column(enum_type(ScheduleKind, 'schedule_kind_enum'), nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default='UTC')
    local_time: Mapped[str | None] = mapped_column(String(5), nullable=True)
    weekday: Mapped[int | None] = mapped_column(Integer, nullable=True)
    day_of_month: Mapped[int | None] = mapped_column(Integer, nullable=True)
    interval_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    task_type: Mapped[AutomationTaskType] = mapped_column(enum_type(AutomationTaskType, 'automation_task_type_enum'), nullable=False)
    execution_mode: Mapped[ExecutionMode] = mapped_column(
        enum_type(ExecutionMode, 'schedule_execution_mode_enum'),
        nullable=False,
        default=ExecutionMode.SIMULATED,
        server_default=ExecutionMode.SIMULATED.value,
    )
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=50)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    retry_backoff_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=60)
    catch_up_grace_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=60)

    system: Mapped[System] = relationship()
    policy: Mapped[BackupPolicy | None] = relationship()
    occurrences: Mapped[list['ScheduleOccurrence']] = relationship(back_populates='schedule')


class ScheduleOccurrence(UUIDMixin, TimestampMixin, DemoMixin, Base):
    __tablename__ = 'schedule_occurrences'
    __table_args__ = (
        UniqueConstraint('schedule_id', 'scheduled_for', name='uq_schedule_occurrences_schedule_scheduled_for'),
        UniqueConstraint('dedupe_key', name='uq_schedule_occurrences_dedupe_key'),
        CheckConstraint('attempt_count >= 0', name='attempt_count_nonnegative'),
        Index('ix_schedule_occurrences_status', 'status'),
        Index('ix_schedule_occurrences_scheduled_for', 'scheduled_for'),
    )

    schedule_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('backup_schedules.id', ondelete='RESTRICT'), nullable=False, index=True)
    scheduled_for: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[ScheduleOccurrenceStatus] = mapped_column(enum_type(ScheduleOccurrenceStatus, 'schedule_occurrence_status_enum'), nullable=False, default=ScheduleOccurrenceStatus.PENDING)
    dedupe_key: Mapped[str] = mapped_column(String(160), nullable=False)
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    recovered: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())
    failure_code: Mapped[str | None] = mapped_column(String(80), nullable=True)
    result: Mapped[str | None] = mapped_column(String(500), nullable=True)
    queued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    schedule: Mapped[BackupSchedule] = relationship(back_populates='occurrences')
    queue_job: Mapped['JobQueueItem | None'] = relationship(back_populates='occurrence', uselist=False)


class JobQueueItem(UUIDMixin, TimestampMixin, DemoMixin, Base):
    __tablename__ = 'job_queue_items'
    __table_args__ = (
        UniqueConstraint('idempotency_key', name='uq_job_queue_items_idempotency_key'),
        CheckConstraint('priority >= 0 AND priority <= 100', name='priority_range'),
        CheckConstraint('attempts >= 0', name='attempts_nonnegative'),
        CheckConstraint('max_attempts >= 1 AND max_attempts <= 10', name='max_attempts_range'),
        CheckConstraint('recovery_count >= 0', name='recovery_count_nonnegative'),
        Index('ix_job_queue_items_status', 'status'),
        Index('ix_job_queue_items_available_at', 'available_at'),
    )

    occurrence_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey('schedule_occurrences.id', ondelete='RESTRICT'), nullable=True, unique=True, index=True)
    system_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey('systems.id', ondelete='RESTRICT'), nullable=True, index=True)
    backup_job_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey('backup_jobs.id', ondelete='RESTRICT'), nullable=True, index=True)
    task_type: Mapped[AutomationTaskType] = mapped_column(enum_type(AutomationTaskType, 'queue_task_type_enum'), nullable=False)
    status: Mapped[QueueJobStatus] = mapped_column(enum_type(QueueJobStatus, 'queue_job_status_enum'), nullable=False, default=QueueJobStatus.QUEUED)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=50)
    idempotency_key: Mapped[str] = mapped_column(String(160), nullable=False)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    retry_base_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=60, server_default='60')
    retry_cap_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=3600, server_default='3600')
    lease_token: Mapped[str | None] = mapped_column(String(64), nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    recovery_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error_code: Mapped[str | None] = mapped_column(String(80), nullable=True)
    last_error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    result: Mapped[str | None] = mapped_column(String(500), nullable=True)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=true())
    real_operations_blocked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=true())
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    occurrence: Mapped[ScheduleOccurrence | None] = relationship(back_populates='queue_job')
    system: Mapped[System | None] = relationship()
    backup_job: Mapped[BackupJob | None] = relationship()


class ComponentHealthSnapshot(UUIDMixin, Base):
    __tablename__ = 'component_health_snapshots'
    __table_args__ = (
        Index('ix_component_health_snapshots_component', 'component'),
        Index('ix_component_health_snapshots_checked_at', 'checked_at'),
    )

    component: Mapped[ComponentKind] = mapped_column(enum_type(ComponentKind, 'component_kind_enum'), nullable=False)
    status: Mapped[ComponentHealth] = mapped_column(enum_type(ComponentHealth, 'component_health_enum'), nullable=False)
    source: Mapped[str] = mapped_column(String(80), nullable=False)
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=true())
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    details: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)


class Notification(UUIDMixin, TimestampMixin, DemoMixin, Base):
    __tablename__ = 'notifications'
    __table_args__ = (
        Index('ix_notifications_status', 'status'),
        Index('ix_notifications_created_at', 'created_at'),
    )

    alert_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey('alerts.id', ondelete='RESTRICT'), nullable=True, index=True)
    severity: Mapped[AlertSeverity] = mapped_column(enum_type(AlertSeverity, 'notification_severity_enum'), nullable=False)
    status: Mapped[NotificationStatus] = mapped_column(enum_type(NotificationStatus, 'notification_status_enum'), nullable=False, default=NotificationStatus.UNREAD)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    channel: Mapped[str] = mapped_column(String(40), nullable=False, default='IN_APP')
    delivery_status: Mapped[str] = mapped_column(String(40), nullable=False, default='STORED_LOCAL')
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    alert: Mapped[Alert | None] = relationship()
