"""Isolated filesystem workspace for the Phase 8.1 local laboratory.

The workspace is deliberately separate from the preview database and from the
Phase 2 ciphertext repository. It only exposes small, bounded, one-shot file
operations under ``.lab/phase81``.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import stat
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from sentinel_core.durable import atomic_bytes, publish

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_LAB_ROOT = REPO_ROOT / '.lab' / 'phase81'
PREVIEW_ROOT = REPO_ROOT / '.lab' / 'preview'
RESOURCE_HOLD = REPO_ROOT / '.lab' / 'phase21' / 'RESOURCE-HOLD'

MAX_SOURCE_BYTES = 10 * 1024 * 1024
MAX_SOURCE_FILES = 100
MAX_LAB_BYTES = 64 * 1024 * 1024
COMMAND_TIMEOUT_SECONDS = 60


class LabError(Exception):
    def __init__(self, code, message, details=None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}

    def __str__(self):
        return f'{self.code}: {self.message}'


@dataclass(frozen=True)
class LabLimits:
    max_source_bytes: int = MAX_SOURCE_BYTES
    max_files: int = MAX_SOURCE_FILES
    max_lab_bytes: int = MAX_LAB_BYTES
    timeout_seconds: int = COMMAND_TIMEOUT_SECONDS


@dataclass(frozen=True)
class SourceFile:
    relative: str
    path: Path
    size_bytes: int
    mode: int
    mtime: int


@dataclass(frozen=True)
class SourceScan:
    files: tuple[SourceFile, ...]
    directories: tuple[str, ...]

    @property
    def total_bytes(self):
        return sum(item.size_bytes for item in self.files)


@dataclass
class LabWorkspace:
    root: Path
    limits: LabLimits = field(default_factory=LabLimits)
    hold_path: Path = RESOURCE_HOLD

    def __post_init__(self):
        raw = Path(self.root).expanduser()
        if raw.is_symlink():
            raise LabError('unsafe_lab_root', 'The laboratory root cannot be a symbolic link')
        resolved = raw.absolute().resolve()
        if resolved == PREVIEW_ROOT or PREVIEW_ROOT in resolved.parents:
            raise LabError('preview_database_forbidden', 'The laboratory cannot use the preview workspace')
        self.root = resolved
        self.hold_path = Path(self.hold_path).expanduser().absolute()

    @classmethod
    def from_environment(cls, root=None):
        configured = root or os.getenv('SENTINEL_LAB_ROOT') or DEFAULT_LAB_ROOT
        candidate = Path(configured).expanduser().absolute()
        lab_parent = (REPO_ROOT / '.lab').resolve()
        resolved = candidate.resolve()
        if resolved == PREVIEW_ROOT or PREVIEW_ROOT in resolved.parents:
            raise LabError('preview_database_forbidden', 'The laboratory cannot use the preview workspace')
        if resolved.parent != lab_parent or not resolved.name.startswith('phase81'):
            raise LabError(
                'unsafe_lab_root',
                'The laboratory root must be a direct phase81 directory under the repository .lab directory',
            )
        return cls(resolved)

    @property
    def source(self):
        return self.root / 'source'

    @property
    def staging(self):
        return self.root / 'staging'

    @property
    def repository(self):
        return self.root / 'repository'

    @property
    def reports(self):
        return self.root / 'reports'

    @property
    def logs(self):
        return self.root / 'logs'

    @property
    def state(self):
        return self.root / 'state'

    @property
    def verification(self):
        return self.root / 'verification'

    @property
    def database_path(self):
        return self.state / 'admin.sqlite3'

    @property
    def database_url(self):
        return f'sqlite+pysqlite:///{self.database_path}'

    def ensure_layout(self):
        self._ensure_private_dir(self.root)
        for path in (
            self.source,
            self.staging,
            self.repository,
            self.reports,
            self.logs,
            self.state,
            self.verification,
        ):
            self._ensure_private_dir(path)

    def _ensure_private_dir(self, path):
        path = Path(path)
        if path.exists():
            if path.is_symlink() or not path.is_dir():
                raise LabError('unsafe_lab_path', f'The laboratory path is not a private directory: {path.name}')
        else:
            path.mkdir(mode=0o700, parents=True, exist_ok=False)
        os.chmod(path, 0o700)

    def hold_active(self):
        return self.hold_path.is_file()

    def ensure_authorized(self, authorized=False):
        if self.hold_active() and not authorized:
            raise LabError(
                'hold_active',
                'RESOURCE-HOLD is active; pass an explicit authorization for this one-shot laboratory run',
                {'hold': str(self.hold_path)},
            )

    def ensure_fixture(self):
        self.ensure_layout()
        fixtures = {
            'documentos/nota.txt': (
                'Backup Sentinel - Fase 8.1\n'
                'Fixture local, pequeno y no confidencial para verificar bytes y hashes.\n'
            ),
            'datos/inventario.csv': (
                'id,nombre,cantidad\n'
                '1,cuaderno,4\n'
                '2,boligrafo,12\n'
                '3,carpeta,7\n'
            ),
            'web/index.html': (
                '<!doctype html>\n<html lang="es"><head><meta charset="utf-8">'
                '<title>Fase 8.1</title></head><body><h1>Laboratorio local</h1></body></html>\n'
            ),
            'web/assets/estilo.css': (
                'body { font-family: sans-serif; margin: 2rem; }\n'
                'h1 { font-size: 1.4rem; }\n'
            ),
            'config/parametros.json': json.dumps(
                {'entorno': 'local_lab', 'cifrado': False, 'datos_reales': False},
                indent=2,
            ) + '\n',
        }
        for relative, content in fixtures.items():
            relative_path = self.safe_relative(relative)
            target = self.source / relative_path
            self._ensure_private_dir(target.parent)
            if target.exists():
                if target.is_symlink() or not target.is_file():
                    raise LabError('unsafe_fixture', f'The fixture path is not a regular file: {relative}')
                continue
            fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            try:
                with os.fdopen(fd, 'wb') as stream:
                    stream.write(content.encode('utf-8'))
                    stream.flush()
                    os.fsync(stream.fileno())
            finally:
                if target.exists() and not target.is_symlink():
                    os.chmod(target, 0o600)
        return self.scan_source()

    def scan_source(self):
        started = time.monotonic()
        source = self.source
        if source.is_symlink() or not source.is_dir():
            raise LabError('source_missing', 'The isolated source directory is missing or unsafe')
        files = []
        directories = []
        total = 0
        for directory, dirnames, filenames in os.walk(source, topdown=True, followlinks=False):
            self._check_deadline(started)
            dirnames.sort()
            filenames.sort()
            directory_path = Path(directory)
            relative_directory = directory_path.relative_to(source).as_posix()
            if relative_directory != '.':
                directories.append(self.safe_relative(relative_directory))
            for name in list(dirnames):
                child = directory_path / name
                mode = child.lstat().st_mode
                if stat.S_ISLNK(mode):
                    raise LabError('source_symlink_rejected', 'Symbolic links are not accepted in the laboratory source')
                if not stat.S_ISDIR(mode):
                    raise LabError('source_special_file_rejected', 'Special files are not accepted in the laboratory source')
            for name in filenames:
                child = directory_path / name
                relative = self.safe_relative(child.relative_to(source).as_posix())
                info = child.lstat()
                if stat.S_ISLNK(info.st_mode):
                    raise LabError('source_symlink_rejected', f'Symbolic link rejected: {relative}')
                if not stat.S_ISREG(info.st_mode):
                    raise LabError('source_special_file_rejected', f'Non-regular file rejected: {relative}')
                if info.st_mode & 0o7000:
                    raise LabError('source_special_permission_rejected', f'Special permission bits rejected: {relative}')
                if not os.access(child, os.R_OK):
                    raise LabError('source_unreadable', f'File is not readable: {relative}')
                total += info.st_size
                if total > self.limits.max_source_bytes:
                    raise LabError('source_size_limit', 'The source exceeds the 10 MiB laboratory limit')
                files.append(SourceFile(
                    relative=relative,
                    path=child,
                    size_bytes=info.st_size,
                    mode=stat.S_IMODE(info.st_mode),
                    mtime=int(info.st_mtime),
                ))
                if len(files) > self.limits.max_files:
                    raise LabError('source_file_limit', 'The source exceeds the 100-file laboratory limit')
        self._check_deadline(started)
        return SourceScan(files=tuple(files), directories=tuple(sorted(directories)))

    def usage_bytes(self):
        started = time.monotonic()
        total = 0
        for directory, dirnames, filenames in os.walk(self.root, topdown=True, followlinks=False):
            self._check_deadline(started)
            dirnames.sort()
            for name in list(dirnames):
                child = Path(directory) / name
                if child.is_symlink():
                    raise LabError('unsafe_lab_path', 'Symbolic links are not accepted inside the laboratory')
            for name in filenames:
                path = Path(directory) / name
                info = path.lstat()
                if stat.S_ISLNK(info.st_mode):
                    raise LabError('unsafe_lab_path', 'Symbolic links are not accepted inside the laboratory')
                if stat.S_ISREG(info.st_mode):
                    total += info.st_size
        return total

    def check_capacity(self, source_bytes):
        current = self.usage_bytes()
        projected = current + (source_bytes * 2) + (64 * 1024)
        if projected > self.limits.max_lab_bytes:
            raise LabError(
                'lab_space_limit',
                'The projected laboratory usage exceeds the configured total-space limit',
                {'current': current, 'projected': projected, 'limit': self.limits.max_lab_bytes},
            )

    def _check_deadline(self, started):
        if time.monotonic() - started > self.limits.timeout_seconds:
            raise LabError('lab_timeout', 'The laboratory operation exceeded its explicit timeout')

    @contextmanager
    def exclusive_run(self):
        self.ensure_layout()
        lock_path = self.state / 'lab.lock'
        if lock_path.is_symlink():
            raise LabError('unsafe_lab_path', 'The laboratory lock cannot be a symbolic link')
        descriptor = os.open(lock_path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        try:
            try:
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as error:
                raise LabError('lab_busy', 'Another laboratory operation is already running') from error
            yield
        finally:
            try:
                fcntl.flock(descriptor, fcntl.LOCK_UN)
            finally:
                os.close(descriptor)

    @staticmethod
    def safe_relative(value):
        if not isinstance(value, str) or not value or '\x00' in value or '\n' in value or '\r' in value:
            raise LabError('unsafe_relative_path', 'A laboratory path is empty or contains control characters')
        if '\\' in value:
            raise LabError('unsafe_relative_path', 'Backslashes are not accepted in laboratory paths')
        path = PurePosixPath(value)
        if path.is_absolute() or any(part in ('', '.', '..') for part in path.parts):
            raise LabError('unsafe_relative_path', 'A laboratory path is absolute or contains traversal')
        if str(path) != value:
            raise LabError('unsafe_relative_path', 'A laboratory path is not canonical')
        return value

    @staticmethod
    def safe_run_key(value):
        if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,79}', value):
            raise LabError('invalid_run_key', 'The run key must use 1-80 safe identifier characters')
        return value

    def final_directory(self, created_at, backup_id):
        relative = f'{created_at:%Y/%m/%d}/{backup_id}'
        return self.repository / relative, relative

    def write_json(self, path, value):
        payload = (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + '\n').encode('utf-8')
        self._ensure_private_dir(Path(path).parent)
        atomic_bytes(path, payload)

    @staticmethod
    def sha256_file(path):
        digest = hashlib.sha256()
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(descriptor, 'rb') as stream:
            for block in iter(lambda: stream.read(64 * 1024), b''):
                digest.update(block)
        return digest.hexdigest()

    def publish_directory(self, staging, destination):
        if staging.is_symlink() or not staging.is_dir():
            raise LabError('unsafe_staging', 'The staging directory is missing or unsafe')
        if destination.exists() or destination.is_symlink():
            raise LabError('backup_already_published', 'The destination already exists; no file was replaced')
        destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        try:
            publish(staging, destination)
        except OSError as error:
            raise LabError('publish_failed', 'Atomic publication failed', {'error': str(error)}) from error


def workspace_for_cli(root=None):
    return LabWorkspace.from_environment(root)
