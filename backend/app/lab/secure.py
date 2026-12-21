"""Encrypted, signed, one-shot FTPS laboratory transfer for Phase 8.2."""
from __future__ import annotations

import ftplib
import hashlib
import json
import os
import re
import secrets
import shutil
import socket
import ssl
import stat
import subprocess
import sys
import tarfile
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from sqlalchemy import func, select

import backend.app.models  # noqa: F401 - registers every model on Base.metadata
from backend.app.core.time import as_utc, utcnow
from backend.app.db.base import Base
from backend.app.db.session import (
    create_engine_for,
    create_session_factory,
    ensure_sqlite_parent,
)
from backend.app.lab.archive import (
    ARCHIVE_NAME,
    CHECKSUMS_NAME,
    MANIFEST_NAME,
    _manifest_directories,
    _manifest_records,
    build_archive,
    read_manifest,
    utc_text,
    verify_archive,
    write_manifest,
)
from backend.app.lab.secure_workspace import SecureLabWorkspace, workspace_for_cli
from backend.app.lab.workspace import REPO_ROOT, LabError, LabWorkspace, SourceScan
from backend.app.models.entities import (
    BackupArtifact,
    BackupJob,
    HostingAccount,
    JobQueueItem,
    StorageLocation,
    System,
)
from backend.app.models.enums import (
    AccountStatus,
    AuthenticityStatus,
    AutomationTaskType,
    CatalogStatus,
    ConnectionProtocol,
    Criticality,
    EncryptionStatus,
    ExecutionMode,
    JobStatus,
    JobType,
    QueueJobStatus,
    RecoveryStatus,
    StorageStatus,
    StorageType,
    SystemStatus,
    SystemType,
    VerificationStatus,
)
from backend.app.security.auth import Principal
from backend.app.services import audit
from backend.app.services.queue import JobQueueService
from backend.app.services.simulation import transition_job
from sentinel_core.durable import atomic_bytes, publish
from sentinel_pull.protocol import BUNDLE, PUBLICATION, publication
from sentinel_pull.repository import initialize
from sentinel_pull.signatures import sign, verify
from sentinel_pull.worker import DownloadWorker, connection, metadata
from sentinel_pull.worker import settings as load_worker_settings
from sentinel_remote.common import (
    FORMAT,
    canonical,
    decode,
    descriptor,
    file_hash,
    hex_digest,
    object_id,
)

SCHEMA_VERSION = 1
SECURE_FORMAT = 'backup-sentinel-secure-transfer/1'
SECURE_KIND = 'backup-sentinel-secure-local-lab'
DATABASE_SECURE_KIND = 'backup-sentinel-database-local-lab'
SECURE_MANIFEST_NAME = 'secure-manifest.json'
SECURE_SIGNATURE_NAME = 'secure-manifest.sig'
SIGNING_KEY_ID = 'phase82-signing-v1'
ENCRYPTION_KEY_ID = 'phase82-recovery-v1'
AGENT_ID = 'local-lab-agent'
AGENT_NAME = 'local-lab/8.2'
ACCOUNT_ID = 'phase82-origin'
ACCOUNT_NAME = 'Laboratorio local Fase 8.2'
SYSTEM_NAME = 'Sistema de prueba Fase 8.2'
STORAGE_NAME = 'Repositorio seguro local Fase 8.2'
RUN_PREFIX = 'local-lab:phase82:'
MAX_METADATA_BYTES = 16 * 1024
MAX_SECURE_BYTES = 10 * 1024 * 1024
MAX_QUARANTINE_BYTES = 12 * 1024 * 1024
LAB_PRINCIPAL = Principal('local-lab')


@dataclass(frozen=True)
class SecurePackage:
    run_dir: Path
    plain_dir: Path
    bundle_dir: Path
    manifest_path: Path
    manifest_signature_path: Path
    backup_id: str
    archive_size: int
    archive_sha256: str
    ciphertext_size: int
    ciphertext_sha256: str
    descriptor_sha256: str
    manifest_sha256: str
    manifest_body: dict


@dataclass(frozen=True)
class SecureVerification:
    manifest: dict
    descriptor: dict
    publication: dict
    tls_version: str | None = None


def _age_binary():
    local = REPO_ROOT / '.lab' / 'tools' / 'usr' / 'bin' / 'age'
    if local.is_file() and not local.is_symlink():
        return str(local)
    found = shutil.which('age')
    if found:
        return found
    raise LabError('age_missing', 'The age encryption tool is not available in the local laboratory')


def _keygen_binary():
    local = REPO_ROOT / '.lab' / 'tools' / 'usr' / 'bin' / 'age-keygen'
    if local.is_file() and not local.is_symlink():
        return str(local)
    found = shutil.which('age-keygen')
    if found:
        return found
    raise LabError('age_keygen_missing', 'The age-keygen tool is not available in the local laboratory')


def _run_tool(command, *, timeout=60):
    try:
        result = subprocess.run(
            command,
            check=False,
            capture_output=True,
            timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise LabError('crypto_tool_failed', 'A cryptographic tool could not be executed') from error
    if result.returncode != 0:
        raise LabError('crypto_tool_failed', 'A cryptographic tool rejected the operation')
    return result.stdout


def _chmod_private(path):
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise LabError('unsafe_key_path', 'A laboratory key path is missing or unsafe')
    os.chmod(path, 0o600)
    return path


def _generate_ed25519(private_path, public_path):
    private_path = Path(private_path)
    public_path = Path(public_path)
    if not private_path.exists():
        _run_tool(['openssl', 'genpkey', '-algorithm', 'ED25519', '-out', str(private_path)])
    _chmod_private(private_path)
    if not public_path.exists():
        _run_tool(['openssl', 'pkey', '-in', str(private_path), '-pubout', '-out', str(public_path)])
    _chmod_private(public_path)


def ensure_keys(workspace: SecureLabWorkspace):
    workspace.ensure_layout()
    _age_binary()
    _keygen_binary()
    origin_private = workspace.origin_keys / 'signing-private.pem'
    origin_public = workspace.origin_keys / 'signing-public.pem'
    trusted_public = workspace.trust / 'trusted-signing-public.pem'
    identity = workspace.receiver_keys / 'identity.agekey'
    recipient_path = workspace.receiver_keys / 'recipient.txt'
    ack_private = workspace.worker_keys / 'ack-private.pem'
    ack_public = workspace.worker_keys / 'ack-public.pem'
    _generate_ed25519(origin_private, origin_public)
    _generate_ed25519(ack_private, ack_public)
    if trusted_public.exists():
        _chmod_private(trusted_public)
        if trusted_public.read_bytes() != origin_public.read_bytes():
            raise LabError('trust_key_mismatch', 'The pinned origin signing key does not match the laboratory key')
    else:
        atomic_bytes(trusted_public, origin_public.read_bytes())
        _chmod_private(trusted_public)
    if not identity.exists():
        _run_tool([_keygen_binary(), '-o', str(identity)])
    _chmod_private(identity)
    recipient = _run_tool([_keygen_binary(), '-y', str(identity)]).decode().strip()
    if re.fullmatch(r'age1[0-9a-z]{58}', recipient) is None:
        raise LabError('recipient_invalid', 'The age recipient is invalid')
    if recipient_path.exists():
        _chmod_private(recipient_path)
        if recipient_path.read_text(encoding='utf-8').strip() != recipient:
            raise LabError('recipient_mismatch', 'The pinned age recipient does not match the recovery identity')
    else:
        atomic_bytes(recipient_path, (recipient + '\n').encode())
        _chmod_private(recipient_path)
    trust = {
        'schema_version': 1,
        'signing_key_id': SIGNING_KEY_ID,
        'public_key': str(trusted_public.relative_to(workspace.root)),
        'public_key_sha256': hashlib.sha256(trusted_public.read_bytes()).hexdigest(),
        'encryption_key_id': ENCRYPTION_KEY_ID,
        'recipient_sha256': hashlib.sha256(recipient.encode()).hexdigest(),
    }
    workspace.write_json(workspace.trust / 'trust.json', trust)
    for directory in (workspace.origin_keys, workspace.receiver_keys, workspace.worker_keys, workspace.trust):
        os.chmod(directory, 0o700)
    return {
        'signing_key_id': SIGNING_KEY_ID,
        'encryption_key_id': ENCRYPTION_KEY_ID,
        'signing_public_sha256': trust['public_key_sha256'],
        'recipient_sha256': trust['recipient_sha256'],
        'trusted_public': trusted_public,
        'origin_private': origin_private,
        'identity': identity,
        'recipient': recipient,
        'ack_private': ack_private,
    }


def ensure_tls(workspace: SecureLabWorkspace):
    workspace.ensure_layout()
    directory = workspace.tls
    ca_key = directory / 'ca.key'
    ca_cert = directory / 'ca.crt'
    server_key = directory / 'server.key'
    server_csr = directory / 'server.csr'
    server_cert = directory / 'server.crt'
    extension = directory / 'server.ext'
    if not ca_key.exists():
        _run_tool(['openssl', 'genpkey', '-algorithm', 'RSA', '-pkeyopt', 'rsa_keygen_bits:2048', '-out', str(ca_key)])
    _chmod_private(ca_key)
    if not ca_cert.exists():
        _run_tool([
            'openssl', 'req', '-x509', '-new', '-key', str(ca_key), '-sha256', '-days', '3',
            '-subj', '/CN=Backup Sentinel Phase 8.2 Laboratory CA', '-out', str(ca_cert),
        ])
    _chmod_private(ca_cert)
    if not server_key.exists():
        _run_tool(['openssl', 'genpkey', '-algorithm', 'RSA', '-pkeyopt', 'rsa_keygen_bits:2048', '-out', str(server_key)])
    _chmod_private(server_key)
    if not server_csr.exists():
        _run_tool([
            'openssl', 'req', '-new', '-key', str(server_key), '-subj', '/CN=localhost', '-out', str(server_csr),
        ])
    _chmod_private(server_csr)
    if not extension.exists():
        atomic_bytes(
            extension,
            b'subjectAltName=DNS:localhost,IP:127.0.0.1\nextendedKeyUsage=serverAuth\nkeyUsage=digitalSignature,keyEncipherment\n',
        )
        _chmod_private(extension)
    if not server_cert.exists():
        _run_tool([
            'openssl', 'x509', '-req', '-in', str(server_csr), '-CA', str(ca_cert), '-CAkey', str(ca_key),
            '-CAcreateserial', '-days', '3', '-sha256', '-extfile', str(extension), '-out', str(server_cert),
        ])
    _chmod_private(server_cert)
    _run_tool(['openssl', 'verify', '-CAfile', str(ca_cert), str(server_cert)])
    for directory_path in (directory,):
        os.chmod(directory_path, 0o700)
    return {
        'ca_cert': ca_cert,
        'server_cert': server_cert,
        'server_key': server_key,
    }


def _free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


def _passive_range(size=32):
    for _ in range(80):
        start = 33000 + secrets.randbelow(9000)
        sockets = []
        try:
            for port in range(start, start + size):
                sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                sockets.append(sock)
                sock.bind(('127.0.0.1', port))
            return start, start + size - 1
        except OSError:
            continue
        finally:
            for sock in sockets:
                sock.close()
    raise LabError('ftps_port_unavailable', 'No local passive FTPS port range is available')


def prepare_ftps(workspace: SecureLabWorkspace, tls):
    password_path = workspace.keys / 'ftps-password'
    if password_path.exists():
        _chmod_private(password_path)
        password = password_path.read_text(encoding='utf-8').strip()
    else:
        password = secrets.token_urlsafe(32)
        atomic_bytes(password_path, (password + '\n').encode())
        _chmod_private(password_path)
    salt = secrets.token_hex(16)
    password_hash = hashlib.pbkdf2_hmac('sha256', password.encode(), bytes.fromhex(salt), 600000).hex()
    passive_first, passive_last = _passive_range()
    config = {
        'host': '127.0.0.1',
        'port': _free_port(),
        'passive_first': passive_first,
        'passive_last': passive_last,
        'certfile': str(tls['server_cert']),
        'keyfile': str(tls['server_key']),
        'accounts': {
            ACCOUNT_ID: {
                'enabled': True,
                'home': str(workspace.outgoing),
                'salt': salt,
                'password_hash': password_hash,
            },
        },
        'rest_supported': True,
    }
    path = workspace.state / 'ftps-server.json'
    workspace.write_json(path, config)
    os.chmod(path, 0o600)
    return {
        'path': path,
        'config': config,
        'password_file': password_path,
        'ca_file': tls['ca_cert'],
    }


class FTPSLabServer:
    def __init__(self, workspace: SecureLabWorkspace, ftps):
        self.workspace = workspace
        self.ftps = ftps
        self.log_path = workspace.logs / 'ftps-server.log'
        self.process = None

    def start(self):
        if self.process is not None and self.process.poll() is None:
            return
        with self.log_path.open('ab') as output:
            self.process = subprocess.Popen(
                [sys.executable, str(REPO_ROOT / 'infrastructure/lab/ftps_server.py'), '--config', str(self.ftps['path'])],
                cwd=REPO_ROOT,
                stdout=output,
                stderr=output,
            )
        for _ in range(100):
            if self.process.poll() is not None:
                raise LabError('ftps_start_failed', 'The local FTPS server stopped during startup')
            try:
                context = ssl.create_default_context(cafile=str(self.ftps['ca_file']))
                ftp = ftplib.FTP_TLS(context=context, timeout=0.5)
                ftp.connect('localhost', self.ftps['config']['port'])
                ftp.auth()
                ftp.close()
                return
            except (OSError, EOFError, ftplib.Error):
                time.sleep(0.1)
        raise LabError('ftps_start_timeout', 'The local FTPS server did not become ready')

    def stop(self):
        if self.process is not None and self.process.poll() is None:
            self.process.kill()
            self.process.wait(timeout=10)
        self.process = None

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, exc_type, exc, traceback):
        self.stop()
        return False


def prepare_worker(workspace: SecureLabWorkspace, ftps, keys, system_id):
    workspace.ensure_layout()
    volume = {
        'kind': 'wsl',
        'volume_id': str(uuid.uuid5(uuid.NAMESPACE_URL, str(workspace.worker_repository))),
    }
    initialize(workspace.worker_repository, volume)
    account = {
        'id': ACCOUNT_ID,
        'agent_id': AGENT_ID,
        'system_id': str(system_id),
        'host': 'localhost',
        'port': ftps['config']['port'],
        'username': ACCOUNT_ID,
        'password_file': str(ftps['password_file']),
        'ca_file': str(ftps['ca_file']),
        'remote_root': '/',
        'signing_keys': {SIGNING_KEY_ID: str(keys['trusted_public'])},
        'max_object_bytes': MAX_SECURE_BYTES,
        'block_bytes': 64 * 1024,
        'attempts': 1,
        'timeout': 5,
        'max_age_seconds': 3600,
    }
    config = {
        'format': 1,
        'repository': {
            'root': str(workspace.worker_repository),
            'max_bytes': 64 * 1024 * 1024,
            'reserve_bytes': 1024 * 1024,
            'volume': volume,
        },
        'accounts': [account],
        'concurrency': 1,
        'ack_private_key': str(keys['ack_private']),
    }
    workspace.write_json(workspace.worker_config, config)
    os.chmod(workspace.worker_config, 0o600)
    checked = load_worker_settings(workspace.worker_config)
    return checked, account


def _open_workspace_database(workspace: LabWorkspace):
    workspace.ensure_layout()
    ensure_sqlite_parent(workspace.database_url)
    engine = create_engine_for(workspace.database_url)
    Base.metadata.create_all(engine)
    if workspace.database_path.exists():
        os.chmod(workspace.database_path, 0o600)
    return engine, create_session_factory(engine)


def _bootstrap_records(session, workspace: SecureLabWorkspace):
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
            hosting_account_id=account.id,
            name=workspace.system_name,
            domain=workspace.system_domain,
            system_type=getattr(workspace, 'system_type', SystemType.APPLICATION),
            description=workspace.system_description,
            authorized_directories=list(getattr(workspace, 'authorized_directories', ['source'])),
            database_references=list(getattr(workspace, 'database_references', [])),
            criticality=Criticality.LOW,
            status=SystemStatus.ACTIVE,
            is_demo=False,
        )
        session.add(system)
        session.flush()
    location = session.scalar(select(StorageLocation).where(StorageLocation.name == workspace.storage_name))
    if location is None:
        location = StorageLocation(
            name=workspace.storage_name,
            storage_type=StorageType.LOCAL,
            root_alias=workspace.root_alias,
            location_reference='repository',
            configured_capacity_bytes=workspace.limits.max_lab_bytes,
            total_bytes=workspace.limits.max_lab_bytes,
            available_bytes=workspace.limits.max_lab_bytes,
            used_bytes=0,
            backup_bytes=0,
            reserved_bytes=0,
            minimum_free_bytes=0,
            warning_percent=75,
            critical_percent=90,
            block_percent=95,
            capacity_verified=True,
            status=StorageStatus.AVAILABLE,
            is_primary=True,
            read_only=False,
            operation_mode=ExecutionMode.LOCAL_LAB,
            last_checked_at=utcnow(),
            last_capacity_at=utcnow(),
            is_demo=False,
        )
        session.add(location)
        session.flush()
    else:
        location.storage_type = StorageType.LOCAL
        location.root_alias = workspace.root_alias
        location.location_reference = 'repository'
        location.operation_mode = ExecutionMode.LOCAL_LAB
        location.configured_capacity_bytes = workspace.limits.max_lab_bytes
        location.total_bytes = workspace.limits.max_lab_bytes
        location.is_primary = True
        location.is_demo = False
        location.last_checked_at = utcnow()
    _refresh_storage(session, workspace, location)
    session.flush()
    return account, system, location


def _refresh_storage(session, workspace: SecureLabWorkspace, location: StorageLocation):
    usage = workspace.usage_bytes()
    total = workspace.limits.max_lab_bytes
    used = min(usage, total)
    backup_bytes = session.scalar(
        select(func.coalesce(func.sum(BackupArtifact.size_bytes), 0)).where(
            BackupArtifact.storage_location_id == location.id
        )
    ) or 0
    location.configured_capacity_bytes = total
    location.total_bytes = total
    location.used_bytes = used
    location.available_bytes = max(total - used, 0)
    location.backup_bytes = int(backup_bytes)
    location.reserved_bytes = 0
    location.minimum_free_bytes = 0
    location.capacity_verified = True
    location.status = StorageStatus.FULL if used >= total * 95 // 100 else StorageStatus.AVAILABLE
    location.last_checked_at = utcnow()
    location.last_capacity_at = utcnow()
    location.last_error = None


class SecureQueueSettings:
    automation_worker_concurrency = 1
    automation_lease_seconds = 300
    automation_max_attempts = 1
    automation_retry_cap_seconds = 0


QUEUE_SETTINGS = SecureQueueSettings()


def _queue(session):
    return JobQueueService(session, QUEUE_SETTINGS)


def _request_id(key):
    return f'secure-lab:{key}'[:64]


def _next_sequence(workspace: SecureLabWorkspace):
    path = workspace.state / 'sequence.json'
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
            current = data['next']
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise LabError('sequence_invalid', 'The laboratory sequence file is invalid') from error
        if not isinstance(current, int) or isinstance(current, bool) or current < 1:
            raise LabError('sequence_invalid', 'The laboratory sequence is invalid')
    else:
        current = 1
    workspace.write_json(path, {'next': current + 1})
    return current


def _encrypt_regular_files(
    workspace: SecureLabWorkspace,
    files,
    output_path: Path,
    recipient: str,
    *,
    max_bytes=MAX_SECURE_BYTES,
):
    """Encrypt a closed set of regular files into the shared age envelope."""
    files = tuple(Path(path) for path in files)
    if not files or len({path.name for path in files}) != len(files):
        raise LabError('package_source_invalid', 'The package entries are empty or duplicated')
    if output_path.exists() or output_path.is_symlink():
        raise LabError('ciphertext_exists', 'The encrypted output already exists')
    for path in files:
        if path.is_symlink() or not path.is_file():
            raise LabError('package_source_invalid', 'A plaintext package entry is missing or unsafe')
    process = subprocess.Popen(
        [_age_binary(), '-r', recipient, '-o', str(output_path)],
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    try:
        with tarfile.open(fileobj=process.stdin, mode='w|', format=tarfile.USTAR_FORMAT) as archive:
            for path in files:
                info = path.lstat()
                if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
                    raise LabError('package_source_invalid', 'A plaintext package entry is not a regular file')
                archive.add(path, arcname=path.name, recursive=False)
        process.stdin.close()
        if process.wait(timeout=workspace.limits.timeout_seconds) != 0:
            raise LabError('encryption_failed', 'age rejected the encryption operation')
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
    if output_path.is_symlink() or not output_path.is_file():
        raise LabError('ciphertext_missing', 'age did not create a regular ciphertext file')
    os.chmod(output_path, 0o600)
    size = output_path.stat().st_size
    if size <= 0 or size > max_bytes:
        raise LabError('ciphertext_limit', 'The ciphertext size is outside the laboratory limit')
    with output_path.open('rb') as stream:
        if stream.read(22) != b'age-encryption.org/v1\n':
            raise LabError('ciphertext_format', 'The encrypted package is not age ciphertext')
    return size, workspace.sha256_file(output_path)


def _encrypt_plaintext(workspace: SecureLabWorkspace, plain_dir: Path, output_path: Path, recipient: str):
    return _encrypt_regular_files(
        workspace,
        [plain_dir / name for name in (ARCHIVE_NAME, MANIFEST_NAME, CHECKSUMS_NAME)],
        output_path,
        recipient,
    )


def _build_transfer_envelope(
    workspace: SecureLabWorkspace,
    bundle_dir: Path,
    *,
    backup_id,
    system_id,
    payload_size,
    payload_sha256,
    keys,
):
    """Write the shared signed transfer and publication envelope."""
    desc = descriptor({
        'format': FORMAT,
        'object_id': backup_id,
        'agent_id': AGENT_ID,
        'system_id': system_id,
        'encryption_key_id': ENCRYPTION_KEY_ID,
        'signing_key_id': SIGNING_KEY_ID,
        'payload_size': payload_size,
        'payload_sha256': payload_sha256,
        'chunk_size': 64 * 1024,
    })
    transfer_raw = canonical(desc)
    atomic_bytes(bundle_dir / 'transfer.json', transfer_raw)
    atomic_bytes(bundle_dir / 'transfer.sig', sign(transfer_raw, keys['origin_private']))
    sequence = _next_sequence(workspace)
    publication_body = {
        'format': PUBLICATION,
        'agent_id': AGENT_ID,
        'system_id': system_id,
        'object_id': backup_id,
        'signing_key_id': SIGNING_KEY_ID,
        'created_at': utc_text(datetime.now(UTC)),
        'sequence': sequence,
        'descriptor_sha256': hashlib.sha256(transfer_raw).hexdigest(),
    }
    publication(publication_body, desc, now=time.time(), max_age=3600)
    publication_raw = canonical(publication_body)
    atomic_bytes(bundle_dir / 'publication.json', publication_raw)
    atomic_bytes(bundle_dir / 'publication.sig', sign(publication_raw, keys['origin_private']))
    return desc, transfer_raw, publication_raw


def build_secure_package(
    workspace: SecureLabWorkspace,
    scan: SourceScan,
    *,
    backup_id,
    job_id,
    system_id,
    run_key,
    keys,
    created_at=None,
):
    workspace.ensure_layout()
    backup_id = str(uuid.UUID(str(backup_id)))
    job_id = str(uuid.UUID(str(job_id)))
    system_id = str(uuid.UUID(str(system_id)))
    created_at = created_at or datetime.now(UTC)
    run_dir = workspace.staging / f'{backup_id}-secure'
    if run_dir.exists() or run_dir.is_symlink():
        raise LabError('staging_exists', 'The secure staging directory already exists for this run')
    run_dir.mkdir(mode=0o700, parents=True, exist_ok=False)
    plain_dir = run_dir / 'plain'
    bundle_dir = run_dir / 'bundle'
    build = build_archive(workspace, scan, plain_dir)
    verification = verify_archive(
        workspace,
        build.archive_path,
        build.records,
        build.directories,
        extraction_dir=workspace.verification / f'{backup_id}-plain',
    )
    write_manifest(
        workspace,
        plain_dir,
        build=build,
        verification=verification,
        backup_id=backup_id,
        job_id=job_id,
        system_id=system_id,
        run_key=run_key,
        created_at=created_at,
        extraction_reference=f'verification/{backup_id}-plain',
    )
    inner_manifest_path = plain_dir / MANIFEST_NAME
    checksums_path = plain_dir / CHECKSUMS_NAME
    bundle_dir.mkdir(mode=0o700)
    ciphertext_size, ciphertext_sha256 = _encrypt_plaintext(
        workspace,
        plain_dir,
        bundle_dir / 'payload.age',
        keys['recipient'],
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
    secure_manifest = {
        'schema_version': SCHEMA_VERSION,
        'format': SECURE_FORMAT,
        'kind': SECURE_KIND,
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
        'plaintext': {
            'archive_size_bytes': build.archive_size,
            'archive_sha256': build.archive_sha256,
            'manifest_sha256': workspace.sha256_file(inner_manifest_path),
            'checksums_sha256': workspace.sha256_file(checksums_path),
            'files': len(build.records),
            'directories': len(build.directories),
            'bytes': scan.total_bytes,
        },
        'limits': {
            'max_source_bytes': workspace.limits.max_source_bytes,
            'max_files': workspace.limits.max_files,
            'max_lab_bytes': workspace.limits.max_lab_bytes,
            'timeout_seconds': workspace.limits.timeout_seconds,
        },
        'warnings': [
            'LOCAL_LAB evidence only; it is not enterprise recovery or production protection.',
            'The encrypted package is readable only with the separate laboratory recovery identity.',
        ],
    }
    secure_raw = canonical(secure_manifest)
    manifest_path = run_dir / SECURE_MANIFEST_NAME
    signature_path = run_dir / SECURE_SIGNATURE_NAME
    atomic_bytes(manifest_path, secure_raw)
    atomic_bytes(signature_path, sign(secure_raw, keys['origin_private']))
    verify(secure_raw, signature_path.read_bytes(), keys['trusted_public'])
    verify(transfer_raw, (bundle_dir / 'transfer.sig').read_bytes(), keys['trusted_public'])
    verify(publication_raw, (bundle_dir / 'publication.sig').read_bytes(), keys['trusted_public'])
    return SecurePackage(
        run_dir=run_dir,
        plain_dir=plain_dir,
        bundle_dir=bundle_dir,
        manifest_path=manifest_path,
        manifest_signature_path=signature_path,
        backup_id=backup_id,
        archive_size=build.archive_size,
        archive_sha256=build.archive_sha256,
        ciphertext_size=ciphertext_size,
        ciphertext_sha256=ciphertext_sha256,
        descriptor_sha256=hashlib.sha256(transfer_raw).hexdigest(),
        manifest_sha256=workspace.sha256_file(manifest_path),
        manifest_body=secure_manifest,
    )


def _require_plain_int(value, *, minimum=0, maximum=None):
    if not isinstance(value, int) or isinstance(value, bool) or value < minimum:
        raise LabError('secure_manifest_invalid', 'A secure manifest integer is invalid')
    if maximum is not None and value > maximum:
        raise LabError('secure_manifest_invalid', 'A secure manifest integer exceeds its limit')
    return value


DATABASE_EXPORT_FORMAT = 'mariadb-dump/gzip'
DATABASE_CONSISTENCY = 'single-transaction-innodb-no-ddl'
DATABASE_ARTIFACT_OVERHEAD = 64 * 1024


def _validate_database_manifest_blocks(data, *, workspace=None):
    database = data['database']
    expected_database = {
        'engine', 'engine_version', 'logical_name', 'source_instance_sha256',
        'export_format', 'consistency', 'tables', 'rows', 'objects', 'inventory_sha256',
    }
    if not isinstance(database, dict) or set(database) != expected_database:
        raise LabError('secure_manifest_schema', 'The secure manifest database fields are invalid')
    if database['engine'] != 'MariaDB':
        raise LabError('secure_manifest_database', 'The secure manifest database engine is not MariaDB')
    if database['export_format'] != DATABASE_EXPORT_FORMAT:
        raise LabError('secure_manifest_database', 'The secure database export format is invalid')
    if database['consistency'] != DATABASE_CONSISTENCY:
        raise LabError('secure_manifest_database', 'The secure database consistency method is invalid')
    if not isinstance(database['engine_version'], str) or not 1 <= len(database['engine_version']) <= 80:
        raise LabError('secure_manifest_database', 'The secure database engine version is invalid')
    if not isinstance(database['logical_name'], str) or re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,63}', database['logical_name']) is None:
        raise LabError('secure_manifest_database', 'The secure database logical name is invalid')
    hex_digest(database['source_instance_sha256'])
    hex_digest(database['inventory_sha256'])
    max_tables = workspace.limits.max_tables if workspace is not None else 100
    max_rows = workspace.limits.max_rows if workspace is not None else 1_000_000
    tables = _require_plain_int(database['tables'], minimum=0, maximum=max_tables)
    rows = _require_plain_int(database['rows'], minimum=0, maximum=max_rows)
    objects = database['objects']
    expected_objects = {'tables', 'views', 'triggers', 'procedures', 'functions', 'events', 'foreign_keys'}
    if not isinstance(objects, dict) or set(objects) != expected_objects:
        raise LabError('secure_manifest_schema', 'The secure manifest database object counts are invalid')
    for key in expected_objects:
        _require_plain_int(objects[key], maximum=max_tables if key == 'tables' else 10000)
    if objects['tables'] != tables:
        raise LabError('secure_manifest_database', 'The secure database table counts are inconsistent')
    plaintext = data['plaintext']
    expected_plaintext = {
        'dump_size_bytes', 'dump_sha256', 'dump_uncompressed_size_bytes',
        'dump_uncompressed_sha256', 'manifest_sha256', 'checksums_sha256', 'tables', 'rows',
    }
    if not isinstance(plaintext, dict) or set(plaintext) != expected_plaintext:
        raise LabError('secure_manifest_schema', 'The secure manifest database plaintext fields are invalid')
    max_dump = workspace.limits.max_dump_bytes if workspace is not None else 64 * 1024 * 1024
    max_uncompressed = workspace.limits.max_dump_uncompressed_bytes if workspace is not None else 256 * 1024 * 1024
    _require_plain_int(plaintext['dump_size_bytes'], minimum=1, maximum=max_dump)
    _require_plain_int(plaintext['dump_uncompressed_size_bytes'], minimum=1, maximum=max_uncompressed)
    for key in ('dump_sha256', 'dump_uncompressed_sha256', 'manifest_sha256', 'checksums_sha256'):
        hex_digest(plaintext[key])
    if plaintext['tables'] != tables or plaintext['rows'] != rows:
        raise LabError('secure_manifest_database', 'The secure database plaintext counts are inconsistent')
    return database


def validate_secure_manifest(data, *, workspace: SecureLabWorkspace | None = None):
    if not isinstance(data, dict):
        raise LabError('secure_manifest_invalid', 'The secure manifest must be an object')
    expected = {
        'schema_version', 'format', 'kind', 'backup_id', 'job_id', 'system_id', 'agent_id',
        'agent_version', 'created_at', 'execution_mode', 'provenance', 'encryption', 'signing',
        'artifact', 'transfer', 'plaintext', 'limits', 'warnings',
    }
    kind = data.get('kind')
    if kind == DATABASE_SECURE_KIND:
        expected = expected | {'database'}
    if set(data) != expected:
        raise LabError('secure_manifest_schema', 'The secure manifest fields are not supported')
    if data['schema_version'] != SCHEMA_VERSION or data['format'] != SECURE_FORMAT or kind not in {SECURE_KIND, DATABASE_SECURE_KIND}:
        raise LabError('secure_manifest_schema', 'The secure manifest format is not supported')
    for key in ('backup_id', 'job_id', 'system_id'):
        try:
            if str(uuid.UUID(data[key])) != data[key]:
                raise ValueError
        except (TypeError, ValueError, AttributeError) as error:
            raise LabError('secure_manifest_invalid', f'The secure manifest {key} is invalid') from error
    trusted_version = workspace.agent_version if workspace is not None else '8.2'
    if data['agent_id'] != AGENT_ID or data['agent_version'] != trusted_version:
        raise LabError('secure_manifest_identity', 'The secure manifest agent identity is not trusted')
    if data['execution_mode'] != ExecutionMode.LOCAL_LAB.value or data['provenance'] != ExecutionMode.LOCAL_LAB.value:
        raise LabError('secure_manifest_provenance', 'The secure manifest is not LOCAL_LAB provenance')
    if not isinstance(data['created_at'], str) or not data['created_at'].endswith('Z'):
        raise LabError('secure_manifest_invalid', 'The secure manifest creation time is invalid')
    encryption = data['encryption']
    if not isinstance(encryption, dict) or set(encryption) != {'applied', 'algorithm', 'key_id'}:
        raise LabError('secure_manifest_schema', 'The secure manifest encryption fields are invalid')
    if encryption['applied'] is not True or encryption['algorithm'] != 'age-x25519' or encryption['key_id'] != ENCRYPTION_KEY_ID:
        raise LabError('secure_manifest_encryption', 'The secure manifest encryption contract is invalid')
    signing = data['signing']
    if not isinstance(signing, dict) or set(signing) != {'algorithm', 'key_id'}:
        raise LabError('secure_manifest_schema', 'The secure manifest signing fields are invalid')
    if signing['algorithm'] != 'Ed25519' or signing['key_id'] != SIGNING_KEY_ID:
        raise LabError('secure_manifest_signing', 'The secure manifest signing contract is invalid')
    artifact = data['artifact']
    if not isinstance(artifact, dict) or set(artifact) != {'name', 'size_bytes', 'sha256'}:
        raise LabError('secure_manifest_schema', 'The secure manifest artifact fields are invalid')
    if artifact['name'] != 'payload.age':
        raise LabError('secure_manifest_artifact', 'The secure manifest artifact name is invalid')
    maximum_artifact = (
        workspace.limits.max_dump_bytes + DATABASE_ARTIFACT_OVERHEAD
        if workspace is not None and kind == DATABASE_SECURE_KIND
        else (
            64 * 1024 * 1024 + DATABASE_ARTIFACT_OVERHEAD
            if kind == DATABASE_SECURE_KIND
            else MAX_SECURE_BYTES
        )
    )
    _require_plain_int(artifact['size_bytes'], minimum=1, maximum=maximum_artifact)
    hex_digest(artifact['sha256'])
    transfer = data['transfer']
    if not isinstance(transfer, dict) or set(transfer) != {'descriptor_sha256'}:
        raise LabError('secure_manifest_schema', 'The secure manifest transfer fields are invalid')
    hex_digest(transfer['descriptor_sha256'])
    if kind == DATABASE_SECURE_KIND:
        _validate_database_manifest_blocks(data, workspace=workspace)
    else:
        plaintext = data['plaintext']
        expected_plaintext = {
            'archive_size_bytes', 'archive_sha256', 'manifest_sha256', 'checksums_sha256',
            'files', 'directories', 'bytes',
        }
        if not isinstance(plaintext, dict) or set(plaintext) != expected_plaintext:
            raise LabError('secure_manifest_schema', 'The secure manifest plaintext fields are invalid')
        _require_plain_int(plaintext['archive_size_bytes'], minimum=1, maximum=MAX_SECURE_BYTES)
        _require_plain_int(plaintext['files'], maximum=100)
        _require_plain_int(plaintext['directories'], maximum=100)
        _require_plain_int(plaintext['bytes'], maximum=MAX_SECURE_BYTES)
        for key in ('archive_sha256', 'manifest_sha256', 'checksums_sha256'):
            hex_digest(plaintext[key])
    limits = data['limits']
    expected_limits = {'max_source_bytes', 'max_files', 'max_lab_bytes', 'timeout_seconds'}
    if kind == DATABASE_SECURE_KIND:
        expected_limits |= {'max_dump_bytes', 'max_dump_uncompressed_bytes', 'max_tables', 'max_rows'}
    if not isinstance(limits, dict) or set(limits) != expected_limits:
        raise LabError('secure_manifest_schema', 'The secure manifest limits fields are invalid')
    for key in expected_limits:
        _require_plain_int(limits[key], minimum=1, maximum=8 * 1024**3)
    if workspace is not None:
        expected_values = {
            'max_source_bytes': workspace.limits.max_source_bytes,
            'max_files': workspace.limits.max_files,
            'max_lab_bytes': workspace.limits.max_lab_bytes,
            'timeout_seconds': workspace.limits.timeout_seconds,
        }
        if kind == DATABASE_SECURE_KIND:
            expected_values.update({
                'max_dump_bytes': workspace.limits.max_dump_bytes,
                'max_dump_uncompressed_bytes': workspace.limits.max_dump_uncompressed_bytes,
                'max_tables': workspace.limits.max_tables,
                'max_rows': workspace.limits.max_rows,
            })
        if any(limits[key] != value for key, value in expected_values.items()):
            raise LabError('secure_manifest_limits', 'The secure manifest limits do not match the laboratory')
    warnings = data['warnings']
    if not isinstance(warnings, list) or not warnings or not all(isinstance(item, str) and item for item in warnings):
        raise LabError('secure_manifest_schema', 'The secure manifest warnings are invalid')
    return data


def _load_verified_manifest(raw, signature, public_path, workspace=None, expected_backup_id=None):
    try:
        verify(raw, signature, public_path)
    except (InvalidSignature, ValueError) as error:
        raise LabError('manifest_signature_invalid', 'The secure manifest signature is invalid') from error
    try:
        data = decode(raw)
    except ValueError as error:
        raise LabError('secure_manifest_invalid', 'The secure manifest is not valid canonical JSON') from error
    if raw != canonical(data):
        raise LabError('secure_manifest_invalid', 'The secure manifest is not canonical')
    validate_secure_manifest(data, workspace=workspace)
    if expected_backup_id is not None and data['backup_id'] != str(expected_backup_id):
        raise LabError('manifest_identity_mismatch', 'The secure manifest backup id does not match')
    return data


def _load_bundle_files(bundle_dir: Path):
    bundle_dir = Path(bundle_dir)
    if bundle_dir.is_symlink() or not bundle_dir.is_dir():
        raise LabError('bundle_missing', 'The downloaded bundle is missing or unsafe')
    actual = {path.name for path in bundle_dir.iterdir()}
    expected = BUNDLE
    if SECURE_MANIFEST_NAME in actual or SECURE_SIGNATURE_NAME in actual:
        expected = BUNDLE | {SECURE_MANIFEST_NAME, SECURE_SIGNATURE_NAME}
    if actual != expected:
        raise LabError('bundle_contents_invalid', 'The downloaded bundle has unexpected entries')
    for name in expected:
        path = bundle_dir / name
        if path.is_symlink() or not path.is_file():
            raise LabError('bundle_contents_invalid', f'A bundle entry is not a regular file: {name}')
    return bundle_dir


def verify_secure_bundle(
    workspace: SecureLabWorkspace,
    bundle_dir: Path,
    manifest_path: Path,
    signature_path: Path,
    *,
    expected_backup_id=None,
    tls_version=None,
):
    workspace.ensure_layout()
    bundle_dir = _load_bundle_files(bundle_dir)
    manifest_path = Path(manifest_path)
    signature_path = Path(signature_path)
    if manifest_path.is_symlink() or not manifest_path.is_file():
        raise LabError('manifest_missing', 'The secure manifest is missing or unsafe')
    if signature_path.is_symlink() or not signature_path.is_file() or signature_path.stat().st_size != 64:
        raise LabError('manifest_signature_invalid', 'The secure manifest signature is missing or invalid')
    raw_manifest = manifest_path.read_bytes()
    manifest = _load_verified_manifest(
        raw_manifest,
        signature_path.read_bytes(),
        workspace.trust / 'trusted-signing-public.pem',
        workspace,
        expected_backup_id,
    )
    transfer_raw = (bundle_dir / 'transfer.json').read_bytes()
    try:
        desc = descriptor(decode(transfer_raw))
    except ValueError as error:
        raise LabError('transfer_invalid', 'The transfer descriptor is invalid') from error
    if transfer_raw != canonical(desc):
        raise LabError('transfer_invalid', 'The transfer descriptor is not canonical')
    if desc['object_id'] != manifest['backup_id'] or desc['system_id'] != manifest['system_id']:
        raise LabError('transfer_identity_mismatch', 'The transfer descriptor identity does not match the manifest')
    if desc['agent_id'] != manifest['agent_id'] or desc['encryption_key_id'] != ENCRYPTION_KEY_ID:
        raise LabError('transfer_identity_mismatch', 'The transfer descriptor key or agent identity does not match')
    if desc['signing_key_id'] != SIGNING_KEY_ID:
        raise LabError('transfer_identity_mismatch', 'The transfer signing key is not trusted')
    try:
        verify(transfer_raw, (bundle_dir / 'transfer.sig').read_bytes(), workspace.trust / 'trusted-signing-public.pem')
    except (InvalidSignature, ValueError) as error:
        raise LabError('transfer_signature_invalid', 'The transfer signature is invalid') from error
    if hashlib.sha256(transfer_raw).hexdigest() != manifest['transfer']['descriptor_sha256']:
        raise LabError('transfer_digest_mismatch', 'The transfer descriptor digest does not match the manifest')
    if desc['payload_size'] != manifest['artifact']['size_bytes'] or desc['payload_sha256'] != manifest['artifact']['sha256']:
        raise LabError('artifact_mismatch', 'The transfer payload does not match the secure manifest')
    payload = bundle_dir / 'payload.age'
    if payload.stat().st_size != manifest['artifact']['size_bytes']:
        raise LabError('ciphertext_size_mismatch', 'The ciphertext size does not match the secure manifest')
    if file_hash(payload) != manifest['artifact']['sha256']:
        raise LabError('ciphertext_checksum_mismatch', 'The ciphertext checksum does not match the secure manifest')
    publication_raw = (bundle_dir / 'publication.json').read_bytes()
    try:
        pub = decode(publication_raw)
        publication(pub, desc, now=time.time(), max_age=10 * 366 * 86400)
    except ValueError as error:
        raise LabError('publication_invalid', 'The publication is invalid') from error
    if publication_raw != canonical(pub):
        raise LabError('publication_invalid', 'The publication is not canonical')
    try:
        verify(publication_raw, (bundle_dir / 'publication.sig').read_bytes(), workspace.trust / 'trusted-signing-public.pem')
    except (InvalidSignature, ValueError) as error:
        raise LabError('publication_signature_invalid', 'The publication signature is invalid') from error
    return SecureVerification(manifest=manifest, descriptor=desc, publication=pub, tls_version=tls_version)


def _verify_inner_backup(workspace: SecureLabWorkspace, directory: Path, secure_manifest):
    expected_names = {ARCHIVE_NAME, MANIFEST_NAME, CHECKSUMS_NAME}
    actual_names = {path.name for path in directory.iterdir()}
    if actual_names != expected_names:
        raise LabError('inner_package_invalid', 'The decrypted package does not contain exactly the expected files')
    for name in expected_names:
        path = directory / name
        if path.is_symlink() or not path.is_file():
            raise LabError('inner_package_invalid', f'A decrypted entry is not a regular file: {name}')
    inner = read_manifest(workspace, directory / MANIFEST_NAME, allowed_root=directory)
    if inner.get('schema_version') != 1 or inner.get('kind') != 'backup-sentinel-local-lab':
        raise LabError('inner_manifest_invalid', 'The decrypted backup manifest is not supported')
    if inner.get('status') != 'COMPLETED' or inner.get('execution_mode') != ExecutionMode.LOCAL_LAB.value:
        raise LabError('inner_manifest_incomplete', 'The decrypted backup is not a completed LOCAL_LAB backup')
    if inner.get('backup_id') != secure_manifest['backup_id'] or inner.get('job_id') != secure_manifest['job_id']:
        raise LabError('inner_identity_mismatch', 'The decrypted backup identity does not match the secure manifest')
    if inner.get('system_id') != secure_manifest['system_id']:
        raise LabError('inner_identity_mismatch', 'The decrypted backup system does not match the secure manifest')
    encryption = inner.get('encryption')
    if not isinstance(encryption, dict) or encryption.get('applied') is not False:
        raise LabError('inner_manifest_invalid', 'The inner origin archive manifest must describe the unencrypted archive')
    archive = inner.get('archive')
    if not isinstance(archive, dict) or archive.get('name') != ARCHIVE_NAME:
        raise LabError('inner_manifest_invalid', 'The inner archive descriptor is invalid')
    archive_path = directory / ARCHIVE_NAME
    archive_size = archive_path.stat().st_size
    archive_sha256 = workspace.sha256_file(archive_path)
    if archive.get('size_bytes') != archive_size or archive.get('sha256') != archive_sha256:
        raise LabError('inner_archive_mismatch', 'The inner archive checksum does not match its manifest')
    records = _manifest_records(workspace, inner)
    source, directories = _manifest_directories(workspace, inner)
    if source.get('files') != len(records) or source.get('directories') != len(directories):
        raise LabError('inner_manifest_invalid', 'The inner source totals are inconsistent')
    if source.get('bytes') != sum(record.size_bytes for record in records):
        raise LabError('inner_manifest_invalid', 'The inner source byte total is inconsistent')
    restore_dir = directory / 'restore'
    verification = verify_archive(workspace, archive_path, records, directories, extraction_dir=restore_dir)
    checksums_expected = (
        f"{archive_sha256}  {ARCHIVE_NAME}\n"
        f"{workspace.sha256_file(directory / MANIFEST_NAME)}  {MANIFEST_NAME}\n"
    )
    if (directory / CHECKSUMS_NAME).read_text(encoding='utf-8') != checksums_expected:
        raise LabError('inner_checksums_mismatch', 'The inner checksums file is inconsistent')
    manifest_sha256 = workspace.sha256_file(directory / MANIFEST_NAME)
    checksums_sha256 = workspace.sha256_file(directory / CHECKSUMS_NAME)
    plaintext = secure_manifest['plaintext']
    if plaintext['archive_size_bytes'] != archive_size or plaintext['archive_sha256'] != archive_sha256:
        raise LabError('inner_archive_mismatch', 'The inner archive does not match the secure manifest')
    if plaintext['manifest_sha256'] != manifest_sha256 or plaintext['checksums_sha256'] != checksums_sha256:
        raise LabError('inner_metadata_mismatch', 'The inner metadata does not match the secure manifest')
    if plaintext['files'] != len(records) or plaintext['directories'] != len(directories):
        raise LabError('inner_scope_mismatch', 'The inner scope does not match the secure manifest')
    if plaintext['bytes'] != source['bytes']:
        raise LabError('inner_scope_mismatch', 'The inner byte total does not match the secure manifest')
    files_compared = 0
    for record in records:
        path = restore_dir / record.path
        info = path.lstat()
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
            raise LabError('inner_file_invalid', 'An inner backup file is not a regular file')
        if info.st_size != record.size_bytes or stat.S_IMODE(info.st_mode) != record.mode:
            raise LabError('inner_file_mismatch', 'An inner backup file size or mode is incorrect')
        if workspace.sha256_file(path) != record.sha256:
            raise LabError('inner_file_checksum_mismatch', 'An inner backup file checksum is incorrect')
        files_compared += 1
    inner_verification = inner.get('verification')
    if not isinstance(inner_verification, dict) or inner_verification.get('passed') is not True:
        raise LabError('inner_verification_failed', 'The decrypted backup lacks a passing origin verification')
    if inner_verification.get('restore_test') != 'PASSED':
        raise LabError('inner_restore_failed', 'The decrypted backup lacks a passing origin restore test')
    return {
        'passed': True,
        'files_compared': files_compared,
        'files': len(records),
        'directories': len(directories),
        'bytes': source['bytes'],
        'archive_size_bytes': archive_size,
        'archive_sha256': archive_sha256,
        'manifest_sha256': manifest_sha256,
        'checksums_sha256': checksums_sha256,
        'archive_verification': verification,
        'restore_test': 'PASSED',
    }


def decrypt_and_verify(
    workspace: SecureLabWorkspace,
    bundle_dir: Path,
    secure_manifest,
    *,
    target_dir: Path,
    identity_path: Path | None = None,
):
    workspace.ensure_layout()
    bundle_dir = _load_bundle_files(bundle_dir)
    identity_path = Path(identity_path) if identity_path is not None else workspace.receiver_keys / 'identity.agekey'
    _chmod_private(identity_path)
    target_dir = Path(target_dir)
    if target_dir.exists() or target_dir.is_symlink():
        raise LabError('verification_exists', 'The decryption target already exists')
    target_dir.mkdir(mode=0o700, parents=True, exist_ok=False)
    process = subprocess.Popen(
        [_age_binary(), '-d', '-i', str(identity_path), str(bundle_dir / 'payload.age')],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    seen = set()
    total = 0
    try:
        with tarfile.open(fileobj=process.stdout, mode='r|') as archive:
            for entry in archive:
                if entry.name not in {ARCHIVE_NAME, MANIFEST_NAME, CHECKSUMS_NAME} or entry.name in seen:
                    raise LabError('decrypted_scope_mismatch', 'The encrypted package contains an unexpected entry')
                if entry.issym() or entry.islnk() or not entry.isfile():
                    raise LabError('decrypted_entry_invalid', 'The encrypted package contains a non-regular entry')
                total += entry.size
                if entry.size < 0 or entry.size > MAX_SECURE_BYTES or total > MAX_SECURE_BYTES:
                    raise LabError('decrypted_size_limit', 'The decrypted package exceeds the laboratory limit')
                source = archive.extractfile(entry)
                if source is None:
                    raise LabError('decrypted_entry_invalid', 'A decrypted entry could not be read')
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
            raise LabError('decryption_failed', 'age rejected the decryption authentication')
        if seen != {ARCHIVE_NAME, MANIFEST_NAME, CHECKSUMS_NAME}:
            raise LabError('decrypted_scope_mismatch', 'The encrypted package is incomplete')
        inner = _verify_inner_backup(workspace, target_dir, secure_manifest)
        return {
            'state': 'VERIFIED',
            'target': str(target_dir.relative_to(workspace.root)),
            'identity_key_id': ENCRYPTION_KEY_ID,
            **inner,
        }
    except (tarfile.TarError, OSError, ValueError) as error:
        raise LabError('decryption_failed', 'The encrypted package could not be decrypted safely') from error
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
        if process.returncode not in (0, None) and target_dir.exists():
            shutil.rmtree(target_dir, ignore_errors=True)


def _copy_regular(source: Path, destination: Path, *, max_bytes, current_total=0):
    source = Path(source)
    info = source.lstat()
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
        raise LabError('unsafe_quarantine_entry', 'A quarantine entry is not a regular file')
    if current_total + info.st_size > max_bytes:
        raise LabError('quarantine_size_limit', 'The quarantine evidence exceeds the size limit')
    descriptor = os.open(source, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        with os.fdopen(descriptor, 'rb') as input_stream:
            target_descriptor = os.open(
                destination,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                0o600,
            )
            with os.fdopen(target_descriptor, 'wb') as output:
                shutil.copyfileobj(input_stream, output, length=64 * 1024)
                output.flush()
                os.fsync(output.fileno())
    finally:
        if destination.exists() and not destination.is_symlink():
            os.chmod(destination, 0o600)
    return info.st_size


def quarantine_bundle(workspace: SecureLabWorkspace, source_dir: Path, *, object_id_value, reason, message):
    workspace.ensure_layout()
    object_id(str(object_id_value))
    source_dir = Path(source_dir)
    if source_dir.is_symlink() or not source_dir.is_dir():
        raise LabError('quarantine_source_missing', 'The quarantine source is missing or unsafe')
    target = workspace.quarantine / f'{object_id_value}-{uuid.uuid4().hex[:8]}'
    target.mkdir(mode=0o700, parents=True, exist_ok=False)
    copied = []
    total = 0
    allowed = set(BUNDLE) | {SECURE_MANIFEST_NAME, SECURE_SIGNATURE_NAME}
    for name in sorted(allowed):
        source = source_dir / name
        if not source.exists():
            continue
        if source.is_symlink() or not source.is_file():
            raise LabError('unsafe_quarantine_entry', f'A quarantine entry is unsafe: {name}')
        total += _copy_regular(source, target / name, max_bytes=MAX_QUARANTINE_BYTES, current_total=total)
        copied.append(name)
    reason_data = {
        'status': 'QUARANTINED',
        'reason': str(reason)[:120],
        'message': str(message)[:500],
        'object_id': str(object_id_value),
        'created_at': utc_text(datetime.now(UTC)),
        'registered': False,
        'counted_valid': False,
        'files': copied,
        'bytes': total,
    }
    workspace.write_json(target / 'reason.json', reason_data)
    return {
        'status': 'QUARANTINED',
        'path': str(target.relative_to(workspace.root)),
        'reason': reason_data['reason'],
        'files': copied,
        'bytes': total,
        'registered': False,
        'counted_valid': False,
    }


def quarantine_remote(workspace: SecureLabWorkspace, account, object_id_value, *, reason, message):
    workspace.ensure_layout()
    oid = object_id(str(object_id_value))
    target = workspace.quarantine / f'{oid}-{uuid.uuid4().hex[:8]}'
    target.mkdir(mode=0o700, parents=True, exist_ok=False)
    names = sorted(BUNDLE | {f'{oid}.manifest.json', f'{oid}.manifest.sig'})
    copied = []
    total = 0
    retrieval_error = None
    try:
        with connection(account) as ftp:
            ftp.voidcmd('TYPE I')
            for remote_name in names:
                local_name = SECURE_MANIFEST_NAME if remote_name == f'{oid}.manifest.json' else (
                    SECURE_SIGNATURE_NAME if remote_name == f'{oid}.manifest.sig' else remote_name
                )
                try:
                    size = ftp.size(remote_name)
                except ftplib.Error:
                    continue
                if size is None or size < 0 or total + size > MAX_QUARANTINE_BYTES:
                    continue
                destination = target / local_name
                descriptor = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
                try:
                    with os.fdopen(descriptor, 'wb') as output:
                        def receive(chunk):
                            nonlocal total
                            total += len(chunk)
                            if total > MAX_QUARANTINE_BYTES:
                                raise LabError('quarantine_size_limit', 'Quarantine evidence exceeded the size limit')
                            output.write(chunk)
                        ftp.retrbinary('RETR ' + remote_name, receive, blocksize=64 * 1024)
                        output.flush()
                        os.fsync(output.fileno())
                finally:
                    if destination.exists() and not destination.is_symlink():
                        os.chmod(destination, 0o600)
                copied.append(local_name)
    except (OSError, EOFError, ValueError, ftplib.Error, LabError) as error:
        retrieval_error = str(error)[:300]
    reason_data = {
        'status': 'QUARANTINED',
        'reason': str(reason)[:120],
        'message': str(message)[:500],
        'object_id': oid,
        'created_at': utc_text(datetime.now(UTC)),
        'registered': False,
        'counted_valid': False,
        'files': copied,
        'bytes': total,
        'retrieval_error': retrieval_error,
    }
    workspace.write_json(target / 'reason.json', reason_data)
    return {
        'status': 'QUARANTINED',
        'path': str(target.relative_to(workspace.root)),
        'reason': reason_data['reason'],
        'files': copied,
        'bytes': total,
        'retrieval_error': retrieval_error,
        'registered': False,
        'counted_valid': False,
    }


def fetch_secure_manifest(workspace: SecureLabWorkspace, account, oid):
    oid = object_id(str(oid))
    with connection(account) as ftp:
        tls_version = ftp.sock.version() if isinstance(ftp.sock, ssl.SSLSocket) else None
        raw = metadata(ftp, f'{oid}.manifest.json', limit=MAX_METADATA_BYTES)
        signature = metadata(ftp, f'{oid}.manifest.sig', limit=64)
        ftp.voidcmd('TYPE I')
        online_size = ftp.size(f'{oid}/payload.age')
    manifest = _load_verified_manifest(
        raw,
        signature,
        workspace.trust / 'trusted-signing-public.pem',
        workspace,
        oid,
    )
    if online_size is not None and online_size != manifest['artifact']['size_bytes']:
        raise LabError('remote_size_mismatch', 'The remote ciphertext size does not match the signed manifest')
    return manifest, raw, signature, tls_version, online_size


def preflight(workspace: SecureLabWorkspace, account, oid):
    manifest, raw, signature, tls_version, online_size = fetch_secure_manifest(workspace, account, oid)
    return {
        'manifest': manifest,
        'raw': raw,
        'signature': signature,
        'tls_version': tls_version,
        'online_size': online_size,
    }


def download_once(config, oid):
    account = config['accounts'][0]
    worker = DownloadWorker(config)
    result = worker.download(account, oid)
    return result


def publish_to_outgoing(workspace: SecureLabWorkspace, package: SecurePackage):
    workspace.ensure_layout()
    target = workspace.outgoing / package.backup_id
    publish(package.bundle_dir, target)
    manifest_raw = package.manifest_path.read_bytes()
    signature = package.manifest_signature_path.read_bytes()
    atomic_bytes(workspace.outgoing / f'{package.backup_id}.manifest.json', manifest_raw)
    atomic_bytes(workspace.outgoing / f'{package.backup_id}.manifest.sig', signature)
    return {
        'bundle': str(target.relative_to(workspace.root)),
        'manifest': str((workspace.outgoing / f'{package.backup_id}.manifest.json').relative_to(workspace.root)),
        'signature': str((workspace.outgoing / f'{package.backup_id}.manifest.sig').relative_to(workspace.root)),
        'manifest_sha256': hashlib.sha256(manifest_raw).hexdigest(),
    }


def publish_final_artifact(workspace: SecureLabWorkspace, downloaded_dir: Path, manifest_path: Path, signature_path: Path, backup_id, *, max_bytes=MAX_QUARANTINE_BYTES):
    workspace.ensure_layout()
    backup_id = str(uuid.UUID(str(backup_id)))
    downloaded_dir = _load_bundle_files(downloaded_dir)
    stage = workspace.repository / f'.incoming-{uuid.uuid4().hex}'
    stage.mkdir(mode=0o700, parents=True, exist_ok=False)
    for name in BUNDLE:
        _copy_regular(downloaded_dir / name, stage / name, max_bytes=max_bytes)
    _copy_regular(manifest_path, stage / SECURE_MANIFEST_NAME, max_bytes=max_bytes)
    _copy_regular(signature_path, stage / SECURE_SIGNATURE_NAME, max_bytes=1024)
    verify_secure_bundle(
        workspace,
        stage,
        stage / SECURE_MANIFEST_NAME,
        stage / SECURE_SIGNATURE_NAME,
        expected_backup_id=backup_id,
    )
    destination = workspace.repository / backup_id
    if destination.exists() or destination.is_symlink():
        raise LabError('artifact_already_published', 'The secure artifact destination already exists')
    publish(stage, destination)
    return destination


def verify_final_artifact(workspace: SecureLabWorkspace, backup_id):
    backup_id = str(uuid.UUID(str(backup_id)))
    final = workspace.repository / backup_id
    return verify_secure_bundle(
        workspace,
        final,
        final / SECURE_MANIFEST_NAME,
        final / SECURE_SIGNATURE_NAME,
        expected_backup_id=backup_id,
    )


def _summary(
    workspace: SecureLabWorkspace,
    *,
    status,
    backup_id,
    job_id,
    queue_id,
    system_id,
    artifact=None,
    manifest=None,
    verification=None,
    idempotent=False,
    report_reference=None,
    transfer=None,
    quarantine=None,
):
    result = {
        'status': status,
        'mode': 'LOCAL_LAB',
        'encryption': 'ENCRYPTED',
        'signature': 'VERIFIED',
        'idempotent': idempotent,
        'backup_id': str(backup_id) if backup_id else None,
        'job_id': str(job_id) if job_id else None,
        'queue_item_id': str(queue_id) if queue_id else None,
        'system_id': str(system_id) if system_id else None,
        'artifact_id': str(artifact.id) if artifact else None,
        'artifact': None,
        'manifest': None,
        'verification': verification,
        'transfer': transfer,
        'quarantine': quarantine or {'count': 0, 'registered': False, 'counted_valid': False},
        'report': report_reference,
    }
    if artifact is not None:
        reference = workspace.safe_relative(artifact.storage_reference)
        result['artifact'] = {
            'reference': reference,
            'size_bytes': artifact.size_bytes,
            'sha256': artifact.sha256,
            'encryption_status': artifact.encryption_status.value,
            'authenticity_status': artifact.authenticity_status.value,
            'verification_status': artifact.verification_status.value,
            'execution_mode': artifact.execution_mode.value,
            'path': str((workspace.repository / Path(reference)).relative_to(workspace.root)),
        }
        manifest_path = workspace.repository / Path(reference).parent / SECURE_MANIFEST_NAME
        result['manifest'] = {
            'reference': str(manifest_path.relative_to(workspace.root)),
            'sha256': workspace.sha256_file(manifest_path) if manifest and manifest_path.is_file() else None,
            'format': SECURE_FORMAT,
        }
    return result


def _prepare_locked(workspace: SecureLabWorkspace):
    workspace.ensure_layout()
    scan = workspace.ensure_fixture()
    workspace.check_capacity(scan.total_bytes)
    keys = ensure_keys(workspace)
    tls = ensure_tls(workspace)
    engine, factory = _open_workspace_database(workspace)
    try:
        with factory() as session:
            _, system, location = _bootstrap_records(session, workspace)
            session.commit()
            system_id = system.id
            location_id = location.id
    finally:
        engine.dispose()
    ftps = prepare_ftps(workspace, tls)
    worker_config, account = prepare_worker(workspace, ftps, keys, system_id)
    return {
        'scan': scan,
        'keys': keys,
        'tls': tls,
        'ftps': ftps,
        'worker_config': worker_config,
        'account': account,
        'system_id': system_id,
        'location_id': location_id,
    }


def prepare_secure_workspace(workspace: SecureLabWorkspace | None = None):
    workspace = workspace or workspace_for_cli()
    prepared = _prepare_locked(workspace)
    scan = prepared['scan']
    return {
        'status': 'PREPARED',
        'root': str(workspace.root.relative_to(workspace.root.parent)),
        'database': str(workspace.database_path.relative_to(workspace.root)),
        'system_id': str(prepared['system_id']),
        'storage_location_id': str(prepared['location_id']),
        'fixture_files': len(scan.files),
        'fixture_bytes': scan.total_bytes,
        'hold_active': workspace.hold_active(),
        'keys': {
            'signing_key_id': SIGNING_KEY_ID,
            'encryption_key_id': ENCRYPTION_KEY_ID,
            'signing_public_sha256': hashlib.sha256(prepared['keys']['trusted_public'].read_bytes()).hexdigest(),
            'private_keys_exported': False,
        },
        'ftps': {
            'host': 'localhost',
            'port': prepared['ftps']['config']['port'],
            'tls_required': True,
            'read_only': True,
        },
        'limits': {
            'max_source_bytes': workspace.limits.max_source_bytes,
            'max_files': workspace.limits.max_files,
            'max_lab_bytes': workspace.limits.max_lab_bytes,
            'timeout_seconds': workspace.limits.timeout_seconds,
        },
    }


def _find_request(session, key):
    return session.scalar(select(JobQueueItem).where(JobQueueItem.idempotency_key == RUN_PREFIX + key))


def _validate_secure_item(item):
    if item.task_type != AutomationTaskType.BACKUP_FILES:
        raise LabError('invalid_lab_task', 'The secure laboratory run is not a files backup request')
    if item.payload.get('execution_mode') != ExecutionMode.LOCAL_LAB.value:
        raise LabError('invalid_lab_mode', 'The secure laboratory request is not marked LOCAL_LAB')
    if item.payload.get('secure_transfer') is not True:
        raise LabError('invalid_lab_mode', 'The secure laboratory request is not marked for encrypted transfer')
    if item.is_simulated:
        raise LabError('invalid_lab_item', 'A secure laboratory request cannot be marked simulated')
    if not item.real_operations_blocked:
        raise LabError('real_operations_not_blocked', 'The secure laboratory request must keep REAL operations blocked')


def _create_request(session, workspace, system, key):
    existing = _find_request(session, key)
    now = utcnow()
    if existing is not None:
        _validate_secure_item(existing)
        if existing.status == QueueJobStatus.COMPLETED:
            return existing, True
        if existing.status == QueueJobStatus.RUNNING:
            if existing.lease_expires_at is not None and as_utc(existing.lease_expires_at) > now:
                raise LabError('lab_busy', 'The idempotent secure laboratory run is already active')
            _queue(session).expire_lease(existing, now)
            session.commit()
            return existing, False
        if existing.status == QueueJobStatus.QUEUED:
            return existing, False
        raise LabError('run_not_retryable', 'The idempotent secure laboratory run finished without a reusable artifact')
    job = BackupJob(
        system_id=system.id,
        job_type=JobType.FILES,
        status=JobStatus.REQUESTED,
        priority=50,
        attempts=0,
        execution_mode=ExecutionMode.LOCAL_LAB,
        is_demo=False,
    )
    session.add(job)
    session.flush()
    transition_job(session, job, JobStatus.QUEUED)
    item = _queue(session).enqueue(
        AutomationTaskType.BACKUP_FILES,
        RUN_PREFIX + key,
        system_id=system.id,
        priority=50,
        max_attempts=1,
        retry_base_seconds=0,
        retry_cap_seconds=0,
        payload={
            'execution_mode': ExecutionMode.LOCAL_LAB.value,
            'secure_transfer': True,
            'run_key': key,
        },
        backup_job_id=job.id,
        is_simulated=False,
        real_operations_blocked=True,
        is_demo=False,
    )
    audit.record(
        session,
        LAB_PRINCIPAL,
        'lab.secure.requested',
        'backup_job',
        job.id,
        request_id=_request_id(key),
        details={
            'queue_item_id': str(item.id),
            'system_id': str(system.id),
            'mode': 'LOCAL_LAB',
            'run_key': key,
            'secure_transfer': True,
        },
        is_demo=False,
    )
    session.commit()
    return item, False


def _advance(factory, *, queue_id, token, job_id, target, action, details, key, workspace=None):
    with factory() as session:
        item = session.get(JobQueueItem, queue_id)
        if item is None or item.status != QueueJobStatus.RUNNING or item.lease_token != token:
            raise LabError('stale_lease', 'The secure laboratory lease is stale')
        job = session.get(BackupJob, job_id)
        if job is None:
            raise LabError('job_missing', 'The secure laboratory job is missing')
        _queue(session).heartbeat(item.id, token)
        transition_job(session, job, target)
        audit.record(
            session,
            LAB_PRINCIPAL,
            action,
            'backup_job',
            job.id,
            request_id=_request_id(key),
            details={**details, 'queue_item_id': str(item.id), 'mode': 'LOCAL_LAB'},
            is_demo=False,
        )
        session.commit()
    if workspace is not None:
        try:
            workspace.write_json(
                workspace.state / 'checkpoints' / f'{queue_id}.json',
                {
                    'phase': getattr(workspace, 'phase', '8.2'),
                    'queue_id': str(queue_id),
                    'job_id': str(job_id),
                    'status': target.value,
                    'action': action,
                    'updated_at': utcnow().isoformat(),
                },
            )
        except OSError:
            pass


def _completed_summary(session, workspace, item):
    job = session.get(BackupJob, item.backup_job_id) if item.backup_job_id else None
    if job is None or job.status != JobStatus.COMPLETED:
        raise LabError('completed_job_inconsistent', 'The completed queue item has no completed backup job')
    artifact = session.get(BackupArtifact, job.backup_artifact_id) if job.backup_artifact_id else None
    if artifact is None:
        raise LabError('completed_job_inconsistent', 'The completed secure job has no artifact')
    if artifact.execution_mode != ExecutionMode.LOCAL_LAB or artifact.encryption_status != EncryptionStatus.ENCRYPTED:
        raise LabError('completed_job_inconsistent', 'The completed secure artifact does not match the contract')
    checked = verify_final_artifact(workspace, artifact.id)
    if checked.manifest['artifact']['sha256'] != artifact.sha256:
        raise LabError('completed_artifact_mismatch', 'The catalog checksum does not match the encrypted artifact')
    if checked.manifest['artifact']['size_bytes'] != artifact.size_bytes:
        raise LabError('completed_artifact_mismatch', 'The catalog size does not match the encrypted artifact')
    return _summary(
        workspace,
        status='COMPLETED',
        backup_id=artifact.id,
        job_id=job.id,
        queue_id=item.id,
        system_id=job.system_id,
        artifact=artifact,
        manifest=checked.manifest,
        verification={'passed': True, 'restore_test': 'PREVIOUSLY_VERIFIED'},
        idempotent=True,
        report_reference=f'reports/{artifact.id}.json',
    )


def _write_failure_report(workspace, *, key, error, backup_id=None, job_id=None, queue_id=None):
    payload = {
        'status': 'FAILED',
        'mode': 'LOCAL_LAB',
        'run_key': key,
        'error_code': error.code if isinstance(error, LabError) else 'secure_lab_failed',
        'message': error.message if isinstance(error, LabError) else str(error)[:500],
        'failed_at': utc_text(datetime.now(UTC)),
        'backup_id': str(backup_id) if backup_id else None,
        'job_id': str(job_id) if job_id else None,
        'queue_item_id': str(queue_id) if queue_id else None,
        'encryption': 'NOT_CONFIRMED',
        'registered': False,
        'counted_valid': False,
    }
    reference = f'reports/failed-{backup_id or uuid.uuid4()}.json'
    try:
        workspace.write_json(workspace.root / reference, payload)
        return reference
    except Exception:  # noqa: BLE001 - failure evidence must not mask the original failure
        return None


def _record_failure(factory, workspace, *, key, token, job_id, queue_id, backup_id, error):
    if queue_id is not None and token is not None:
        with factory() as session:
            item = session.get(JobQueueItem, queue_id)
            job = session.get(BackupJob, job_id) if job_id else None
            code = error.code if isinstance(error, LabError) else 'secure_lab_failed'
            owned = (
                item is not None
                and item.status == QueueJobStatus.RUNNING
                and item.lease_token == token
            )
            decision = None
            if owned:
                _, decision = _queue(session).fail(item.id, token, code, str(error)[:500])
            if job is not None and owned and job.status not in {
                JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED,
            }:
                if decision is not None and decision.retry:
                    if job.status is not JobStatus.QUEUED:
                        if job.status is not JobStatus.BLOCKED:
                            transition_job(session, job, JobStatus.BLOCKED)
                        transition_job(session, job, JobStatus.QUEUED)
                    job.result = 'retry_scheduled'
                else:
                    if job.status is not JobStatus.BLOCKED:
                        transition_job(session, job, JobStatus.BLOCKED)
                    transition_job(session, job, JobStatus.FAILED)
                    job.result = code
            audit.record(
                session,
                LAB_PRINCIPAL,
                'lab.secure.failed',
                'backup_job',
                job_id or queue_id or 'unknown',
                request_id=_request_id(key),
                outcome=audit.AuditOutcome.FAILURE,
                details={
                    'queue_item_id': str(queue_id) if queue_id else None,
                    'backup_id': str(backup_id) if backup_id else None,
                    'error_code': code,
                    'message': str(error)[:300],
                    'mode': 'LOCAL_LAB',
                    'retry_scheduled': bool(decision and decision.retry),
                    'registered': False,
                    'counted_valid': False,
                },
                is_demo=False,
            )
            session.commit()
    return _write_failure_report(
        workspace,
        key=key,
        error=error,
        backup_id=backup_id,
        job_id=job_id,
        queue_id=queue_id,
    )


def run_secure_lab(workspace: SecureLabWorkspace | None = None, *, key='phase82-demo-001', authorized=False):
    workspace = workspace or workspace_for_cli()
    key = workspace.safe_run_key(key)
    workspace.ensure_authorized(authorized)
    with workspace.exclusive_run():
        prepared = _prepare_locked(workspace)
        return _run_locked(workspace, key, prepared)


def run_secure_queue_item(
    workspace: SecureLabWorkspace | None = None,
    *,
    queue_id,
    token,
    job_id,
    key,
    authorized=False,
    prepared=None,
):
    """Execute a queue item already claimed by the scheduler/dispatcher."""
    workspace = workspace or workspace_for_cli()
    key = workspace.safe_run_key(key)
    workspace.ensure_authorized(authorized)
    with workspace.exclusive_run():
        return _run_locked(
            workspace,
            key,
            prepared or _prepare_locked(workspace),
            queue_id=queue_id,
            token=token,
            job_id=job_id,
        )


def _run_locked(workspace: SecureLabWorkspace, key, prepared, *, queue_id=None, token=None, job_id=None):
    engine, factory = _open_workspace_database(workspace)
    backup_id = None
    report_reference = None
    try:
        with factory() as session:
            _, system, location = _bootstrap_records(session, workspace)
            session.commit()
            if queue_id is not None:
                claimed = session.get(JobQueueItem, queue_id)
                if claimed is None:
                    raise LabError('job_missing', 'The dispatched secure laboratory queue item is missing')
                _validate_secure_item(claimed)
                if claimed.status == QueueJobStatus.COMPLETED:
                    return _completed_summary(session, workspace, claimed)
                if claimed.status != QueueJobStatus.RUNNING:
                    raise LabError('run_not_retryable', 'The dispatched secure laboratory item is not running')
                if not token or claimed.lease_token != token:
                    raise LabError('stale_lease', 'The dispatched secure laboratory lease is stale')
                job = session.get(BackupJob, job_id or claimed.backup_job_id)
                if job is None or job.execution_mode is not ExecutionMode.LOCAL_LAB:
                    raise LabError('job_missing', 'The dispatched secure laboratory request has no LOCAL_LAB job')
                if job.status not in {JobStatus.QUEUED, JobStatus.RUNNING}:
                    raise LabError('job_state_invalid', 'The dispatched secure laboratory job is not ready')
                if claimed.system_id is not None and claimed.system_id != job.system_id:
                    raise LabError('job_system_mismatch', 'The queue item and job belong to different systems')
                if job.system_id != prepared['system_id']:
                    raise LabError('job_system_mismatch', 'The job does not belong to the prepared laboratory system')
                queue_id = claimed.id
                job_id = job.id
            else:
                item, already_completed = _create_request(session, workspace, system, key)
                if already_completed:
                    return _completed_summary(session, workspace, item)
                queue = _queue(session)
                claimed = queue.claim_next(utcnow(), concurrency=1)
                if claimed is None or claimed.id != item.id:
                    raise LabError('lab_busy', 'No single secure laboratory slot was available')
                token = claimed.lease_token
                queue_id = claimed.id
                job = session.get(BackupJob, claimed.backup_job_id)
                if job is None:
                    raise LabError('job_missing', 'The secure laboratory request has no backup job')
                job_id = job.id
            job.attempts = claimed.attempts
            transition_job(session, job, JobStatus.RUNNING)
            audit.record(
                session,
                LAB_PRINCIPAL,
                'lab.secure.started',
                'backup_job',
                job.id,
                request_id=_request_id(key),
                details={
                    'queue_item_id': str(claimed.id),
                    'attempt': claimed.attempts,
                    'mode': 'LOCAL_LAB',
                    'ftps_required': True,
                },
                is_demo=False,
            )
            session.commit()

        backup_id = uuid.uuid4()
        created_at = datetime.now(UTC)
        package = build_secure_package(
            workspace,
            prepared['scan'],
            backup_id=backup_id,
            job_id=job_id,
            system_id=prepared['system_id'],
            run_key=key,
            keys=prepared['keys'],
            created_at=created_at,
        )
        _advance(
            factory,
            queue_id=queue_id,
            token=token,
            job_id=job_id,
            target=JobStatus.ENCRYPTING,
            action='lab.secure.encrypted',
            details={
                'backup_id': str(backup_id),
                'algorithm': 'age-x25519',
                'encryption_key_id': ENCRYPTION_KEY_ID,
                'ciphertext_size': package.ciphertext_size,
                'ciphertext_sha256': package.ciphertext_sha256,
                'signing_key_id': SIGNING_KEY_ID,
            },
            key=key,
            workspace=workspace,
        )
        remote = publish_to_outgoing(workspace, package)
        _advance(
            factory,
            queue_id=queue_id,
            token=token,
            job_id=job_id,
            target=JobStatus.TRANSFERRING,
            action='lab.secure.transfer.started',
            details={
                'backup_id': str(backup_id),
                'protocol': 'FTPS',
                'tls_required': True,
                'remote_bundle': remote['bundle'],
                'manifest_sha256': remote['manifest_sha256'],
            },
            key=key,
            workspace=workspace,
        )
        transfer_details = None
        downloaded = None
        quarantine_result = None
        server = FTPSLabServer(workspace, prepared['ftps'])
        try:
            with server:
                try:
                    preflight_info = preflight(workspace, prepared['account'], backup_id)
                    downloaded = download_once(prepared['worker_config'], str(backup_id))
                except Exception as error:
                    try:
                        quarantine_result = quarantine_remote(
                            workspace,
                            prepared['account'],
                            backup_id,
                            reason=error.code if isinstance(error, LabError) else 'transfer_failed',
                            message=error.message if isinstance(error, LabError) else str(error)[:300],
                        )
                    except Exception:  # noqa: BLE001
                        quarantine_result = {'status': 'QUARANTINE_FAILED', 'registered': False, 'counted_valid': False}
                    if isinstance(error, LabError):
                        error.details = {**error.details, 'quarantine': quarantine_result}
                    raise
                transfer_details = {
                    'protocol': 'FTPS',
                    'tls_version': preflight_info['tls_version'],
                    'host': 'localhost',
                    'port': prepared['ftps']['config']['port'],
                    'remote_root': '/',
                    'remote_bundle': remote['bundle'],
                    'state': downloaded['state'],
                    'ciphertext_bytes': downloaded.get('bytes', package.ciphertext_size),
                    'manifest_signature_verified_before_metadata_trust': True,
                }
        finally:
            server.stop()
        try:
            local_verification = verify_secure_bundle(
                workspace,
                Path(downloaded['path']),
                package.manifest_path,
                package.manifest_signature_path,
                expected_backup_id=backup_id,
                tls_version=transfer_details['tls_version'],
            )
        except LabError as error:
            try:
                quarantine_result = quarantine_bundle(
                    workspace,
                    Path(downloaded['path']),
                    object_id_value=backup_id,
                    reason=error.code,
                    message=error.message,
                )
            except Exception:  # noqa: BLE001
                quarantine_result = {'status': 'QUARANTINE_FAILED', 'registered': False, 'counted_valid': False}
            raise
        _advance(
            factory,
            queue_id=queue_id,
            token=token,
            job_id=job_id,
            target=JobStatus.VERIFYING,
            action='lab.secure.download.verified',
            details={
                'backup_id': str(backup_id),
                'ciphertext_sha256': local_verification.manifest['artifact']['sha256'],
                'descriptor_sha256': local_verification.manifest['transfer']['descriptor_sha256'],
                'tls_version': transfer_details['tls_version'],
            },
            key=key,
            workspace=workspace,
        )
        decrypted = decrypt_and_verify(
            workspace,
            Path(downloaded['path']),
            local_verification.manifest,
            target_dir=workspace.verification / f'{backup_id}-secure',
        )
        final = publish_final_artifact(
            workspace,
            Path(downloaded['path']),
            package.manifest_path,
            package.manifest_signature_path,
            backup_id,
        )
        report_path = workspace.reports / f'{backup_id}.json'
        report = {
            'status': 'VERIFIED_PENDING_DATABASE',
            'mode': 'LOCAL_LAB',
            'run_key': key,
            'backup_id': str(backup_id),
            'job_id': str(job_id),
            'system_id': str(prepared['system_id']),
            'encryption': local_verification.manifest['encryption'],
            'signing': local_verification.manifest['signing'],
            'artifact': local_verification.manifest['artifact'],
            'plaintext': local_verification.manifest['plaintext'],
            'transfer': transfer_details,
            'decryption': decrypted,
            'repository': str(final.relative_to(workspace.root)),
            'manifest': {
                'reference': str((final / SECURE_MANIFEST_NAME).relative_to(workspace.root)),
                'sha256': package.manifest_sha256,
            },
            'quarantine': quarantine_result,
            'database_registered': False,
            'created_at': local_verification.manifest['created_at'],
            'warnings': local_verification.manifest['warnings'],
        }
        workspace.write_json(report_path, report)
        report_reference = f'reports/{backup_id}.json'
        with factory() as session:
            item = session.get(JobQueueItem, queue_id)
            job = session.get(BackupJob, job_id)
            location = session.get(StorageLocation, prepared['location_id'])
            if item is None or item.status != QueueJobStatus.RUNNING or item.lease_token != token:
                raise LabError('stale_lease', 'The secure laboratory lease is stale; the artifact was not registered')
            if job is None or job.status != JobStatus.VERIFYING:
                raise LabError('job_state_invalid', 'The secure laboratory job is not in verification')
            if location is None:
                raise LabError('storage_missing', 'The secure laboratory storage location is missing')
            artifact = BackupArtifact(
                id=backup_id,
                system_id=prepared['system_id'],
                hosting_account_id=session.get(System, prepared['system_id']).hosting_account_id,
                storage_location_id=location.id,
                backup_type=JobType.FILES,
                agent_identity=workspace.agent_name,
                size_bytes=local_verification.manifest['artifact']['size_bytes'],
                sha256=local_verification.manifest['artifact']['sha256'],
                encryption_status=EncryptionStatus.ENCRYPTED,
                authenticity_status=AuthenticityStatus.VERIFIED,
                verification_status=VerificationStatus.VERIFIED,
                catalog_status=CatalogStatus.VERIFIED,
                recovery_status=RecoveryStatus.NOT_REQUESTED,
                storage_reference=f'{backup_id}/payload.age',
                manifest_version='8.2',
                key_id=ENCRYPTION_KEY_ID,
                manifest_valid=True,
                physical_expected=True,
                last_verified_at=utcnow(),
                execution_mode=ExecutionMode.LOCAL_LAB,
                is_demo=False,
            )
            session.add(artifact)
            session.flush()
            job.backup_artifact_id = artifact.id
            job.result = 'secure_local_lab_transfer_completed'
            transition_job(session, job, JobStatus.COMPLETED)
            _queue(session).complete(item.id, token, f'secure_local_lab_transfer_completed:{artifact.id}')
            _refresh_storage(session, workspace, location)
            audit.record(
                session,
                LAB_PRINCIPAL,
                'lab.secure.signature.verified',
                'backup_artifact',
                artifact.id,
                request_id=_request_id(key),
                details={
                    'signing_key_id': SIGNING_KEY_ID,
                    'descriptor_sha256': local_verification.manifest['transfer']['descriptor_sha256'],
                    'manifest_sha256': package.manifest_sha256,
                },
                is_demo=False,
            )
            audit.record(
                session,
                LAB_PRINCIPAL,
                'lab.secure.decrypted',
                'backup_artifact',
                artifact.id,
                request_id=_request_id(key),
                details={
                    'files_compared': decrypted['files_compared'],
                    'archive_sha256': decrypted['archive_sha256'],
                    'restore_test': decrypted['restore_test'],
                    'execution_mode': 'LOCAL_LAB',
                },
                is_demo=False,
            )
            audit.record(
                session,
                LAB_PRINCIPAL,
                'lab.secure.artifact.published',
                'backup_artifact',
                artifact.id,
                request_id=_request_id(key),
                details={
                    'storage_reference': artifact.storage_reference,
                    'sha256': artifact.sha256,
                    'size_bytes': artifact.size_bytes,
                    'encryption': 'ENCRYPTED',
                    'catalog_status': artifact.catalog_status.value,
                },
                is_demo=False,
            )
            audit.record(
                session,
                LAB_PRINCIPAL,
                'lab.secure.completed',
                'backup_job',
                job.id,
                request_id=_request_id(key),
                details={
                    'artifact_id': str(artifact.id),
                    'status': job.status.value,
                    'mode': job.execution_mode.value,
                    'queue_item_id': str(item.id),
                    'quarantined': quarantine_result is not None,
                },
                is_demo=False,
            )
            session.commit()
        report['status'] = 'COMPLETED'
        report['database_registered'] = True
        try:
            workspace.write_json(report_path, report)
        except (OSError, LabError):
            pass
        return _summary(
            workspace,
            status='COMPLETED',
            backup_id=backup_id,
            job_id=job_id,
            queue_id=queue_id,
            system_id=prepared['system_id'],
            artifact=artifact,
            manifest=local_verification.manifest,
            verification=decrypted,
            idempotent=False,
            report_reference=report_reference,
            transfer=transfer_details,
            quarantine=quarantine_result,
        )
    except Exception as error:
        reference = _record_failure(
            factory,
            workspace,
            key=key,
            token=token,
            job_id=job_id,
            queue_id=queue_id,
            backup_id=backup_id,
            error=error,
        )
        if reference is not None:
            details = {'failure_report': reference}
            if isinstance(error, LabError):
                details = {**error.details, **details}
            raise LabError(
                error.code if isinstance(error, LabError) else 'secure_lab_failed',
                error.message if isinstance(error, LabError) else str(error)[:500],
                details,
            ) from error
        raise
    finally:
        engine.dispose()


def verify_secure_backup(workspace: SecureLabWorkspace | None = None, *, backup_id=None):
    workspace = workspace or workspace_for_cli()
    workspace.ensure_layout()
    if not workspace.database_path.is_file():
        raise LabError('laboratory_not_prepared', 'The isolated secure laboratory database has not been prepared')
    engine, factory = _open_workspace_database(workspace)
    try:
        with factory() as session:
            statement = select(BackupArtifact).where(BackupArtifact.execution_mode == ExecutionMode.LOCAL_LAB)
            if backup_id is not None:
                statement = statement.where(BackupArtifact.id == uuid.UUID(str(backup_id)))
            artifact = session.scalar(statement.order_by(BackupArtifact.created_at.desc()).limit(1))
            if artifact is None:
                raise LabError('backup_not_found', 'No LOCAL_LAB secure artifact was found')
            if artifact.encryption_status != EncryptionStatus.ENCRYPTED:
                raise LabError('artifact_not_encrypted', 'The selected LOCAL_LAB artifact is not encrypted')
            checked = verify_final_artifact(workspace, artifact.id)
            if checked.manifest['artifact']['sha256'] != artifact.sha256:
                raise LabError('artifact_checksum_mismatch', 'The catalog SHA-256 does not match the encrypted artifact')
            if checked.manifest['artifact']['size_bytes'] != artifact.size_bytes:
                raise LabError('artifact_size_mismatch', 'The catalog size does not match the encrypted artifact')
            decrypted = decrypt_and_verify(
                workspace,
                workspace.repository / str(artifact.id),
                checked.manifest,
                target_dir=workspace.verification / f'{artifact.id}-verify-{uuid.uuid4().hex[:8]}',
            )
            job = session.scalar(select(BackupJob).where(BackupJob.backup_artifact_id == artifact.id))
            item = session.scalar(select(JobQueueItem).where(JobQueueItem.backup_job_id == job.id)) if job else None
            artifact.last_verified_at = utcnow()
            audit.record(
                session,
                LAB_PRINCIPAL,
                'lab.secure.reverified',
                'backup_artifact',
                artifact.id,
                details={
                    'files_compared': decrypted['files_compared'],
                    'ciphertext_sha256': artifact.sha256,
                    'restore_test': decrypted['restore_test'],
                },
                is_demo=False,
            )
            session.commit()
            return _summary(
                workspace,
                status='VERIFIED',
                backup_id=artifact.id,
                job_id=job.id if job else None,
                queue_id=item.id if item else None,
                system_id=artifact.system_id,
                artifact=artifact,
                manifest=checked.manifest,
                verification=decrypted,
                idempotent=False,
                report_reference=f'reports/{artifact.id}.json',
            )
    finally:
        engine.dispose()


def laboratory_status(workspace: SecureLabWorkspace | None = None):
    workspace = workspace or workspace_for_cli()
    workspace.ensure_layout()
    status = {
        'root': str(workspace.root),
        'hold_active': workspace.hold_active(),
        'database_exists': workspace.database_path.is_file(),
        'usage_bytes': workspace.usage_bytes(),
        'keys_present': all(
            path.is_file()
            for path in (
                workspace.origin_keys / 'signing-private.pem',
                workspace.trust / 'trusted-signing-public.pem',
                workspace.receiver_keys / 'identity.agekey',
                workspace.worker_keys / 'ack-private.pem',
            )
        ),
        'tls_present': (workspace.tls / 'ca.crt').is_file() and (workspace.tls / 'server.crt').is_file(),
        'quarantine_entries': len([path for path in workspace.quarantine.iterdir() if path.is_dir()]),
        'limits': {
            'max_source_bytes': workspace.limits.max_source_bytes,
            'max_files': workspace.limits.max_files,
            'max_lab_bytes': workspace.limits.max_lab_bytes,
            'timeout_seconds': workspace.limits.timeout_seconds,
        },
    }
    if not workspace.database_path.is_file():
        status['artifacts'] = 0
        return status
    engine, factory = _open_workspace_database(workspace)
    try:
        with factory() as session:
            status['artifacts'] = session.scalar(
                select(func.count()).select_from(BackupArtifact).where(
                    BackupArtifact.execution_mode == ExecutionMode.LOCAL_LAB,
                    BackupArtifact.encryption_status == EncryptionStatus.ENCRYPTED,
                )
            ) or 0
            status['jobs'] = session.scalar(
                select(func.count()).select_from(BackupJob).where(
                    BackupJob.execution_mode == ExecutionMode.LOCAL_LAB
                )
            ) or 0
            last = session.scalar(
                select(BackupArtifact)
                .where(
                    BackupArtifact.execution_mode == ExecutionMode.LOCAL_LAB,
                    BackupArtifact.encryption_status == EncryptionStatus.ENCRYPTED,
                )
                .order_by(BackupArtifact.created_at.desc())
                .limit(1)
            )
            if last is not None:
                status['last_backup'] = {
                    'id': str(last.id),
                    'created_at': utc_text(
                        last.created_at.replace(tzinfo=UTC) if last.created_at.tzinfo is None else last.created_at
                    ),
                    'size_bytes': last.size_bytes,
                    'sha256': last.sha256,
                    'storage_reference': last.storage_reference,
                    'encryption_status': last.encryption_status.value,
                    'verification_status': last.verification_status.value,
                    'execution_mode': last.execution_mode.value,
                }
        return status
    finally:
        engine.dispose()
