"""Deterministic, unencrypted TAR.GZ archives for the Phase 8.1 laboratory."""
from __future__ import annotations

import hashlib
import io
import json
import os
import stat
import tarfile
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from backend.app.lab.workspace import LabError, LabWorkspace, SourceScan
from sentinel_core.durable import atomic_bytes

SCHEMA_VERSION = 1
ARCHIVE_NAME = 'files.tar.gz'
MANIFEST_NAME = 'manifest.json'
CHECKSUMS_NAME = 'checksums.sha256'


@dataclass(frozen=True)
class FileRecord:
    path: str
    size_bytes: int
    sha256: str
    mode: int
    mtime: int


@dataclass(frozen=True)
class ArchiveBuild:
    archive_path: Path
    archive_size: int
    archive_sha256: str
    records: tuple[FileRecord, ...]
    directories: tuple[str, ...]


def utc_text(value):
    return value.astimezone(UTC).isoformat(timespec='microseconds').replace('+00:00', 'Z')


def _check_deadline(started, timeout):
    if time.monotonic() - started > timeout:
        raise LabError('lab_timeout', 'The laboratory operation exceeded its explicit timeout')


def _tar_info(name, mode, mtime, *, directory=False, size=0):
    info = tarfile.TarInfo(name)
    info.mode = mode & 0o777
    info.mtime = int(mtime)
    info.uid = 0
    info.gid = 0
    info.uname = ''
    info.gname = ''
    if directory:
        info.type = tarfile.DIRTYPE
        info.size = 0
    else:
        info.size = size
    return info


def build_archive(workspace: LabWorkspace, scan: SourceScan, staging_dir: Path) -> ArchiveBuild:
    started = time.monotonic()
    if staging_dir.exists() or staging_dir.is_symlink():
        raise LabError('staging_exists', 'The staging directory already exists for this run')
    staging_dir.mkdir(mode=0o700, parents=True, exist_ok=False)
    archive_path = staging_dir / ARCHIVE_NAME
    records = []
    source = workspace.source
    with tarfile.open(archive_path, mode='w:gz', format=tarfile.PAX_FORMAT) as archive:
        for relative in scan.directories:
            _check_deadline(started, workspace.limits.timeout_seconds)
            path = source / relative
            info = path.lstat()
            if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
                raise LabError('source_changed', f'Source directory changed during backup: {relative}')
            archive.addfile(_tar_info(relative + '/', stat.S_IMODE(info.st_mode), info.st_mtime, directory=True))
        for item in scan.files:
            _check_deadline(started, workspace.limits.timeout_seconds)
            descriptor = os.open(item.path, os.O_RDONLY | os.O_NOFOLLOW)
            try:
                with os.fdopen(descriptor, 'rb') as stream:
                    descriptor = None
                    info = os.fstat(stream.fileno())
                    if not stat.S_ISREG(info.st_mode):
                        raise LabError('source_changed', f'Source file is not regular: {item.relative}')
                    if info.st_size != item.size_bytes or stat.S_IMODE(info.st_mode) != item.mode:
                        raise LabError('source_changed', f'Source file metadata changed during backup: {item.relative}')
                    data = stream.read(item.size_bytes + 1)
                    if len(data) != item.size_bytes:
                        raise LabError('source_changed', f'Source file size changed during backup: {item.relative}')
            finally:
                if descriptor is not None:
                    os.close(descriptor)
            digest = hashlib.sha256(data).hexdigest()
            record = FileRecord(
                path=item.relative,
                size_bytes=len(data),
                sha256=digest,
                mode=item.mode,
                mtime=item.mtime,
            )
            records.append(record)
            archive.addfile(
                _tar_info(item.relative, item.mode, item.mtime, size=len(data)),
                io.BytesIO(data),
            )
    _check_deadline(started, workspace.limits.timeout_seconds)
    if archive_path.is_symlink() or not archive_path.is_file():
        raise LabError('archive_missing', 'The archive was not created as a regular file')
    os.chmod(archive_path, 0o600)
    return ArchiveBuild(
        archive_path=archive_path,
        archive_size=archive_path.stat().st_size,
        archive_sha256=workspace.sha256_file(archive_path),
        records=tuple(records),
        directories=scan.directories,
    )


def verify_archive(
    workspace: LabWorkspace,
    archive_path: Path,
    records: tuple[FileRecord, ...],
    directories: tuple[str, ...],
    extraction_dir: Path | None = None,
):
    started = time.monotonic()
    if archive_path.is_symlink() or not archive_path.is_file():
        raise LabError('archive_missing', 'The archive is missing or unsafe')
    if archive_path.stat().st_size > workspace.limits.max_lab_bytes:
        raise LabError('archive_size_limit', 'The archive exceeds the laboratory size limit')
    if len(records) > workspace.limits.max_files:
        raise LabError('archive_count_limit', 'The archive declares more files than the laboratory limit')
    if len(directories) > workspace.limits.max_files:
        raise LabError('archive_count_limit', 'The archive declares more directories than the laboratory limit')
    if sum(record.size_bytes for record in records) > workspace.limits.max_source_bytes:
        raise LabError('archive_size_limit', 'The archive declares more source bytes than the laboratory limit')
    expected_files = {record.path: record for record in records}
    expected_directories = set(directories)
    if extraction_dir is not None:
        if extraction_dir.exists() or extraction_dir.is_symlink():
            raise LabError('verification_exists', 'The verification extraction directory already exists')
        extraction_dir.mkdir(mode=0o700, parents=True, exist_ok=False)
    seen_files = set()
    seen_directories = set()
    files_compared = 0
    try:
        with tarfile.open(archive_path, mode='r:gz') as archive:
            for member in archive:
                _check_deadline(started, workspace.limits.timeout_seconds)
                name = member.name.rstrip('/')
                name = workspace.safe_relative(name)
                if member.issym() or member.islnk():
                    raise LabError('archive_link_rejected', 'Links are not accepted in laboratory archives')
                if not (member.isfile() or member.isdir()):
                    raise LabError('archive_special_entry_rejected', 'Special archive entries are not accepted')
                if member.mode & 0o7000:
                    raise LabError('archive_special_permission_rejected', f'Special permission bits rejected: {name}')
                if member.isdir():
                    if name not in expected_directories or name in seen_directories:
                        raise LabError('archive_scope_mismatch', f'Unexpected or duplicate directory: {name}')
                    if len(seen_directories) >= workspace.limits.max_files:
                        raise LabError('archive_count_limit', 'The archive contains too many directories')
                    seen_directories.add(name)
                    if extraction_dir is not None:
                        target = extraction_dir / name
                        target.mkdir(mode=0o700, parents=True, exist_ok=True)
                        os.chmod(target, member.mode & 0o777)
                    continue
                expected = expected_files.get(name)
                if expected is None or name in seen_files:
                    raise LabError('archive_scope_mismatch', f'Unexpected or duplicate file: {name}')
                if len(seen_files) >= workspace.limits.max_files:
                    raise LabError('archive_count_limit', 'The archive contains too many files')
                seen_files.add(name)
                if member.size != expected.size_bytes:
                    raise LabError('archive_size_mismatch', f'Archive member size mismatch: {name}')
                with archive.extractfile(member) as stream:
                    data = stream.read(expected.size_bytes + 1)
                if len(data) != expected.size_bytes:
                    raise LabError('archive_size_mismatch', f'Archive member read mismatch: {name}')
                digest = hashlib.sha256(data).hexdigest()
                if digest != expected.sha256:
                    raise LabError('archive_checksum_mismatch', f'Archive member checksum mismatch: {name}')
                files_compared += 1
                if extraction_dir is not None:
                    target = extraction_dir / name
                    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                    descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
                    with os.fdopen(descriptor, 'wb') as output:
                        output.write(data)
                        output.flush()
                        os.fsync(output.fileno())
                    os.chmod(target, member.mode & 0o777)
                    os.utime(target, (member.mtime, member.mtime))
                    if workspace.sha256_file(target) != expected.sha256:
                        raise LabError('extraction_checksum_mismatch', f'Extracted file checksum mismatch: {name}')
        _check_deadline(started, workspace.limits.timeout_seconds)
        if seen_files != set(expected_files) or seen_directories != expected_directories:
            raise LabError('archive_scope_mismatch', 'The archive does not contain exactly the declared source scope')
        if files_compared != len(expected_files):
            raise LabError('archive_count_mismatch', 'The archive contains an unexpected number of files')
        if extraction_dir is not None:
            for path in extraction_dir.rglob('*'):
                info = path.lstat()
                if stat.S_ISLNK(info.st_mode):
                    raise LabError('extraction_link_rejected', 'A symbolic link appeared in the verification extraction')
                if not (stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode)):
                    raise LabError('extraction_special_entry_rejected', 'A special entry appeared in the verification extraction')
    except tarfile.TarError as error:
        raise LabError('archive_invalid', 'The archive is not a valid gzip-compressed tar file') from error
    finally:
        if extraction_dir is not None:
            os.chmod(extraction_dir, 0o700)
    return {
        'archive_sha256': workspace.sha256_file(archive_path),
        'files_compared': files_compared,
        'directories_compared': len(seen_directories),
    }


def inspect_archive(workspace: LabWorkspace, archive_path: Path, records, directories):
    return verify_archive(workspace, archive_path, tuple(records), tuple(directories), extraction_dir=None)


def write_manifest(
    workspace: LabWorkspace,
    staging_dir: Path,
    *,
    build: ArchiveBuild,
    verification,
    backup_id,
    job_id,
    system_id,
    run_key,
    created_at,
    extraction_reference,
):
    manifest = {
        'schema_version': SCHEMA_VERSION,
        'kind': 'backup-sentinel-local-lab',
        'backup_id': backup_id,
        'job_id': job_id,
        'system_id': system_id,
        'run_key': run_key,
        'created_at': utc_text(created_at),
        'agent': 'local-lab/8.1',
        'execution_mode': 'LOCAL_LAB',
        'status': 'COMPLETED',
        'source': {
            'root': 'source',
            'files': len(build.records),
            'directories': len(build.directories),
            'directory_paths': list(build.directories),
            'bytes': sum(record.size_bytes for record in build.records),
        },
        'archive': {
            'name': ARCHIVE_NAME,
            'media_type': 'application/gzip',
            'compression': 'gzip',
            'format': 'tar',
            'size_bytes': build.archive_size,
            'sha256': build.archive_sha256,
        },
        'encryption': {
            'applied': False,
            'algorithm': 'NONE',
            'key_id': None,
            'note': 'The local laboratory does not perform encryption and does not claim it does.',
        },
        'limits': {
            'max_source_bytes': workspace.limits.max_source_bytes,
            'max_files': workspace.limits.max_files,
            'max_lab_bytes': workspace.limits.max_lab_bytes,
            'timeout_seconds': workspace.limits.timeout_seconds,
        },
        'files': [
            {
                'path': record.path,
                'size_bytes': record.size_bytes,
                'sha256': record.sha256,
                'mode': f'{record.mode:04o}',
            }
            for record in sorted(build.records, key=lambda item: item.path)
        ],
        'verification': {
            'passed': True,
            'archive_sha256': verification['archive_sha256'],
            'files_compared': verification['files_compared'],
            'directories_compared': verification['directories_compared'],
            'restore_test': 'PASSED',
            'extraction_reference': extraction_reference,
            'verified_at': utc_text(datetime.now(UTC)),
        },
        'warnings': [
            'The laboratory archive is not encrypted and is not enterprise protection.',
            'Verification extraction is local and isolated; it is not a production restore.',
        ],
    }
    manifest_path = staging_dir / MANIFEST_NAME
    workspace.write_json(manifest_path, manifest)
    checksums = (
        f"{build.archive_sha256}  {ARCHIVE_NAME}\n"
        f"{workspace.sha256_file(manifest_path)}  {MANIFEST_NAME}\n"
    )
    atomic_path = staging_dir / CHECKSUMS_NAME
    atomic_bytes(atomic_path, checksums.encode('utf-8'))
    return manifest, checksums


def read_manifest(workspace: LabWorkspace, path: Path, *, allowed_root: Path):
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise LabError('manifest_missing', 'The laboratory manifest is missing or unsafe')
    resolved = path.resolve()
    root = allowed_root.resolve()
    if resolved != root and root not in resolved.parents:
        raise LabError('manifest_path_escape', 'The manifest is outside the laboratory repository')
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError) as error:
        raise LabError('manifest_invalid', 'The laboratory manifest is not valid JSON') from error
    if not isinstance(data, dict):
        raise LabError('manifest_invalid', 'The laboratory manifest must be an object')
    return data


def _manifest_records(workspace: LabWorkspace, manifest):
    items = manifest.get('files')
    if not isinstance(items, list):
        raise LabError('manifest_invalid', 'The manifest files entry must be a list')
    records = []
    for item in items:
        if not isinstance(item, dict):
            raise LabError('manifest_invalid', 'Every manifest file entry must be an object')
        path = workspace.safe_relative(item.get('path'))
        size = item.get('size_bytes')
        digest = item.get('sha256')
        mode = item.get('mode')
        if not isinstance(size, int) or isinstance(size, bool) or size < 0:
            raise LabError('manifest_invalid', f'Invalid manifest file size: {path}')
        if not isinstance(digest, str) or len(digest) != 64 or any(char not in '0123456789abcdef' for char in digest):
            raise LabError('manifest_invalid', f'Invalid manifest file digest: {path}')
        if not isinstance(mode, str):
            raise LabError('manifest_invalid', f'Invalid manifest file mode: {path}')
        try:
            numeric_mode = int(mode, 8)
        except ValueError as error:
            raise LabError('manifest_invalid', f'Invalid manifest file mode: {path}') from error
        if not 0 <= numeric_mode <= 0o777:
            raise LabError('manifest_invalid', f'Invalid manifest file mode: {path}')
        records.append(FileRecord(path=path, size_bytes=size, sha256=digest, mode=numeric_mode, mtime=0))
    return tuple(records)


def _manifest_directories(workspace: LabWorkspace, manifest):
    source = manifest.get('source')
    if not isinstance(source, dict):
        raise LabError('manifest_invalid', 'The manifest source entry must be an object')
    directories = source.get('directory_paths')
    if not isinstance(directories, list):
        raise LabError('manifest_source_invalid', 'The manifest source directories must be a list')
    validated = tuple(workspace.safe_relative(item) for item in directories)
    if len(set(validated)) != len(validated):
        raise LabError('manifest_source_invalid', 'The manifest source directories contain duplicates')
    return source, validated


def verify_published(workspace: LabWorkspace, final_dir: Path, backup_id=None):
    final_dir = Path(final_dir)
    if final_dir.is_symlink() or not final_dir.is_dir():
        raise LabError('backup_missing', 'The published backup directory is missing or unsafe')
    expected_names = {ARCHIVE_NAME, MANIFEST_NAME, CHECKSUMS_NAME}
    actual_names = {path.name for path in final_dir.iterdir()}
    if actual_names != expected_names:
        raise LabError('backup_contents_invalid', 'The published backup contains unexpected or missing files')
    for name in expected_names:
        if (final_dir / name).is_symlink() or not (final_dir / name).is_file():
            raise LabError('backup_contents_invalid', f'Published entry is not a regular file: {name}')
    manifest = read_manifest(workspace, final_dir / MANIFEST_NAME, allowed_root=workspace.repository)
    if manifest.get('schema_version') != SCHEMA_VERSION or manifest.get('kind') != 'backup-sentinel-local-lab':
        raise LabError('manifest_invalid', 'The manifest schema is not supported')
    if manifest.get('status') != 'COMPLETED' or manifest.get('execution_mode') != 'LOCAL_LAB':
        raise LabError('manifest_incomplete', 'The manifest does not describe a completed LOCAL_LAB backup')
    if backup_id is not None and manifest.get('backup_id') != str(backup_id):
        raise LabError('manifest_identity_mismatch', 'The manifest backup id does not match the requested artifact')
    encryption = manifest.get('encryption')
    if not isinstance(encryption, dict) or encryption.get('applied') is not False:
        raise LabError('manifest_encryption_invalid', 'The local laboratory manifest must state that encryption was not applied')
    archive = manifest.get('archive')
    if not isinstance(archive, dict):
        raise LabError('manifest_invalid', 'The manifest archive entry must be an object')
    if archive.get('name') != ARCHIVE_NAME or archive.get('sha256') != workspace.sha256_file(final_dir / ARCHIVE_NAME):
        raise LabError('archive_checksum_mismatch', 'The published archive checksum does not match the manifest')
    if archive.get('size_bytes') != (final_dir / ARCHIVE_NAME).stat().st_size:
        raise LabError('archive_size_mismatch', 'The published archive size does not match the manifest')
    verification = manifest.get('verification')
    if not isinstance(verification, dict) or verification.get('passed') is not True or verification.get('restore_test') != 'PASSED':
        raise LabError('manifest_verification_invalid', 'The manifest does not record a passed verification')
    records = _manifest_records(workspace, manifest)
    source, directories = _manifest_directories(workspace, manifest)
    if sum(record.size_bytes for record in records) != source.get('bytes'):
        raise LabError('manifest_source_invalid', 'The manifest source byte total does not match its file list')
    if len(records) != source.get('files') or len(directories) != source.get('directories'):
        raise LabError('manifest_source_invalid', 'The manifest source counts do not match its declared entries')
    inspection = inspect_archive(workspace, final_dir / ARCHIVE_NAME, records, directories)
    if inspection['files_compared'] != len(records):
        raise LabError('archive_count_mismatch', 'The published archive file count does not match the manifest')
    checksums = (final_dir / CHECKSUMS_NAME).read_text(encoding='utf-8')
    expected_checksums = (
        f"{archive['sha256']}  {ARCHIVE_NAME}\n"
        f"{workspace.sha256_file(final_dir / MANIFEST_NAME)}  {MANIFEST_NAME}\n"
    )
    if checksums != expected_checksums:
        raise LabError('checksums_mismatch', 'The published checksums file does not match the manifest and archive')
    return manifest
