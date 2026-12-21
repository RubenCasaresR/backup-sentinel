"""Phase 10.3 NEUBOX package reception, catalog registration and file recovery."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import stat
import sys
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

from nacl.signing import SigningKey
from sqlalchemy import select

import backend.app.models  # noqa: F401 - registers every model on Base.metadata
from backend.app.core.state_machine import RESTORE_TRANSITIONS, can_transition
from backend.app.core.time import as_utc, utcnow
from backend.app.lab.neubox_workspace import workspace_for_cli
from backend.app.lab.secure import (
    _bootstrap_records,
    _open_workspace_database,
    _refresh_storage,
)
from backend.app.lab.workspace import LabError
from backend.app.models.entities import (
    BackupArtifact,
    BackupJob,
    RestoreRequest,
)
from backend.app.models.enums import (
    AuditOutcome,
    AuthenticityStatus,
    CatalogStatus,
    EncryptionStatus,
    ExecutionMode,
    JobStatus,
    JobType,
    RecoveryStatus,
    RestoreStatus,
    RestoreVerification,
    VerificationStatus,
)
from backend.app.security.auth import Principal
from backend.app.services import audit
from backend.app.services.simulation import transition_restore
from sentinel_neubox.ack import read_ack
from sentinel_neubox.archive import ArchiveError, ArchiveLimits, extract_zip_safely
from sentinel_neubox.config import WorkerSettings, load_settings
from sentinel_neubox.errors import NeuboxError, WorkerError, error_summary
from sentinel_neubox.repository import read_journal_status
from sentinel_neubox.verify import PackageVerifier
from sentinel_neubox.worker import run_once, verify_local

PHASE = '10.3'
PRINCIPAL = Principal('neubox-lab-cli')
SYSTEM_TRUST_SCHEMA = 1
FILES_ARTIFACT = 'files.zip.enc'
DATABASE_ARTIFACT = 'database.sql.enc'
JOB_NAMESPACE = uuid.UUID('3f5e1e6e-1a1d-4f9e-a5e0-6f0c6a4d2b10')
MANIFEST_MAX_BYTES = 65536
RECOVERY_KEY_BYTES = 32
RECOVERY_KEY_MAX_BYTES = 4096
TRUST_MAX_BYTES = 1024 * 1024
CHECKPOINT_STAGES = {'REQUESTED', 'VALIDATING', 'READY', 'RUNNING', 'COMPLETED', 'FAILED'}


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


def _print(value, stream=None):
    stream = stream or sys.stdout
    json.dump(value, stream, ensure_ascii=False, indent=2, sort_keys=True)
    stream.write('\n')


def _checkpoint(workspace, request_id, status, *, stage, **details):
    if stage not in CHECKPOINT_STAGES:
        raise LabError('invalid_checkpoint_stage', 'The recovery checkpoint stage is not supported')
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


def _manifest_timestamp(value, label):
    try:
        parsed = datetime.strptime(value, '%Y-%m-%dT%H:%M:%SZ')
    except (TypeError, ValueError) as error:
        raise LabError('manifest_timestamp_invalid', f'{label} is not a valid UTC timestamp') from error
    return parsed.replace(tzinfo=UTC)


def _private_source_bytes(path, *, label, max_bytes):
    path = Path(path)
    try:
        info = os.lstat(path)
    except OSError as error:
        raise LabError('trust_source_missing', f'{label} is missing') from error
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
        raise LabError('unsafe_trust_source', f'{label} must be a regular file without symbolic links')
    if os.name == 'posix':
        if info.st_mode & 0o077:
            raise LabError('unsafe_trust_permissions', f'{label} must not be accessible by group or others')
        if info.st_uid != os.geteuid():
            raise LabError('unsafe_trust_permissions', f'{label} must be owned by the current user')
    if info.st_size > max_bytes:
        raise LabError('trust_source_too_large', f'{label} exceeds its size limit')
    try:
        descriptor = os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0))
    except OSError as error:
        raise LabError('trust_source_unreadable', f'{label} cannot be opened safely') from error
    try:
        data = os.read(descriptor, max_bytes + 1)
    finally:
        os.close(descriptor)
    if len(data) > max_bytes:
        raise LabError('trust_source_too_large', f'{label} exceeds its size limit')
    return data


def _install_private_bytes(data, destination, *, label):
    destination = Path(destination)
    if os.path.lexists(destination):
        try:
            info = os.lstat(destination)
        except OSError as error:
            raise LabError('unsafe_trust_path', f'The existing {label} path cannot be inspected') from error
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
            raise LabError('unsafe_trust_path', f'The existing {label} path must be a regular file')
        try:
            existing = destination.read_bytes()
        except OSError as error:
            raise LabError('trust_install_failed', f'The existing {label} could not be read') from error
        if existing != data:
            raise LabError('trust_conflict', f'The existing {label} differs from the supplied material')
        if os.name == 'posix':
            os.chmod(destination, 0o600)
        return False
    try:
        destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        descriptor = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), 0o600)
        try:
            view = memoryview(data)
            while view:
                written = os.write(descriptor, view)
                if written <= 0:
                    raise LabError('trust_install_failed', f'{label} could not be written completely')
                view = view[written:]
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
        os.chmod(destination, 0o600)
    except FileExistsError as error:
        raise LabError('trust_conflict', f'{label} appeared concurrently') from error
    except OSError as error:
        raise LabError('trust_install_failed', f'{label} could not be installed') from error
    return True


def _account_trust(settings: WorkerSettings):
    accounts = {}
    for account in settings.accounts:
        if account.id in accounts:
            raise LabError('invalid_worker_config', 'Worker account identifiers must be unique')
        accounts[account.id] = {
            'site_id': account.site_id,
            'source_id': account.source_id,
            'agent_id': account.agent_id,
            'signing_keys': {
                key_id: bytes(key).hex() for key_id, key in sorted(account.signing_keys.items())
            },
        }
    if not accounts:
        raise LabError('invalid_worker_config', 'At least one worker account is required')
    return accounts


def _trust_payload(settings: WorkerSettings):
    return {
        'schema_version': SYSTEM_TRUST_SCHEMA,
        'phase': PHASE,
        'repository_volume_id': settings.repository.volume_id,
        'ack_public_key': SigningKey(bytes(settings.ack_private_key)).verify_key.encode().hex(),
        'accounts': _account_trust(settings),
    }


def _validate_trust(value):
    expected_keys = {'schema_version', 'phase', 'repository_volume_id', 'ack_public_key', 'accounts'}
    if not isinstance(value, dict) or set(value) != expected_keys:
        raise LabError('trust_metadata_invalid', 'The NEUBOX trust metadata has unexpected or missing fields')
    if value['schema_version'] != SYSTEM_TRUST_SCHEMA or value['phase'] != PHASE:
        raise LabError('trust_metadata_invalid', 'The NEUBOX trust metadata version is not supported')
    if not isinstance(value['repository_volume_id'], str) or not value['repository_volume_id']:
        raise LabError('trust_metadata_invalid', 'The NEUBOX repository volume identifier is invalid')
    ack_public_key = _parse_hex(value['ack_public_key'], 32, 'NEUBOX trust ACK public key')
    accounts = value['accounts']
    if not isinstance(accounts, dict) or not accounts:
        raise LabError('trust_metadata_invalid', 'The NEUBOX trust metadata has no accounts')
    validated = {}
    for account_id, account in accounts.items():
        if not isinstance(account_id, str) or not account_id:
            raise LabError('trust_metadata_invalid', 'The NEUBOX trust account identifier is invalid')
        if not isinstance(account, dict) or set(account) != {'site_id', 'source_id', 'agent_id', 'signing_keys'}:
            raise LabError('trust_metadata_invalid', 'The NEUBOX trust account metadata is invalid')
        for field in ('site_id', 'source_id', 'agent_id'):
            if not isinstance(account[field], str) or not account[field]:
                raise LabError('trust_metadata_invalid', 'The NEUBOX trust identity is invalid')
        signing_keys = account['signing_keys']
        if not isinstance(signing_keys, dict) or not signing_keys:
            raise LabError('trust_metadata_invalid', 'The NEUBOX trust signing keys are missing')
        keys = {}
        for key_id, public_hex in signing_keys.items():
            if not isinstance(key_id, str) or not key_id:
                raise LabError('trust_metadata_invalid', 'The NEUBOX trust key identifier is invalid')
            keys[key_id] = _parse_hex(public_hex, 32, 'NEUBOX trust signing key')
        validated[account_id] = {**account, 'signing_keys': keys}
    return {
        **value,
        'ack_public_key': ack_public_key,
        'accounts': validated,
    }


def _parse_hex(value, size, label):
    if not isinstance(value, str) or not value:
        raise LabError('trust_metadata_invalid', f'{label} is missing')
    try:
        key = bytes.fromhex(value)
    except ValueError as error:
        raise LabError('trust_metadata_invalid', f'{label} is not valid hexadecimal') from error
    if len(key) != size:
        raise LabError('trust_metadata_invalid', f'{label} has an invalid length')
    return key


def _read_trust(workspace):
    path = workspace.trust_metadata
    try:
        info = os.lstat(path)
    except OSError as error:
        raise LabError('trust_metadata_missing', 'The NEUBOX trust metadata is missing') from error
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
        raise LabError('trust_metadata_invalid', 'The NEUBOX trust metadata must be a regular file')
    if os.name == 'posix' and (info.st_mode & 0o077 or info.st_uid != os.geteuid()):
        raise LabError('trust_metadata_invalid', 'The NEUBOX trust metadata permissions are unsafe')
    if info.st_size > TRUST_MAX_BYTES:
        raise LabError('trust_metadata_invalid', 'The NEUBOX trust metadata exceeds its size limit')
    try:
        value = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError) as error:
        raise LabError('trust_metadata_invalid', 'The NEUBOX trust metadata cannot be read') from error
    return _validate_trust(value)


def _read_recovery_key(workspace):
    try:
        data = _private_source_bytes(
            workspace.recovery_key,
            label='NEUBOX recovery private key',
            max_bytes=RECOVERY_KEY_MAX_BYTES,
        )
    except LabError as error:
        if error.code == 'trust_source_missing':
            raise LabError('recovery_key_missing', 'The NEUBOX recovery private key is missing') from error
        raise
    if len(data) != RECOVERY_KEY_BYTES:
        raise LabError('recovery_key_invalid', 'The NEUBOX recovery private key must be exactly 32 bytes')
    return data


def _install_trust(workspace, settings):
    payload = _trust_payload(settings)
    if os.path.lexists(workspace.trust_metadata):
        if _read_trust(workspace) != _validate_trust(payload):
            raise LabError('trust_conflict', 'The existing NEUBOX trust metadata differs from the worker configuration')
        if os.name == 'posix':
            os.chmod(workspace.trust_metadata, 0o600)
        return False
    workspace.write_json(workspace.trust_metadata, payload)
    os.chmod(workspace.trust_metadata, 0o600)
    return True


def _account_identity(account):
    return {
        'site_id': account['site_id'],
        'source_id': account['source_id'],
        'agent_id': account['agent_id'],
    }


def _verify_package_with_trust(workspace, trust, backup_id):
    package_dir = workspace.packages / backup_id
    if package_dir.is_symlink() or not package_dir.is_dir():
        raise LabError('package_missing', 'The verified package directory is missing or unsafe')
    last_error = None
    for account_id in sorted(trust['accounts']):
        account = trust['accounts'][account_id]
        verifier = PackageVerifier(signing_keys=account['signing_keys'])
        try:
            summary, manifest, manifest_bytes, signature_bytes = verifier._verify_package(
                package_dir,
                expected_job_id=backup_id,
                expected_type=None,
                expected_sequence=None,
                expected_identity=_account_identity(account),
                now=None,
            )
        except NeuboxError as error:
            last_error = error
            continue
        ack = read_ack(workspace.acks, account_id, backup_id, trust['ack_public_key'])
        if ack is None:
            raise LabError('ack_invalid', 'The stored acknowledgement is missing or invalid')
        if (
            ack['site_id'] != account['site_id']
            or ack['source_id'] != account['source_id']
            or ack['agent_id'] != account['agent_id']
            or ack['backup_id'] != backup_id
            or ack['sequence_number'] != manifest['sequence_number']
            or ack['manifest_sha256'] != summary['manifest_sha256']
        ):
            raise LabError('ack_mismatch', 'The acknowledgement does not match the verified package')
        return {
            'summary': summary,
            'manifest': manifest,
            'manifest_sha256': summary['manifest_sha256'],
            'manifest_size': len(manifest_bytes),
            'signature_sha256': hashlib.sha256(signature_bytes).hexdigest(),
            'account_id': account_id,
            'account': account,
            'ack': ack,
        }
    if last_error is not None:
        raise LabError('package_verification_failed', f'The stored package failed trust verification: {last_error}') from last_error
    raise LabError('trusted_signing_key_unavailable', 'No trusted signing key matched the package identity')


def _artifact_values(backup_id, info, *, system, account_row, location):
    manifest = info['manifest']
    package_dir = f'packages/{backup_id}'
    return {
        'id': uuid.UUID(backup_id),
        'system_id': system.id,
        'hosting_account_id': account_row.id,
        'storage_location_id': location.id,
        'backup_type': JobType(manifest['backup_type']),
        'agent_identity': f"{manifest['source_id']}/{manifest['agent_id']}",
        'size_bytes': info['manifest_size'],
        'sha256': info['manifest_sha256'],
        'encryption_status': EncryptionStatus.ENCRYPTED,
        'authenticity_status': AuthenticityStatus.VERIFIED,
        'verification_status': VerificationStatus.VERIFIED,
        'catalog_status': CatalogStatus.VERIFIED,
        'recovery_status': RecoveryStatus.NOT_REQUESTED,
        'storage_reference': f'{package_dir}/manifest.json',
        'manifest_version': str(manifest['schema_version']),
        'key_id': manifest['encryption']['encryption_key_id'],
        'manifest_valid': True,
        'physical_expected': False,
        'last_verified_at': _manifest_timestamp(manifest['completed_at_utc'], 'completed_at_utc'),
        'execution_mode': ExecutionMode.LOCAL_LAB,
        'is_demo': False,
    }


def _artifact_matches(artifact, values):
    fields = (
        'system_id', 'hosting_account_id', 'storage_location_id', 'backup_type', 'agent_identity',
        'size_bytes', 'sha256', 'encryption_status', 'authenticity_status', 'verification_status',
        'storage_reference', 'manifest_version', 'key_id', 'execution_mode', 'is_demo',
    )
    return all(getattr(artifact, field) == values[field] for field in fields)


def _register_verified_package(workspace, trust, backup_id, job):
    if job is None or job.get('state') != 'VERIFIED':
        raise LabError('journal_missing', 'The verified package has no verified worker journal entry')
    info = _verify_package_with_trust(workspace, trust, backup_id)
    manifest = info['manifest']
    if (
        job.get('manifest_sha256') != info['manifest_sha256']
        or job.get('backup_type') != manifest['backup_type']
        or job.get('sequence_number') != manifest['sequence_number']
    ):
        raise LabError('journal_mismatch', 'The worker journal metadata differs from the verified manifest')
    local_files = [artifact['name'] for artifact in manifest['artifacts']]
    summary = info['summary']
    with _session(workspace) as session:
        account_row, system, location = _bootstrap_records(session, workspace)
        system.authorized_directories = []
        system.database_references = []
        system.description = workspace.system_description
        values = _artifact_values(backup_id, info, system=system, account_row=account_row, location=location)
        artifact = session.get(BackupArtifact, values['id'])
        artifact_created = False
        if artifact is None:
            artifact = BackupArtifact(**values)
            session.add(artifact)
            session.flush()
            artifact_created = True
        elif not _artifact_matches(artifact, values):
            raise LabError('artifact_registration_conflict', 'The catalog artifact conflicts with the verified package')
        job_id = uuid.uuid5(JOB_NAMESPACE, backup_id)
        backup_job = session.get(BackupJob, job_id)
        job_created = False
        if backup_job is None:
            requested_at = _manifest_timestamp(manifest['created_at_utc'], 'created_at_utc')
            finished_at = _manifest_timestamp(manifest['completed_at_utc'], 'completed_at_utc')
            backup_job = BackupJob(
                id=job_id,
                system_id=system.id,
                policy_id=None,
                backup_artifact_id=artifact.id,
                job_type=values['backup_type'],
                requested_at=requested_at,
                status=JobStatus.COMPLETED,
                priority=50,
                attempts=1,
                started_at=requested_at,
                finished_at=finished_at,
                result='neubox_package_verified',
                execution_mode=ExecutionMode.LOCAL_LAB,
                is_demo=False,
            )
            session.add(backup_job)
            job_created = True
        elif (
            backup_job.system_id != system.id
            or backup_job.backup_artifact_id != artifact.id
            or backup_job.job_type != values['backup_type']
            or backup_job.execution_mode != ExecutionMode.LOCAL_LAB
            or backup_job.status != JobStatus.COMPLETED
        ):
            raise LabError('artifact_registration_conflict', 'The catalog job conflicts with the verified package')
        _refresh_storage(session, workspace, location)
        if artifact_created or job_created:
            audit.record(
                session,
                PRINCIPAL,
                'neubox.package_registered',
                'backup_artifact',
                artifact.id,
                request_id=f'neubox:{backup_id}'[:64],
                details={
                    'phase': PHASE,
                    'backup_id': backup_id,
                    'backup_type': manifest['backup_type'],
                    'agent_id': manifest['agent_id'],
                    'manifest_sha256': info['manifest_sha256'],
                    'manifest_size': info['manifest_size'],
                    'package_reference': f'packages/{backup_id}',
                    'receipt_id': info['ack']['receipt_id'],
                    'signing_key_id': summary['signing_key_id'],
                    'encryption_key_id': summary['encryption_key_id'],
                    'execution_mode': ExecutionMode.LOCAL_LAB.value,
                    'database_executed': False,
                    'cleanup_authorized': False,
                    'registered': artifact_created,
                    'job_created': job_created,
                },
            )
        session.commit()
        session.refresh(artifact)
        session.refresh(backup_job)
        storage_used = location.used_bytes
        return {
            'backup_id': backup_id,
            'artifact_id': str(artifact.id),
            'job_id': str(backup_job.id),
            'backup_type': artifact.backup_type.value,
            'agent_identity': artifact.agent_identity,
            'manifest_sha256': artifact.sha256,
            'manifest_size': artifact.size_bytes,
            'package_reference': f'packages/{backup_id}',
            'verification_status': artifact.verification_status.value,
            'catalog_status': artifact.catalog_status.value,
            'execution_mode': artifact.execution_mode.value,
            'registered': artifact_created,
            'job_created': job_created,
            'reused': not (artifact_created or job_created),
            'receipt_id': info['ack']['receipt_id'],
            'artifacts': local_files,
            'storage_used_bytes': storage_used,
        }


def prepare_neubox_lab(workspace=None, *, worker_config, recovery_key_file, authorized=False):
    workspace = workspace or workspace_for_cli()
    workspace.ensure_layout()
    workspace.ensure_authorized(authorized)
    if not worker_config:
        raise LabError('invalid_argument', 'A NEUBOX worker configuration file is required')
    if not recovery_key_file:
        raise LabError('invalid_argument', 'A recovery private key file is required')
    try:
        settings = load_settings(worker_config)
    except WorkerError as error:
        raise LabError(error.code, error.message, error.details) from error
    with workspace.exclusive_run():
        if settings.repository.root.resolve() != workspace.repository.resolve():
            raise LabError(
                'repository_mismatch',
                'The worker repository root must equal the NEUBOX workspace repository',
                {'worker_repository': str(settings.repository.root), 'workspace_repository': str(workspace.repository)},
            )
        recovery_key = _private_source_bytes(
            recovery_key_file,
            label='NEUBOX recovery private key',
            max_bytes=RECOVERY_KEY_MAX_BYTES,
        )
        if len(recovery_key) != RECOVERY_KEY_BYTES:
            raise LabError('recovery_key_invalid', 'The NEUBOX recovery private key must be exactly 32 bytes')
        trust_created = _install_trust(workspace, settings)
        key_created = _install_private_bytes(
            recovery_key,
            workspace.recovery_key,
            label='NEUBOX recovery private key',
        )
        installed_key = _read_recovery_key(workspace)
        return {
            'status': 'PREPARED',
            'phase': PHASE,
            'root': str(workspace.root),
            'database': str(workspace.database_path),
            'repository': str(workspace.repository),
            'worker_accounts': sorted(account.id for account in settings.accounts),
            'trust_accounts': sorted(_read_trust(workspace)['accounts']),
            'repository_volume_id': settings.repository.volume_id,
            'trust_metadata_created': trust_created,
            'recovery_key_created': key_created,
            'recovery_key_sha256': hashlib.sha256(installed_key).hexdigest(),
            'trust_metadata_reference': 'keys/neubox-trust.json',
            'recovery_key_reference': 'keys/receiver/recovery.x25519',
            'worker_credentials_copied': False,
            'ftps_credentials_required_for_restore': False,
            'hold_active': workspace.hold_active(),
            'execution_mode': ExecutionMode.LOCAL_LAB.value,
        }


def sync_neubox_packages(workspace=None, *, worker_config, authorized=False):
    workspace = workspace or workspace_for_cli()
    workspace.ensure_layout()
    workspace.ensure_authorized(authorized)
    if not worker_config:
        raise LabError('invalid_argument', 'A NEUBOX worker configuration file is required')
    try:
        settings = load_settings(worker_config)
    except WorkerError as error:
        raise LabError(error.code, error.message, error.details) from error
    with workspace.exclusive_run():
        if settings.repository.root.resolve() != workspace.repository.resolve():
            raise LabError(
                'repository_mismatch',
                'The worker repository root must equal the NEUBOX workspace repository',
                {'worker_repository': str(settings.repository.root), 'workspace_repository': str(workspace.repository)},
            )
        trust_created = _install_trust(workspace, settings)
        try:
            worker_report = run_once(settings)
        except WorkerError as error:
            raise LabError(error.code, error.message, error.details) from error
        try:
            local_report = verify_local(settings)
        except WorkerError as error:
            raise LabError(error.code, error.message, error.details) from error
        journal = read_journal_status(workspace.repository, settings.repository.volume_id)
        jobs_by_id = {job['backup_id']: job for job in journal.get('jobs', [])}
        trust = _read_trust(workspace)
        packages = []
        failed = []
        failed_keys = set()

        def add_failure(backup_id, error, account_id=None):
            error = error if isinstance(error, dict) else {'code': 'unknown', 'message': 'Unknown failure'}
            key = (backup_id, error.get('code'))
            if key in failed_keys:
                return
            failed_keys.add(key)
            item = {'backup_id': backup_id, 'error': error}
            if account_id is not None:
                item['account_id'] = account_id
            failed.append(item)

        for account in worker_report.get('accounts', []):
            if account.get('error'):
                add_failure(None, account['error'], account.get('account_id'))
            for item in account.get('failed', []):
                add_failure(item.get('backup_id'), item.get('error'), item.get('account_id'))
        for item in local_report.get('verified_jobs', []):
            backup_id = item['backup_id']
            job = jobs_by_id.get(backup_id)
            if job is None or job.get('account_id') != item.get('account_id'):
                add_failure(
                    backup_id,
                    {'code': 'journal_mismatch', 'message': 'The verified job is missing or inconsistent in the journal'},
                )
                continue
            try:
                packages.append(_register_verified_package(workspace, trust, backup_id, job))
            except Exception as error:  # noqa: BLE001
                add_failure(backup_id, error_summary(error))
        for item in local_report.get('failed', []):
            add_failure(item.get('backup_id'), item.get('error'))
        registered = sum(1 for item in packages if item['registered'])
        reused = sum(1 for item in packages if item['reused'])
        status = 'OK'
        if (
            worker_report.get('status') != 'OK'
            or local_report.get('status') != 'OK'
            or local_report.get('failed_count', 0)
            or failed
        ):
            status = 'ATTENTION'
        return {
            'status': status,
            'phase': PHASE,
            'root': str(workspace.root),
            'database': str(workspace.database_path),
            'repository': str(workspace.repository),
            'repository_volume_id': settings.repository.volume_id,
            'trust_metadata_created': trust_created,
            'worker_status': worker_report.get('status'),
            'worker_verified_count': worker_report.get('verified_count', 0),
            'worker_failed_count': worker_report.get('failed_count', 0),
            'worker_accounts': worker_report.get('accounts', []),
            'local_verification_status': local_report.get('status'),
            'local_verified_count': local_report.get('verified_count', 0),
            'local_failed_count': local_report.get('failed_count', 0),
            'gaps': local_report.get('gaps', []),
            'registered_count': registered,
            'reused_count': reused,
            'package_count': len(packages),
            'failed_count': len(failed),
            'packages': packages,
            'failed': failed,
            'database_executed': False,
            'cleanup_authorized': False,
            'hold_active': workspace.hold_active(),
            'execution_mode': ExecutionMode.LOCAL_LAB.value,
        }


def _eligible_artifact(artifact):
    return (
        artifact.execution_mode == ExecutionMode.LOCAL_LAB
        and artifact.encryption_status == EncryptionStatus.ENCRYPTED
        and artifact.authenticity_status == AuthenticityStatus.VERIFIED
        and artifact.verification_status == VerificationStatus.VERIFIED
        and artifact.catalog_status not in {CatalogStatus.INVALID, CatalogStatus.MISSING}
    )


def _artifact_summary(artifact, *, job=None):
    return {
        'id': str(artifact.id),
        'backup_type': artifact.backup_type.value,
        'agent_identity': artifact.agent_identity,
        'size_bytes': artifact.size_bytes,
        'sha256': artifact.sha256,
        'storage_reference': artifact.storage_reference,
        'manifest_version': artifact.manifest_version,
        'key_id': artifact.key_id,
        'encryption_status': artifact.encryption_status.value,
        'authenticity_status': artifact.authenticity_status.value,
        'verification_status': artifact.verification_status.value,
        'catalog_status': artifact.catalog_status.value,
        'recovery_status': artifact.recovery_status.value,
        'execution_mode': artifact.execution_mode.value,
        'last_verified_at': _iso(artifact.last_verified_at),
        'eligible_for_local_restore': _eligible_artifact(artifact),
        'job_id': str(job.id) if job is not None else None,
        'job_status': job.status.value if job is not None else None,
    }


def list_neubox_artifacts(workspace=None):
    workspace = workspace or workspace_for_cli()
    workspace.ensure_layout()
    base = {
        'status': 'OK',
        'phase': PHASE,
        'root': str(workspace.root),
        'database': str(workspace.database_path),
        'repository': str(workspace.repository),
        'trust_configured': workspace.trust_metadata.is_file(),
        'recovery_key_present': workspace.recovery_key.is_file(),
        'hold_active': workspace.hold_active(),
    }
    if not workspace.database_path.is_file():
        return {**base, 'artifacts': [], 'count': 0}
    with _session(workspace) as session:
        items = session.scalars(select(BackupArtifact).order_by(BackupArtifact.created_at.desc())).all()
        artifacts = []
        for artifact in items:
            job = session.scalar(
                select(BackupJob).where(BackupJob.backup_artifact_id == artifact.id).order_by(BackupJob.requested_at.desc()).limit(1)
            )
            artifacts.append(_artifact_summary(artifact, job=job))
    return {**base, 'artifacts': artifacts, 'count': len(artifacts)}


def verify_neubox_packages(workspace=None):
    workspace = workspace or workspace_for_cli()
    workspace.ensure_layout()
    trust = _read_trust(workspace)
    verified = []
    failures = []
    if workspace.database_path.is_file():
        with _session(workspace) as session:
            artifacts = session.scalars(select(BackupArtifact).order_by(BackupArtifact.created_at)).all()
            for artifact in artifacts:
                if not _eligible_artifact(artifact):
                    continue
                try:
                    info = _verify_package_with_trust(workspace, trust, str(artifact.id))
                    if info['manifest_sha256'] != artifact.sha256 or info['manifest_size'] != artifact.size_bytes:
                        raise LabError('artifact_verification_mismatch', 'The catalog artifact differs from the verified package')
                    verified.append(
                        {
                            **_artifact_summary(artifact),
                            'receipt_id': info['ack']['receipt_id'],
                            'artifacts': [entry['name'] for entry in info['manifest']['artifacts']],
                        }
                    )
                except Exception as error:  # noqa: BLE001
                    failures.append({'artifact_id': str(artifact.id), 'error': error_summary(error)})
    return {
        'status': 'OK' if not failures else 'ATTENTION',
        'phase': PHASE,
        'root': str(workspace.root),
        'verified_count': len(verified),
        'failed_count': len(failures),
        'verified': verified,
        'failed': failures,
        'database_executed': False,
        'hold_active': workspace.hold_active(),
    }


def _request_summary(request):
    return {
        'id': str(request.id),
        'artifact_id': str(request.backup_artifact_id),
        'destination': request.authorized_destination,
        'status': request.status.value,
        'verification_result': request.verification_result.value,
        'requested_at': _iso(request.requested_at),
        'started_at': _iso(request.started_at),
        'completed_at': _iso(request.completed_at),
        'files_restored': request.files_restored,
        'bytes_restored': request.bytes_restored,
        'report_reference': request.recovery_report_reference,
        'result': request.result,
        'failure_code': request.failure_code,
        'execution_mode': request.execution_mode.value,
        'provenance': request.provenance,
        'database_executed': False,
    }


def _refresh_artifact_recovery(session, artifact):
    latest = session.scalar(
        select(RestoreRequest)
        .where(RestoreRequest.backup_artifact_id == artifact.id)
        .order_by(RestoreRequest.requested_at.desc(), RestoreRequest.id.desc())
        .limit(1)
    )
    if latest is None:
        artifact.recovery_status = RecoveryStatus.NOT_REQUESTED
    elif latest.status == RestoreStatus.COMPLETED:
        artifact.recovery_status = RecoveryStatus.COMPLETED
        artifact.catalog_status = CatalogStatus.RESTORED
    elif latest.status == RestoreStatus.FAILED:
        artifact.recovery_status = RecoveryStatus.FAILED
    elif latest.status == RestoreStatus.BLOCKED:
        artifact.recovery_status = RecoveryStatus.BLOCKED
    else:
        artifact.recovery_status = RecoveryStatus.REQUESTED


def create_restore_request(workspace=None, *, artifact_id, destination=None, authorized=False):
    workspace = workspace or workspace_for_cli()
    workspace.ensure_layout()
    workspace.ensure_authorized(authorized)
    try:
        artifact_uuid = uuid.UUID(str(artifact_id))
    except (TypeError, ValueError) as error:
        raise LabError('invalid_artifact_id', 'The artifact identifier must be a UUID') from error
    if destination:
        workspace.safe_relative(destination)
    with workspace.exclusive_run():  # noqa: SIM117
        with _session(workspace) as session:
            artifact = session.get(BackupArtifact, artifact_uuid)
            if artifact is None:
                raise LabError('artifact_not_found', 'The requested artifact was not found')
            if not _eligible_artifact(artifact):
                raise LabError('artifact_not_recoverable', 'Only a verified LOCAL_LAB NEUBOX artifact can be restored')
            destination = destination or f'restore/{uuid.uuid4()}'
            workspace.safe_relative(destination)
            existing = session.scalar(
                select(RestoreRequest)
                .where(
                    RestoreRequest.backup_artifact_id == artifact.id,
                    RestoreRequest.authorized_destination == destination,
                )
                .order_by(RestoreRequest.requested_at.desc())
                .limit(1)
            )
            if existing is not None:
                if existing.status == RestoreStatus.FAILED:
                    raise LabError('destination_requires_new_request', 'A failed request destination cannot be reused')
                _refresh_artifact_recovery(session, artifact)
                session.commit()
                return {**_request_summary(existing), 'created': False, 'reused': True}
            conflicting = session.scalar(
                select(RestoreRequest).where(RestoreRequest.authorized_destination == destination).limit(1)
            )
            if conflicting is not None:
                raise LabError('destination_already_requested', 'The destination is already assigned to another restore request')
            request = RestoreRequest(
                backup_artifact_id=artifact.id,
                authorized_destination=destination,
                status=RestoreStatus.REQUESTED,
                verification_result=RestoreVerification.PENDING,
                execution_mode=ExecutionMode.LOCAL_LAB,
                provenance=ExecutionMode.LOCAL_LAB.value,
                is_demo=False,
            )
            session.add(request)
            session.flush()
            _refresh_artifact_recovery(session, artifact)
            audit.record(
                session,
                PRINCIPAL,
                'neubox.restore.requested',
                'restore_request',
                request.id,
                request_id=str(request.id),
                details={
                    'phase': PHASE,
                    'artifact_id': str(artifact.id),
                    'destination': destination,
                    'execution_mode': ExecutionMode.LOCAL_LAB.value,
                    'hold_active': workspace.hold_active(),
                    'database_executed': False,
                },
            )
            session.commit()
            session.refresh(request)
            _checkpoint(workspace, request.id, 'REQUESTED', stage='REQUESTED', artifact_id=str(artifact.id))
            return {**_request_summary(request), 'created': True, 'reused': False}


def _restore_parent(workspace, destination, *, create):
    base = workspace.restored
    try:
        base_info = os.lstat(base)
    except OSError as error:
        raise LabError('unsafe_restore_destination', 'The restore base directory is missing') from error
    if stat.S_ISLNK(base_info.st_mode) or not stat.S_ISDIR(base_info.st_mode):
        raise LabError('unsafe_restore_destination', 'The restore base directory is unsafe')
    current = base
    for part in PurePosixPath(destination).parent.parts:
        current = current / part
        if os.path.lexists(current):
            try:
                info = os.lstat(current)
            except OSError as error:
                raise LabError('unsafe_restore_destination', 'A restore destination parent cannot be inspected') from error
            if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
                raise LabError('unsafe_restore_destination', 'A restore destination parent is unsafe')
            if os.name == 'posix' and (info.st_mode & 0o077 or info.st_uid != os.geteuid()):
                raise LabError('unsafe_restore_destination', 'A restore destination parent has unsafe permissions')
            if os.name == 'posix':
                os.chmod(current, 0o700)
        elif create:
            try:
                os.mkdir(current, 0o700)
            except FileExistsError as error:
                raise LabError('unsafe_restore_destination', 'A restore destination parent appeared concurrently') from error
            except OSError as error:
                raise LabError('restore_destination_failed', 'A restore destination parent could not be created') from error
            os.chmod(current, 0o700)
        else:
            return None
    return current


def _archive_limits(workspace):
    return ArchiveLimits(
        max_members=min(1000, max(workspace.limits.max_files, 1)),
        max_files=workspace.limits.max_files,
        max_total_bytes=workspace.limits.max_source_bytes,
        max_member_bytes=workspace.limits.max_source_bytes,
        max_depth=32,
        max_ratio=100,
    )


def _file_record(entry):
    if not isinstance(entry, dict) or not isinstance(entry.get('path'), str):
        raise LabError('restore_report_invalid', 'The recovery report contains an invalid file record')
    return {
        'path': entry['path'],
        'size_bytes': int(entry.get('size_bytes', entry.get('size', 0))),
        'sha256': str(entry.get('sha256', '')),
    }


def _expected_scope(entries, directories):
    files = {}
    for entry in entries:
        record = _file_record(entry)
        if record['path'] in files:
            raise LabError('restore_report_invalid', 'The recovery report repeats a file path')
        files[record['path']] = record
    dirs = set()
    for value in directories:
        if not isinstance(value, str) or value in {'', '.'} or value.startswith('../') or '/../' in value:
            raise LabError('restore_report_invalid', 'The recovery report contains an invalid directory')
        dirs.add(value)
    return files, dirs


def _verify_tree(root, entries, directories, *, max_files, max_bytes):
    root = Path(root)
    try:
        info = os.lstat(root)
    except OSError as error:
        raise LabError('restore_tree_missing', 'The restored directory is missing') from error
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
        raise LabError('restore_tree_missing', 'The restored directory is not a real directory')
    if os.name == 'posix' and (
        (info.st_mode & 0o077) != 0 or info.st_uid != os.geteuid()
    ):
        raise LabError('restore_permission_rejected', 'The restored directory has unsafe permissions or ownership')
    files, expected_dirs = _expected_scope(entries, directories)
    seen_files = {}
    seen_dirs = set()
    total = 0
    for directory, dirnames, filenames in os.walk(root, topdown=True, followlinks=False):
        current = Path(directory)
        for name in dirnames + filenames:
            path = current / name
            entry_info = os.lstat(path)
            relative = path.relative_to(root).as_posix()
            if stat.S_ISLNK(entry_info.st_mode):
                raise LabError('restore_symlink_rejected', f'The restored tree contains a symbolic link: {relative}')
            if stat.S_ISDIR(entry_info.st_mode):
                if relative not in expected_dirs:
                    raise LabError('restore_scope_mismatch', f'The restored tree contains an unexpected directory: {relative}')
                if os.name == 'posix' and (
                    (entry_info.st_mode & 0o077) != 0 or entry_info.st_uid != os.geteuid()
                ):
                    raise LabError('restore_permission_rejected', f'The restored directory has unsafe permissions: {relative}')
                seen_dirs.add(relative)
            elif stat.S_ISREG(entry_info.st_mode):
                if relative not in files:
                    raise LabError('restore_scope_mismatch', f'The restored tree contains an unexpected file: {relative}')
                if os.name == 'posix' and (
                    (entry_info.st_mode & 0o777) != 0o600 or entry_info.st_uid != os.geteuid()
                ):
                    raise LabError('restore_permission_rejected', f'The restored file has unsafe permissions: {relative}')
                if entry_info.st_size != files[relative]['size_bytes']:
                    raise LabError('restore_size_mismatch', f'The restored file size differs: {relative}')
                digest = hashlib.sha256()
                descriptor = os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0))
                try:
                    with os.fdopen(descriptor, 'rb') as stream:
                        for block in iter(lambda: stream.read(64 * 1024), b''):
                            digest.update(block)
                finally:
                    pass
                if digest.hexdigest() != files[relative]['sha256']:
                    raise LabError('restore_checksum_mismatch', f'The restored file checksum differs: {relative}')
                total += entry_info.st_size
                if len(seen_files) + 1 > max_files or total > max_bytes:
                    raise LabError('restore_size_limit', 'The restored tree exceeds configured limits')
                seen_files[relative] = True
            else:
                raise LabError('restore_special_entry_rejected', f'The restored tree contains a special file: {relative}')
    missing_files = sorted(set(files) - set(seen_files))
    missing_dirs = sorted(set(expected_dirs) - seen_dirs)
    if missing_files or missing_dirs:
        raise LabError(
            'restore_scope_mismatch',
            'The restored tree does not match the archive inventory',
            {'missing_files': missing_files[:20], 'missing_directories': missing_dirs[:20]},
        )
    ordered = sorted(
        ({'path': path, 'size_bytes': files[path]['size_bytes'], 'sha256': files[path]['sha256']} for path in files),
        key=lambda item: item['path'],
    )
    return {
        'files': ordered,
        'directories': sorted(seen_dirs),
        'file_count': len(seen_files),
        'directory_count': len(seen_dirs),
        'bytes': total,
        'permissions_safe': True,
        'unexpected_files': [],
    }


def _report_reference(request_id):
    return f'reports/{request_id}.json'


def _write_report(workspace, request_id, body):
    reference = _report_reference(request_id)
    workspace.write_json(workspace.reports / f'{request_id}.json', body)
    return reference


def _failure_report(*, request, code, message, stage, started_at, completed_at, published, database_present=False):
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
            'duration_seconds': round((completed_at - started_at).total_seconds(), 6),
        },
        'database_executed': False,
        'database_handling': {'executed': False, 'database_artifact_present': database_present, 'database_restored': False},
        'cleanup': {'plaintext_discarded': True, 'destination_published': published, 'origin_remote_deleted': False},
        'limitations': [
            'LOCAL_LAB file recovery only; database artifacts are never executed by this restore.',
            'Origin FTPS access and primary credentials are not required or used for file recovery.',
        ],
    }


def _read_report(workspace, request_id):
    path = workspace.reports / f'{request_id}.json'
    try:
        info = os.lstat(path)
    except OSError as error:
        raise LabError('restore_report_missing', 'The recovery report is missing') from error
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
        raise LabError('restore_report_invalid', 'The recovery report must be a regular file')
    try:
        value = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError) as error:
        raise LabError('restore_report_invalid', 'The recovery report cannot be read') from error
    if not isinstance(value, dict) or value.get('schema_version') != 1 or value.get('phase') != PHASE:
        raise LabError('restore_report_invalid', 'The recovery report has an unsupported format')
    return value


def _complete_local(session, request):
    if not can_transition(RESTORE_TRANSITIONS, request.status, RestoreStatus.COMPLETED):
        raise LabError('invalid_restore_transition', 'The restore request cannot transition to COMPLETED')
    request.status = RestoreStatus.COMPLETED
    request.verification_result = RestoreVerification.VERIFIED
    request.completed_at = utcnow()
    session.flush()


def _fail_restore(workspace, request_id, *, code, message, stage, started_at, published, database_present=False):
    completed_at = utcnow()
    with _session(workspace) as session:
        request = session.get(RestoreRequest, uuid.UUID(str(request_id)))
        if request is None:
            raise LabError('restore_request_not_found', 'The restore request was not found')
        artifact = session.get(BackupArtifact, request.backup_artifact_id)
        report = _failure_report(
            request=request,
            code=code,
            message=message,
            stage=stage,
            started_at=started_at,
            completed_at=completed_at,
            published=published,
            database_present=database_present,
        )
        reference = _write_report(workspace, request.id, report)
        request.status = RestoreStatus.FAILED
        request.verification_result = RestoreVerification.FAILED
        request.result = 'failed'
        request.failure_code = code[:80]
        request.files_restored = 0
        request.bytes_restored = 0
        request.recovery_report_reference = reference
        request.completed_at = completed_at
        if artifact is not None:
            _refresh_artifact_recovery(session, artifact)
        audit.record(
            session,
            PRINCIPAL,
            'neubox.restore.failed',
            'restore_request',
            request.id,
            request_id=str(request.id),
            outcome=AuditOutcome.FAILURE,
            details={
                'phase': PHASE,
                'stage': stage,
                'failure_code': code[:80],
                'artifact_id': str(request.backup_artifact_id),
                'destination': request.authorized_destination,
                'execution_mode': ExecutionMode.LOCAL_LAB.value,
                'destination_published': published,
                'database_executed': False,
            },
        )
        session.commit()
        session.refresh(request)
        _checkpoint(workspace, request.id, 'FAILED', stage='FAILED', code=code[:80], message=message[:500], artifact_id=str(request.backup_artifact_id))
        return {
            **_request_summary(request),
            'status': 'FAILED',
            'failure': {'code': code[:80], 'message': message[:500], 'stage': stage, 'destination_published': published},
            'executed': False,
            'reused': False,
            'database_executed': False,
            'error': {'code': code[:80], 'message': message[:500]},
        }


def execute_restore(workspace=None, *, request_id, authorized=False):
    workspace = workspace or workspace_for_cli()
    workspace.ensure_layout()
    workspace.ensure_authorized(authorized)
    try:
        request_uuid = uuid.UUID(str(request_id))
    except (TypeError, ValueError) as error:
        raise LabError('invalid_request_id', 'The restore request identifier must be a UUID') from error
    with workspace.exclusive_run():
        with _session(workspace) as session:
            request = session.get(RestoreRequest, request_uuid)
            if request is None:
                raise LabError('restore_request_not_found', 'The restore request was not found')
            if request.execution_mode != ExecutionMode.LOCAL_LAB:
                raise LabError('restore_mode_unsupported', 'Only LOCAL_LAB restore requests are supported')
            if request.status == RestoreStatus.COMPLETED:
                artifact = session.get(BackupArtifact, request.backup_artifact_id)
                return {
                    **_request_summary(request),
                    'artifact': _artifact_summary(artifact) if artifact is not None else None,
                    'executed': False,
                    'reused': True,
                    'database_executed': False,
                }
            if request.status == RestoreStatus.FAILED:
                raise LabError('restore_not_retryable', 'A failed restore request cannot be retried')
            if request.status not in {RestoreStatus.REQUESTED, RestoreStatus.VALIDATING, RestoreStatus.READY}:
                raise LabError('restore_not_ready', 'The restore request is not executable in its current state')
            artifact = session.get(BackupArtifact, request.backup_artifact_id)
            if artifact is None or not _eligible_artifact(artifact):
                raise LabError('artifact_not_recoverable', 'The linked artifact is not recoverable in LOCAL_LAB')
            backup_id = str(artifact.id)
            backup_type = artifact.backup_type
            expected_sha256 = artifact.sha256
            expected_size = artifact.size_bytes
            destination = workspace.safe_relative(request.authorized_destination)
            final_path = workspace.restored / destination
            if os.path.lexists(final_path):
                raise LabError('destination_already_exists', 'The restore destination already exists; no file was replaced')
            _restore_parent(workspace, destination, create=False)

        started_wall = utcnow()
        stage = 'PREFLIGHT'
        published = False
        database_present = False
        decrypt_dir = None
        extract_dir = None
        final_path = workspace.restored / destination
        try:
            with _session(workspace) as session:
                request = session.get(RestoreRequest, request_uuid)
                if request.status == RestoreStatus.REQUESTED:
                    transition_restore(session, request, RestoreStatus.VALIDATING)
                request.started_at = request.started_at or started_wall
                session.commit()
            _checkpoint(workspace, request_uuid, 'VALIDATING', stage='VALIDATING', artifact_id=backup_id)

            trust = _read_trust(workspace)
            recovery_key = _read_recovery_key(workspace)
            info = _verify_package_with_trust(workspace, trust, backup_id)
            manifest = info['manifest']
            if (
                info['manifest_sha256'] != expected_sha256
                or info['manifest_size'] != expected_size
                or JobType(manifest['backup_type']) != backup_type
            ):
                raise LabError('artifact_verification_mismatch', 'The package does not match the catalog artifact')
            artifacts_by_name = {entry['name']: entry for entry in manifest['artifacts']}
            if FILES_ARTIFACT not in artifacts_by_name:
                raise LabError('database_only_restore_unsupported', 'The package has no files.zip artifact; database restore is not executed')
            database_present = DATABASE_ARTIFACT in artifacts_by_name
            files_record = artifacts_by_name[FILES_ARTIFACT]
            artifact_rows = {row['name']: row for row in info['summary']['artifacts']}
            if FILES_ARTIFACT not in artifact_rows:
                raise LabError('artifact_verification_mismatch', 'The verified files artifact is absent from the package summary')
            stage = 'READY'
            with _session(workspace) as session:
                request = session.get(RestoreRequest, request_uuid)
                transition_restore(session, request, RestoreStatus.READY)
                session.commit()
            _checkpoint(workspace, request_uuid, 'READY', stage='READY', artifact_id=backup_id)

            account = info['account']
            verifier = PackageVerifier(signing_keys=account['signing_keys'])
            decrypt_dir = workspace.staging / f'neubox-decrypt-{uuid.uuid4()}'
            stage = 'DECRYPT'
            decrypted = verifier.verify_and_decrypt(
                workspace.packages / backup_id,
                recovery_secret_key=recovery_key,
                output_dir=decrypt_dir,
                expected_job_id=backup_id,
                expected_type=None,
                expected_sequence=None,
                expected_identity=_account_identity(account),
                now=None,
            )
            decrypted_files = {item['plaintext_file']: item for item in decrypted.get('plaintext_artifacts', [])}
            if 'files.zip' not in decrypted_files:
                raise LabError('artifact_verification_mismatch', 'The decrypted package did not produce files.zip')

            with _session(workspace) as session:
                request = session.get(RestoreRequest, request_uuid)
                transition_restore(session, request, RestoreStatus.RUNNING)
                session.commit()
            _checkpoint(workspace, request_uuid, 'RUNNING', stage='RUNNING', artifact_id=backup_id)

            stage = 'EXTRACT'
            extract_dir = workspace.staging / f'neubox-extract-{uuid.uuid4()}'
            try:
                extracted = extract_zip_safely(
                    Path(decrypt_dir) / 'files.zip',
                    extract_dir,
                    limits=_archive_limits(workspace),
                )
            except ArchiveError as error:
                raise LabError('archive_invalid', str(error)) from error
            stage = 'VERIFY'
            tree = _verify_tree(
                extract_dir,
                extracted['files'],
                extracted.get('directories', []),
                max_files=workspace.limits.max_files,
                max_bytes=workspace.limits.max_source_bytes,
            )
            stage = 'PUBLISH'
            parent = _restore_parent(workspace, destination, create=True)
            if parent != final_path.parent:
                raise LabError('unsafe_restore_destination', 'The restore destination parent is inconsistent')
            workspace.publish_directory(extract_dir, final_path)
            published = True
            extract_dir = None
            stage = 'POST_VERIFY'
            final_tree = _verify_tree(
                final_path,
                tree['files'],
                tree.get('directories', []),
                max_files=workspace.limits.max_files,
                max_bytes=workspace.limits.max_source_bytes,
            )
            completed_wall = utcnow()
            report = {
                'schema_version': 1,
                'phase': PHASE,
                'status': 'COMPLETED',
                'confidence': 'VERIFIED',
                'request_id': str(request_uuid),
                'artifact_id': backup_id,
                'backup_type': manifest['backup_type'],
                'sequence_number': manifest['sequence_number'],
                'destination': destination,
                'destination_path': str(final_path),
                'execution_mode': ExecutionMode.LOCAL_LAB.value,
                'provenance': ExecutionMode.LOCAL_LAB.value,
                'source': {
                    'backup_id': backup_id,
                    'site_id': manifest['site_id'],
                    'source_id': manifest['source_id'],
                    'agent_id': manifest['agent_id'],
                    'agent_version': manifest['agent_version'],
                    'sequence_number': manifest['sequence_number'],
                    'backup_type': manifest['backup_type'],
                    'created_at_utc': manifest['created_at_utc'],
                    'completed_at_utc': manifest['completed_at_utc'],
                },
                'trust': {
                    'account_id': info['account_id'],
                    'signing_key_id': info['summary']['signing_key_id'],
                    'encryption_key_id': info['summary']['encryption_key_id'],
                    'manifest_sha256': info['manifest_sha256'],
                    'manifest_size': info['manifest_size'],
                    'package_reference': f'packages/{backup_id}',
                    'receipt_id': info['ack']['receipt_id'],
                    'ack_reference': f'acks/{info["account_id"]}-{backup_id}.json',
                    'ack_verified': True,
                    'verify_and_decrypt_verified': True,
                },
                'inventory': {
                    'files': final_tree['files'],
                    'directories': final_tree['directories'],
                    'file_count': final_tree['file_count'],
                    'directory_count': final_tree['directory_count'],
                    'bytes': final_tree['bytes'],
                    'artifact_name': FILES_ARTIFACT,
                    'artifact_plaintext_name': 'files.zip',
                    'artifact_plaintext_size_bytes': files_record['plaintext_size_bytes'],
                },
                'verification': {
                    'package_verified': True,
                    'signature': 'VERIFIED',
                    'manifest': 'VERIFIED',
                    'authenticity': 'VERIFIED',
                    'decryption': 'VERIFIED',
                    'checksum': 'VERIFIED',
                    'archive': 'VERIFIED',
                    'path_safety': 'VERIFIED',
                    'permissions': 'VERIFIED',
                    'physical_restore': 'VERIFIED',
                    'tree_matches_manifest': True,
                    'unexpected_files': [],
                },
                'source_independence': {
                    'origin_ftps_used': False,
                    'origin_ftps_credentials_required': False,
                    'origin_private_signing_key_used': False,
                    'source_files_used': False,
                    'primary_credentials_used': False,
                    'local_package_and_recovery_key_only': True,
                },
                'database_handling': {
                    'executed': False,
                    'database_artifact_present': database_present,
                    'database_restored': False,
                    'plaintext_present_on_disk_during_restore': database_present,
                    'retained': False,
                    'note': 'Database artifacts are never executed or imported by this files-only restore.',
                },
                'limits': {
                    'max_restored_bytes': workspace.limits.max_source_bytes,
                    'max_files': workspace.limits.max_files,
                    'max_lab_bytes': workspace.limits.max_lab_bytes,
                    'archive_max_members': _archive_limits(workspace).max_members,
                    'archive_max_total_bytes': _archive_limits(workspace).max_total_bytes,
                    'archive_max_member_bytes': _archive_limits(workspace).max_member_bytes,
                    'archive_max_ratio': _archive_limits(workspace).max_ratio,
                },
                'timing': {
                    'started_at': _iso(started_wall),
                    'completed_at': _iso(completed_wall),
                    'duration_seconds': round((completed_wall - started_wall).total_seconds(), 6),
                },
                'cleanup': {
                    'plaintext_discarded': True,
                    'origin_remote_deleted': False,
                    'destination_published': True,
                },
                'limitations': [
                    'LOCAL_LAB file recovery only; database artifacts are never executed by this restore.',
                    'Origin FTPS access and primary credentials are not required or used for file recovery.',
                    'Recovery verifies physical files and hashes; application-level business validation is out of scope.',
                ],
                'report_reference': _report_reference(request_uuid),
                'database_executed': False,
                'physical_restore_verified': True,
            }
            reference = _write_report(workspace, request_uuid, report)
            with _session(workspace) as session:
                request = session.get(RestoreRequest, request_uuid)
                artifact = session.get(BackupArtifact, request.backup_artifact_id)
                stage = 'COMPLETE'
                _complete_local(session, request)
                request.files_restored = final_tree['file_count']
                request.bytes_restored = final_tree['bytes']
                request.result = 'neubox_files_restore_verified'
                request.failure_code = None
                request.recovery_report_reference = reference
                if artifact is not None:
                    _refresh_artifact_recovery(session, artifact)
                audit.record(
                    session,
                    PRINCIPAL,
                    'neubox.restore.completed',
                    'restore_request',
                    request.id,
                    request_id=str(request.id),
                    details={
                        'phase': PHASE,
                        'artifact_id': backup_id,
                        'destination': destination,
                        'files_restored': final_tree['file_count'],
                        'bytes_restored': final_tree['bytes'],
                        'execution_mode': ExecutionMode.LOCAL_LAB.value,
                        'database_executed': False,
                        'database_restored': False,
                        'origin_ftps_used': False,
                        'duration_seconds': report['timing']['duration_seconds'],
                    },
                )
                session.commit()
                session.refresh(request)
                result = {
                    **_request_summary(request),
                    'artifact_id': backup_id,
                    'executed': True,
                    'reused': False,
                    'database_executed': False,
                    'files_restored': final_tree['file_count'],
                    'bytes_restored': final_tree['bytes'],
                    'report_path': reference,
                    'verification': report['verification'],
                }
            _checkpoint(
                workspace,
                request_uuid,
                'COMPLETED',
                stage='COMPLETED',
                artifact_id=backup_id,
                files_restored=final_tree['file_count'],
                bytes_restored=final_tree['bytes'],
            )
            return result
        except Exception as error:  # noqa: BLE001
            code = getattr(error, 'code', None)
            message = getattr(error, 'message', None)
            if not isinstance(code, str) or not code:
                code = error_summary(error)['code']
            if not isinstance(message, str) or not message:
                message = str(error)
            published_here = published
            if published_here and extract_dir is None:
                try:
                    shutil.rmtree(final_path)
                except OSError:
                    pass
            return _fail_restore(
                workspace,
                request_uuid,
                code=code,
                message=message,
                stage=stage,
                started_at=started_wall,
                published=published_here,
                database_present=database_present,
            )
        finally:
            for leftover in (extract_dir, decrypt_dir):
                if leftover is not None and os.path.lexists(leftover):
                    shutil.rmtree(leftover, ignore_errors=True)


def verify_restore(workspace=None, *, request_id):
    workspace = workspace or workspace_for_cli()
    workspace.ensure_layout()
    try:
        request_uuid = uuid.UUID(str(request_id))
    except (TypeError, ValueError) as error:
        raise LabError('invalid_request_id', 'The restore request identifier must be a UUID') from error
    with _session(workspace) as session:
        request = session.get(RestoreRequest, request_uuid)
        if request is None:
            raise LabError('restore_request_not_found', 'The restore request was not found')
        if request.status != RestoreStatus.COMPLETED:
            raise LabError('restore_not_completed', 'Only a completed restore request can be verified')
        artifact = session.get(BackupArtifact, request.backup_artifact_id)
        if artifact is None or artifact.id != request.backup_artifact_id or not _eligible_artifact(artifact):
            raise LabError('artifact_not_found', 'The linked artifact is missing or not recoverable')
        report = _read_report(workspace, request_uuid)
        if (
            report.get('status') != 'COMPLETED'
            or report.get('request_id') != str(request_uuid)
            or report.get('artifact_id') != str(artifact.id)
            or report.get('destination') != request.authorized_destination
        ):
            raise LabError('restore_report_invalid', 'The recovery report does not belong to the completed request')
        trust = _read_trust(workspace)
        info = _verify_package_with_trust(workspace, trust, str(artifact.id))
        if (
            info['manifest_sha256'] != artifact.sha256
            or info['manifest_size'] != artifact.size_bytes
            or JobType(info['manifest']['backup_type']) != artifact.backup_type
        ):
            raise LabError('artifact_verification_mismatch', 'The package no longer matches the catalog artifact')
        report_trust = report.get('trust')
        if (
            not isinstance(report_trust, dict)
            or report_trust.get('manifest_sha256') != info['manifest_sha256']
            or report_trust.get('manifest_size') != info['manifest_size']
            or report_trust.get('receipt_id') != info['ack']['receipt_id']
            or report_trust.get('account_id') != info['account_id']
            or report_trust.get('ack_verified') is not True
        ):
            raise LabError('restore_report_invalid', 'The recovery report trust evidence differs from the verified package')
        inventory = report.get('inventory')
        if not isinstance(inventory, dict):
            raise LabError('restore_report_invalid', 'The recovery report has no verified inventory')
        files = inventory.get('files')
        directories = inventory.get('directories', [])
        if not isinstance(files, list) or not isinstance(directories, list):
            raise LabError('restore_report_invalid', 'The recovery report inventory is invalid')
        files_artifact = next(
            (entry for entry in info['manifest']['artifacts'] if entry['name'] == FILES_ARTIFACT),
            None,
        )
        if files_artifact is None or inventory.get('artifact_plaintext_size_bytes') != files_artifact['plaintext_size_bytes']:
            raise LabError('restore_report_invalid', 'The recovery report file artifact size differs from the manifest')
        destination = workspace.safe_relative(report['destination'])
        tree = _verify_tree(
            workspace.restored / destination,
            files,
            directories,
            max_files=workspace.limits.max_files,
            max_bytes=workspace.limits.max_source_bytes,
        )
        if (
            tree['file_count'] != request.files_restored
            or tree['bytes'] != request.bytes_restored
            or tree['file_count'] != inventory.get('file_count')
            or tree['bytes'] != inventory.get('bytes')
        ):
            raise LabError('restore_inventory_mismatch', 'The restored tree differs from the recovery report')
        return {
            'status': 'PASS',
            'phase': PHASE,
            'request_id': str(request_uuid),
            'artifact_id': str(artifact.id),
            'destination': destination,
            'status_code': request.status.value,
            'verification_result': request.verification_result.value,
            'files_verified': tree['file_count'],
            'bytes_verified': tree['bytes'],
            'directory_count': tree['directory_count'],
            'permissions_safe': tree['permissions_safe'],
            'sha256_verified': True,
            'package_verified': True,
            'ack_verified': True,
            'manifest_sha256': info['manifest_sha256'],
            'receipt_id': info['ack']['receipt_id'],
            'report_reference': request.recovery_report_reference,
            'database_executed': False,
            'application_recovery_claimed': False,
            'origin_ftps_used': False,
            'hold_active': workspace.hold_active(),
        }


def restore_status(workspace=None):
    workspace = workspace or workspace_for_cli()
    workspace.ensure_layout()
    base = {
        'status': 'OK',
        'phase': PHASE,
        'root': str(workspace.root),
        'database': str(workspace.database_path),
        'repository': str(workspace.repository),
        'trust_configured': workspace.trust_metadata.is_file(),
        'recovery_key_present': workspace.recovery_key.is_file(),
        'hold_active': workspace.hold_active(),
    }
    if not workspace.database_path.is_file():
        return {**base, 'artifact_count': 0, 'request_count': 0, 'requests': [], 'requests_by_status': {}}
    with _session(workspace) as session:
        artifacts = session.scalars(select(BackupArtifact).order_by(BackupArtifact.created_at)).all()
        requests = session.scalars(select(RestoreRequest).order_by(RestoreRequest.requested_at)).all()
        counts = {}
        for request in requests:
            counts[request.status.value] = counts.get(request.status.value, 0) + 1
        summaries = []
        for request in requests:
            report_path = workspace.reports / f'{request.id}.json'
            destination_relative = workspace.safe_relative(request.authorized_destination)
            destination_path = workspace.restored / destination_relative
            summaries.append(
                {
                    **_request_summary(request),
                    'report_present': report_path.is_file(),
                    'report_sha256': workspace.sha256_file(report_path) if report_path.is_file() else None,
                    'destination_exists': os.path.lexists(destination_path),
                    'destination_verified_by_status': False,
                }
            )
    return {
        **base,
        'artifact_count': len(artifacts),
        'eligible_artifact_count': sum(1 for artifact in artifacts if _eligible_artifact(artifact)),
        'request_count': len(requests),
        'requests': summaries,
        'requests_by_status': counts,
        'database_executed': False,
        'physical_restore_evidence_requires_verify': True,
    }


def _parser():
    parser = argparse.ArgumentParser(prog='backup-sentinel-neubox-lab')
    parser.add_argument('--root', help='Optional neubox directory under the repository .lab directory')
    subparsers = parser.add_subparsers(dest='command', required=True)

    prepare = subparsers.add_parser('prepare', help='Install NEUBOX trust metadata and the recovery private key in the isolated lab')
    prepare.add_argument('--worker-config', required=True)
    prepare.add_argument('--recovery-key', required=True)
    prepare.add_argument('--authorized', action='store_true', help='Explicit one-shot hold authorization')

    sync = subparsers.add_parser('sync', help='Run the NEUBOX worker once, verify locally and register packages in the catalog')
    sync.add_argument('--worker-config', required=True)
    sync.add_argument('--authorized', action='store_true', help='Explicit one-shot hold authorization')

    subparsers.add_parser('artifacts', help='List registered NEUBOX artifacts')
    subparsers.add_parser('verify-packages', help='Re-verify registered packages and acknowledgements without network access')

    request = subparsers.add_parser('request', help='Create a LOCAL_LAB file restore request')
    request.add_argument('--artifact-id', required=True)
    request.add_argument('--destination', help='Destination under restored/; defaults to restore/<uuid>')
    request.add_argument('--authorized', action='store_true', help='Explicit one-shot hold authorization')

    execute = subparsers.add_parser('execute', help='Execute one file restore request')
    execute.add_argument('--request-id', required=True)
    execute.add_argument('--authorized', action='store_true', help='Explicit one-shot hold authorization')

    verify = subparsers.add_parser('verify', help='Re-verify a completed restore from the local package and final directory')
    verify.add_argument('--request-id', required=True)
    subparsers.add_parser('status', help='Read-only NEUBOX laboratory status')
    return parser


def main(argv=None):
    os.umask(0o077)
    args = _parser().parse_args(argv)
    try:
        workspace = workspace_for_cli(args.root)
        if args.command == 'prepare':
            result = prepare_neubox_lab(
                workspace,
                worker_config=args.worker_config,
                recovery_key_file=args.recovery_key,
                authorized=args.authorized,
            )
        elif args.command == 'sync':
            result = sync_neubox_packages(workspace, worker_config=args.worker_config, authorized=args.authorized)
        elif args.command == 'artifacts':
            result = list_neubox_artifacts(workspace)
        elif args.command == 'verify-packages':
            result = verify_neubox_packages(workspace)
        elif args.command == 'request':
            result = create_restore_request(
                workspace,
                artifact_id=args.artifact_id,
                destination=args.destination,
                authorized=args.authorized,
            )
        elif args.command == 'execute':
            result = execute_restore(workspace, request_id=args.request_id, authorized=args.authorized)
        elif args.command == 'verify':
            result = verify_restore(workspace, request_id=args.request_id)
        else:
            result = restore_status(workspace)
        _print(result)
        failed = False
        if args.command in {'sync', 'verify-packages'}:
            failed = result.get('status') != 'OK'
        elif args.command == 'execute':
            failed = result.get('status') == 'FAILED'
        elif args.command == 'verify':
            failed = result.get('status') != 'PASS'
        return 1 if failed else 0
    except LabError as error:
        _print(
            {
                'status': 'ERROR',
                'phase': PHASE,
                'code': error.code,
                'message': error.message,
                'details': error.details,
            },
            stream=sys.stderr,
        )
        return 2 if error.code in {'hold_active', 'lab_busy'} else 1
    except NeuboxError as error:
        summary = error_summary(error)
        _print({'status': 'ERROR', 'phase': PHASE, **summary, 'details': {}}, stream=sys.stderr)
        return 1
    except (ValueError, OSError) as error:
        _print({'status': 'ERROR', 'phase': PHASE, 'code': 'invalid_argument', 'message': str(error)}, stream=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
