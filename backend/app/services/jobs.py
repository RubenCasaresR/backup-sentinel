"""Backup job service. Creating a job never starts a real operation."""
from backend.app.core.errors import conflict, not_found, real_operations_disabled
from backend.app.models.entities import BackupJob, BackupPolicy, System
from backend.app.models.enums import ExecutionMode, JobStatus, SystemStatus
from backend.app.repositories.admin import BackupJobRepository
from backend.app.schemas.jobs import BackupJobCreate
from backend.app.services import audit
from backend.app.services.common import commit, page


class BackupJobService:
    def __init__(self, session):
        self.session = session
        self.repository = BackupJobRepository(session)

    def list(self, params, system_id=None, status=None, job_type=None):
        items, total = self.repository.list(params, system_id, status, job_type)
        return page(items, total, params)

    def get(self, job_id):
        job = self.repository.get(job_id)
        if job is None:
            raise not_found('backup job')
        return job

    def create(self, payload: BackupJobCreate, principal, request_id=None):
        if payload.execution_mode != ExecutionMode.SIMULATED:
            raise real_operations_disabled()
        system = self.session.get(System, payload.system_id)
        if system is None:
            raise not_found('system')
        if system.status != SystemStatus.ACTIVE:
            raise conflict('system_not_active', 'The system must be active to request a job')
        if payload.policy_id is not None:
            policy = self.session.get(BackupPolicy, payload.policy_id)
            if policy is None:
                raise not_found('backup policy')
            if policy.system_id != payload.system_id:
                raise conflict('policy_system_mismatch', 'The policy does not belong to the selected system')
            if not policy.enabled:
                raise conflict('policy_disabled', 'The policy is disabled')
        job = BackupJob(
            system_id=payload.system_id,
            policy_id=payload.policy_id,
            job_type=payload.job_type,
            priority=payload.priority,
            status=JobStatus.REQUESTED,
            attempts=0,
            execution_mode=ExecutionMode.SIMULATED,
            is_demo=False,
        )
        self.session.add(job)
        self.session.flush()
        audit.record(
            self.session, principal, 'job.create', 'backup_job', job.id,
            request_id=request_id,
            details={'system_id': str(job.system_id), 'job_type': job.job_type.value, 'status': job.status.value, 'mode': job.execution_mode.value},
        )
        commit(self.session)
        self.session.refresh(job)
        return job
