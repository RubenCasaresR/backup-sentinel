"""Phase 9.3 integral file and MariaDB recovery-set orchestration."""
from __future__ import annotations

import argparse
import configparser
import csv
import hashlib
import io
import json
import os
import re
import shutil
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import select

import backend.app.models  # noqa: F401 - registers every model on Base.metadata
from backend.app.core.time import as_utc, utcnow
from backend.app.lab.database_engine import (
    create_database_job,
    create_database_recovery_request,
    execute_database_recovery,
    prepare_database_lab,
    run_database_backup,
)
from backend.app.lab.database_tools import (
    load_database_config,
    run_query,
)
from backend.app.lab.phase93_workspace import (
    PHASE93_CAPTURE_LABEL,
    PHASE93_DATABASE,
    PHASE93_FILE_FIXTURE,
    PHASE93_ROOT,
    PHASE93_SYSTEM_ID,
    PHASE93_TRUST_FILENAME,
    Phase93DatabaseWorkspace,
    Phase93FileRecoveryWorkspace,
    Phase93FileWorkspace,
)
from backend.app.lab.recovery_engine import (
    _copy_source_bundle,
    _verify_local_bundle,
    create_recovery_request,
    execute_recovery,
)
from backend.app.lab.recovery_set import (
    RECOVERY_SET_SIGNATURE,
    build_recovery_set,
    copy_recovery_set,
    verify_recovery_set,
)
from backend.app.lab.secure import (
    _bootstrap_records,
    _copy_regular,
    _open_workspace_database,
    _refresh_storage,
    build_secure_package,
    ensure_keys,
    publish_final_artifact,
    verify_final_artifact,
    verify_secure_bundle,
)
from backend.app.lab.workspace import LabError
from backend.app.models.entities import (
    BackupArtifact,
    BackupJob,
    DatabaseBackupMetadata,
    HostingAccount,
    StorageLocation,
    System,
)
from backend.app.models.enums import (
    AccountStatus,
    AuthenticityStatus,
    CatalogStatus,
    ConnectionProtocol,
    Criticality,
    EncryptionStatus,
    ExecutionMode,
    JobStatus,
    JobType,
    RecoveryStatus,
    SystemStatus,
    SystemType,
    VerificationStatus,
)
from backend.app.security import validation
from sentinel_core.durable import atomic_bytes

PHASE = '9.3'
PHASE93_CONFIG = 'phase93.json'
TRUST_PIN = 'recovery-set-trust.json'
KEY_CUSTODY = 'key-custody'
KEY_CUSTODY_RECOVERY = 'recovery'


@contextmanager
def _session(workspace):
    engine, factory = _open_workspace_database(workspace)
    try:
        with factory() as session:
            yield session
    finally:
        engine.dispose()


def _iso(value):
    return as_utc(value).isoformat() if value is not None else None


def _ensure_private_dir(path):
    path = Path(path)
    if path.exists():
        if path.is_symlink() or not path.is_dir():
            raise LabError('phase93_path_unsafe', 'A Phase 9.3 directory is missing or unsafe')
    else:
        path.mkdir(mode=0o700, parents=True, exist_ok=False)
    os.chmod(path, 0o700)
    return path


def _write_json(path, payload):
    atomic_bytes(Path(path), (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + '\n').encode('utf-8'))
    os.chmod(path, 0o600)


def _read_json(path, code='phase93_metadata_invalid'):
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise LabError(code, 'A Phase 9.3 metadata file is missing or unsafe')
    try:
        value = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError) as error:
        raise LabError(code, 'A Phase 9.3 metadata file is invalid') from error
    if not isinstance(value, dict):
        raise LabError(code, 'A Phase 9.3 metadata file is invalid')
    return value


def _sha256(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(64 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _install_file(source, destination, *, max_bytes=16 * 1024 * 1024):
    source = Path(source)
    destination = Path(destination)
    if destination.exists() or destination.is_symlink():
        if destination.is_symlink() or not destination.is_file():
            raise LabError('phase93_key_conflict', 'A Phase 9.3 credential path is missing or unsafe')
        if _sha256(source) != _sha256(destination):
            raise LabError('phase93_key_conflict', 'A Phase 9.3 credential conflicts with the installed authority')
        os.chmod(destination, 0o600)
        return False
    _copy_regular(source, destination, max_bytes=max_bytes)
    return True


def _copy_fixture_tree(source_root, destination_root):
    source_root = Path(source_root)
    destination_root = Path(destination_root)
    if source_root.is_symlink() or not source_root.is_dir():
        raise LabError('phase93_fixture_missing', 'The Phase 9.3 file fixture is missing or unsafe')
    _ensure_private_dir(destination_root)
    copied = 0
    for directory, dirnames, filenames in os.walk(source_root, topdown=True, followlinks=False):
        current = Path(directory)
        relative = current.relative_to(source_root)
        target = destination_root / relative
        _ensure_private_dir(target)
        for name in sorted(dirnames):
            child = current / name
            if child.is_symlink() or not child.is_dir():
                raise LabError('phase93_fixture_unsafe', 'The Phase 9.3 file fixture contains an unsafe directory')
        for name in sorted(filenames):
            source = current / name
            if source.is_symlink() or not source.is_file():
                raise LabError('phase93_fixture_unsafe', 'The Phase 9.3 file fixture contains an unsafe file')
            destination = target / name
            if destination.exists() or destination.is_symlink():
                if destination.is_symlink() or not destination.is_file() or _sha256(source) != _sha256(destination):
                    raise LabError('phase93_fixture_conflict', 'The Phase 9.3 file fixture conflicts with the capture source')
                os.chmod(destination, 0o600)
            else:
                _copy_regular(source, destination, max_bytes=1024 * 1024)
                copied += 1
    return copied


def _install_authority(source_workspace, target_workspace, *, include_origin_private=False):
    source_workspace.ensure_layout()
    target_workspace.ensure_layout()
    source_workspace.ensure_authorized(True)
    target_workspace.ensure_authorized(True)
    copied = {}
    pairs = {
        'trusted_public': (source_workspace.trust / PHASE93_TRUST_FILENAME, target_workspace.trust / PHASE93_TRUST_FILENAME),
        'receiver_identity': (source_workspace.receiver_keys / 'identity.agekey', target_workspace.receiver_keys / 'identity.agekey'),
        'recipient': (source_workspace.receiver_keys / 'recipient.txt', target_workspace.receiver_keys / 'recipient.txt'),
    }
    if include_origin_private:
        pairs['origin_private'] = (
            source_workspace.origin_keys / 'signing-private.pem',
            target_workspace.origin_keys / 'signing-private.pem',
        )
        pairs['origin_public'] = (
            source_workspace.origin_keys / 'signing-public.pem',
            target_workspace.origin_keys / 'signing-public.pem',
        )
    for label, (source, destination) in pairs.items():
        if source.is_symlink() or not source.is_file():
            raise LabError('phase93_key_missing', f'The Phase 9.3 authority is missing its {label} material')
        copied[label] = _install_file(source, destination)
    metadata = {
        'schema_version': 1,
        'phase': PHASE,
        'public_key_sha256': _sha256(target_workspace.trust / PHASE93_TRUST_FILENAME),
        'recipient_sha256': _sha256(target_workspace.receiver_keys / 'recipient.txt'),
        'recovery_identity_present': (target_workspace.receiver_keys / 'identity.agekey').is_file(),
        'origin_private_key_present': (target_workspace.origin_keys / 'signing-private.pem').is_file(),
        'copied': copied,
    }
    target_workspace.write_json(target_workspace.keys / 'phase93-key-provenance.json', metadata)
    return metadata


def _bootstrap_common_system(workspace):
    workspace.ensure_layout()
    workspace.ensure_authorized(True)
    with _session(workspace) as session:
        account = session.scalar(
            select(HostingAccount).where(
                HostingAccount.name == workspace.account_name,
                HostingAccount.provider == 'LOCAL_LAB',
            )
        )
        if account is None:
            account = HostingAccount(
                name=workspace.account_name,
                provider='LOCAL_LAB',
                host='127.0.0.1',
                connection_protocol=ConnectionProtocol.FTPS,
                credentials_reference=workspace.credentials_reference,
                status=AccountStatus.ACTIVE,
                is_demo=False,
            )
            session.add(account)
            session.flush()
        system = session.scalar(
            select(System).where(
                System.hosting_account_id == account.id,
                System.name == workspace.system_name,
            )
        )
        if system is None:
            system = System(
                id=uuid.UUID(PHASE93_SYSTEM_ID),
                hosting_account_id=account.id,
                name=workspace.system_name,
                domain=workspace.system_domain,
                system_type=SystemType.APPLICATION,
                description=workspace.system_description,
                authorized_directories=list(getattr(workspace, 'authorized_directories', ['source'])),
                database_references=list(getattr(workspace, 'database_references', [])),
                criticality=Criticality.LOW,
                status=SystemStatus.ACTIVE,
                is_demo=False,
            )
            session.add(system)
            session.flush()
        elif system.id != uuid.UUID(PHASE93_SYSTEM_ID):
            raise LabError('phase93_system_conflict', 'A Phase 9.3 catalog already contains another system identity')
        system.authorized_directories = list(getattr(workspace, 'authorized_directories', ['source']))
        system.database_references = list(getattr(workspace, 'database_references', []))
        system.description = workspace.system_description
        _account, system, location = _bootstrap_records(session, workspace)
        if system.id != uuid.UUID(PHASE93_SYSTEM_ID):
            raise LabError('phase93_system_conflict', 'The Phase 9.3 system identity could not be preserved')
        _refresh_storage(session, workspace, location)
        session.commit()
        return {
            'account_id': str(account.id),
            'system_id': str(system.id),
            'location_id': str(location.id),
        }


def _export_key_custody(file_workspace, root):
    custody_root = Path(root) / KEY_CUSTODY
    recovery_root = custody_root / KEY_CUSTODY_RECOVERY
    _ensure_private_dir(custody_root)
    _ensure_private_dir(recovery_root)
    copied = {}
    for name, source, destination in (
        ('identity', file_workspace.receiver_keys / 'identity.agekey', recovery_root / 'identity.agekey'),
        ('recipient', file_workspace.receiver_keys / 'recipient.txt', recovery_root / 'recipient.txt'),
        ('trust', file_workspace.trust / PHASE93_TRUST_FILENAME, recovery_root / PHASE93_TRUST_FILENAME),
    ):
        if source.is_symlink() or not source.is_file():
            raise LabError('phase93_key_missing', f'The Phase 9.3 key custody source is missing: {name}')
        copied[name] = _install_file(source, destination)
    metadata = {
        'schema_version': 1,
        'phase': PHASE,
        'recovery_identity_present': True,
        'origin_signing_private_key_present': False,
        'trust_public_sha256': _sha256(recovery_root / PHASE93_TRUST_FILENAME),
        'recipient_sha256': _sha256(recovery_root / 'recipient.txt'),
        'copied': copied,
        'limitations': [
            'La custodia esta en otro directorio del mismo dispositivo; no es una copia fisica independiente.',
            'No se copian claves privadas de firma del origen.',
        ],
    }
    _write_json(custody_root / 'key-custody.json', metadata)
    return metadata


def prepare_phase93(root=None, *, authorized=False):
    root = Path(root) if root is not None else PHASE93_ROOT
    _ensure_private_dir(root)
    for name in ('config', 'recovery-sets', 'isolated-copy', 'reports', 'logs', 'evidence'):
        _ensure_private_dir(root / name)
    file_workspace = Phase93FileWorkspace(root=root / 'capture' / 'files')
    database_workspace = Phase93DatabaseWorkspace(root=root / 'capture' / 'database')
    file_workspace.ensure_layout()
    file_workspace.ensure_authorized(authorized)
    ensure_keys(file_workspace)
    _copy_fixture_tree(PHASE93_FILE_FIXTURE, file_workspace.source)
    _bootstrap_common_system(file_workspace)
    database_workspace.ensure_layout()
    database_workspace.ensure_authorized(authorized)
    _install_authority(file_workspace, database_workspace, include_origin_private=True)
    _bootstrap_common_system(database_workspace)
    database_prepared = prepare_database_lab(database_workspace, authorized=True)
    custody = _export_key_custody(file_workspace, root)
    trust_sha256 = _sha256(file_workspace.trust / PHASE93_TRUST_FILENAME)
    config = {
        'schema_version': 1,
        'phase': PHASE,
        'system_id': PHASE93_SYSTEM_ID,
        'capture_label': PHASE93_CAPTURE_LABEL,
        'database': PHASE93_DATABASE,
        'root': str(root),
        'created_at': utcnow().isoformat(),
        'execution_mode': ExecutionMode.LOCAL_LAB.value,
        'file_fixture_files': len([path for path in file_workspace.source.rglob('*') if path.is_file()]),
        'database_fixture': database_prepared['fixture'],
        'trust_sha256': trust_sha256,
        'limits': {
            'file_max_bytes': file_workspace.limits.max_source_bytes,
            'file_max_files': file_workspace.limits.max_files,
            'database_max_dump_bytes': database_workspace.limits.max_dump_bytes,
        },
    }
    _write_json(root / 'config' / PHASE93_CONFIG, config)
    _write_json(
        root / 'config' / TRUST_PIN,
        {
            'schema_version': 1,
            'phase': PHASE,
            'trust_sha256': trust_sha256,
            'trusted_public_reference': f'{KEY_CUSTODY}/{KEY_CUSTODY_RECOVERY}/{PHASE93_TRUST_FILENAME}',
            'created_at': utcnow().isoformat(),
            'pinned': True,
        },
    )
    return {
        'status': 'PREPARED',
        'phase': PHASE,
        'root': str(root),
        'system_id': PHASE93_SYSTEM_ID,
        'capture_label': PHASE93_CAPTURE_LABEL,
        'hold_active': file_workspace.hold_active(),
        'file_fixture': str(file_workspace.source.relative_to(root)),
        'database_fixture': database_prepared['fixture'],
        'key_custody': 'PRIVATE_LOCAL_PATH',
        'origin_signing_private_key_present': True,
        'trust_sha256': trust_sha256,
        'custody': custody,
        'maria_instances_started': 0,
    }


def capture_files(root=None, *, authorized=False):
    root = Path(root) if root is not None else PHASE93_ROOT
    workspace = Phase93FileWorkspace(root=root / 'capture' / 'files')
    workspace.ensure_layout()
    workspace.ensure_authorized(authorized)
    _copy_fixture_tree(PHASE93_FILE_FIXTURE, workspace.source)
    _bootstrap_common_system(workspace)
    keys = ensure_keys(workspace)
    scan = workspace.scan_source()
    workspace.check_capacity(scan.total_bytes)
    backup_id = str(uuid.uuid4())
    job_id = str(uuid.uuid4())
    started = utcnow()
    started_monotonic = time.monotonic()
    package = build_secure_package(
        workspace,
        scan,
        backup_id=backup_id,
        job_id=job_id,
        system_id=PHASE93_SYSTEM_ID,
        run_key=f'phase93:{PHASE93_CAPTURE_LABEL}:files',
        keys=keys,
    )
    final_dir = publish_final_artifact(
        workspace,
        package.bundle_dir,
        package.manifest_path,
        package.manifest_signature_path,
        backup_id,
        max_bytes=workspace.limits.max_source_bytes + 64 * 1024,
    )
    verification = verify_final_artifact(workspace, backup_id)
    completed = utcnow()
    duration = round(max(time.monotonic() - started_monotonic, 0.0), 3)
    with _session(workspace) as session:
        account = session.scalar(
            select(HostingAccount).where(
                HostingAccount.name == workspace.account_name,
                HostingAccount.provider == 'LOCAL_LAB',
            )
        )
        system = session.get(System, uuid.UUID(PHASE93_SYSTEM_ID))
        location = session.scalar(select(StorageLocation).where(StorageLocation.name == workspace.storage_name))
        if account is None or system is None or location is None:
            raise LabError('phase93_catalog_incomplete', 'The Phase 9.3 file catalog is incomplete')
        job = BackupJob(
            id=uuid.UUID(job_id),
            system_id=system.id,
            policy_id=None,
            backup_artifact_id=None,
            job_type=JobType.FILES,
            requested_at=started,
            status=JobStatus.COMPLETED,
            priority=50,
            attempts=1,
            started_at=started,
            finished_at=completed,
            result='phase93_integral_file_capture_verified',
            execution_mode=ExecutionMode.LOCAL_LAB,
            is_demo=False,
        )
        session.add(job)
        session.flush()
        artifact = BackupArtifact(
            id=uuid.UUID(backup_id),
            system_id=system.id,
            hosting_account_id=account.id,
            storage_location_id=location.id,
            backup_type=JobType.FILES,
            agent_identity=f"{verification.manifest['agent_id']}/{verification.manifest['agent_version']}",
            size_bytes=verification.manifest['artifact']['size_bytes'],
            sha256=verification.manifest['artifact']['sha256'],
            encryption_status=EncryptionStatus.ENCRYPTED,
            authenticity_status=AuthenticityStatus.VERIFIED,
            verification_status=VerificationStatus.VERIFIED,
            catalog_status=CatalogStatus.VERIFIED,
            recovery_status=RecoveryStatus.NOT_REQUESTED,
            storage_reference=f'{backup_id}/payload.age',
            manifest_version=verification.manifest['agent_version'],
            key_id=verification.manifest['encryption']['key_id'],
            manifest_valid=True,
            physical_expected=True,
            last_verified_at=completed,
            execution_mode=ExecutionMode.LOCAL_LAB,
            is_demo=False,
        )
        session.add(artifact)
        session.flush()
        job.backup_artifact_id = artifact.id
        _refresh_storage(session, workspace, location)
        session.commit()
        report = {
            'schema_version': 1,
            'phase': PHASE,
            'status': 'COMPLETED',
            'role': 'files',
            'artifact_id': backup_id,
            'job_id': job_id,
            'system_id': PHASE93_SYSTEM_ID,
            'capture_label': PHASE93_CAPTURE_LABEL,
            'execution_mode': ExecutionMode.LOCAL_LAB.value,
            'provenance': ExecutionMode.LOCAL_LAB.value,
            'artifact': {
                'size_bytes': verification.manifest['artifact']['size_bytes'],
                'sha256': verification.manifest['artifact']['sha256'],
                'manifest_sha256': package.manifest_sha256,
            },
            'files': len(scan.files),
            'directories': len(scan.directories),
            'bytes': scan.total_bytes,
            'timing': {
                'started_at': _iso(started),
                'completed_at': _iso(completed),
                'duration_seconds': duration,
            },
            'verification': {
                'signature': 'VERIFIED',
                'encryption': 'VERIFIED',
                'file_hashes': 'VERIFIED',
                'source_agent_version': verification.manifest['agent_version'],
            },
            'limitations': [
                'Evidencia LOCAL_LAB de archivos ficticios; no demuestra recuperacion empresarial.',
                'La captura se realizo con escrituras detenidas en el laboratorio.',
            ],
        }
        workspace.write_json(workspace.reports / f'{backup_id}.json', report)
    shutil.rmtree(package.run_dir, ignore_errors=True)
    return {
        **report,
        'artifact_root': str(final_dir),
        'root': str(workspace.root),
    }


def configure_database(
    root=None,
    *,
    source_port,
    recovery_port,
    password,
    source_socket=None,
    recovery_socket=None,
    engine_version='10.11.14-MariaDB-0ubuntu0.24.04.1',
    tools_dir=None,
    authorized=False,
):
    root = Path(root) if root is not None else PHASE93_ROOT
    if not isinstance(password, str) or not password:
        raise LabError('phase93_database_password_required', 'A laboratory MariaDB password is required')
    workspace = Phase93DatabaseWorkspace(root=root / 'capture' / 'database')
    workspace.ensure_layout()
    workspace.ensure_authorized(authorized)
    tools_dir = Path(tools_dir) if tools_dir is not None else root.parent.parent / '.lab' / 'tools' / 'mariadb' / 'bin'
    source_socket = Path(source_socket) if source_socket is not None else workspace.database_origin / 'mariadb.sock'
    recovery_socket = Path(recovery_socket) if recovery_socket is not None else workspace.database_recovery / 'mariadb.sock'
    config = {
        'schema_version': 1,
        'engine': 'MariaDB',
        'engine_version': engine_version,
        'source': {
            'host': 'localhost',
            'port': source_port,
            'database': PHASE93_DATABASE,
            'options_file': 'database-origin/client.cnf',
        },
        'recovery': {
            'host': 'localhost',
            'port': recovery_port,
            'database': PHASE93_DATABASE,
            'options_file': 'database-recovery/client.cnf',
        },
        'tools': {
            'mariadb': str(tools_dir / 'mariadb'),
            'mariadb_dump': str(tools_dir / 'mariadb-dump'),
        },
    }
    workspace.write_json(workspace.database_config, config)
    os.chmod(workspace.database_config, 0o600)
    for endpoint, socket_path, port, directory in (
        (config['source'], source_socket, source_port, workspace.database_origin),
        (config['recovery'], recovery_socket, recovery_port, workspace.database_recovery),
    ):
        options = workspace.root / endpoint['options_file']
        content = (
            '[client]\n'
            'host=localhost\n'
            'protocol=socket\n'
            f'socket={socket_path}\n'
            f'port={port}\n'
            'user=lab\n'
            f'password={password}\n'
        )
        atomic_bytes(options, content.encode('utf-8'))
        os.chmod(options, 0o600)
        os.chmod(directory, 0o700)
    loaded = load_database_config(workspace, require_options=True, require_tools=False)
    return {
        'status': 'CONFIGURED',
        'phase': PHASE,
        'root': str(workspace.root),
        'source_endpoint_sha256': loaded.source.instance_sha256(),
        'recovery_endpoint_sha256': loaded.recovery.instance_sha256(),
        'database': PHASE93_DATABASE,
        'options_private': True,
        'maria_instances_started': 0,
    }


def capture_database(root=None, *, authorized=False):
    root = Path(root) if root is not None else PHASE93_ROOT
    workspace = Phase93DatabaseWorkspace(root=root / 'capture' / 'database')
    workspace.ensure_layout()
    workspace.ensure_authorized(authorized)
    _bootstrap_common_system(workspace)
    job = create_database_job(workspace, authorized=True)
    result = run_database_backup(workspace, job_id=job['id'], authorized=True)
    report = {
        'schema_version': 1,
        'phase': PHASE,
        'status': result['status'],
        'role': 'database',
        'backup_id': result['backup_id'],
        'job_id': job['id'],
        'system_id': result.get('system_id', PHASE93_SYSTEM_ID),
        'capture_label': PHASE93_CAPTURE_LABEL,
        'artifact': result.get('artifact'),
        'timing': result.get('timing'),
        'verification': result.get('verification'),
        'reused': result.get('reused', False),
        'executed': result.get('executed', False),
        'limitations': result.get('limitations', []),
    }
    workspace.write_json(workspace.reports / f'phase93-{result["job_id"]}.json', report)
    return {**report, 'root': str(workspace.root)}


def _latest_artifact(workspace, backup_type):
    with _session(workspace) as session:
        artifact = session.scalar(
            select(BackupArtifact)
            .where(
                BackupArtifact.backup_type == backup_type,
                BackupArtifact.execution_mode == ExecutionMode.LOCAL_LAB,
                BackupArtifact.system_id == uuid.UUID(PHASE93_SYSTEM_ID),
            )
            .order_by(BackupArtifact.created_at.desc())
            .limit(1)
        )
        if artifact is None:
            raise LabError('phase93_artifact_missing', f'No Phase 9.3 {backup_type.value} artifact is available')
        return {
            'id': str(artifact.id),
            'system_id': str(artifact.system_id),
            'created_at': _iso(artifact.created_at),
            'storage_reference': artifact.storage_reference,
            'sha256': artifact.sha256,
            'size_bytes': artifact.size_bytes,
        }


def _report_timing(path):
    if path.is_symlink() or not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    timing = data.get('timing') if isinstance(data, dict) else None
    return timing if isinstance(timing, dict) else None


def build_set(root=None, *, authorized=False):
    root = Path(root) if root is not None else PHASE93_ROOT
    file_workspace = Phase93FileWorkspace(root=root / 'capture' / 'files')
    database_workspace = Phase93DatabaseWorkspace(root=root / 'capture' / 'database')
    file_workspace.ensure_layout()
    database_workspace.ensure_layout()
    file_workspace.ensure_authorized(authorized)
    database_workspace.ensure_authorized(authorized)
    file_artifact = _latest_artifact(file_workspace, JobType.FILES)
    database_artifact = _latest_artifact(database_workspace, JobType.DATABASE)
    if file_artifact['system_id'] != PHASE93_SYSTEM_ID or database_artifact['system_id'] != PHASE93_SYSTEM_ID:
        raise LabError('phase93_system_mismatch', 'The captured artifacts do not share the Phase 9.3 system identity')
    file_bundle = file_workspace.repository / file_artifact['id']
    database_bundle = database_workspace.repository / database_artifact['id']
    file_report = _report_timing(file_workspace.reports / f"{file_artifact['id']}.json")
    database_report = _report_timing(database_workspace.reports / f"{database_artifact['id']}.json")
    timings = [timing for timing in (file_report, database_report) if timing]
    started_values = [item['started_at'] for item in timings if isinstance(item.get('started_at'), str)]
    completed_values = [item['completed_at'] for item in timings if isinstance(item.get('completed_at'), str)]
    started = min(started_values, default=file_artifact['created_at'])
    completed = max(completed_values, default=database_artifact['created_at'])
    result = build_recovery_set(
        file_workspace,
        root / 'recovery-sets',
        members=[
            {
                'role': 'files',
                'bundle': file_bundle,
                'manifest': file_bundle / 'secure-manifest.json',
                'signature': file_bundle / 'secure-manifest.sig',
            },
            {
                'role': 'database',
                'bundle': database_bundle,
                'manifest': database_bundle / 'secure-manifest.json',
                'signature': database_bundle / 'secure-manifest.sig',
            },
        ],
        capture_id=PHASE93_CAPTURE_LABEL,
        capture_label=PHASE93_CAPTURE_LABEL,
        capture_started_at=started,
        capture_completed_at=completed,
        authorized=True,
        workspaces={'files': file_workspace, 'database': database_workspace},
    )
    set_root = Path(result['root'])
    _write_json(
        root / 'config' / TRUST_PIN,
        {
            'schema_version': 1,
            'phase': PHASE,
            'recovery_set_id': result['recovery_set_id'],
            'trust_sha256': result['trust_sha256'],
            'trusted_public_reference': f'{KEY_CUSTODY}/{KEY_CUSTODY_RECOVERY}/{PHASE93_TRUST_FILENAME}',
            'created_at': utcnow().isoformat(),
            'pinned': True,
        },
    )
    copy_result = copy_recovery_set(
        set_root,
        root / 'isolated-copy',
        expected_trust_sha256=result['trust_sha256'],
        authorized=True,
    )
    report = {
        'schema_version': 1,
        'phase': PHASE,
        'status': 'COMPLETED',
        'recovery_set_id': result['recovery_set_id'],
        'system_id': PHASE93_SYSTEM_ID,
        'capture_label': PHASE93_CAPTURE_LABEL,
        'set_root': str(set_root),
        'isolated_copy_root': copy_result['root'],
        'trust_sha256': result['trust_sha256'],
        'members': result['members'],
        'capture': result['capture'],
        'source_independence': {
            'source_origin_private_key_required_for_recovery': False,
            'isolated_copy_same_device': True,
        },
        'limitations': [
            'La copia aislada esta en el mismo dispositivo; no es proteccion fisica independiente.',
            'La consistencia es de captura detenida y no transaccional entre motores.',
        ],
    }
    _write_json(root / 'reports' / f"set-{result['recovery_set_id']}.json", report)
    return {**report, 'isolated_copy': copy_result}


def _trust_pin(root, expected_trust_sha256=None):
    if expected_trust_sha256 is not None:
        return expected_trust_sha256
    pin = _read_json(Path(root) / 'config' / TRUST_PIN, 'phase93_trust_pin_missing')
    value = pin.get('trust_sha256')
    if not isinstance(value, str) or len(value) != 64:
        raise LabError('phase93_trust_pin_missing', 'The Phase 9.3 trust pin is invalid')
    return value


def _set_path(root, set_id, *, prefer_copy=True):
    set_id = str(uuid.UUID(str(set_id)))
    candidates = []
    if prefer_copy:
        candidates.append(Path(root) / 'isolated-copy' / set_id)
    candidates.append(Path(root) / 'recovery-sets' / set_id)
    for candidate in candidates:
        if candidate.is_dir() and not candidate.is_symlink():
            return candidate
    raise LabError('phase93_recovery_set_missing', 'The requested Phase 9.3 Recovery Set does not exist')


def _key_custody_paths(root):
    base = Path(root) / KEY_CUSTODY / KEY_CUSTODY_RECOVERY
    identity = base / 'identity.agekey'
    trust = base / PHASE93_TRUST_FILENAME
    if identity.is_symlink() or not identity.is_file() or trust.is_symlink() or not trust.is_file():
        raise LabError('phase93_key_custody_missing', 'The Phase 9.3 recovery key custody is incomplete')
    return identity, trust


def _install_recovery_credentials(workspace, trust_source, identity_source):
    workspace.ensure_layout()
    workspace.ensure_authorized(True)
    copied = {}
    for label, source, destination in (
        ('trust', trust_source, workspace.trust / PHASE93_TRUST_FILENAME),
        ('identity', identity_source, workspace.receiver_keys / 'identity.agekey'),
    ):
        if source.is_symlink() or not source.is_file():
            raise LabError('phase93_recovery_credential_missing', f'A Phase 9.3 recovery credential is missing: {label}')
        copied[label] = _install_file(source, destination)
    workspace.write_json(
        workspace.keys / 'phase93-recovery-credentials.json',
        {
            'schema_version': 1,
            'phase': PHASE,
            'trust_public_sha256': _sha256(workspace.trust / PHASE93_TRUST_FILENAME),
            'recovery_identity_present': True,
            'origin_private_key_present': False,
            'source_origin_private_key_used': False,
            'copied': copied,
        },
    )
    return copied


def _import_file_artifact(workspace, set_root, member):
    bundle = Path(set_root) / member['bundle_path']
    verification = verify_secure_bundle(
        workspace,
        bundle,
        bundle / 'secure-manifest.json',
        bundle / 'secure-manifest.sig',
        expected_backup_id=member['artifact_id'],
    )
    _copy_source_bundle(workspace, bundle, member['artifact_id'])
    _bundle, copied_verification = _verify_local_bundle(workspace, member['artifact_id'], expected_sha256=member['sha256'])
    manifest = copied_verification.manifest
    with _session(workspace) as session:
        account = session.scalar(
            select(HostingAccount).where(
                HostingAccount.name == workspace.account_name,
                HostingAccount.provider == 'LOCAL_LAB',
            )
        )
        system = session.get(System, uuid.UUID(PHASE93_SYSTEM_ID))
        location = session.scalar(select(StorageLocation).where(StorageLocation.name == workspace.storage_name))
        if account is None or system is None or location is None:
            raise LabError('phase93_recovery_catalog_incomplete', 'The Phase 9.3 file recovery catalog is incomplete')
        artifact = session.get(BackupArtifact, uuid.UUID(member['artifact_id']))
        if artifact is None:
            artifact = BackupArtifact(
                id=uuid.UUID(member['artifact_id']),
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
                storage_reference=f"{member['artifact_id']}/payload.age",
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
        elif artifact.sha256 != manifest['artifact']['sha256'] or artifact.size_bytes != manifest['artifact']['size_bytes']:
            raise LabError('phase93_artifact_conflict', 'The file recovery artifact conflicts with the catalog')
        _refresh_storage(session, workspace, location)
        session.commit()
    return verification


def _write_endpoint_options(source_endpoint, destination_root, socket_path):
    parser = configparser.ConfigParser(interpolation=None)
    try:
        with source_endpoint.options_file.open(encoding='utf-8') as stream:
            parser.read_file(stream)
    except (OSError, configparser.Error) as error:
        raise LabError('phase93_database_config_invalid', 'The Phase 9.3 database options are invalid') from error
    if set(parser.sections()) != {'client'}:
        raise LabError('phase93_database_config_invalid', 'The Phase 9.3 database options are invalid')
    client = parser['client']
    protocol = client.get('protocol')
    if protocol not in {'socket', 'tcp'}:
        raise LabError('phase93_database_config_invalid', 'The Phase 9.3 database protocol is invalid')
    values = {'host': source_endpoint.host, 'port': str(source_endpoint.port), 'protocol': protocol}
    for name in ('user', 'password'):
        value = client.get(name)
        if not value:
            raise LabError('phase93_database_config_invalid', 'The Phase 9.3 database credentials are incomplete')
        values[name] = value
    if protocol == 'socket':
        values['socket'] = str(socket_path)
    destination = destination_root / 'client.cnf'
    content = '[client]\n' + ''.join(f'{name}={value}\n' for name, value in values.items())
    atomic_bytes(destination, content.encode('utf-8'))
    os.chmod(destination, 0o600)
    return destination


def _copy_database_credentials(source_workspace, target_workspace, root):
    target_workspace.ensure_layout()
    target_workspace.ensure_authorized(True)
    config = load_database_config(source_workspace, require_options=True, require_tools=False)
    target_workspace.write_json(
        target_workspace.database_config,
        {
            'schema_version': 1,
            'engine': 'MariaDB',
            'engine_version': config.engine_version,
            'source': {
                'host': config.source.host,
                'port': config.source.port,
                'database': config.source.database,
                'options_file': 'database-origin/client.cnf',
            },
            'recovery': {
                'host': config.recovery.host,
                'port': config.recovery.port,
                'database': config.recovery.database,
                'options_file': 'database-recovery/client.cnf',
            },
            'tools': {
                'mariadb': str(config.tools.mariadb),
                'mariadb_dump': str(config.tools.mariadb_dump),
            },
        },
    )
    os.chmod(target_workspace.database_config, 0o600)
    _write_endpoint_options(
        config.source,
        target_workspace.database_origin,
        target_workspace.database_origin / 'mariadb.sock',
    )
    _write_endpoint_options(
        config.recovery,
        target_workspace.database_recovery,
        target_workspace.database_recovery / 'mariadb.sock',
    )
    _install_file(source_workspace.expected_inventory_path, target_workspace.expected_inventory_path)
    _install_recovery_credentials(
        target_workspace,
        Path(root) / KEY_CUSTODY / KEY_CUSTODY_RECOVERY / PHASE93_TRUST_FILENAME,
        Path(root) / KEY_CUSTODY / KEY_CUSTODY_RECOVERY / 'identity.agekey',
    )
    return {
        'config': str(target_workspace.database_config),
        'source_options_present': (target_workspace.database_origin / 'client.cnf').is_file(),
        'recovery_options_present': (target_workspace.database_recovery / 'client.cnf').is_file(),
        'expected_inventory_present': target_workspace.expected_inventory_path.is_file(),
    }


def _import_database_artifact(workspace, set_root, member):
    bundle = Path(set_root) / member['bundle_path']
    verification = verify_secure_bundle(
        workspace,
        bundle,
        bundle / 'secure-manifest.json',
        bundle / 'secure-manifest.sig',
        expected_backup_id=member['artifact_id'],
    )
    _copy_source_bundle(workspace, bundle, member['artifact_id'])
    _local_bundle, local_verification = _verify_local_bundle(workspace, member['artifact_id'], expected_sha256=member['sha256'])
    manifest = local_verification.manifest
    database = manifest['database']
    plaintext = manifest['plaintext']
    with _session(workspace) as session:
        account = session.scalar(
            select(HostingAccount).where(
                HostingAccount.name == workspace.account_name,
                HostingAccount.provider == 'LOCAL_LAB',
            )
        )
        system = session.get(System, uuid.UUID(PHASE93_SYSTEM_ID))
        location = session.scalar(select(StorageLocation).where(StorageLocation.name == workspace.storage_name))
        if account is None or system is None or location is None:
            raise LabError('phase93_recovery_catalog_incomplete', 'The Phase 9.3 database recovery catalog is incomplete')
        artifact = session.get(BackupArtifact, uuid.UUID(member['artifact_id']))
        if artifact is None:
            artifact = BackupArtifact(
                id=uuid.UUID(member['artifact_id']),
                system_id=system.id,
                hosting_account_id=account.id,
                storage_location_id=location.id,
                backup_type=JobType.DATABASE,
                agent_identity=f"{manifest['agent_id']}/{manifest['agent_version']}",
                size_bytes=manifest['artifact']['size_bytes'],
                sha256=manifest['artifact']['sha256'],
                encryption_status=EncryptionStatus.ENCRYPTED,
                authenticity_status=AuthenticityStatus.VERIFIED,
                verification_status=VerificationStatus.VERIFIED,
                catalog_status=CatalogStatus.VERIFIED,
                recovery_status=RecoveryStatus.NOT_REQUESTED,
                storage_reference=f"{member['artifact_id']}/payload.age",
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
            session.add(
                DatabaseBackupMetadata(
                    artifact_id=artifact.id,
                    engine=database['engine'],
                    engine_version=database['engine_version'],
                    logical_database_name=database['logical_name'],
                    export_format=database['export_format'],
                    consistency_method=database['consistency'],
                    source_instance_sha256=database['source_instance_sha256'],
                    dump_size_bytes=plaintext['dump_size_bytes'],
                    dump_sha256=plaintext['dump_sha256'],
                    dump_uncompressed_size_bytes=plaintext['dump_uncompressed_size_bytes'],
                    dump_uncompressed_sha256=plaintext['dump_uncompressed_sha256'],
                    inventory_sha256=database['inventory_sha256'],
                    tables=database['tables'],
                    rows=database['rows'],
                    objects=database['objects'],
                    manifest_reference=f"{member['artifact_id']}/secure-manifest.json",
                    is_demo=False,
                )
            )
        elif artifact.sha256 != manifest['artifact']['sha256'] or artifact.size_bytes != manifest['artifact']['size_bytes']:
            raise LabError('phase93_artifact_conflict', 'The database recovery artifact conflicts with the catalog')
        _refresh_storage(session, workspace, location)
        session.commit()
    return verification


def recover_files(root=None, *, set_id, destination=None, authorized=False, expected_trust_sha256=None):
    root = Path(root) if root is not None else PHASE93_ROOT
    trust_sha256 = _trust_pin(root, expected_trust_sha256)
    set_root = _set_path(root, set_id)
    verification = verify_recovery_set(set_root, expected_trust_sha256=trust_sha256)
    member = next((item for item in verification['manifest']['members'] if item['role'] == 'files'), None)
    if member is None:
        raise LabError('phase93_member_missing', 'The Recovery Set has no files member')
    workspace = Phase93FileRecoveryWorkspace(root=root / 'recovery' / 'files')
    workspace.ensure_layout()
    workspace.ensure_authorized(authorized)
    _bootstrap_common_system(workspace)
    identity, trust = _key_custody_paths(root)
    _install_recovery_credentials(workspace, trust, identity)
    _import_file_artifact(workspace, set_root, member)
    destination = destination or f'restore/integral-{verification["recovery_set_id"][:8]}'
    destination = validation.authorized_restore_destination(destination)
    request = create_recovery_request(
        workspace,
        artifact_id=member['artifact_id'],
        destination=destination,
        authorized=True,
    )
    result = execute_recovery(workspace, request_id=request['id'], authorized=True)
    return {
        **result,
        'phase': PHASE,
        'role': 'files',
        'recovery_set_id': verification['recovery_set_id'],
        'recovery_root': str(workspace.root),
        'destination_path': str(workspace.restored / destination),
        'source_origin_private_key_used': False,
    }


def recover_database(root=None, *, set_id, authorized=False, expected_trust_sha256=None):
    root = Path(root) if root is not None else PHASE93_ROOT
    trust_sha256 = _trust_pin(root, expected_trust_sha256)
    set_root = _set_path(root, set_id)
    verification = verify_recovery_set(set_root, expected_trust_sha256=trust_sha256)
    member = next((item for item in verification['manifest']['members'] if item['role'] == 'database'), None)
    if member is None:
        raise LabError('phase93_member_missing', 'The Recovery Set has no database member')
    capture_workspace = Phase93DatabaseWorkspace(root=root / 'capture' / 'database')
    workspace = Phase93DatabaseWorkspace(root=root / 'recovery' / 'database')
    workspace.ensure_layout()
    workspace.ensure_authorized(authorized)
    _bootstrap_common_system(workspace)
    _copy_database_credentials(capture_workspace, workspace, root)
    _import_database_artifact(workspace, set_root, member)
    request = create_database_recovery_request(
        workspace,
        artifact_id=member['artifact_id'],
        authorized=True,
    )
    result = execute_database_recovery(
        workspace,
        request_id=request['id'],
        source_stopped=True,
        authorized=True,
    )
    return {
        **result,
        'phase': PHASE,
        'role': 'database',
        'recovery_set_id': verification['recovery_set_id'],
        'recovery_root': str(workspace.root),
        'source_database_contacted': False,
    }


def _read_text(path):
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise LabError('phase93_consistency_file_missing', 'A recovered consistency file is missing or unsafe')
    return path.read_text(encoding='utf-8')


def _query_database(workspace, sql):
    config = load_database_config(workspace, require_options=True, require_tools=True)
    return run_query(workspace, config.recovery, config.tools, sql)


def verify_integral_consistency(root, *, set_id, file_destination, database_workspace, expected_trust_sha256=None):
    root = Path(root) if root is not None else PHASE93_ROOT
    trust_sha256 = _trust_pin(root, expected_trust_sha256)
    set_root = _set_path(root, set_id)
    verification = verify_recovery_set(set_root, expected_trust_sha256=trust_sha256)
    file_root = Path(file_destination)
    checks = []

    application = json.loads(_read_text(file_root / 'config' / 'aplicacion.json'))
    checks.append({
        'name': 'application_system_identity',
        'passed': application.get('system_id') == verification['system_id'] and application.get('capture_label') == verification['capture']['label'],
        'expected': f"{verification['system_id']}:{verification['capture']['label']}",
        'actual': f"{application.get('system_id')}:{application.get('capture_label')}",
    })

    product_rows = list(csv.DictReader(io.StringIO(_read_text(file_root / 'datos' / 'productos.csv'))))
    expected_products = [
        f"{row['id']}|{row['sku']}|{row['nombre']}|{row['precio']}" for row in product_rows
    ]
    actual_products = _query_database(
        database_workspace,
        "SELECT CONCAT_WS('|', id, sku, nombre, CAST(precio AS CHAR)) FROM productos ORDER BY id",
    ).splitlines()
    checks.append({
        'name': 'files_products_match_database',
        'passed': actual_products == expected_products,
        'expected': expected_products,
        'actual': actual_products,
    })

    order_text = _read_text(file_root / 'documentos' / 'pedido-1.txt')
    order_match = re.search(r'^Total:\s*([0-9.]+)\s*$', order_text, flags=re.MULTILINE)
    expected_total = order_match.group(1) if order_match else ''
    actual_total = _query_database(database_workspace, "SELECT CAST(total AS CHAR) FROM pedidos WHERE id = 1")
    checks.append({
        'name': 'order_document_matches_database',
        'passed': bool(expected_total) and actual_total == expected_total,
        'expected': expected_total,
        'actual': actual_total,
    })

    inventory_rows = list(csv.DictReader(io.StringIO(_read_text(file_root / 'inventario' / 'movimientos.csv'))))
    expected_inventory = f"{len(inventory_rows)}|{sum(int(row['delta']) for row in inventory_rows)}"
    actual_inventory = _query_database(
        database_workspace,
        "SELECT CONCAT(COUNT(*), '|', COALESCE(SUM(delta), 0)) FROM inventario_movimientos",
    )
    checks.append({
        'name': 'inventory_files_match_database',
        'passed': actual_inventory == expected_inventory,
        'expected': expected_inventory,
        'actual': actual_inventory,
    })

    return {
        'status': 'PASS' if all(item['passed'] for item in checks) else 'FAILED',
        'phase': PHASE,
        'recovery_set_id': verification['recovery_set_id'],
        'checks': checks,
        'cross_engine_transaction_claimed': False,
        'limitations': [
            'La comprobacion es de laboratorio y compara datos ficticios; no valida una aplicacion empresarial.',
        ],
    }


def _parse_timestamp(value):
    if not value:
        return None
    try:
        return as_utc(__import__('datetime').datetime.fromisoformat(str(value).replace('Z', '+00:00')))
    except ValueError:
        return None


def recover_integral(root=None, *, set_id, authorized=False, expected_trust_sha256=None):
    root = Path(root) if root is not None else PHASE93_ROOT
    if authorized is not True:
        raise LabError('authorization_required', 'Integral Phase 9.3 recovery requires explicit authorization')
    trust_sha256 = _trust_pin(root, expected_trust_sha256)
    started = utcnow()
    started_monotonic = time.monotonic()
    files_result = recover_files(
        root,
        set_id=set_id,
        authorized=True,
        expected_trust_sha256=trust_sha256,
    )
    database_result = recover_database(
        root,
        set_id=set_id,
        authorized=True,
        expected_trust_sha256=trust_sha256,
    )
    database_workspace = Phase93DatabaseWorkspace(root=root / 'recovery' / 'database')
    consistency = verify_integral_consistency(
        root,
        set_id=set_id,
        file_destination=files_result['destination_path'],
        database_workspace=database_workspace,
        expected_trust_sha256=trust_sha256,
    )
    completed = utcnow()
    duration = round(max(time.monotonic() - started_monotonic, 0.0), 3)
    set_root = _set_path(root, set_id)
    set_verification = verify_recovery_set(set_root, expected_trust_sha256=trust_sha256)
    capture_started = _parse_timestamp(set_verification['capture'].get('started_at'))
    capture_completed = _parse_timestamp(set_verification['capture'].get('completed_at'))
    capture_window = (
        round(max((capture_completed - capture_started).total_seconds(), 0.0), 3)
        if capture_started is not None and capture_completed is not None
        else None
    )
    status = 'PASS_LOCAL_LAB' if consistency['status'] == 'PASS' else 'FAILED'
    report = {
        'schema_version': 1,
        'phase': PHASE,
        'status': status,
        'recovery_set_id': set_verification['recovery_set_id'],
        'system_id': set_verification['system_id'],
        'capture': set_verification['capture'],
        'file_recovery': files_result,
        'database_recovery': database_result,
        'consistency': consistency,
        'metrics': {
            'rpo': {
                'observed_data_loss_window_seconds': 0.0,
                'basis': 'QUIESCED_LOGICAL_CAPTURE_WITHOUT_WRITES',
                'production_claim': False,
            },
            'rto': {
                'observed_seconds': duration,
                'scope': 'fase93.file+phase93.database+consistency',
                'production_claim': False,
            },
            'capture_window_seconds': capture_window,
        },
        'timing': {
            'started_at': _iso(started),
            'completed_at': _iso(completed),
            'duration_seconds': duration,
        },
        'source_independence': {
            'source_files_used_for_recovery': False,
            'source_database_contacted': False,
            'origin_private_signing_key_required': False,
            'origin_ftps_required': False,
        },
        'limitations': [
            'Validacion LOCAL_LAB con datos ficticios; no es recuperacion empresarial ni de produccion.',
            'La consistencia entre archivos y MariaDB es logica y de captura detenida; no transaccional.',
            'La copia aislada esta en el mismo dispositivo; no demuestra proteccion fisica.',
            'RPO observado se basa en una captura sin escrituras; no es una medicion de produccion.',
        ],
    }
    _write_json(root / 'reports' / f'integral-{set_verification["recovery_set_id"]}.json', report)
    return report


def status(root=None):
    root = Path(root) if root is not None else PHASE93_ROOT
    sets = []
    for directory in (root / 'recovery-sets', root / 'isolated-copy'):
        if not directory.is_dir() or directory.is_symlink():
            continue
        for candidate in sorted(directory.iterdir()):
            if not candidate.is_dir() or candidate.is_symlink() or candidate.name.startswith('.'):
                continue
            try:
                verification = verify_recovery_set(candidate)
                sets.append({
                    'set_id': verification['recovery_set_id'],
                    'location': directory.name,
                    'root_verified': True,
                    'trust_sha256': verification['trust_sha256'],
                })
            except LabError as error:
                sets.append({'set_id': candidate.name, 'location': directory.name, 'root_verified': False, 'error': error.code})
    identity = root / KEY_CUSTODY / KEY_CUSTODY_RECOVERY / 'identity.agekey'
    return {
        'status': 'OK',
        'phase': PHASE,
        'root': str(root),
        'configured': (root / 'config' / PHASE93_CONFIG).is_file(),
        'trust_pin_present': (root / 'config' / TRUST_PIN).is_file(),
        'recovery_identity_present': identity.is_file() and not identity.is_symlink(),
        'recovery_sets': sets,
        'recovery_set_count': len(sets),
        'services_started_by_phase93': 0,
        'usage_bytes': sum(path.stat().st_size for path in root.rglob('*') if path.is_file()) if root.is_dir() else 0,
    }


def _build_parser():
    parser = argparse.ArgumentParser(description='Phase 9.3 integral file and MariaDB recovery')
    parser.add_argument('--root', default=str(PHASE93_ROOT))
    sub = parser.add_subparsers(dest='command', required=True)

    prepare = sub.add_parser('prepare')
    prepare.add_argument('--authorized', action='store_true')

    files = sub.add_parser('capture-files')
    files.add_argument('--authorized', action='store_true')

    configure = sub.add_parser('configure-database')
    configure.add_argument('--source-port', type=int, required=True)
    configure.add_argument('--recovery-port', type=int, required=True)
    configure.add_argument('--password-env', default='SENTINEL_PHASE93_DB_PASSWORD')
    configure.add_argument('--source-socket')
    configure.add_argument('--recovery-socket')
    configure.add_argument('--authorized', action='store_true')

    database = sub.add_parser('capture-database')
    database.add_argument('--authorized', action='store_true')

    build = sub.add_parser('build-set')
    build.add_argument('--authorized', action='store_true')

    verify = sub.add_parser('verify-set')
    verify.add_argument('--set-id', required=True)

    integral = sub.add_parser('recover-integral')
    integral.add_argument('--set-id', required=True)
    integral.add_argument('--authorized', action='store_true')

    sub.add_parser('status')
    return parser


def main(argv=None):
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.command == 'prepare':
        result = prepare_phase93(args.root, authorized=args.authorized)
    elif args.command == 'capture-files':
        result = capture_files(args.root, authorized=args.authorized)
    elif args.command == 'configure-database':
        password = os.environ.get(args.password_env, '')
        if not password:
            parser.error(f'{args.password_env} must contain the laboratory MariaDB password')
        result = configure_database(
            args.root,
            source_port=args.source_port,
            recovery_port=args.recovery_port,
            password=password,
            source_socket=args.source_socket,
            recovery_socket=args.recovery_socket,
            authorized=args.authorized,
        )
    elif args.command == 'capture-database':
        result = capture_database(args.root, authorized=args.authorized)
    elif args.command == 'build-set':
        result = build_set(args.root, authorized=args.authorized)
    elif args.command == 'verify-set':
        trust = _trust_pin(args.root)
        result = verify_recovery_set(_set_path(args.root, args.set_id), expected_trust_sha256=trust)
        result = {key: value for key, value in result.items() if key != 'manifest'} | {
            'manifest_sha256': _sha256(_set_path(args.root, args.set_id) / 'recovery-set.json'),
            'signature_sha256': _sha256(_set_path(args.root, args.set_id) / RECOVERY_SET_SIGNATURE),
        }
    elif args.command == 'recover-integral':
        result = recover_integral(args.root, set_id=args.set_id, authorized=args.authorized)
    else:
        result = status(args.root)
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
