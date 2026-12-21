"""Encrypted and signed MariaDB package assembly for Phase 9.2."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import tarfile
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from backend.app.lab.archive import CHECKSUMS_NAME, utc_text
from backend.app.lab.database_tools import (
    CONSISTENCY,
    ENGINE,
    EXPORT_FORMAT,
    inspect_sql_dump,
    inventory_sha256,
    inventory_summary,
    validate_inventory,
)
from backend.app.lab.secure import (
    AGENT_ID,
    DATABASE_ARTIFACT_OVERHEAD,
    DATABASE_SECURE_KIND,
    ENCRYPTION_KEY_ID,
    SCHEMA_VERSION,
    SECURE_FORMAT,
    SECURE_MANIFEST_NAME,
    SECURE_SIGNATURE_NAME,
    SIGNING_KEY_ID,
    _age_binary,
    _build_transfer_envelope,
    _chmod_private,
    _encrypt_regular_files,
    verify_secure_bundle,
)
from backend.app.lab.workspace import LabError
from backend.app.models.enums import ExecutionMode
from sentinel_core.durable import atomic_bytes
from sentinel_pull.signatures import sign, verify
from sentinel_remote.common import canonical

DATABASE_MANIFEST_NAME = 'database-manifest.json'
DATABASE_DUMP_NAME = 'database.sql.gz'
INNER_NAMES = frozenset({DATABASE_DUMP_NAME, DATABASE_MANIFEST_NAME, CHECKSUMS_NAME})


@dataclass(frozen=True)
class DatabasePackage:
    run_dir: Path
    plain_dir: Path
    bundle_dir: Path
    manifest_path: Path
    manifest_signature_path: Path
    dump_path: Path
    backup_id: str
    ciphertext_size: int
    ciphertext_sha256: str
    manifest_sha256: str
    manifest_body: dict


@dataclass(frozen=True)
class DatabaseDecryption:
    secure_manifest: dict
    inner_manifest: dict
    target_dir: Path
    dump_path: Path
    verification: dict


def prepare_bundle_directory(workspace, backup_id):
    workspace.ensure_layout()
    backup_id = str(uuid.UUID(str(backup_id)))
    run_dir = workspace.staging / f'{backup_id}-database'
    if run_dir.exists() or run_dir.is_symlink():
        raise LabError('staging_exists', 'The database staging directory already exists for this run')
    run_dir.mkdir(mode=0o700)
    plain_dir = run_dir / 'plain'
    plain_dir.mkdir(mode=0o700)
    (run_dir / 'bundle').mkdir(mode=0o700)
    return run_dir, plain_dir, run_dir / 'bundle'


def _database_block(config, preflight, inventory, routines):
    summary = inventory_summary(inventory, routines)
    return {
        'engine': ENGINE,
        'engine_version': config.engine_version,
        'logical_name': config.source.database,
        'source_instance_sha256': config.source.instance_sha256(),
        'export_format': EXPORT_FORMAT,
        'consistency': CONSISTENCY,
        'tables': summary['tables'],
        'rows': summary['rows'],
        'objects': summary['objects'],
        'inventory_sha256': inventory_sha256(inventory),
    }


def _inner_manifest(backup_id, job_id, system_id, created_at, config, preflight, inventory, routines, dump):
    return {
        'schema_version': SCHEMA_VERSION,
        'kind': DATABASE_SECURE_KIND,
        'backup_id': backup_id,
        'job_id': job_id,
        'system_id': system_id,
        'created_at': utc_text(created_at),
        'status': 'COMPLETED',
        'execution_mode': ExecutionMode.LOCAL_LAB.value,
        'provenance': ExecutionMode.LOCAL_LAB.value,
        'database': _database_block(config, preflight, inventory, routines),
        'dump': {
            'name': DATABASE_DUMP_NAME,
            'size_bytes': dump['compressed_size_bytes'],
            'sha256': dump['compressed_sha256'],
            'uncompressed_size_bytes': dump['uncompressed_size_bytes'],
            'uncompressed_sha256': dump['uncompressed_sha256'],
        },
        'preflight': {
            'version': preflight['version'],
            'tables': preflight['tables'],
            'nontransactional_tables': preflight['nontransactional_tables'],
        },
        'inventory': inventory,
        'verification': {
            'passed': True,
            'completion_marker': dump['completion_marker'],
            'has_create_table': dump['has_create_table'],
        },
        'warnings': [
            'LOCAL_LAB logical database evidence only; it is not enterprise database recovery.',
            'The fixture is fictitious and the dump is encrypted with the separate laboratory recovery identity.',
        ],
    }


def build_database_package(
    workspace,
    *,
    backup_id,
    job_id,
    system_id,
    config,
    preflight,
    inventory,
    routines,
    dump_info,
    keys,
    created_at=None,
    plain_dir=None,
):
    workspace.ensure_layout()
    backup_id = str(uuid.UUID(str(backup_id)))
    job_id = str(uuid.UUID(str(job_id)))
    system_id = str(uuid.UUID(str(system_id)))
    created_at = created_at or datetime.now(UTC)
    if plain_dir is None:
        run_dir, plain_dir, bundle_dir = prepare_bundle_directory(workspace, backup_id)
    else:
        plain_dir = Path(plain_dir)
        run_dir = plain_dir.parent
        bundle_dir = run_dir / 'bundle'
        if plain_dir != run_dir / 'plain' or not plain_dir.is_dir() or plain_dir.is_symlink():
            raise LabError('staging_invalid', 'The database staging directory is unsafe')
    dump_path = plain_dir / DATABASE_DUMP_NAME
    if dump_path.is_symlink() or not dump_path.is_file():
        raise LabError('database_dump_missing', 'The staged database dump is missing or unsafe')
    inspected = inspect_sql_dump(
        dump_path,
        max_compressed=workspace.limits.max_dump_bytes,
        max_uncompressed=workspace.limits.max_dump_uncompressed_bytes,
    )
    if inspected['compressed_sha256'] != dump_info['compressed_sha256'] or inspected['uncompressed_sha256'] != dump_info['uncompressed_sha256']:
        raise LabError('database_dump_changed', 'The staged dump changed after its export check')
    validate_inventory(inventory, workspace.limits)
    summary = inventory_summary(inventory, routines)
    if not summary['tables'] or not summary['rows']:
        raise LabError('database_empty', 'The database fixture is empty')
    inner = _inner_manifest(
        backup_id, job_id, system_id, created_at, config, preflight, inventory, routines, inspected,
    )
    inner_raw = canonical(inner)
    manifest_path = plain_dir / DATABASE_MANIFEST_NAME
    atomic_bytes(manifest_path, inner_raw)
    os.chmod(manifest_path, 0o600)
    manifest_sha256 = workspace.sha256_file(manifest_path)
    checksums_path = plain_dir / CHECKSUMS_NAME
    atomic_bytes(
        checksums_path,
        (
            f"{inspected['compressed_sha256']}  {DATABASE_DUMP_NAME}\n"
            f"{manifest_sha256}  {DATABASE_MANIFEST_NAME}\n"
        ).encode(),
    )
    os.chmod(checksums_path, 0o600)
    checksums_sha256 = workspace.sha256_file(checksums_path)
    if bundle_dir.exists() and any(bundle_dir.iterdir()):
        raise LabError('staging_exists', 'The database bundle staging directory is not empty')
    bundle_dir.mkdir(mode=0o700, exist_ok=True)
    ciphertext_size, ciphertext_sha256 = _encrypt_regular_files(
        workspace,
        [dump_path, manifest_path, checksums_path],
        bundle_dir / 'payload.age',
        keys['recipient'],
        max_bytes=workspace.limits.max_dump_bytes + DATABASE_ARTIFACT_OVERHEAD,
    )
    _desc, transfer_raw, publication_raw = _build_transfer_envelope(
        workspace,
        bundle_dir,
        backup_id=backup_id,
        system_id=system_id,
        payload_size=ciphertext_size,
        payload_sha256=ciphertext_sha256,
        keys=keys,
    )
    database = inner['database']
    secure_manifest = {
        'schema_version': SCHEMA_VERSION,
        'format': SECURE_FORMAT,
        'kind': DATABASE_SECURE_KIND,
        'backup_id': backup_id,
        'job_id': job_id,
        'system_id': system_id,
        'agent_id': AGENT_ID,
        'agent_version': workspace.agent_version,
        'created_at': utc_text(created_at),
        'execution_mode': ExecutionMode.LOCAL_LAB.value,
        'provenance': ExecutionMode.LOCAL_LAB.value,
        'encryption': {
            'applied': True,
            'algorithm': 'age-x25519',
            'key_id': ENCRYPTION_KEY_ID,
        },
        'signing': {
            'algorithm': 'Ed25519',
            'key_id': SIGNING_KEY_ID,
        },
        'artifact': {
            'name': 'payload.age',
            'size_bytes': ciphertext_size,
            'sha256': ciphertext_sha256,
        },
        'transfer': {
            'descriptor_sha256': hashlib.sha256(transfer_raw).hexdigest(),
        },
        'database': database,
        'plaintext': {
            'dump_size_bytes': inspected['compressed_size_bytes'],
            'dump_sha256': inspected['compressed_sha256'],
            'dump_uncompressed_size_bytes': inspected['uncompressed_size_bytes'],
            'dump_uncompressed_sha256': inspected['uncompressed_sha256'],
            'manifest_sha256': manifest_sha256,
            'checksums_sha256': checksums_sha256,
            'tables': database['tables'],
            'rows': database['rows'],
        },
        'limits': {
            'max_source_bytes': workspace.limits.max_source_bytes,
            'max_files': workspace.limits.max_files,
            'max_lab_bytes': workspace.limits.max_lab_bytes,
            'timeout_seconds': workspace.limits.timeout_seconds,
            'max_dump_bytes': workspace.limits.max_dump_bytes,
            'max_dump_uncompressed_bytes': workspace.limits.max_dump_uncompressed_bytes,
            'max_tables': workspace.limits.max_tables,
            'max_rows': workspace.limits.max_rows,
        },
        'warnings': [
            'LOCAL_LAB logical database evidence only; it is not enterprise database recovery.',
            'The encrypted package is readable only with the separate laboratory recovery identity.',
        ],
    }
    secure_raw = canonical(secure_manifest)
    secure_path = run_dir / SECURE_MANIFEST_NAME
    secure_signature = run_dir / SECURE_SIGNATURE_NAME
    atomic_bytes(secure_path, secure_raw)
    atomic_bytes(secure_signature, sign(secure_raw, keys['origin_private']))
    verify(secure_raw, secure_signature.read_bytes(), keys['trusted_public'])
    verify(transfer_raw, (bundle_dir / 'transfer.sig').read_bytes(), keys['trusted_public'])
    verify(publication_raw, (bundle_dir / 'publication.sig').read_bytes(), keys['trusted_public'])
    return DatabasePackage(
        run_dir=run_dir,
        plain_dir=plain_dir,
        bundle_dir=bundle_dir,
        manifest_path=secure_path,
        manifest_signature_path=secure_signature,
        dump_path=dump_path,
        backup_id=backup_id,
        ciphertext_size=ciphertext_size,
        ciphertext_sha256=ciphertext_sha256,
        manifest_sha256=workspace.sha256_file(secure_path),
        manifest_body=secure_manifest,
    )


def _verify_inner_database(workspace, directory, secure_manifest):
    directory = Path(directory)
    actual = {path.name for path in directory.iterdir()}
    if actual != INNER_NAMES:
        raise LabError('inner_package_invalid', 'The decrypted database package does not contain exactly the expected files')
    for name in INNER_NAMES:
        path = directory / name
        if path.is_symlink() or not path.is_file():
            raise LabError('inner_package_invalid', f'A decrypted database entry is not a regular file: {name}')
    try:
        inner = json.loads((directory / DATABASE_MANIFEST_NAME).read_text(encoding='utf-8'))
    except (OSError, ValueError) as error:
        raise LabError('inner_manifest_invalid', 'The decrypted database manifest is invalid') from error
    expected_keys = {
        'schema_version', 'kind', 'backup_id', 'job_id', 'system_id', 'created_at',
        'status', 'execution_mode', 'provenance', 'database', 'dump', 'preflight',
        'inventory', 'verification', 'warnings',
    }
    if not isinstance(inner, dict) or set(inner) != expected_keys:
        raise LabError('inner_manifest_invalid', 'The decrypted database manifest fields are invalid')
    if inner['schema_version'] != SCHEMA_VERSION or inner['kind'] != DATABASE_SECURE_KIND or inner['status'] != 'COMPLETED':
        raise LabError('inner_manifest_invalid', 'The decrypted database manifest is not supported')
    if inner['execution_mode'] != ExecutionMode.LOCAL_LAB.value or inner['provenance'] != ExecutionMode.LOCAL_LAB.value:
        raise LabError('inner_manifest_invalid', 'The decrypted database manifest is not LOCAL_LAB provenance')
    for key in ('backup_id', 'job_id', 'system_id'):
        if inner[key] != secure_manifest[key]:
            raise LabError('inner_identity_mismatch', 'The decrypted database identity does not match the secure manifest')
    if inner['database'] != secure_manifest['database']:
        raise LabError('inner_database_mismatch', 'The decrypted database metadata does not match the secure manifest')
    dump = inner['dump']
    if not isinstance(dump, dict) or set(dump) != {'name', 'size_bytes', 'sha256', 'uncompressed_size_bytes', 'uncompressed_sha256'}:
        raise LabError('inner_manifest_invalid', 'The decrypted database dump descriptor is invalid')
    if dump['name'] != DATABASE_DUMP_NAME:
        raise LabError('inner_manifest_invalid', 'The decrypted database dump name is invalid')
    inspection = inspect_sql_dump(
        directory / DATABASE_DUMP_NAME,
        max_compressed=workspace.limits.max_dump_bytes,
        max_uncompressed=workspace.limits.max_dump_uncompressed_bytes,
    )
    if inspection['compressed_size_bytes'] != dump['size_bytes'] or inspection['compressed_sha256'] != dump['sha256']:
        raise LabError('inner_dump_mismatch', 'The decrypted database dump does not match its manifest')
    if inspection['uncompressed_size_bytes'] != dump['uncompressed_size_bytes'] or inspection['uncompressed_sha256'] != dump['uncompressed_sha256']:
        raise LabError('inner_dump_mismatch', 'The decrypted uncompressed database dump does not match its manifest')
    inventory = inner['inventory']
    validate_inventory(inventory, workspace.limits)
    if inventory_sha256(inventory) != inner['database']['inventory_sha256']:
        raise LabError('inner_inventory_mismatch', 'The decrypted database inventory digest is inconsistent')
    summary = inventory_summary(inventory)
    if summary['tables'] != inner['database']['tables'] or summary['rows'] != inner['database']['rows']:
        raise LabError('inner_inventory_mismatch', 'The decrypted database inventory totals are inconsistent')
    manifest_sha256 = workspace.sha256_file(directory / DATABASE_MANIFEST_NAME)
    expected_checksums = (
        f"{inspection['compressed_sha256']}  {DATABASE_DUMP_NAME}\n"
        f"{manifest_sha256}  {DATABASE_MANIFEST_NAME}\n"
    )
    if (directory / CHECKSUMS_NAME).read_text(encoding='utf-8') != expected_checksums:
        raise LabError('inner_checksums_mismatch', 'The decrypted database checksums are inconsistent')
    plaintext = secure_manifest['plaintext']
    if plaintext['dump_size_bytes'] != inspection['compressed_size_bytes'] or plaintext['dump_sha256'] != inspection['compressed_sha256']:
        raise LabError('inner_dump_mismatch', 'The database dump does not match the secure manifest')
    if plaintext['dump_uncompressed_size_bytes'] != inspection['uncompressed_size_bytes'] or plaintext['dump_uncompressed_sha256'] != inspection['uncompressed_sha256']:
        raise LabError('inner_dump_mismatch', 'The expanded database dump does not match the secure manifest')
    if plaintext['manifest_sha256'] != manifest_sha256:
        raise LabError('inner_metadata_mismatch', 'The database inner manifest does not match the secure manifest')
    if plaintext['checksums_sha256'] != workspace.sha256_file(directory / CHECKSUMS_NAME):
        raise LabError('inner_metadata_mismatch', 'The database checksums file does not match the secure manifest')
    verification = inner['verification']
    if not isinstance(verification, dict) or verification.get('passed') is not True or verification.get('completion_marker') is not True:
        raise LabError('inner_verification_failed', 'The decrypted database package lacks a passing dump check')
    return {
        'passed': True,
        'tables': inner['database']['tables'],
        'rows': inner['database']['rows'],
        'objects': inner['database']['objects'],
        'inventory_sha256': inner['database']['inventory_sha256'],
        'dump_size_bytes': inspection['compressed_size_bytes'],
        'dump_sha256': inspection['compressed_sha256'],
        'dump_uncompressed_size_bytes': inspection['uncompressed_size_bytes'],
        'dump_uncompressed_sha256': inspection['uncompressed_sha256'],
        'manifest_sha256': manifest_sha256,
        'checksums_sha256': workspace.sha256_file(directory / CHECKSUMS_NAME),
    }


def decrypt_database_package(
    workspace,
    bundle_dir,
    manifest_path,
    signature_path,
    *,
    target_dir,
    identity_path=None,
    expected_backup_id=None,
):
    verification = verify_secure_bundle(
        workspace,
        bundle_dir,
        manifest_path,
        signature_path,
        expected_backup_id=expected_backup_id,
    )
    secure_manifest = verification.manifest
    if secure_manifest['kind'] != DATABASE_SECURE_KIND:
        raise LabError('bundle_kind_mismatch', 'The secure package is not a database backup')
    identity_path = Path(identity_path) if identity_path is not None else workspace.receiver_keys / 'identity.agekey'
    _chmod_private(identity_path)
    target_dir = Path(target_dir)
    if target_dir.exists() or target_dir.is_symlink():
        raise LabError('verification_exists', 'The database decryption target already exists')
    target_dir.mkdir(mode=0o700, parents=True, exist_ok=False)
    process = subprocess.Popen(
        [_age_binary(), '-d', '-i', str(identity_path), str(Path(bundle_dir) / 'payload.age')],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    seen = set()
    total = 0
    try:
        with tarfile.open(fileobj=process.stdout, mode='r|') as archive:
            for entry in archive:
                if entry.name not in INNER_NAMES or entry.name in seen:
                    raise LabError('decrypted_scope_mismatch', 'The encrypted database package contains an unexpected entry')
                if entry.issym() or entry.islnk() or not entry.isfile():
                    raise LabError('decrypted_entry_invalid', 'The encrypted database package contains a non-regular entry')
                total += entry.size
                if entry.size < 0 or total > workspace.limits.max_lab_bytes:
                    raise LabError('decrypted_size_limit', 'The decrypted database package exceeds the laboratory limit')
                source = archive.extractfile(entry)
                if source is None:
                    raise LabError('decrypted_entry_invalid', 'A decrypted database entry could not be read')
                descriptor = os.open(
                    target_dir / entry.name,
                    os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                    0o600,
                )
                with os.fdopen(descriptor, 'wb') as output:
                    shutil.copyfileobj(source, output, length=64 * 1024)
                    output.flush()
                    os.fsync(output.fileno())
                seen.add(entry.name)
        while process.stdout.read(64 * 1024):
            pass
        if process.wait(timeout=workspace.limits.timeout_seconds) != 0:
            raise LabError('decryption_failed', 'age rejected the database decryption authentication')
        if seen != INNER_NAMES:
            raise LabError('decrypted_scope_mismatch', 'The encrypted database package is incomplete')
        inner_verification = _verify_inner_database(workspace, target_dir, secure_manifest)
        try:
            inner = json.loads((target_dir / DATABASE_MANIFEST_NAME).read_text(encoding='utf-8'))
        except (OSError, ValueError) as error:
            raise LabError('inner_manifest_invalid', 'The decrypted database manifest is invalid') from error
        return DatabaseDecryption(
            secure_manifest=secure_manifest,
            inner_manifest=inner,
            target_dir=target_dir,
            dump_path=target_dir / DATABASE_DUMP_NAME,
            verification=inner_verification,
        )
    except (tarfile.TarError, OSError, ValueError) as error:
        raise LabError('decryption_failed', 'The encrypted database package could not be decrypted safely') from error
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
        if process.returncode not in (0, None) and target_dir.exists():
            shutil.rmtree(target_dir, ignore_errors=True)


def verify_stored_package(workspace, bundle_dir, manifest_path, signature_path, *, target_dir, expected_backup_id=None):
    return decrypt_database_package(
        workspace,
        bundle_dir,
        manifest_path,
        signature_path,
        target_dir=target_dir,
        expected_backup_id=expected_backup_id,
    )
