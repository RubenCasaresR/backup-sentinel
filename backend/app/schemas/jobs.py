"""Backup job and simulation contracts."""
import uuid
from datetime import datetime

from pydantic import Field

from backend.app.models.enums import (
    ExecutionMode,
    JobStatus,
    JobType,
    SimulationScenario,
)
from backend.app.schemas.backups import BackupArtifactRead
from backend.app.schemas.common import CreateModel, ReadModel


class BackupJobCreate(CreateModel):
    system_id: uuid.UUID
    policy_id: uuid.UUID | None = None
    job_type: JobType = JobType.FULL
    priority: int = Field(default=50, ge=0, le=100)
    execution_mode: ExecutionMode = ExecutionMode.SIMULATED


class BackupJobRead(ReadModel):
    id: uuid.UUID
    system_id: uuid.UUID
    policy_id: uuid.UUID | None
    backup_artifact_id: uuid.UUID | None
    job_type: JobType
    requested_at: datetime
    status: JobStatus
    priority: int
    attempts: int
    started_at: datetime | None
    finished_at: datetime | None
    result: str | None
    execution_mode: ExecutionMode
    created_at: datetime
    updated_at: datetime
    is_demo: bool


class JobSimulationRequest(CreateModel):
    scenario: SimulationScenario
    artifact_size_bytes: int = Field(default=1024 * 1024, ge=1, le=1024 * 1024 * 1024)


class JobSimulationResponse(ReadModel):
    job: BackupJobRead
    artifact: BackupArtifactRead | None
    mode: ExecutionMode
    simulated: bool
    provenance: str
    scenario: SimulationScenario
