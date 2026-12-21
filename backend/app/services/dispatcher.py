"""Simulation-only dispatcher and single-slot worker."""
from backend.app.core.errors import APIError
from backend.app.models.entities import BackupJob, BackupPolicy, System
from backend.app.models.enums import (
    AuditOutcome,
    AutomationTaskType,
    ExecutionMode,
    JobStatus,
    JobType,
    QueueJobStatus,
    SimulationScenario,
    SystemStatus,
)
from backend.app.security.auth import Principal
from backend.app.services import audit
from backend.app.services.common import commit
from backend.app.services.queue import JobQueueService
from backend.app.services.simulation import SimulationService

TASK_TO_JOB = {
    AutomationTaskType.BACKUP_FULL: JobType.FULL,
    AutomationTaskType.BACKUP_FILES: JobType.FILES,
    AutomationTaskType.BACKUP_DATABASE: JobType.DATABASE,
}
AUTOMATION_PRINCIPAL = Principal('automation', ())


class DispatchError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


class JobDispatcher:
    def __init__(self, session, settings, *, local_lab_executor=None):
        self.session = session
        self.settings = settings
        self.local_lab_executor = local_lab_executor

    def dispatch(self, item):
        mode = item.payload.get('execution_mode')
        if mode == ExecutionMode.REAL.value:
            raise DispatchError('real_operations_disabled', 'REAL automation is not allowed')
        if mode == ExecutionMode.LOCAL_LAB.value:
            if item.is_simulated:
                raise DispatchError('invalid_lab_item', 'A LOCAL_LAB queue item cannot be simulated')
            if not item.real_operations_blocked:
                raise DispatchError('real_operations_not_blocked', 'LOCAL_LAB must keep REAL operations blocked')
            if item.task_type not in {AutomationTaskType.BACKUP_FILES, AutomationTaskType.BACKUP_DATABASE}:
                raise DispatchError('local_lab_task_unsupported', 'LOCAL_LAB only supports files and database backups')
            if item.backup_job_id is None or item.system_id is None:
                raise DispatchError('job_missing', 'The LOCAL_LAB queue item has no linked job and system')
            if self.local_lab_executor is None:
                raise DispatchError('local_lab_unavailable', 'The LOCAL_LAB executor is not available')
            return self.local_lab_executor(item)
        if mode == ExecutionMode.PILOT.value:
            if item.is_simulated:
                raise DispatchError('invalid_pilot_item', 'A PILOT queue item cannot be simulated')
            if not item.real_operations_blocked:
                raise DispatchError('real_operations_not_blocked', 'PILOT must keep REAL operations blocked')
            if item.task_type not in {AutomationTaskType.DOWNLOAD_BACKUP, AutomationTaskType.VERIFY_BACKUP}:
                raise DispatchError('pilot_task_unsupported', 'PILOT only supports local synchronization and verification')
            return self._neubox_pilot(item)
        if mode not in {None, ExecutionMode.SIMULATED.value} or not item.is_simulated:
            raise DispatchError('real_operations_disabled', 'Only simulated automation is allowed')
        if item.task_type in TASK_TO_JOB:
            return self._backup(item)
        supported = {
            AutomationTaskType.DETECT_CHANGES,
            AutomationTaskType.DOWNLOAD_BACKUP,
            AutomationTaskType.VERIFY_BACKUP,
            AutomationTaskType.RECONCILE_STORAGE,
            AutomationTaskType.CAPACITY_CHECK,
            AutomationTaskType.RETENTION_SIMULATION,
            AutomationTaskType.COPY_TO_SECONDARY,
            AutomationTaskType.AGENT_CHECK,
        }
        if item.task_type not in supported:
            raise DispatchError('invalid_task', 'The automation task type is not supported')
        return f'simulated_{item.task_type.value.lower()}_completed'

    def _neubox_pilot(self, item):
        from backend.app.services.neubox import NeuboxIntegrationService

        service = NeuboxIntegrationService(self.session, self.settings)
        request_id = f'neubox-dispatch:{item.id}'[:64]
        if item.task_type is AutomationTaskType.DOWNLOAD_BACKUP:
            result = service.sync(AUTOMATION_PRINCIPAL, request_id=request_id)
            if result.status != 'OK':
                codes = ','.join(sorted({issue.error_code for issue in result.issues if issue.error_code}))[:120]
                raise DispatchError('neubox_sync_failed', f'NEUBOX synchronization failed: {codes or "unknown_error"}')
            return f'neubox_sync_completed:registered={result.registered_count}:reused={result.reused_count}:failed={result.failed_count}'
        result = service.verify_all(AUTOMATION_PRINCIPAL, request_id=request_id)
        if result['status'] != 'OK':
            codes = ','.join(sorted({issue['error_code'] for issue in result['issues'] if issue.get('error_code')}))[:120]
            raise DispatchError('neubox_verification_failed', f'NEUBOX verification failed: {codes or "unknown_error"}')
        return f"neubox_verify_completed:verified={result['verified_count']}"

    def _backup(self, item):
        if item.system_id is None:
            raise DispatchError('invalid_task', 'A backup task requires a system')
        system = self.session.get(System, item.system_id)
        if system is None or system.status != SystemStatus.ACTIVE:
            raise DispatchError('system_not_active', 'The system must exist and be active')
        policy_id = item.payload.get('policy_id')
        policy = self.session.get(BackupPolicy, policy_id) if policy_id else None
        if policy_id and (policy is None or policy.system_id != system.id):
            raise DispatchError('invalid_configuration', 'The policy does not belong to the system')
        if policy is not None and not policy.enabled:
            raise DispatchError('invalid_configuration', 'The policy is disabled')
        job = BackupJob(
            system_id=system.id,
            policy_id=policy.id if policy else None,
            job_type=TASK_TO_JOB[item.task_type],
            priority=item.priority,
            status=JobStatus.QUEUED,
            attempts=0,
            execution_mode=ExecutionMode.SIMULATED,
            is_demo=item.is_demo,
        )
        self.session.add(job)
        self.session.flush()
        item.backup_job_id = job.id
        size_bytes = int(item.payload.get('artifact_size_bytes', 1024 * 1024))
        size_bytes = max(1, min(size_bytes, 1024 * 1024 * 1024))
        response = SimulationService(self.session, self.settings).simulate_job(
            job.id,
            SimulationScenario.SUCCESS,
            size_bytes,
            AUTOMATION_PRINCIPAL,
        )
        if response['job'].status is not JobStatus.COMPLETED:
            raise DispatchError(response['job'].result or 'backup_not_completed', 'The simulated backup did not complete')
        return f'simulated_backup_completed:{job.id}'


class AutomationWorker:
    def __init__(self, session, settings, *, local_lab_executor=None):
        self.session = session
        self.settings = settings
        self.queue = JobQueueService(session, settings)
        self.dispatcher = JobDispatcher(session, settings, local_lab_executor=local_lab_executor)

    @staticmethod
    def _mode(item):
        return item.payload.get('execution_mode') or ExecutionMode.SIMULATED.value

    def _failure(self, item, token, code, message, now):
        self.session.refresh(item)
        if item.status == QueueJobStatus.RUNNING and item.lease_token == token:
            self.queue.fail(item.id, token, code, message, now)
        audit.record(
            self.session, AUTOMATION_PRINCIPAL, 'automation.dispatch', 'job_queue_item', item.id,
            outcome=AuditOutcome.FAILURE,
            details={'task_type': item.task_type.value, 'error_code': code, 'mode': self._mode(item)},
            is_demo=item.is_demo,
        )
        commit(self.session)
        return item

    def process_one(self, now=None):
        item = self.queue.claim_next(now)
        if item is None:
            return None
        token = item.lease_token
        self.queue.heartbeat(item.id, token, now)
        commit(self.session)
        try:
            result = self.dispatcher.dispatch(item)
        except DispatchError as error:
            return self._failure(item, token, error.code, error.message, now)
        except APIError as error:
            return self._failure(item, token, error.code, error.message, now)
        except Exception:  # noqa: BLE001 - any unexpected failure must release the lease
            return self._failure(item, token, 'dispatch_error', 'The task failed unexpectedly', now)
        self.session.refresh(item)
        if item.status == QueueJobStatus.RUNNING and item.lease_token == token:
            self.queue.complete(item.id, token, result, now)
        audit.record(
            self.session, AUTOMATION_PRINCIPAL, 'automation.dispatch', 'job_queue_item', item.id,
            details={'task_type': item.task_type.value, 'status': item.status.value, 'mode': self._mode(item)},
            is_demo=item.is_demo,
        )
        commit(self.session)
        return item
