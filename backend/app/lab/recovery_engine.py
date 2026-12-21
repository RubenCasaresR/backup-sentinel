"""Phase 9.1: physical file recovery from copied encrypted LOCAL_LAB evidence."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import func, select

import backend.app.models  # noqa: F401 - registers every model on Base.metadata
from backend.app.core.state_machine import RESTORE_TRANSITIONS, can_transition
from backend.app.core.time import as_utc, utcnow
from backend.app.lab.archive import (
    FileRecord,
    _manifest_directories,
    _manifest_records,
    read_manifest,
)
from backend.app.lab.phase83_workspace import Phase83LabWorkspace
from backend.app.lab.recovery_workspace import (
    Phase91RecoveryWorkspace,
    workspace_for_cli,
)
from backend.app.lab.secure import (
    _bootstrap_records,
    _copy_regular,
    _open_workspace_database,
    _refresh_storage,
    decrypt_and_verify,
    verify_secure_bundle,
)
from backend.app.lab.workspace import LabError
from backend.app.models.entities import (
    BackupArtifact,
    RestoreRequest,
)
from backend.app.models.enums import (
    AuditOutcome,
    AuthenticityStatus,
    CatalogStatus,
    EncryptionStatus,
    ExecutionMode,
    JobType,
    RecoveryStatus,
    RestoreStatus,
    RestoreVerification,
    VerificationStatus,
)
from backend.app.security import validation
from backend.app.security.auth import Principal
from backend.app.services import audit
from backend.app.services.simulation import transition_restore

PHASE = '9.1'
SOURCE_AGENT_VERSION = '8.3'
BUNDLE_FILES = (
    'payload.age',
    'publication.json',
    'publication.sig',
    'transfer.json',
    'transfer.sig',
    'secure-manifest.json',
    'secure-manifest.sig',
)
KEY_FILES = {
    'trusted-signing-public.pem': ('trust', 16 * 1024),
    'identity.agekey': ('receiver', 16 * 1024),
}
TERMINAL = {
    RestoreStatus.COMPLETED,
    RestoreStatus.FAILED,
    RestoreStatus.BLOCKED,
    RestoreStatus.CANCELLED,
    RestoreStatus.REJECTED,
}
INTERRUPTED = {
    RestoreStatus.REQUESTED,
    RestoreStatus.VALIDATING,
    RestoreStatus.READY,
    RestoreStatus.RUNNING,
}
PRINCIPAL = Principal('phase91-cli')


class _SourcePhase83Workspace(Phase83LabWorkspace):
    """Read-only trust view: verification must never chmod or create origin paths."""

    def ensure_layout(self):
        if self.root.is_symlink() or not self.root.is_dir():
            raise LabError('source_workspace_missing', 'The Phase 8.3 source workspace is missing or unsafe')
        return self


@contextmanager
def _session(workspace):
    engine, factory = _open_workspace_database(workspace)
    try:
        with factory() as session:
            yield session
    finally:
        engine.dispose()


def _iso(value):
    if value is None:
        return None
    return as_utc(value).isoformat()


def _checkpoint(workspace, request_id, status, *, stage, **details):
    payload = {
        'schema_version': 1,
        'phase': PHASE,
        'request_id': str(request_id),
        'status': status,
        'stage': stage,
        'updated_at': utcnow().isoformat(),
        **details,
    }
    workspace.write_json(workspace.checkpoints / f'{request_id}.json', payload)
    return payload


def _read_json(path, default=None):
    try:
        value = json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return default
    return value if isinstance(value, dict) else default


def _source_workspace(root):
    configured = root or str(Phase83LabWorkspace.from_environment().root)
    validated = Phase83LabWorkspace.from_environment(configured)
    return _SourcePhase83Workspace(validated.root)


def _find_source_bundle(source, artifact_id=None):
    repository = source.repository
    if repository.is_symlink() or not repository.is_dir():
        raise LabError('source_repository_missing', 'The source evidence repository is missing or unsafe')
    candidates = []
    for directory, dirnames, filenames in os.walk(repository, topdown=True, followlinks=False):
        dirnames[:] = sorted(name for name in dirnames if not (Path(directory) / name).is_symlink())
        current = Path(directory)
        if artifact_id is not None and current.name != artifact_id:
            continue
        names = set(filenames)
        if {'payload.age', 'secure-manifest.json', 'secure-manifest.sig'}.issubset(names):
            candidates.append(current)
    if not candidates:
        raise LabError('source_artifact_missing', 'No eligible encrypted source artifact was found')
    selected = max(candidates, key=lambda path: (path.stat().st_mtime_ns, path.as_posix()))
    if artifact_id is not None:
        try:
            uuid.UUID(artifact_id)
        except ValueError as error:
            raise LabError('invalid_artifact_id', 'The artifact identifier must be a UUID') from error
        if selected.name != artifact_id:
            raise LabError('source_artifact_missing', 'The requested encrypted source artifact was not found')
    return selected


def _install_key(source, destination, *, max_bytes):
    if destination.exists() or destination.is_symlink():
        if destination.is_symlink() or not destination.is_file():
            raise LabError('key_material_conflict', 'The recovery key path is missing or unsafe')
        if hashlib.sha256(source.read_bytes()).digest() != hashlib.sha256(destination.read_bytes()).digest():
            raise LabError('key_material_conflict', 'The recovery key material conflicts with the prepared laboratory')
        os.chmod(destination, 0o600)
        return False
    _copy_regular(source, destination, max_bytes=max_bytes)
    return True


def _install_keys(workspace, source, public_key, identity):
    workspace.ensure_layout()
    copied = {}
    for label, source_path, destination, maximum in (
        ('signing_public', public_key, workspace.trust / 'trusted-signing-public.pem', KEY_FILES['trusted-signing-public.pem'][1]),
        ('receiver_identity', identity, workspace.receiver_keys / 'identity.agekey', KEY_FILES['identity.agekey'][1]),
    ):
        if source_path.is_symlink() or not source_path.is_file():
            raise LabError('key_material_missing', f'The source {label} key material is missing or unsafe')
        copied[label] = _install_key(source_path, destination, max_bytes=maximum)
    trust_path = workspace.keys / 'recovery-trust.json'
    trust = _read_json(trust_path)
    current = {
        'schema_version': 1,
        'phase': PHASE,
        'source_agent_version': SOURCE_AGENT_VERSION,
        'signing_public_sha256': hashlib.sha256((workspace.trust / 'trusted-signing-public.pem').read_bytes()).hexdigest(),
        'receiver_identity_sha256': hashlib.sha256((workspace.receiver_keys / 'identity.agekey').read_bytes()).hexdigest(),
        'origin_private_signing_key_copied': False,
        'origin_ftps_credentials_copied': False,
    }
    if trust is not None and trust != current:
        raise LabError('key_material_conflict', 'The recovery trust metadata conflicts with the prepared laboratory')
    if trust is None:
        workspace.write_json(trust_path, current)
    return current, copied


def _copy_source_bundle(workspace, source_bundle, artifact_id):
    destination = workspace.repository / artifact_id
    if destination.exists() or destination.is_symlink():
        if destination.is_symlink() or not destination.is_dir():
            raise LabError('artifact_destination_unsafe', 'The recovery artifact path is missing or unsafe')
        return False
    stage = workspace.staging / f'prepare-{artifact_id}-{uuid.uuid4().hex[:8]}'
    stage.mkdir(mode=0o700, parents=False, exist_ok=False)
    try:
        for name in BUNDLE_FILES:
            source_path = source_bundle / name
            if source_path.is_symlink() or not source_path.is_file():
                raise LabError('source_bundle_incomplete', f'A source bundle entry is missing or unsafe: {name}')
            _copy_regular(source_path, stage / name, max_bytes=16 * 1024 * 1024)
        workspace.publish_directory(stage, destination)
    except Exception:
        if stage.exists() and not stage.is_symlink():
            shutil.rmtree(stage, ignore_errors=True)
        raise
    return True


def _local_bundle(workspace, artifact_id):
    bundle = workspace.repository / artifact_id
    if bundle.is_symlink() or not bundle.is_dir():
        raise LabError('local_bundle_missing', 'The copied encrypted artifact is missing from the recovery repository')
    actual = {path.name for path in bundle.iterdir()}
    if actual != set(BUNDLE_FILES):
        raise LabError('local_bundle_incomplete', 'The copied encrypted artifact has unexpected or missing entries')
    for name in BUNDLE_FILES:
        path = bundle / name
        if path.is_symlink() or not path.is_file():
            raise LabError('local_bundle_incomplete', f'A copied artifact entry is missing or unsafe: {name}')
    return bundle


def _verify_local_bundle(workspace, artifact_id, expected_sha256=None):
    bundle = _local_bundle(workspace, artifact_id)
    verification = verify_secure_bundle(
        workspace,
        bundle,
        bundle / 'secure-manifest.json',
        bundle / 'secure-manifest.sig',
        expected_backup_id=artifact_id,
    )
    manifest = verification.manifest
    if expected_sha256 is not None and manifest['artifact']['sha256'] != expected_sha256:
        raise LabError('artifact_expected_checksum_mismatch', 'The artifact does not match the independently supplied checksum')
    return bundle, verification


def _artifact_summary(artifact):
    return {
        'id': str(artifact.id),
        'size_bytes': artifact.size_bytes,
        'sha256': artifact.sha256,
        'encryption_status': artifact.encryption_status.value,
        'authenticity_status': artifact.authenticity_status.value,
        'verification_status': artifact.verification_status.value,
        'catalog_status': artifact.catalog_status.value,
        'recovery_status': artifact.recovery_status.value,
        'execution_mode': artifact.execution_mode.value,
        'storage_reference': artifact.storage_reference,
    }


def prepare_recovery_lab(
    workspace: Phase91RecoveryWorkspace | None = None,
    *,
    source_root=None,
    artifact_id=None,
    expected_sha256=None,
    authorized=False,
):
    workspace = workspace or workspace_for_cli()
    workspace.ensure_layout()
    workspace.ensure_authorized(authorized)
    if artifact_id is not None:
        try:
            uuid.UUID(artifact_id)
        except ValueError as error:
            raise LabError('invalid_artifact_id', 'The artifact identifier must be a UUID') from error
    with workspace.exclusive_run():
        local_bundle = workspace.repository / artifact_id if artifact_id is not None else None
        source_bundle = None
        source_manifest = None
        if local_bundle is None or not local_bundle.is_dir():
            source = _source_workspace(source_root)
            source_bundle = _find_source_bundle(source, artifact_id)
            source_verification = verify_secure_bundle(
                source,
                source_bundle,
                source_bundle / 'secure-manifest.json',
                source_bundle / 'secure-manifest.sig',
                expected_backup_id=source_bundle.name,
            )
            source_manifest = source_verification.manifest
            artifact_id = source_manifest['backup_id']
            if expected_sha256 is not None and source_manifest['artifact']['sha256'] != expected_sha256:
                raise LabError('artifact_expected_checksum_mismatch', 'The source artifact does not match the supplied checksum')
            workspace.check_capacity(source_manifest['artifact']['size_bytes'])
            _install_keys(
                workspace,
                source,
                source.trust / 'trusted-signing-public.pem',
                source.receiver_keys / 'identity.agekey',
            )
            copied = _copy_source_bundle(workspace, source_bundle, artifact_id)
        else:
            artifact_id = local_bundle.name
            copied = False
        _bundle, verification = _verify_local_bundle(workspace, artifact_id, expected_sha256=expected_sha256)
        manifest = source_manifest or verification.manifest
        if manifest['agent_version'] != SOURCE_AGENT_VERSION:
            raise LabError('source_agent_unsupported', 'The copied artifact was not produced by the supported Phase 8.3 agent')
        if artifact_id != manifest['backup_id']:
            raise LabError('artifact_identity_mismatch', 'The copied artifact directory does not match its signed identity')
        with _session(workspace) as session:
            account, system, location = _bootstrap_records(session, workspace)
            system.authorized_directories = []
            system.description = workspace.system_description
            artifact = session.get(BackupArtifact, uuid.UUID(artifact_id))
            if artifact is None:
                artifact = BackupArtifact(
                    id=uuid.UUID(artifact_id),
                    system_id=system.id,
                    hosting_account_id=account.id,
                    storage_location_id=location.id,
                    backup_type=JobType.FILES,
                    agent_identity=f"{manifest['agent_id']}/{manifest['agent_version']}",
                    size_bytes=manifest['artifact']['size_bytes'],
                    sha256=manifest['artifact']['sha256'],
                    encryption_status=EncryptionStatus.ENCRYPTED,
                    authenticity_status=AuthenticityStatus.VERIFIED,
                    verification_status=VerificationStatus.VERIFIED,
                    catalog_status=CatalogStatus.VERIFIED,
                    recovery_status=RecoveryStatus.NOT_REQUESTED,
                    storage_reference=f'{artifact_id}/payload.age',
                    manifest_version=manifest['agent_version'],
                    key_id=manifest['encryption']['key_id'],
                    manifest_valid=True,
                    physical_expected=True,
                    last_verified_at=utcnow(),
                    execution_mode=ExecutionMode.LOCAL_LAB,
                    is_demo=False,
                )
                session.add(artifact)
                session.flush()
            elif (
                str(artifact.id) != artifact_id
                or artifact.sha256 != manifest['artifact']['sha256']
                or artifact.size_bytes != manifest['artifact']['size_bytes']
                or artifact.storage_location_id != location.id
            ):
                raise LabError('artifact_registration_conflict', 'The recovery artifact conflicts with its existing catalog record')
            _refresh_storage(session, workspace, location)
            session.commit()
            session.refresh(artifact)
            result = {
                'status': 'PREPARED',
                'phase': PHASE,
                'root': str(workspace.root),
                'database': str(workspace.database_path),
                'artifact': _artifact_summary(artifact),
                'copied': copied,
                'source_root_used_for_prepare': source_bundle is not None,
                'source_agent_version': SOURCE_AGENT_VERSION,
                'private_origin_key_present': False,
                'ftps_server_configured': False,
                'hold_active': workspace.hold_active(),
                'execution_mode': ExecutionMode.LOCAL_LAB.value,
                'limits': {
                    'max_restored_bytes': workspace.limits.max_source_bytes,
                    'max_files': workspace.limits.max_files,
                    'max_lab_bytes': workspace.limits.max_lab_bytes,
                    'timeout_seconds': workspace.limits.timeout_seconds,
                },
            }
        return result


def list_artifacts(workspace: Phase91RecoveryWorkspace | None = None):
    workspace = workspace or workspace_for_cli()
    workspace.ensure_layout()
    if not workspace.database_path.is_file():
        return {'status': 'OK', 'phase': PHASE, 'artifacts': [], 'count': 0}
    with _session(workspace) as session:
        items = session.scalars(select(BackupArtifact).order_by(BackupArtifact.created_at.desc())).all()
        artifacts = []
        for artifact in items:
            eligible = (
                artifact.execution_mode is ExecutionMode.LOCAL_LAB
                and artifact.encryption_status is EncryptionStatus.ENCRYPTED
                and artifact.authenticity_status is AuthenticityStatus.VERIFIED
                and artifact.verification_status is VerificationStatus.VERIFIED
                and artifact.catalog_status not in {CatalogStatus.INVALID, CatalogStatus.MISSING}
            )
            artifacts.append({**_artifact_summary(artifact), 'eligible_for_local_recovery': eligible})
    return {'status': 'OK', 'phase': PHASE, 'artifacts': artifacts, 'count': len(artifacts)}


def _artifact_eligible(artifact):
    return (
        artifact.execution_mode is ExecutionMode.LOCAL_LAB
        and artifact.encryption_status is EncryptionStatus.ENCRYPTED
        and artifact.authenticity_status is AuthenticityStatus.VERIFIED
        and artifact.verification_status is VerificationStatus.VERIFIED
        and artifact.catalog_status not in {CatalogStatus.INVALID, CatalogStatus.MISSING}
    )


def _refresh_artifact_recovery(session, artifact):
    statuses = set(
        session.scalars(
            select(RestoreRequest.status).where(RestoreRequest.backup_artifact_id == artifact.id)
        ).all()
    )
    if RestoreStatus.COMPLETED in statuses:
        artifact.recovery_status = RecoveryStatus.COMPLETED
        artifact.catalog_status = CatalogStatus.RESTORED
    elif statuses & {RestoreStatus.REQUESTED, RestoreStatus.VALIDATING, RestoreStatus.READY, RestoreStatus.RUNNING}:
        artifact.recovery_status = RecoveryStatus.REQUESTED
    elif RestoreStatus.FAILED in statuses:
        artifact.recovery_status = RecoveryStatus.FAILED
    elif RestoreStatus.BLOCKED in statuses:
        artifact.recovery_status = RecoveryStatus.BLOCKED
    else:
        artifact.recovery_status = RecoveryStatus.NOT_REQUESTED


def _request_summary(request):
    return {
        'id': str(request.id),
        'artifact_id': str(request.backup_artifact_id),
        'destination': request.authorized_destination,
        'status': request.status.value,
        'verification': request.verification_result.value,
        'execution_mode': request.execution_mode.value,
        'provenance': request.provenance,
        'requested_at': _iso(request.requested_at),
        'started_at': _iso(request.started_at),
        'completed_at': _iso(request.completed_at),
        'files_restored': request.files_restored,
        'bytes_restored': request.bytes_restored,
        'report': request.recovery_report_reference,
        'result': request.result,
        'failure_code': request.failure_code,
    }


def _validated_destination(value):
    try:
        validated = validation.authorized_restore_destination(value)
    except ValueError as error:
        raise LabError('invalid_recovery_destination', 'The recovery destination must stay under restore/') from error
    if validated.count('/') != 1:
        raise LabError('invalid_recovery_destination', 'The recovery destination must be one direct child of restore/')
    return validated


def create_recovery_request(
    workspace: Phase91RecoveryWorkspace | None = None,
    *,
    artifact_id,
    destination=None,
    authorized=False,
):
    workspace = workspace or workspace_for_cli()
    workspace.ensure_layout()
    workspace.ensure_authorized(authorized)
    try:
        artifact_uuid = uuid.UUID(artifact_id)
    except ValueError as error:
        raise LabError('invalid_artifact_id', 'The artifact identifier must be a UUID') from error
    destination = _validated_destination(destination or f'restore/{uuid.uuid4()}')
    final_path = workspace.restored / destination
    if final_path.exists() or final_path.is_symlink():
        raise LabError('destination_exists', 'The authorized recovery destination already exists; choose a new destination')
    with workspace.exclusive_run():  # noqa: SIM117
        with _session(workspace) as session:
            artifact = session.get(BackupArtifact, artifact_uuid)
            if artifact is None:
                raise LabError('artifact_not_found', 'The recovery artifact is not registered in the Phase 9.1 catalog')
            if not _artifact_eligible(artifact):
                raise LabError('artifact_not_recoverable', 'The artifact is not an eligible LOCAL_LAB encrypted artifact')
            existing = session.scalar(
                select(RestoreRequest).where(
                    RestoreRequest.backup_artifact_id == artifact.id,
                    RestoreRequest.authorized_destination == destination,
                ).order_by(RestoreRequest.requested_at.desc()).limit(1)
            )
            if existing is not None:
                if existing.status is RestoreStatus.COMPLETED:
                    return {**_request_summary(existing), 'reused': True, 'executed': False}
                if existing.status is RestoreStatus.FAILED:
                    raise LabError('destination_requires_new_request', 'A failed destination cannot be reused; choose a new destination')
                return {**_request_summary(existing), 'reused': True, 'executed': False}
            if session.scalar(
                select(RestoreRequest.id).where(RestoreRequest.authorized_destination == destination).limit(1)
            ) is not None:
                raise LabError('destination_already_requested', 'The destination is already assigned to a recovery request')
            request = RestoreRequest(
                backup_artifact_id=artifact.id,
                authorized_destination=destination,
                status=RestoreStatus.REQUESTED,
                requested_at=utcnow(),
                verification_result=RestoreVerification.PENDING,
                result=None,
                failure_code=None,
                files_restored=0,
                bytes_restored=0,
                provenance=ExecutionMode.LOCAL_LAB.value,
                execution_mode=ExecutionMode.LOCAL_LAB,
                is_demo=False,
            )
            session.add(request)
            session.flush()
            _refresh_artifact_recovery(session, artifact)
            audit.record(
                session,
                PRINCIPAL,
                'recovery.requested',
                'restore_request',
                request.id,
                request_id=str(request.id),
                details={
                    'phase': PHASE,
                    'artifact_id': str(artifact.id),
                    'destination': destination,
                    'mode': ExecutionMode.LOCAL_LAB.value,
                    'hold_active': workspace.hold_active(),
                },
            )
            session.commit()
            session.refresh(request)
            return {**_request_summary(request), 'reused': False, 'executed': False}


def _verify_tree(workspace, root, records, directories, *, started=None):
    started = time.monotonic() if started is None else started
    root = Path(root)
    if root.is_symlink() or not root.is_dir():
        raise LabError('recovery_tree_missing', 'The recovered tree is missing or unsafe')
    expected_files = {record.path: record for record in records}
    expected_directories = set(directories)
    seen_files = set()
    seen_directories = set()
    total = 0
    inventory = []
    for directory, dirnames, filenames in os.walk(root, topdown=True, followlinks=False):
        workspace._check_deadline(started)
        current = Path(directory)
        for name in sorted(dirnames):
            path = current / name
            info = path.lstat()
            relative = path.relative_to(root).as_posix()
            if stat.S_ISLNK(info.st_mode):
                raise LabError('recovery_symlink_rejected', f'A symbolic link appeared in recovery: {relative}')
            if not stat.S_ISDIR(info.st_mode):
                raise LabError('recovery_special_entry_rejected', f'A non-directory appeared in recovery: {relative}')
            if relative not in expected_directories or relative in seen_directories:
                raise LabError('recovery_scope_mismatch', f'Unexpected or duplicate recovered directory: {relative}')
            if stat.S_IMODE(info.st_mode) & 0o022 or stat.S_IMODE(info.st_mode) & 0o7000:
                raise LabError('recovery_permission_rejected', f'Unsafe recovered directory permissions: {relative}')
            seen_directories.add(relative)
        for name in sorted(filenames):
            workspace._check_deadline(started)
            path = current / name
            info = path.lstat()
            relative = path.relative_to(root).as_posix()
            expected = expected_files.get(relative)
            if stat.S_ISLNK(info.st_mode):
                raise LabError('recovery_symlink_rejected', f'A symbolic link appeared in recovery: {relative}')
            if not stat.S_ISREG(info.st_mode):
                raise LabError('recovery_special_entry_rejected', f'A special entry appeared in recovery: {relative}')
            if expected is None or relative in seen_files:
                raise LabError('recovery_scope_mismatch', f'Unexpected or duplicate recovered file: {relative}')
            mode = stat.S_IMODE(info.st_mode)
            if mode & 0o7000:
                raise LabError('recovery_permission_rejected', f'Special permission bits found in recovery: {relative}')
            if mode & 0o022:
                raise LabError('recovery_permission_rejected', f'Group/other write permission found in recovery: {relative}')
            if mode != expected.mode:
                raise LabError('recovery_mode_mismatch', f'Recovered file mode mismatch: {relative}')
            if info.st_size != expected.size_bytes:
                raise LabError('recovery_size_mismatch', f'Recovered file size mismatch: {relative}')
            total += info.st_size
            if total > workspace.limits.max_source_bytes:
                raise LabError('recovery_size_limit', 'The recovered file set exceeds the restored-byte limit')
            digest = workspace.sha256_file(path)
            if digest != expected.sha256:
                raise LabError('recovery_checksum_mismatch', f'Recovered file checksum mismatch: {relative}')
            seen_files.add(relative)
            inventory.append(
                {'path': relative, 'size_bytes': info.st_size, 'sha256': digest, 'mode': oct(mode)[2:].zfill(4)}
            )
    workspace._check_deadline(started)
    if len(seen_files) > workspace.limits.max_files:
        raise LabError('recovery_count_limit', 'The recovered file set exceeds the file-count limit')
    if seen_files != set(expected_files):
        raise LabError('recovery_scope_mismatch', 'The recovered tree does not contain exactly the expected files')
    if seen_directories != expected_directories:
        raise LabError('recovery_scope_mismatch', 'The recovered tree does not contain exactly the expected directories')
    return {
        'files': sorted(inventory, key=lambda item: item['path']),
        'file_count': len(inventory),
        'directory_count': len(seen_directories),
        'bytes': total,
        'unexpected_files': [],
        'permissions_safe': True,
    }


def _complete_local(session, request):
    if not can_transition(RESTORE_TRANSITIONS, request.status, RestoreStatus.COMPLETED):
        raise LabError('invalid_restore_transition', 'The recovery request cannot transition to COMPLETED')
    request.status = RestoreStatus.COMPLETED
    request.verification_result = RestoreVerification.VERIFIED
    request.completed_at = utcnow()
    session.flush()


def _failure_report(request, *, code, message, stage, started_at, completed_at, published):
    return {
        'schema_version': 1,
        'phase': PHASE,
        'status': 'FAILED',
        'confidence': 'FAILED',
        'request_id': str(request.id),
        'artifact_id': str(request.backup_artifact_id),
        'destination': request.authorized_destination,
        'execution_mode': request.execution_mode.value,
        'provenance': request.provenance,
        'failure': {'code': code, 'message': message[:500], 'stage': stage, 'destination_published': published},
        'timing': {
            'started_at': _iso(started_at),
            'completed_at': _iso(completed_at),
            'duration_seconds': None,
        },
        'source_independence': {
            'source_repository_required': False,
            'source_repository_accessed': False,
            'source_files_used': False,
            'origin_ftps_used': False,
            'origin_private_signing_key_used': False,
        },
        'evidence': {
            'staging_preserved': True,
            'partial_recovery_declared_success': False,
            'destination_published': published,
        },
        'application_recovery': 'NOT_CLAIMED',
    }


def _fail_recovery(workspace, session, request_id, *, code, message, stage, started_at, published):
    completed_at = utcnow()
    session.rollback()
    request = session.get(RestoreRequest, uuid.UUID(str(request_id)))
    if request is not None and request.status not in TERMINAL:
        try:
            if can_transition(RESTORE_TRANSITIONS, request.status, RestoreStatus.FAILED):
                request.status = RestoreStatus.FAILED
            else:
                request.status = RestoreStatus.FAILED
            request.verification_result = RestoreVerification.FAILED
            request.result = 'physical_recovery_failed'
            request.failure_code = code[:80]
            request.completed_at = completed_at
            request.recovery_report_reference = f'reports/{request.id}.json'
            artifact = session.get(BackupArtifact, request.backup_artifact_id)
            if artifact is not None:
                _refresh_artifact_recovery(session, artifact)
            audit.record(
                session,
                PRINCIPAL,
                'recovery.failed',
                'restore_request',
                request.id,
                request_id=str(request.id),
                outcome=AuditOutcome.FAILURE,
                details={
                    'phase': PHASE,
                    'artifact_id': str(request.backup_artifact_id),
                    'destination': request.authorized_destination,
                    'code': code,
                    'stage': stage,
                    'destination_published': published,
                },
            )
            session.commit()
        except Exception:  # noqa: BLE001
            session.rollback()
    if request is not None:
        report = _failure_report(
            request,
            code=code,
            message=message,
            stage=stage,
            started_at=started_at,
            completed_at=completed_at,
            published=published,
        )
        report['timing']['duration_seconds'] = round(max(completed_at.timestamp() - started_at.timestamp(), 0.0), 3)
        workspace.write_json(workspace.reports / f'{request.id}.json', report)
        _checkpoint(workspace, request.id, 'FAILED', stage=stage, code=code, destination_published=published)
        return {**_request_summary(request), 'status': 'FAILED', 'failure_code': code, 'executed': True}
    return {'status': 'FAILED', 'failure_code': code, 'message': message[:500], 'executed': False}


def execute_recovery(
    workspace: Phase91RecoveryWorkspace | None = None,
    *,
    request_id,
    authorized=False,
):
    workspace = workspace or workspace_for_cli()
    workspace.ensure_layout()
    workspace.ensure_authorized(authorized)
    try:
        request_uuid = uuid.UUID(request_id)
    except ValueError as error:
        raise LabError('invalid_request_id', 'The recovery request identifier must be a UUID') from error
    with workspace.exclusive_run():  # noqa: SIM117
        with _session(workspace) as session:
            request = session.get(RestoreRequest, request_uuid)
            if request is None:
                raise LabError('request_not_found', 'The recovery request was not found')
            if request.execution_mode is not ExecutionMode.LOCAL_LAB:
                raise LabError('real_operations_disabled', 'Only LOCAL_LAB physical recovery is enabled')
            if request.provenance != ExecutionMode.LOCAL_LAB.value:
                raise LabError('recovery_provenance_required', 'The request does not have LOCAL_LAB provenance')
            if request.status is RestoreStatus.COMPLETED:
                return {**_request_summary(request), 'reused': True, 'executed': False}
            if request.status in TERMINAL:
                raise LabError('request_not_retryable', 'A terminal recovery request cannot be executed again')
            if request.status is RestoreStatus.RUNNING:
                raise LabError('recovery_interrupted', 'An interrupted RUNNING request requires inspection and a new request')
            if request.status not in {RestoreStatus.REQUESTED, RestoreStatus.READY}:
                raise LabError('request_not_ready', 'The recovery request is not in a startable state')
            destination = _validated_destination(request.authorized_destination)
            final_path = workspace.restored / destination
            if final_path.exists() or final_path.is_symlink():
                raise LabError('destination_exists', 'The authorized recovery destination already exists; no files were replaced')
            artifact = session.get(BackupArtifact, request.backup_artifact_id)
            if artifact is None or not _artifact_eligible(artifact):
                raise LabError('artifact_not_recoverable', 'The artifact is not an eligible LOCAL_LAB encrypted artifact')
            started_wall = utcnow()
            started = time.monotonic()
            request.started_at = started_wall
            request.verification_result = RestoreVerification.PENDING
            request.failure_code = None
            request.result = None
            transition_restore(session, request, RestoreStatus.VALIDATING)
            _refresh_artifact_recovery(session, artifact)
            audit.record(
                session,
                PRINCIPAL,
                'recovery.started',
                'restore_request',
                request.id,
                request_id=str(request.id),
                details={
                    'phase': PHASE,
                    'artifact_id': str(artifact.id),
                    'destination': destination,
                    'hold_active': workspace.hold_active(),
                    'mode': ExecutionMode.LOCAL_LAB.value,
                },
            )
            session.commit()
            _checkpoint(workspace, request.id, 'VALIDATING', stage='VALIDATING', destination=destination)
            stage = 'VALIDATING'
            published = False
            try:
                bundle, verification = _verify_local_bundle(workspace, str(artifact.id))
                manifest = verification.manifest
                if (
                    manifest['artifact']['sha256'] != artifact.sha256
                    or manifest['artifact']['size_bytes'] != artifact.size_bytes
                    or manifest['backup_id'] != str(artifact.id)
                ):
                    raise LabError('artifact_metadata_mismatch', 'The signed artifact metadata does not match the recovery catalog')
                if manifest['plaintext']['files'] > workspace.limits.max_files:
                    raise LabError('recovery_count_limit', 'The signed artifact declares too many files')
                if manifest['plaintext']['bytes'] > workspace.limits.max_source_bytes:
                    raise LabError('recovery_size_limit', 'The signed artifact declares too many restored bytes')
                workspace.check_capacity(manifest['plaintext']['bytes'])
                session.commit()
                _checkpoint(workspace, request.id, 'VALIDATING', stage='SIGNATURE_VERIFIED', code='none')
                audit.record(
                    session,
                    PRINCIPAL,
                    'recovery.signature_verified',
                    'restore_request',
                    request.id,
                    request_id=str(request.id),
                    details={
                        'phase': PHASE,
                        'artifact_id': str(artifact.id),
                        'ciphertext_sha256': manifest['artifact']['sha256'],
                        'signing_key_id': manifest['signing']['key_id'],
                    },
                )
                session.commit()
                transition_restore(session, request, RestoreStatus.READY)
                stage = 'READY'
                _checkpoint(workspace, request.id, 'READY', stage='READY', destination=destination)
                session.commit()
                transition_restore(session, request, RestoreStatus.RUNNING)
                _refresh_artifact_recovery(session, artifact)
                session.commit()
                stage = 'DECRYPTING'
                _checkpoint(workspace, request.id, 'RUNNING', stage='DECRYPTING', destination=destination)
                decrypt_target = workspace.staging / f'decrypt-{request.id}-{uuid.uuid4().hex[:8]}'
                decrypted = decrypt_and_verify(
                    workspace,
                    bundle,
                    manifest,
                    target_dir=decrypt_target,
                )
                inner = read_manifest(workspace, decrypt_target / 'manifest.json', allowed_root=decrypt_target)
                records = _manifest_records(workspace, inner)
                _, directories = _manifest_directories(workspace, inner)
                if len(records) != manifest['plaintext']['files'] or len(directories) != manifest['plaintext']['directories']:
                    raise LabError('recovery_scope_mismatch', 'The decrypted scope differs from the signed manifest')
                if sum(record.size_bytes for record in records) != manifest['plaintext']['bytes']:
                    raise LabError('recovery_scope_mismatch', 'The decrypted bytes differ from the signed manifest')
                stage = 'EXTRACTING'
                _checkpoint(
                    workspace,
                    request.id,
                    'RUNNING',
                    stage='EXTRACTING',
                    files=len(records),
                    bytes=sum(record.size_bytes for record in records),
                )
                extraction = _verify_tree(workspace, decrypt_target / 'restore', records, directories, started=started)
                audit.record(
                    session,
                    PRINCIPAL,
                    'recovery.extracted_and_verified',
                    'restore_request',
                    request.id,
                    request_id=str(request.id),
                    details={
                        'phase': PHASE,
                        'files': extraction['file_count'],
                        'directories': extraction['directory_count'],
                        'bytes': extraction['bytes'],
                    },
                )
                session.commit()
                stage = 'PUBLISHING'
                _checkpoint(workspace, request.id, 'RUNNING', stage='PUBLISHING', destination=destination)
                workspace.publish_directory(decrypt_target / 'restore', final_path)
                published = True
                stage = 'PUBLISHED'
                _checkpoint(workspace, request.id, 'RUNNING', stage='PUBLISHED', destination=destination)
                final = _verify_tree(workspace, final_path, records, directories, started=started)
                completed_wall = utcnow()
                duration = round(max(completed_wall.timestamp() - started_wall.timestamp(), 0.0), 3)
                report = {
                    'schema_version': 1,
                    'phase': PHASE,
                    'status': 'VERIFIED_PENDING_DATABASE',
                    'confidence': 'VERIFIED',
                    'request_id': str(request.id),
                    'artifact_id': str(artifact.id),
                    'destination': destination,
                    'destination_path': f'restored/{destination}',
                    'execution_mode': ExecutionMode.LOCAL_LAB.value,
                    'provenance': ExecutionMode.LOCAL_LAB.value,
                    'source': {
                        'system_id': manifest['system_id'],
                        'job_id': manifest['job_id'],
                        'backup_id': manifest['backup_id'],
                        'agent_id': manifest['agent_id'],
                        'agent_version': manifest['agent_version'],
                        'backup_created_at': manifest['created_at'],
                        'backup_execution_mode': manifest['execution_mode'],
                    },
                    'verification': {
                        'signature': 'VERIFIED',
                        'authenticity': 'VERIFIED',
                        'decryption': 'VERIFIED',
                        'archive_integrity': 'VERIFIED',
                        'file_integrity': 'VERIFIED',
                        'physical_restore': 'VERIFIED',
                        'application_recovery': 'NOT_CLAIMED',
                        'ciphertext_size_bytes': manifest['artifact']['size_bytes'],
                        'ciphertext_sha256': manifest['artifact']['sha256'],
                        'archive_size_bytes': decrypted['archive_size_bytes'],
                        'archive_sha256': decrypted['archive_sha256'],
                        'manifest_sha256': decrypted['manifest_sha256'],
                        'checksums_sha256': decrypted['checksums_sha256'],
                        'files_expected': len(records),
                        'files_restored': final['file_count'],
                        'directories_restored': final['directory_count'],
                        'bytes_restored': final['bytes'],
                        'files': final['files'],
                        'directories': sorted(directories),
                        'unexpected_files': final['unexpected_files'],
                        'permissions_safe': final['permissions_safe'],
                    },
                    'timing': {
                        'started_at': _iso(started_wall),
                        'completed_at': _iso(completed_wall),
                        'duration_seconds': duration,
                    },
                    'limits': {
                        'max_restored_bytes': workspace.limits.max_source_bytes,
                        'max_files': workspace.limits.max_files,
                        'one_operation_at_a_time': True,
                    },
                    'source_independence': {
                        'source_repository_required': False,
                        'source_repository_accessed': False,
                        'source_files_used': False,
                        'origin_ftps_used': False,
                        'origin_private_signing_key_used': False,
                        'origin_server_private_certificate_used': False,
                    },
                    'evidence': {
                        'original_phase83_evidence_modified': False,
                        'staging_preserved': True,
                        'checkpoint': f'state/checkpoints/{request.id}.json',
                        'report': f'reports/{request.id}.json',
                    },
                    'limitations': [
                        'Physical file recovery only; application/database recovery is not claimed.',
                        'The original source system was not contacted or tested.',
                    ],
                }
                workspace.write_json(workspace.reports / f'{request.id}.json', report)
                _checkpoint(workspace, request.id, 'VERIFIED', stage='VERIFIED', destination=destination)
                _complete_local(session, request)
                request.files_restored = final['file_count']
                request.bytes_restored = final['bytes']
                request.result = 'physical_recovery_verified'
                request.failure_code = None
                request.recovery_report_reference = f'reports/{request.id}.json'
                request.started_at = started_wall
                _refresh_artifact_recovery(session, artifact)
                audit.record(
                    session,
                    PRINCIPAL,
                    'recovery.completed',
                    'restore_request',
                    request.id,
                    request_id=str(request.id),
                    details={
                        'phase': PHASE,
                        'artifact_id': str(artifact.id),
                        'destination': destination,
                        'files': final['file_count'],
                        'bytes': final['bytes'],
                        'duration_seconds': duration,
                        'verification': 'VERIFIED',
                    },
                )
                session.commit()
                report['status'] = 'COMPLETED'
                workspace.write_json(workspace.reports / f'{request.id}.json', report)
                _checkpoint(workspace, request.id, 'COMPLETED', stage='COMPLETED', destination=destination)
                session.refresh(request)
                return {**_request_summary(request), 'reused': False, 'executed': True}
            except Exception as error:  # noqa: BLE001
                code = getattr(error, 'code', type(error).__name__)
                message = getattr(error, 'message', str(error))
                return _fail_recovery(
                    workspace,
                    session,
                    request.id,
                    code=code,
                    message=message,
                    stage=stage,
                    started_at=started_wall,
                    published=published,
                )


def verify_recovery(workspace: Phase91RecoveryWorkspace | None = None, *, request_id):
    workspace = workspace or workspace_for_cli()
    workspace.ensure_layout()
    try:
        request_uuid = uuid.UUID(request_id)
    except ValueError as error:
        raise LabError('invalid_request_id', 'The recovery request identifier must be a UUID') from error
    with _session(workspace) as session:
        request = session.get(RestoreRequest, request_uuid)
        if request is None:
            raise LabError('request_not_found', 'The recovery request was not found')
        if request.status is not RestoreStatus.COMPLETED:
            raise LabError('request_not_completed', 'Only a completed physical recovery can be verified')
        report = _read_json(workspace.reports / f'{request.id}.json')
        if report is None:
            raise LabError('report_missing', 'The completed recovery report is missing')
        files = report.get('verification', {}).get('files')
        directories = report.get('verification', {}).get('directories')
        if not isinstance(files, list) or not isinstance(directories, list):
            raise LabError('report_invalid', 'The recovery report has no file/directory inventory')
        records = []
        for item in files:
            mode_text = item.get('mode')
            try:
                mode = int(mode_text, 8) if isinstance(mode_text, str) else None
            except ValueError:
                mode = None
            if mode is None:
                raise LabError('report_invalid', 'A recovery report file mode is invalid')
            records.append(
                FileRecord(
                    path=workspace.safe_relative(item.get('path')),
                    size_bytes=int(item.get('size_bytes')),
                    sha256=item.get('sha256'),
                    mode=mode,
                    mtime=0,
                )
            )
        artifact = session.get(BackupArtifact, request.backup_artifact_id)
        if artifact is None:
            raise LabError('artifact_not_found', 'The recovery artifact is not registered')
        final_path = workspace.restored / request.authorized_destination
        verification = _verify_tree(workspace, final_path, records, directories)
        if verification['file_count'] != report.get('verification', {}).get('files_restored'):
            raise LabError('report_inventory_mismatch', 'The recovered inventory does not match the report totals')
        return {
            'status': 'PASS',
            'phase': PHASE,
            'request_id': str(request.id),
            'artifact_id': str(request.backup_artifact_id),
            'destination': request.authorized_destination,
            'files_verified': verification['file_count'],
            'bytes_verified': verification['bytes'],
            'hashes': 'VERIFIED',
            'report_status': report.get('status'),
            'application_recovery': 'NOT_CLAIMED',
        }


def recovery_status(workspace: Phase91RecoveryWorkspace | None = None):
    workspace = workspace or workspace_for_cli()
    workspace.ensure_layout()
    status = {
        'status': 'OK',
        'phase': PHASE,
        'root': str(workspace.root),
        'hold_active': workspace.hold_active(),
        'database_exists': workspace.database_path.is_file(),
        'usage_bytes': workspace.usage_bytes(),
        'private_key_present': (workspace.receiver_keys / 'identity.agekey').is_file(),
        'origin_private_signing_key_present': (workspace.keys / 'origin' / 'signing-private.pem').exists(),
        'ftps_server_configured': False,
        'limits': {
            'max_restored_bytes': workspace.limits.max_source_bytes,
            'max_files': workspace.limits.max_files,
            'max_lab_bytes': workspace.limits.max_lab_bytes,
            'timeout_seconds': workspace.limits.timeout_seconds,
        },
    }
    if not workspace.database_path.is_file():
        return {**status, 'artifacts': 0, 'requests': 0}
    with _session(workspace) as session:
        status['artifacts'] = session.scalar(select(func.count()).select_from(BackupArtifact)) or 0
        for value in RestoreStatus:
            status[f'requests_{value.value.lower()}'] = session.scalar(
                select(func.count()).select_from(RestoreRequest).where(RestoreRequest.status == value)
            ) or 0
        status['requests'] = session.scalar(select(func.count()).select_from(RestoreRequest)) or 0
    return status


def _request_report_path(workspace, request_id):
    return workspace.reports / f'{request_id}.json'


def inspect_interrupted(workspace: Phase91RecoveryWorkspace | None = None):
    workspace = workspace or workspace_for_cli()
    workspace.ensure_layout()
    checkpoints = []
    for path in sorted(workspace.checkpoints.glob('*.json')):
        payload = _read_json(path)
        if payload is not None:
            checkpoints.append(payload)
    reports = []
    for path in sorted(workspace.reports.glob('*.json')):
        payload = _read_json(path)
        if payload is not None:
            reports.append(
                {
                    'request_id': payload.get('request_id'),
                    'status': payload.get('status'),
                    'failure': payload.get('failure'),
                    'destination': payload.get('destination'),
                }
            )
    if not workspace.database_path.is_file():
        return {
            'status': 'OK',
            'phase': PHASE,
            'read_only': True,
            'interrupted': [],
            'checkpoints': checkpoints,
            'reports': reports,
        }
    with _session(workspace) as session:
        requests = session.scalars(
            select(RestoreRequest).where(RestoreRequest.status.in_(tuple(INTERRUPTED))).order_by(RestoreRequest.requested_at)
        ).all()
        interrupted = []
        for request in requests:
            destination = workspace.restored / request.authorized_destination
            interrupted.append(
                {
                    **_request_summary(request),
                    'destination_exists': destination.exists(),
                    'report_exists': _request_report_path(workspace, request.id).is_file(),
                }
            )
    return {
        'status': 'OK',
        'phase': PHASE,
        'read_only': True,
        'interrupted': interrupted,
        'checkpoints': checkpoints,
        'reports': reports,
    }


def read_report(workspace: Phase91RecoveryWorkspace | None = None, *, request_id):
    workspace = workspace or workspace_for_cli()
    workspace.ensure_layout()
    try:
        request_uuid = uuid.UUID(request_id)
    except ValueError as error:
        raise LabError('invalid_request_id', 'The recovery request identifier must be a UUID') from error
    report = _read_json(workspace.reports / f'{request_uuid}.json')
    if report is None:
        raise LabError('report_missing', 'The recovery report is missing')
    return report


def reconcile(workspace: Phase91RecoveryWorkspace | None = None):
    workspace = workspace or workspace_for_cli()
    workspace.ensure_layout()
    result = {
        'status': 'RECONCILED',
        'phase': PHASE,
        'read_only': True,
        'mutated': False,
        'requests': 0,
        'completed': 0,
        'interrupted': 0,
        'failed': 0,
        'reports_pending': 0,
        'completed_without_report': 0,
        'completed_without_destination': 0,
        'orphan_destinations': [],
        'checkpoint_mismatches': [],
    }
    if not workspace.database_path.is_file():
        return result
    with _session(workspace) as session:
        requests = session.scalars(select(RestoreRequest).order_by(RestoreRequest.requested_at)).all()
        completed_destinations = set()
        result['requests'] = len(requests)
        for request in requests:
            report = _read_json(_request_report_path(workspace, request.id))
            destination = workspace.restored / request.authorized_destination
            if request.status is RestoreStatus.COMPLETED:
                result['completed'] += 1
                completed_destinations.add(request.authorized_destination)
                if report is None:
                    result['completed_without_report'] += 1
                if not destination.is_dir() or destination.is_symlink():
                    result['completed_without_destination'] += 1
            elif request.status in INTERRUPTED:
                result['interrupted'] += 1
                if report is not None and report.get('status') != 'COMPLETED':
                    result['reports_pending'] += 1
            elif request.status in {RestoreStatus.FAILED, RestoreStatus.BLOCKED, RestoreStatus.CANCELLED, RestoreStatus.REJECTED}:
                result['failed'] += 1
            checkpoint = _read_json(workspace.checkpoints / f'{request.id}.json')
            if checkpoint is not None and checkpoint.get('status') == 'COMPLETED' and request.status is not RestoreStatus.COMPLETED:
                result['checkpoint_mismatches'].append({'request_id': str(request.id), 'checkpoint': 'COMPLETED', 'request': request.status.value})
    actual_destinations = set()
    restore_root = workspace.restored / 'restore'
    if restore_root.is_dir():
        for child in restore_root.iterdir():
            if child.is_dir() and not child.is_symlink():
                actual_destinations.add(f'restore/{child.name}')
    result['orphan_destinations'] = sorted(actual_destinations - completed_destinations)
    if any(
        result[key]
        for key in ('reports_pending', 'completed_without_report', 'completed_without_destination', 'checkpoint_mismatches')
    ) or result['orphan_destinations']:
        result['status'] = 'ATTENTION'
    return result
