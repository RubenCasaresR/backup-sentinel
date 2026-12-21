"""Automation, schedule, queue and execution contracts."""
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, field_validator, model_validator

from backend.app.models.enums import (
    AutomationTaskType,
    ExecutionMode,
    QueueJobStatus,
    ScheduleKind,
    ScheduleOccurrenceStatus,
)
from backend.app.schemas.common import CreateModel, ReadModel
from backend.app.security import validation

LOCAL_TIME_PATTERN = r'^([01]\d|2[0-3]):[0-5]\d$'


def validate_schedule_definition(kind, timezone, local_time, weekday, day_of_month, interval_minutes):
    try:
        ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, ValueError) as error:
        raise ValueError('timezone must be a valid IANA timezone') from error
    if kind is ScheduleKind.MANUAL:
        return
    if kind is ScheduleKind.INTERVAL:
        if interval_minutes is None or not 1 <= interval_minutes <= 525600:
            raise ValueError('interval_minutes must be between 1 and 525600 for interval schedules')
        return
    if local_time is None:
        raise ValueError('local_time is required for daily, weekly and monthly schedules')
    if kind is ScheduleKind.WEEKLY and (weekday is None or not 0 <= weekday <= 6):
        raise ValueError('weekday must be between 0 and 6 for weekly schedules')
    if kind is ScheduleKind.MONTHLY and (day_of_month is None or not 1 <= day_of_month <= 31):
        raise ValueError('day_of_month must be between 1 and 31 for monthly schedules')


class ScheduleCreate(CreateModel):
    system_id: uuid.UUID
    policy_id: uuid.UUID | None = None
    name: str = Field(min_length=1, max_length=160)
    kind: ScheduleKind
    timezone: str = Field(default='UTC', min_length=1, max_length=64)
    local_time: str | None = Field(default=None, pattern=LOCAL_TIME_PATTERN)
    weekday: int | None = Field(default=None, ge=0, le=6)
    day_of_month: int | None = Field(default=None, ge=1, le=31)
    interval_minutes: int | None = Field(default=None, ge=1, le=525600)
    task_type: AutomationTaskType = AutomationTaskType.BACKUP_FULL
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
            self.kind, self.timezone, self.local_time, self.weekday, self.day_of_month, self.interval_minutes,
        )
        return self


class ScheduleUpdate(CreateModel):
    policy_id: uuid.UUID | None = None
    name: str | None = Field(default=None, min_length=1, max_length=160)
    kind: ScheduleKind | None = None
    timezone: str | None = Field(default=None, min_length=1, max_length=64)
    local_time: str | None = Field(default=None, pattern=LOCAL_TIME_PATTERN)
    weekday: int | None = Field(default=None, ge=0, le=6)
    day_of_month: int | None = Field(default=None, ge=1, le=31)
    interval_minutes: int | None = Field(default=None, ge=1, le=525600)
    task_type: AutomationTaskType | None = None
    priority: int | None = Field(default=None, ge=0, le=100)
    enabled: bool | None = None
    max_attempts: int | None = Field(default=None, ge=1, le=10)
    retry_backoff_seconds: int | None = Field(default=None, ge=0, le=86400)
    catch_up_grace_minutes: int | None = Field(default=None, ge=0, le=10080)

    @field_validator('name')
    @classmethod
    def _name(cls, value):
        return validation.safe_name(value, 'name', 160) if value is not None else value

    @field_validator('timezone')
    @classmethod
    def _timezone(cls, value):
        if value is None:
            return value
        value = value.strip()
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as error:
            raise ValueError('timezone must be a valid IANA timezone') from error
        return value


class ScheduleRead(ReadModel):
    id: uuid.UUID
    system_id: uuid.UUID
    policy_id: uuid.UUID | None
    name: str
    kind: ScheduleKind
    timezone: str
    local_time: str | None
    weekday: int | None
    day_of_month: int | None
    interval_minutes: int | None
    task_type: AutomationTaskType
    execution_mode: ExecutionMode
    priority: int
    enabled: bool
    next_run_at: datetime | None
    last_run_at: datetime | None
    max_attempts: int
    retry_backoff_seconds: int
    catch_up_grace_minutes: int
    created_at: datetime
    updated_at: datetime
    is_demo: bool


class SchedulePreviewRequest(CreateModel):
    kind: ScheduleKind
    timezone: str = Field(default='UTC', min_length=1, max_length=64)
    local_time: str | None = Field(default=None, pattern=LOCAL_TIME_PATTERN)
    weekday: int | None = Field(default=None, ge=0, le=6)
    day_of_month: int | None = Field(default=None, ge=1, le=31)
    interval_minutes: int | None = Field(default=None, ge=1, le=525600)
    count: int = Field(default=5, ge=1, le=10)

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
            self.kind, self.timezone, self.local_time, self.weekday, self.day_of_month, self.interval_minutes,
        )
        return self


class SchedulePreviewResponse(ReadModel):
    timezone: str
    generated_at: datetime
    runs: list[datetime]
    simulated: bool
    notes: list[str]


class ScheduleOccurrenceRead(ReadModel):
    id: uuid.UUID
    schedule_id: uuid.UUID
    scheduled_for: datetime
    status: ScheduleOccurrenceStatus
    dedupe_key: str
    attempt_count: int
    recovered: bool
    failure_code: str | None
    result: str | None
    queued_at: datetime | None
    started_at: datetime | None
    finished_at: datetime | None
    created_at: datetime
    updated_at: datetime
    is_demo: bool


class QueueJobRead(ReadModel):
    id: uuid.UUID
    occurrence_id: uuid.UUID | None
    system_id: uuid.UUID | None
    backup_job_id: uuid.UUID | None
    task_type: AutomationTaskType
    status: QueueJobStatus
    priority: int
    idempotency_key: str
    available_at: datetime
    attempts: int
    max_attempts: int
    retry_base_seconds: int
    retry_cap_seconds: int
    lease_token: str | None
    lease_expires_at: datetime | None
    heartbeat_at: datetime | None
    recovery_count: int
    last_error_code: str | None
    last_error: str | None
    result: str | None
    payload: dict
    is_simulated: bool
    real_operations_blocked: bool
    started_at: datetime | None
    finished_at: datetime | None
    created_at: datetime
    updated_at: datetime
    is_demo: bool


class AutomationHistoryItem(ReadModel):
    occurrence_id: uuid.UUID
    schedule_id: uuid.UUID
    schedule_name: str
    system_id: uuid.UUID
    task_type: AutomationTaskType
    scheduled_for: datetime
    occurrence_status: ScheduleOccurrenceStatus
    queue_status: QueueJobStatus | None
    result: str | None
    attempt_count: int
    recovered: bool
    created_at: datetime


class AutomationSummary(ReadModel):
    generated_at: datetime
    mode: str
    simulated: bool
    schedules_total: int
    schedules_enabled: int
    schedules_due: int
    schedules_manual: int
    queue_queued: int
    queue_running: int
    queue_failed: int
    queue_dead_letter: int
    occurrences_completed: int
    occurrences_failed: int
    occurrences_missed: int
    occurrences_recovered: int
    notifications_unread: int
    next_run_at: datetime | None
    last_run_at: datetime | None
    notes: list[str]


class AutomationRunResponse(ReadModel):
    generated_at: datetime
    mode: str
    simulated: bool
    due_schedules: int
    enqueued: int
    missed: int
    recovered: int
    recovery_exhausted: int
    processed: int
    queue_status: QueueJobStatus | None
    result: str | None
    notes: list[str]
