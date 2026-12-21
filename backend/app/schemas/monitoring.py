"""Monitoring, health, RPO, notification and metrics contracts."""
import uuid
from datetime import datetime

from backend.app.models.enums import (
    AlertSeverity,
    ComponentHealth,
    ComponentKind,
    NotificationStatus,
    RPOStatus,
)
from backend.app.schemas.common import ReadModel


class ComponentHealthRead(ReadModel):
    id: uuid.UUID | None
    component: ComponentKind
    status: ComponentHealth
    source: str
    reason: str
    latency_ms: int | None
    simulated: bool
    checked_at: datetime | None
    details: dict


class MonitoringComponentsResponse(ReadModel):
    generated_at: datetime
    mode: str
    simulated: bool
    items: list[ComponentHealthRead]
    counts: dict[str, int]
    notes: list[str]


class RPOSystemRead(ReadModel):
    system_id: uuid.UUID
    system_name: str
    criticality: str
    last_received_at: datetime | None
    last_verified_at: datetime | None
    age_hours: float | None
    status: RPOStatus
    simulated: bool
    reason: str


class RPOReport(ReadModel):
    generated_at: datetime
    mode: str
    simulated: bool
    threshold_hours: int
    overall_status: RPOStatus
    systems_total: int
    healthy: int
    at_risk: int
    breached: int
    no_backup: int
    unknown: int
    items: list[RPOSystemRead]
    notes: list[str]


class PlatformMetrics(ReadModel):
    systems_total: int
    systems_active: int
    jobs_total: int
    jobs_completed: int
    jobs_failed: int
    jobs_pending: int
    artifacts_total: int
    artifacts_verified: int
    alerts_open: int
    notifications_unread: int
    queue_total: int
    schedules_enabled: int
    simulated: bool


class MonitoringSummary(ReadModel):
    generated_at: datetime
    mode: str
    simulated: bool
    component_counts: dict[str, int]
    overall_component_status: ComponentHealth
    components: list[ComponentHealthRead]
    rpo: RPOReport
    metrics: PlatformMetrics
    notes: list[str]


class HealthCheckResponse(ReadModel):
    generated_at: datetime
    mode: str
    simulated: bool
    checked: int
    alerts_created: int
    notifications_created: int
    items: list[ComponentHealthRead]
    notes: list[str]


class NotificationRead(ReadModel):
    id: uuid.UUID
    alert_id: uuid.UUID | None
    severity: AlertSeverity
    status: NotificationStatus
    title: str
    message: str
    channel: str
    delivery_status: str
    read_at: datetime | None
    created_at: datetime
    updated_at: datetime
    is_demo: bool
