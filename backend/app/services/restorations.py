"""Restore request service. A request is metadata, not an executed restore."""
from backend.app.core.errors import not_found, real_operations_disabled
from backend.app.models.entities import BackupArtifact, RestoreRequest
from backend.app.models.enums import (
    AuthenticityStatus,
    CatalogStatus,
    EncryptionStatus,
    ExecutionMode,
    RestoreStatus,
    RestoreVerification,
    VerificationStatus,
)
from backend.app.repositories.admin import RestoreRequestRepository
from backend.app.schemas.restorations import RestoreRequestCreate
from backend.app.services import audit
from backend.app.services.common import commit, page


def artifact_is_recoverable(artifact):
    return (
        artifact.execution_mode in {ExecutionMode.SIMULATED, ExecutionMode.REAL}
        and artifact.encryption_status == EncryptionStatus.ENCRYPTED
        and artifact.authenticity_status == AuthenticityStatus.VERIFIED
        and artifact.verification_status == VerificationStatus.VERIFIED
        and artifact.catalog_status not in {CatalogStatus.INVALID, CatalogStatus.MISSING}
    )


class RestoreService:
    def __init__(self, session):
        self.session = session
        self.repository = RestoreRequestRepository(session)

    def list(self, params, status=None, artifact_id=None):
        items, total = self.repository.list(params, status, artifact_id)
        return page(items, total, params)

    def get(self, request_id):
        request = self.repository.get(request_id)
        if request is None:
            raise not_found('restore request')
        return request

    def create(self, payload: RestoreRequestCreate, principal, request_id=None):
        if payload.execution_mode != ExecutionMode.SIMULATED:
            raise real_operations_disabled()
        artifact = self.session.get(BackupArtifact, payload.backup_artifact_id)
        if artifact is None:
            raise not_found('backup artifact')
        recoverable = artifact_is_recoverable(artifact)
        request = RestoreRequest(
            backup_artifact_id=artifact.id,
            authorized_destination=payload.authorized_destination,
            status=RestoreStatus.REQUESTED if recoverable else RestoreStatus.BLOCKED,
            verification_result=RestoreVerification.VERIFIED if recoverable else RestoreVerification.BLOCKED,
            result=None if recoverable else 'artifact_not_verified',
            execution_mode=ExecutionMode.SIMULATED,
            is_demo=False,
        )
        self.session.add(request)
        self.session.flush()
        audit.record(
            self.session, principal, 'restore.request', 'restore_request', request.id,
            request_id=request_id,
            details={'artifact_id': str(artifact.id), 'status': request.status.value, 'verification': request.verification_result.value, 'mode': request.execution_mode.value},
        )
        commit(self.session)
        self.session.refresh(request)
        return request
