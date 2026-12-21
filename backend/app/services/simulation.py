"""Deterministic, local-only simulations of the job and restore pipelines."""
from backend.app.adapters.factory import build_adapters
from backend.app.core.errors import (
    APIError,
    conflict,
    not_found,
    real_operations_disabled,
)
from backend.app.core.state_machine import (
    JOB_TRANSITIONS,
    LOCAL_LAB_JOB_TRANSITIONS,
    RESTORE_TRANSITIONS,
    allowed_targets,
    can_transition,
)
from backend.app.core.time import utcnow
from backend.app.models.entities import Alert, BackupArtifact, BackupJob, RestoreRequest
from backend.app.models.enums import (
    AlertSeverity,
    AlertStatus,
    AuthenticityStatus,
    EncryptionStatus,
    ExecutionMode,
    JobStatus,
    RestoreStatus,
    RestoreVerification,
    SimulationScenario,
    StorageStatus,
    VerificationStatus,
)
from backend.app.repositories.admin import primary_storage
from backend.app.services import audit
from backend.app.services.common import commit
from backend.app.services.restorations import artifact_is_recoverable

JOB_TERMINAL = {JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED}
RESTORE_TERMINAL = {RestoreStatus.COMPLETED, RestoreStatus.FAILED, RestoreStatus.REJECTED, RestoreStatus.CANCELLED}


def transition_job(session, job, target):
    if target == job.status:
        return job
    transitions = LOCAL_LAB_JOB_TRANSITIONS if job.execution_mode == ExecutionMode.LOCAL_LAB else JOB_TRANSITIONS
    if not can_transition(transitions, job.status, target):
        raise APIError(
            409,
            'invalid_job_transition',
            f'Cannot transition job from {job.status.value} to {target.value}',
            {'allowed': allowed_targets(transitions, job.status)},
        )
    if target == JobStatus.COMPLETED:
        artifact = session.get(BackupArtifact, job.backup_artifact_id) if job.backup_artifact_id else None
        if artifact is None or artifact.system_id != job.system_id:
            raise APIError(409, 'artifact_not_linked', 'A job cannot complete without a linked artifact from the same system')
        encrypted = artifact.encryption_status == EncryptionStatus.ENCRYPTED
        local_lab_unencrypted = (
            job.execution_mode == ExecutionMode.LOCAL_LAB
            and artifact.execution_mode == ExecutionMode.LOCAL_LAB
            and artifact.encryption_status == EncryptionStatus.NOT_ENCRYPTED
        )
        if not (
            (encrypted or local_lab_unencrypted)
            and artifact.authenticity_status == AuthenticityStatus.VERIFIED
            and artifact.verification_status == VerificationStatus.VERIFIED
        ):
            raise APIError(409, 'artifact_not_verified', 'The linked artifact has not passed encryption, authenticity and verification checks')
    job.status = target
    now = utcnow()
    if target == JobStatus.RUNNING and job.started_at is None:
        job.started_at = now
    if target in JOB_TERMINAL:
        job.finished_at = now
    session.flush()
    return job


def transition_restore(session, request, target):
    if target == request.status:
        return request
    if not can_transition(RESTORE_TRANSITIONS, request.status, target):
        raise APIError(
            409,
            'invalid_restore_transition',
            f'Cannot transition restore request from {request.status.value} to {target.value}',
            {'allowed': allowed_targets(RESTORE_TRANSITIONS, request.status)},
        )
    if target == RestoreStatus.COMPLETED:
        artifact = session.get(BackupArtifact, request.backup_artifact_id)
        if artifact is None or not artifact_is_recoverable(artifact):
            raise APIError(409, 'artifact_not_recoverable', 'A restore cannot complete without a verified artifact')
        request.verification_result = RestoreVerification.VERIFIED
    request.status = target
    if target == RestoreStatus.COMPLETED:
        request.completed_at = utcnow()
    session.flush()
    return request


class SimulationService:
    def __init__(self, session, settings):
        self.session = session
        self.settings = settings

    def _require_simulation(self, execution_mode):
        if not self.settings.allow_simulations:
            raise APIError(403, 'simulations_disabled', 'Simulations are disabled by configuration')
        if execution_mode != ExecutionMode.SIMULATED:
            raise real_operations_disabled()

    def _alert(self, system_id, severity, category, title, message, is_demo):
        alert = Alert(
            system_id=system_id,
            severity=severity,
            status=AlertStatus.OPEN,
            category=category,
            title=title,
            message=message,
            is_demo=is_demo,
        )
        self.session.add(alert)
        self.session.flush()
        return alert

    def simulate_job(self, job_id, scenario, artifact_size_bytes, principal, request_id=None):
        job = self.session.get(BackupJob, job_id)
        if job is None:
            raise not_found('backup job')
        self._require_simulation(job.execution_mode)
        if job.status in JOB_TERMINAL:
            raise conflict('job_finished', 'The job is already in a terminal state')
        if job.status not in {JobStatus.REQUESTED, JobStatus.QUEUED, JobStatus.BLOCKED}:
            raise conflict('job_in_progress', 'The job is already in an active pipeline state')
        if job.status == JobStatus.BLOCKED and scenario is not SimulationScenario.BLOCKED:
            transition_job(self.session, job, JobStatus.QUEUED)
        if job.status == JobStatus.REQUESTED and scenario is not SimulationScenario.BLOCKED:
            transition_job(self.session, job, JobStatus.QUEUED)
        if scenario is SimulationScenario.BLOCKED:
            transition_job(self.session, job, JobStatus.BLOCKED)
            job.result = 'simulated_blocked'
            self._alert(job.system_id, AlertSeverity.HIGH, 'simulation', 'Simulated job blocked', 'The simulated job was blocked before execution.', job.is_demo)
            artifact = None
        else:
            job.attempts += 1
            transition_job(self.session, job, JobStatus.RUNNING)
            bundle = build_adapters(ExecutionMode.SIMULATED)
            if scenario is SimulationScenario.FAILURE:
                job.result = 'simulated_failure'
                transition_job(self.session, job, JobStatus.FAILED)
                self._alert(job.system_id, AlertSeverity.MEDIUM, 'simulation', 'Simulated backup failure', 'The simulated backup failed deterministically.', job.is_demo)
                artifact = None
            elif scenario is SimulationScenario.INCOMPLETE:
                transition_job(self.session, job, JobStatus.ENCRYPTING)
                transition_job(self.session, job, JobStatus.TRANSFERRING)
                job.result = 'simulated_incomplete_transfer'
                transition_job(self.session, job, JobStatus.BLOCKED)
                self._alert(job.system_id, AlertSeverity.HIGH, 'simulation', 'Simulated incomplete transfer', 'The simulated transfer stopped before verification.', job.is_demo)
                artifact = None
            else:
                transition_job(self.session, job, JobStatus.ENCRYPTING)
                location = primary_storage(self.session)
                if location is None or location.status not in {StorageStatus.ACTIVE, StorageStatus.AVAILABLE, StorageStatus.LOW_SPACE}:
                    job.result = 'simulated_storage_unavailable'
                    transition_job(self.session, job, JobStatus.BLOCKED)
                    self._alert(job.system_id, AlertSeverity.HIGH, 'storage', 'Simulated storage unavailable', 'No active primary storage location is configured.', job.is_demo)
                    artifact = None
                else:
                    plan = bundle.backup.plan(job.system_id, job.id, artifact_size_bytes)
                    transition_job(self.session, job, JobStatus.TRANSFERRING)
                    transfer = bundle.transfer.transfer(job.system_id, job.id, artifact_size_bytes)
                    transition_job(self.session, job, JobStatus.VERIFYING)
                    verification = bundle.verification.verify(job.system_id, job.id, plan.sha256)
                    artifact = BackupArtifact(
                        system_id=job.system_id,
                        storage_location_id=location.id,
                        size_bytes=plan.size_bytes,
                        sha256=plan.sha256,
                        encryption_status=EncryptionStatus.ENCRYPTED if verification.encrypted else EncryptionStatus.FAILED,
                        authenticity_status=AuthenticityStatus.VERIFIED if verification.authentic else AuthenticityStatus.FAILED,
                        verification_status=VerificationStatus.VERIFIED if verification.verified else VerificationStatus.FAILED,
                        storage_reference=plan.storage_reference,
                        manifest_version=plan.manifest_version,
                        key_id=plan.key_id,
                        execution_mode=ExecutionMode.SIMULATED,
                        is_demo=job.is_demo,
                    )
                    self.session.add(artifact)
                    self.session.flush()
                    job.backup_artifact_id = artifact.id
                    job.result = 'simulated_success' if transfer.ok and verification.ok else 'simulated_verification_failure'
                    transition_job(self.session, job, JobStatus.COMPLETED if artifact_is_recoverable(artifact) else JobStatus.FAILED)
        audit.record(
            self.session, principal, 'job.simulate', 'backup_job', job.id,
            request_id=request_id,
            details={
                'scenario': scenario.value,
                'status': job.status.value,
                'mode': job.execution_mode.value,
                'provenance': 'simulated',
                'artifact_id': str(job.backup_artifact_id) if job.backup_artifact_id else None,
            },
            is_demo=job.is_demo,
        )
        commit(self.session)
        self.session.refresh(job)
        artifact = self.session.get(BackupArtifact, job.backup_artifact_id) if job.backup_artifact_id else None
        return {
            'job': job,
            'artifact': artifact,
            'mode': ExecutionMode.SIMULATED,
            'simulated': True,
            'provenance': 'simulated',
            'scenario': scenario,
        }

    def simulate_restore(self, request_id, scenario, principal, request_audit_id=None):
        request = self.session.get(RestoreRequest, request_id)
        if request is None:
            raise not_found('restore request')
        self._require_simulation(request.execution_mode)
        if request.status in RESTORE_TERMINAL:
            raise conflict('restore_finished', 'The restore request is already in a terminal state')
        artifact = request.artifact
        recoverable = artifact is not None and artifact_is_recoverable(artifact)
        if not recoverable:
            if request.status != RestoreStatus.BLOCKED:
                transition_restore(self.session, request, RestoreStatus.BLOCKED)
            request.verification_result = RestoreVerification.BLOCKED
            request.result = 'artifact_not_verified'
        elif scenario is SimulationScenario.BLOCKED:
            transition_restore(self.session, request, RestoreStatus.BLOCKED)
            request.verification_result = RestoreVerification.VERIFIED
            request.result = 'simulated_restore_blocked'
        else:
            if request.status == RestoreStatus.BLOCKED:
                transition_restore(self.session, request, RestoreStatus.VALIDATING)
            if request.status == RestoreStatus.REQUESTED:
                transition_restore(self.session, request, RestoreStatus.VALIDATING)
            if request.status == RestoreStatus.VALIDATING:
                request.verification_result = RestoreVerification.VERIFIED
                transition_restore(self.session, request, RestoreStatus.READY)
            if request.status == RestoreStatus.READY:
                transition_restore(self.session, request, RestoreStatus.RUNNING)
            if scenario is SimulationScenario.FAILURE or scenario is SimulationScenario.INCOMPLETE:
                request.result = 'simulated_restore_failure'
                transition_restore(self.session, request, RestoreStatus.FAILED)
            else:
                bundle = build_adapters(ExecutionMode.SIMULATED)
                plan = bundle.restore.restore(artifact.id, request.authorized_destination)
                request.recovery_report_reference = plan.report_reference
                request.result = 'simulated_restore_success' if plan.ok else 'simulated_restore_failure'
                transition_restore(self.session, request, RestoreStatus.COMPLETED if plan.ok else RestoreStatus.FAILED)
        audit.record(
            self.session, principal, 'restore.simulate', 'restore_request', request.id,
            request_id=request_audit_id,
            details={
                'scenario': scenario.value,
                'status': request.status.value,
                'mode': request.execution_mode.value,
                'provenance': 'simulated',
                'report': request.recovery_report_reference,
            },
            is_demo=request.is_demo,
        )
        commit(self.session)
        self.session.refresh(request)
        return {
            'request': request,
            'mode': ExecutionMode.SIMULATED,
            'simulated': True,
            'provenance': 'simulated',
            'scenario': scenario,
        }
