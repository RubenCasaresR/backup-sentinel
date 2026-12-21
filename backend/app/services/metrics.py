"""Small aggregate metrics derived only from persisted administrative records."""
from backend.app.models.entities import (
    Alert,
    BackupArtifact,
    BackupJob,
    BackupSchedule,
    JobQueueItem,
    Notification,
    System,
)
from backend.app.models.enums import (
    AlertStatus,
    JobStatus,
    NotificationStatus,
    SystemStatus,
    VerificationStatus,
)
from backend.app.repositories.admin import count_by
from backend.app.schemas.monitoring import PlatformMetrics

PENDING = (
    JobStatus.REQUESTED,
    JobStatus.QUEUED,
    JobStatus.RUNNING,
    JobStatus.ENCRYPTING,
    JobStatus.TRANSFERRING,
    JobStatus.VERIFYING,
)


class MetricsService:
    def __init__(self, session):
        self.session = session

    def snapshot(self):
        return PlatformMetrics(
            systems_total=count_by(self.session, System),
            systems_active=count_by(self.session, System, System.status == SystemStatus.ACTIVE),
            jobs_total=count_by(self.session, BackupJob),
            jobs_completed=count_by(self.session, BackupJob, BackupJob.status == JobStatus.COMPLETED),
            jobs_failed=count_by(self.session, BackupJob, BackupJob.status == JobStatus.FAILED),
            jobs_pending=count_by(self.session, BackupJob, BackupJob.status.in_(PENDING)),
            artifacts_total=count_by(self.session, BackupArtifact),
            artifacts_verified=count_by(
                self.session, BackupArtifact, BackupArtifact.verification_status == VerificationStatus.VERIFIED,
            ),
            alerts_open=count_by(self.session, Alert, Alert.status == AlertStatus.OPEN),
            notifications_unread=count_by(
                self.session, Notification, Notification.status == NotificationStatus.UNREAD,
            ),
            queue_total=count_by(self.session, JobQueueItem),
            schedules_enabled=count_by(self.session, BackupSchedule, BackupSchedule.enabled.is_(True)),
            simulated=True,
        )
