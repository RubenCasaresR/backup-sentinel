"""Restore request contracts. A request is not an executed restore."""
import uuid
from datetime import datetime

from pydantic import Field, field_validator

from backend.app.models.enums import (
    ExecutionMode,
    RestoreStatus,
    RestoreVerification,
    SimulationScenario,
)
from backend.app.schemas.common import CreateModel, ReadModel
from backend.app.security import validation


class RestoreRequestCreate(CreateModel):
    backup_artifact_id: uuid.UUID
    authorized_destination: str = Field(min_length=1, max_length=255)
    execution_mode: ExecutionMode = ExecutionMode.SIMULATED

    @field_validator('authorized_destination')
    @classmethod
    def _destination(cls, value):
        return validation.authorized_restore_destination(value)


class RestoreRequestRead(ReadModel):
    id: uuid.UUID
    backup_artifact_id: uuid.UUID
    authorized_destination: str
    status: RestoreStatus
    requested_at: datetime
    started_at: datetime | None = None
    verification_result: RestoreVerification
    recovery_report_reference: str | None
    result: str | None
    failure_code: str | None = None
    files_restored: int = 0
    bytes_restored: int = 0
    provenance: str = 'SIMULATED'
    completed_at: datetime | None
    execution_mode: ExecutionMode
    created_at: datetime
    updated_at: datetime
    is_demo: bool


class RestoreSimulationRequest(CreateModel):
    scenario: SimulationScenario


class RestoreSimulationResponse(ReadModel):
    request: RestoreRequestRead
    mode: ExecutionMode
    simulated: bool
    provenance: str
    scenario: SimulationScenario
