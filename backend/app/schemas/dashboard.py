"""Dashboard contracts. Every summary declares that data is simulated in Phase 3."""
import uuid
from datetime import date, datetime

from backend.app.models.enums import AuditOutcome, ExecutionMode, JobStatus, JobType
from backend.app.schemas.common import ReadModel


class RecentExecution(ReadModel):
    id: uuid.UUID
    system_id: uuid.UUID
    system_name: str
    job_type: JobType
    status: JobStatus
    requested_at: datetime
    finished_at: datetime | None
    execution_mode: ExecutionMode
    is_demo: bool


class ActivityItem(ReadModel):
    id: uuid.UUID
    occurred_at: datetime
    actor: str
    action: str
    entity_type: str
    entity_id: str
    outcome: AuditOutcome
    is_demo: bool


class BackupTrend(ReadModel):
    day: date
    completed_jobs: int
    artifacts_created: int


class SystemWithoutRecentBackup(ReadModel):
    id: uuid.UUID
    name: str
    last_verified_backup_at: datetime | None


class StorageSummary(ReadModel):
    used_bytes: int
    verified_bytes: int
    configured_capacity_bytes: int | None
    available_bytes: int | None
    capacity_verified: bool
    simulated: bool
    note: str


class DashboardSummary(ReadModel):
    generated_at: datetime
    mode: str
    simulated: bool
    systems_total: int
    systems_active: int
    systems_without_recent_backup_count: int
    systems_without_recent_backup: list[SystemWithoutRecentBackup]
    pending_jobs: int
    failed_jobs: int
    verified_backups: int
    pending_verification: int
    open_alerts: int
    storage: StorageSummary
    recent_executions: list[RecentExecution]
    activity: list[ActivityItem]
    trends: list[BackupTrend]
    platform_status: str
    demo_records: dict
    real_records: dict
    notes: list[str]
