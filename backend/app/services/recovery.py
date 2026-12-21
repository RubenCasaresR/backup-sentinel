"""Administrative recovery for expired leases and delayed schedules."""

from sqlalchemy import select

from backend.app.core.time import as_utc, utcnow
from backend.app.models.entities import BackupJob, JobQueueItem
from backend.app.models.enums import (
    AuditOutcome,
    ExecutionMode,
    JobStatus,
    QueueJobStatus,
    ScheduleOccurrenceStatus,
)
from backend.app.security.auth import Principal
from backend.app.services import audit
from backend.app.services.common import commit
from backend.app.services.queue import JobQueueService
from backend.app.services.scheduler import SchedulerService
from backend.app.services.simulation import transition_job

RECOVERY_PRINCIPAL = Principal('automation-recovery', ())


class JobRecoveryService:
    def __init__(self, session, settings):
        self.session = session
        self.settings = settings
        self.queue = JobQueueService(session, settings)

    def recover_expired(self, now=None, max_jobs=10):
        now = as_utc(now) or utcnow()
        items = list(
            self.session.scalars(
                select(JobQueueItem)
                .where(
                    JobQueueItem.status == QueueJobStatus.RUNNING,
                    JobQueueItem.lease_expires_at.is_not(None),
                    JobQueueItem.lease_expires_at < now,
                )
                .order_by(JobQueueItem.lease_expires_at.asc())
                .limit(max_jobs)
            ).all()
        )
        recovered = 0
        exhausted = 0
        for item in items:
            job = self.session.get(BackupJob, item.backup_job_id) if item.backup_job_id else None
            local_lab = job is not None and job.execution_mode is ExecutionMode.LOCAL_LAB
            pilot = item.payload.get('execution_mode') == ExecutionMode.PILOT.value
            if item.attempts >= item.max_attempts or item.recovery_count >= self.settings.automation_max_recoveries:
                item.status = QueueJobStatus.DEAD_LETTER
                item.last_error_code = 'recovery_limit_exceeded'
                item.last_error = 'The task exceeded the recovery or attempt limit'
                item.lease_token = None
                item.lease_expires_at = None
                item.finished_at = now
                if item.occurrence is not None:
                    item.occurrence.status = ScheduleOccurrenceStatus.FAILED
                    item.occurrence.failure_code = 'recovery_limit_exceeded'
                    item.occurrence.result = item.last_error
                    item.occurrence.finished_at = now
                if local_lab and job.status not in {JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED}:
                    if job.status is not JobStatus.BLOCKED:
                        transition_job(self.session, job, JobStatus.BLOCKED)
                    transition_job(self.session, job, JobStatus.FAILED)
                    job.result = 'recovery_limit_exceeded'
                exhausted += 1
            else:
                self.queue.expire_lease(item, now)
                item.recovery_count += 1
                item.last_error_code = 'lease_expired'
                item.last_error = 'The worker lease expired before the task completed'
                if local_lab and job.status not in {JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED}:
                    if job.status is not JobStatus.BLOCKED:
                        transition_job(self.session, job, JobStatus.BLOCKED)
                    transition_job(self.session, job, JobStatus.QUEUED)
                    job.result = 'recovery_requeued'
                recovered += 1
            audit.record(
                self.session, RECOVERY_PRINCIPAL, 'automation.recover', 'job_queue_item', item.id,
                outcome=AuditOutcome.SUCCESS if item.status == QueueJobStatus.QUEUED else AuditOutcome.FAILURE,
                details={
                    'recovery_count': item.recovery_count,
                    'attempts': item.attempts,
                    'status': item.status.value,
                    'mode': ExecutionMode.PILOT.value if pilot else ('LOCAL_LAB' if local_lab else 'SIMULATED'),
                    'backup_job_id': str(item.backup_job_id) if item.backup_job_id else None,
                },
                is_demo=item.is_demo,
            )
        commit(self.session)
        return {'recovered': recovered, 'exhausted': exhausted, 'checked': len(items)}

    def recover_due_schedules(self, now=None):
        now = as_utc(now) or utcnow()
        return SchedulerService(self.session, self.settings).run_due(now)
