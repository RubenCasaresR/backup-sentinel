"""Durable SQLite journal, quotas, event log, and locks for a NEUBOX receiver volume."""

from __future__ import annotations

import fcntl
import json
import os
import re
import sqlite3
import stat
import threading
from contextlib import contextmanager
from pathlib import Path

from sentinel_core.durable import atomic_bytes

from .ack import utc_timestamp
from .errors import WorkerError

VOLUME_FILENAME = ".volume.json"
JOURNAL_FILENAME = "journal.sqlite"
EVENTS_FILENAME = "events.log"
LOCK_FILENAME = "worker.lock"
_VOLUME_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    backup_id TEXT PRIMARY KEY,
    account_id TEXT NOT NULL,
    site_id TEXT NOT NULL,
    source_id TEXT NOT NULL,
    agent_id TEXT NOT NULL,
    sequence_number INTEGER NOT NULL,
    manifest_sha256 TEXT NOT NULL,
    signature_sha256 TEXT NOT NULL,
    manifest_size INTEGER NOT NULL,
    signature_size INTEGER NOT NULL,
    package_bytes INTEGER NOT NULL,
    content_bytes INTEGER NOT NULL,
    backup_type TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('RECEIVING', 'VERIFIED', 'FAILED')),
    error_code TEXT,
    error_message TEXT,
    received_at TEXT NOT NULL,
    verified_at TEXT,
    package_reference TEXT,
    ack_reference TEXT,
    UNIQUE (site_id, source_id, agent_id, sequence_number)
);
CREATE TABLE IF NOT EXISTS artifacts (
    backup_id TEXT NOT NULL,
    name TEXT NOT NULL,
    ciphertext_size_bytes INTEGER NOT NULL,
    ciphertext_sha256 TEXT NOT NULL,
    plaintext_size_bytes INTEGER NOT NULL,
    received_bytes INTEGER NOT NULL DEFAULT 0,
    state TEXT NOT NULL CHECK (state IN ('RECEIVING', 'VERIFIED', 'FAILED')),
    error_code TEXT,
    PRIMARY KEY (backup_id, name),
    FOREIGN KEY (backup_id) REFERENCES jobs(backup_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS ix_jobs_identity_sequence
    ON jobs(site_id, source_id, agent_id, sequence_number);
CREATE INDEX IF NOT EXISTS ix_jobs_state ON jobs(state);
"""

_JOB_JSON_FIELDS = (
    "backup_id",
    "account_id",
    "site_id",
    "source_id",
    "agent_id",
    "sequence_number",
    "manifest_sha256",
    "signature_sha256",
    "manifest_size",
    "signature_size",
    "package_bytes",
    "content_bytes",
    "backup_type",
    "state",
    "error_code",
    "error_message",
    "received_at",
    "verified_at",
    "package_reference",
    "ack_reference",
)


def _validate_volume_id(volume_id: str) -> str:
    if not isinstance(volume_id, str) or _VOLUME_ID_RE.fullmatch(volume_id) is None:
        raise WorkerError("invalid_volume_id", "repository volume_id must be a safe identifier")
    return volume_id


def _private_directory_info(path: Path) -> os.stat_result:
    try:
        info = os.lstat(path)
    except OSError as exc:
        raise WorkerError("repository_missing", "repository root is missing") from exc
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
        raise WorkerError("unsafe_repository_root", "repository root must be a regular directory")
    if os.name == "posix":
        if info.st_uid != os.geteuid():
            raise WorkerError("unsafe_repository_root", "repository root must be owned by the current user")
        if stat.S_IMODE(info.st_mode) != 0o700:
            raise WorkerError("unsafe_repository_root", "repository root must have mode 0700")
    return info


def _read_volume(path: Path) -> dict:
    try:
        info = os.lstat(path)
    except OSError as exc:
        raise WorkerError("volume_unbound", "repository volume metadata is missing") from exc
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
        raise WorkerError("volume_mismatch", "repository volume metadata is not a regular file")
    if os.name == "posix" and (info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o600):
        raise WorkerError("volume_mismatch", "repository volume metadata has unsafe ownership or mode")
    if info.st_size > 4096:
        raise WorkerError("volume_mismatch", "repository volume metadata is too large")
    try:
        raw = path.read_text(encoding="utf-8")
        value = json.loads(
            raw,
            object_pairs_hook=lambda pairs: _reject_duplicates(pairs),
        )
    except (OSError, ValueError) as exc:
        raise WorkerError("volume_mismatch", "repository volume metadata is invalid") from exc
    if not isinstance(value, dict) or set(value) != {"format", "volume_id", "device", "inode"}:
        raise WorkerError("volume_mismatch", "repository volume metadata fields are invalid")
    if value["format"] != 1 or not isinstance(value["volume_id"], str):
        raise WorkerError("volume_mismatch", "repository volume metadata format is invalid")
    for field in ("device", "inode"):
        if not isinstance(value[field], int) or isinstance(value[field], bool):
            raise WorkerError("volume_mismatch", "repository volume device binding is invalid")
    return value


def _reject_duplicates(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def check_volume(root: Path | str, volume_id: str) -> dict:
    root = Path(root)
    volume_id = _validate_volume_id(volume_id)
    info = _private_directory_info(root)
    value = _read_volume(root / VOLUME_FILENAME)
    if value["volume_id"] != volume_id:
        raise WorkerError("volume_mismatch", "configured volume_id does not match the repository")
    if os.name == "posix" and (value["device"] != info.st_dev or value["inode"] != info.st_ino):
        raise WorkerError("volume_mismatch", "repository device binding does not match its original location")
    journal = root / JOURNAL_FILENAME
    if journal.exists() or journal.is_symlink():
        try:
            journal_info = os.lstat(journal)
        except OSError as exc:
            raise WorkerError("unsafe_repository_path", "journal.sqlite cannot be inspected") from exc
        if stat.S_ISLNK(journal_info.st_mode) or not stat.S_ISREG(journal_info.st_mode):
            raise WorkerError("unsafe_repository_path", "journal.sqlite must be a regular file")
        if os.name == "posix" and (journal_info.st_uid != os.geteuid() or stat.S_IMODE(journal_info.st_mode) != 0o600):
            raise WorkerError("unsafe_repository_path", "journal.sqlite must be owned with mode 0600")
    return value


def ensure_volume(root: Path | str, volume_id: str) -> dict:
    root = Path(root)
    volume_id = _validate_volume_id(volume_id)
    if not root.is_absolute():
        raise WorkerError("invalid_repository_root", "repository root must be absolute")
    if root.is_symlink():
        raise WorkerError("unsafe_repository_root", "repository root cannot be a symbolic link")
    if root.exists():
        info = _private_directory_info(root)
    else:
        parent = root.parent
        if parent.is_symlink() or not parent.is_dir():
            raise WorkerError("invalid_repository_root", "repository parent must be an existing regular directory")
        try:
            os.mkdir(root, 0o700)
            os.chmod(root, 0o700)
        except OSError as exc:
            raise WorkerError("repository_create_failed", "repository root could not be created") from exc
        info = _private_directory_info(root)
    marker = root / VOLUME_FILENAME
    if marker.exists() or marker.is_symlink():
        return check_volume(root, volume_id)
    if any(root.iterdir()):
        raise WorkerError("volume_unbound", "a non-empty repository has no volume binding")
    payload = json.dumps(
        {
            "format": 1,
            "volume_id": volume_id,
            "device": info.st_dev,
            "inode": info.st_ino,
        },
        indent=2,
        sort_keys=True,
    ).encode("utf-8") + b"\n"
    atomic_bytes(marker, payload)
    os.chmod(marker, 0o600)
    return check_volume(root, volume_id)


class WorkerLock:
    """Process-exclusive non-blocking repository lock."""

    def __init__(self, root: Path | str) -> None:
        self.root = Path(root)
        self._fd: int | None = None

    def __enter__(self):
        if self._fd is not None:
            raise WorkerError("worker_lock_invalid", "worker lock is already held by this instance")
        path = self.root / LOCK_FILENAME
        if path.is_symlink():
            raise WorkerError("unsafe_repository_path", "worker.lock cannot be a symbolic link")
        try:
            descriptor = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        except OSError as exc:
            raise WorkerError("worker_lock_failed", "worker lock cannot be opened") from exc
        try:
            info = os.fstat(descriptor)
            if not stat.S_ISREG(info.st_mode):
                raise WorkerError("unsafe_repository_path", "worker.lock must be a regular file")
            if os.name == "posix" and info.st_uid != os.geteuid():
                raise WorkerError("unsafe_repository_path", "worker.lock must be owned by the current user")
            os.chmod(path, 0o600)
            try:
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise WorkerError("worker_busy", "another receiver already holds the repository lock") from exc
        except BaseException:
            os.close(descriptor)
            raise
        self._fd = descriptor
        return self

    def __exit__(self, exc_type, exc, traceback):
        descriptor = self._fd
        self._fd = None
        if descriptor is not None:
            try:
                fcntl.flock(descriptor, fcntl.LOCK_UN)
            finally:
                os.close(descriptor)
        return False


class Journal:
    """Thread-safe access to the enclosing repository's SQLite journal."""

    def __init__(self, root: Path | str, volume_id: str) -> None:
        self.root = Path(root)
        self.volume_id = volume_id
        check_volume(self.root, volume_id)
        self.path = self.root / JOURNAL_FILENAME
        self._lock = threading.RLock()
        self._event_lock = threading.Lock()
        try:
            self._connection = sqlite3.connect(
                self.path,
                timeout=30.0,
                isolation_level=None,
                check_same_thread=False,
            )
            os.chmod(self.path, 0o600)
            self._connection.row_factory = sqlite3.Row
            self._connection.execute("PRAGMA foreign_keys=ON")
            self._connection.execute("PRAGMA busy_timeout=30000")
            self._connection.execute("PRAGMA journal_mode=WAL")
            self._connection.execute("PRAGMA synchronous=FULL")
            self._connection.executescript(_SCHEMA)
        except sqlite3.Error as exc:
            raise WorkerError("journal_unavailable", "journal.sqlite could not be opened") from exc
        for suffix in ("-wal", "-shm"):
            sidecar = Path(str(self.path) + suffix)
            if sidecar.exists() and not sidecar.is_symlink():
                try:
                    os.chmod(sidecar, 0o600)
                except OSError:
                    pass

    def close(self) -> None:
        with self._lock:
            try:
                self._connection.close()
            except sqlite3.Error:
                pass

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        self.close()
        return False

    @contextmanager
    def _transaction(self):
        with self._lock:
            try:
                self._connection.execute("BEGIN IMMEDIATE")
            except sqlite3.Error as exc:
                raise WorkerError("journal_unavailable", "journal transaction could not begin") from exc
            try:
                yield self._connection
            except BaseException:
                self._connection.execute("ROLLBACK")
                raise
            else:
                self._connection.execute("COMMIT")

    def _read(self, sql: str, parameters=()):
        with self._lock:
            try:
                return self._connection.execute(sql, parameters).fetchall()
            except sqlite3.Error as exc:
                raise WorkerError("journal_unavailable", "journal query failed") from exc

    @staticmethod
    def _job_dict(row) -> dict:
        return {field: row[field] for field in _JOB_JSON_FIELDS}

    def get_job(self, backup_id: str) -> dict | None:
        rows = self._read("SELECT * FROM jobs WHERE backup_id = ?", (backup_id,))
        return self._job_dict(rows[0]) if rows else None

    def find_sequence_job(self, site_id: str, source_id: str, agent_id: str, sequence_number: int) -> dict | None:
        rows = self._read(
            "SELECT * FROM jobs WHERE site_id = ? AND source_id = ? AND agent_id = ? AND sequence_number = ?",
            (site_id, source_id, agent_id, sequence_number),
        )
        return self._job_dict(rows[0]) if rows else None

    def max_verified_sequence(self, site_id: str, source_id: str, agent_id: str) -> int:
        rows = self._read(
            "SELECT COALESCE(MAX(sequence_number), 0) AS value FROM jobs "
            "WHERE site_id = ? AND source_id = ? AND agent_id = ? AND state = 'VERIFIED'",
            (site_id, source_id, agent_id),
        )
        return int(rows[0]["value"])

    def total_package_bytes(self, exclude_backup_id: str | None = None) -> int:
        if exclude_backup_id is None:
            rows = self._read("SELECT COALESCE(SUM(package_bytes), 0) AS value FROM jobs")
        else:
            rows = self._read(
                "SELECT COALESCE(SUM(package_bytes), 0) AS value FROM jobs WHERE backup_id != ?",
                (exclude_backup_id,),
            )
        return int(rows[0]["value"])

    def staged_bytes(self, backup_id: str) -> int:
        root = self.root / ".incomplete" / backup_id
        if not root.is_dir() or root.is_symlink():
            return 0
        total = 0
        try:
            for entry in root.iterdir():
                info = entry.lstat()
                if stat.S_ISREG(info.st_mode):
                    total += info.st_size
        except OSError:
            return 0
        return total

    def insert_job(self, job: dict, artifacts: list[dict]) -> None:
        with self._transaction() as connection:
            try:
                connection.execute(
                    "INSERT INTO jobs (backup_id, account_id, site_id, source_id, agent_id, sequence_number, "
                    "manifest_sha256, signature_sha256, manifest_size, signature_size, package_bytes, "
                    "content_bytes, backup_type, state, error_code, error_message, received_at, verified_at, "
                    "package_reference, ack_reference) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        job["backup_id"],
                        job["account_id"],
                        job["site_id"],
                        job["source_id"],
                        job["agent_id"],
                        job["sequence_number"],
                        job["manifest_sha256"],
                        job["signature_sha256"],
                        job["manifest_size"],
                        job["signature_size"],
                        job["package_bytes"],
                        job["content_bytes"],
                        job["backup_type"],
                        job["state"],
                        job.get("error_code"),
                        job.get("error_message"),
                        job["received_at"],
                        job.get("verified_at"),
                        job.get("package_reference"),
                        job.get("ack_reference"),
                    ),
                )
                for artifact in artifacts:
                    connection.execute(
                        "INSERT INTO artifacts (backup_id, name, ciphertext_size_bytes, ciphertext_sha256, "
                        "plaintext_size_bytes, received_bytes, state, error_code) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                        (
                            job["backup_id"],
                            artifact["name"],
                            artifact["ciphertext_size_bytes"],
                            artifact["ciphertext_sha256"],
                            artifact["plaintext_size_bytes"],
                            artifact.get("received_bytes", 0),
                            artifact.get("state", "RECEIVING"),
                            artifact.get("error_code"),
                        ),
                    )
            except sqlite3.IntegrityError as exc:
                raise WorkerError("journal_collision", "journal rejected a duplicate backup or sequence") from exc

    def update_job(self, backup_id: str, **fields) -> None:
        allowed = {
            "state",
            "error_code",
            "error_message",
            "verified_at",
            "package_reference",
            "ack_reference",
            "package_bytes",
            "content_bytes",
        }
        if not fields or not set(fields).issubset(allowed):
            raise WorkerError("invalid_journal_update", "unsupported journal job update")
        assignments = ", ".join(f"{name} = ?" for name in fields)
        values = list(fields.values()) + [backup_id]
        with self._transaction() as connection:
            cursor = connection.execute(f"UPDATE jobs SET {assignments} WHERE backup_id = ?", values)
            if cursor.rowcount != 1:
                raise WorkerError("journal_missing", "journal job was not found for update")

    def list_artifacts(self, backup_id: str) -> list[dict]:
        rows = self._read("SELECT * FROM artifacts WHERE backup_id = ? ORDER BY name", (backup_id,))
        return [dict(row) for row in rows]

    def update_artifact(self, backup_id: str, name: str, **fields) -> None:
        allowed = {"received_bytes", "state", "error_code"}
        if not fields or not set(fields).issubset(allowed):
            raise WorkerError("invalid_journal_update", "unsupported journal artifact update")
        assignments = ", ".join(f"{name} = ?" for name in fields)
        values = list(fields.values()) + [backup_id, name]
        with self._transaction() as connection:
            cursor = connection.execute(
                f"UPDATE artifacts SET {assignments} WHERE backup_id = ? AND name = ?",
                values,
            )
            if cursor.rowcount != 1:
                raise WorkerError("journal_missing", "journal artifact was not found for update")

    def mark_receiving(self, backup_id: str) -> None:
        with self._transaction() as connection:
            connection.execute(
                "UPDATE jobs SET state = 'RECEIVING', error_code = NULL, error_message = NULL "
                "WHERE backup_id = ? AND state != 'VERIFIED'",
                (backup_id,),
            )
            connection.execute(
                "UPDATE artifacts SET state = 'RECEIVING', error_code = NULL "
                "WHERE backup_id = ? AND state != 'VERIFIED'",
                (backup_id,),
            )

    def mark_verified(self, backup_id: str, *, verified_at: str, package_reference: str, ack_reference: str) -> None:
        with self._transaction() as connection:
            row = connection.execute("SELECT state FROM jobs WHERE backup_id = ?", (backup_id,)).fetchone()
            if row is None:
                raise WorkerError("journal_missing", "journal job was not found")
            if row["state"] == "VERIFIED":
                return
            connection.execute(
                "UPDATE jobs SET state = 'VERIFIED', error_code = NULL, error_message = NULL, "
                "verified_at = ?, package_reference = ?, ack_reference = ? WHERE backup_id = ?",
                (verified_at, package_reference, ack_reference, backup_id),
            )
            connection.execute(
                "UPDATE artifacts SET state = 'VERIFIED', error_code = NULL, "
                "received_bytes = ciphertext_size_bytes WHERE backup_id = ?",
                (backup_id,),
            )

    def mark_failed(self, backup_id: str, code: str, message: str, *, artifact_name: str | None = None) -> None:
        code = str(code)[:80]
        message = str(message)[:500]
        with self._transaction() as connection:
            connection.execute(
                "UPDATE jobs SET state = 'FAILED', error_code = ?, error_message = ?, verified_at = NULL "
                "WHERE backup_id = ? AND state != 'VERIFIED'",
                (code, message, backup_id),
            )
            if artifact_name is None:
                connection.execute(
                    "UPDATE artifacts SET state = 'FAILED', error_code = ? "
                    "WHERE backup_id = ? AND state != 'VERIFIED'",
                    (code, backup_id),
                )
            else:
                connection.execute(
                    "UPDATE artifacts SET state = 'FAILED', error_code = ? "
                    "WHERE backup_id = ? AND name = ? AND state != 'VERIFIED'",
                    (code, backup_id, artifact_name),
                )

    def list_jobs(self) -> list[dict]:
        rows = self._read("SELECT * FROM jobs ORDER BY site_id, source_id, agent_id, sequence_number, backup_id")
        return [self._job_dict(row) for row in rows]

    def sequence_gaps(self) -> list[dict]:
        jobs = self.list_jobs()
        groups: dict[tuple[str, str, str], set[int]] = {}
        maxima: dict[tuple[str, str, str], int] = {}
        for job in jobs:
            identity = (job["site_id"], job["source_id"], job["agent_id"])
            groups.setdefault(identity, set())
            if job["state"] == "VERIFIED":
                groups[identity].add(job["sequence_number"])
                maxima[identity] = max(maxima.get(identity, 0), job["sequence_number"])
        gaps = []
        for identity, verified in sorted(groups.items()):
            maximum = maxima.get(identity, 0)
            missing = [number for number in range(1, maximum + 1) if number not in verified]
            if missing:
                gaps.append(
                    {
                        "site_id": identity[0],
                        "source_id": identity[1],
                        "agent_id": identity[2],
                        "max_verified_sequence": maximum,
                        "missing_sequences": missing,
                    }
                )
        return gaps

    def append_event(self, event: str, **data) -> None:
        record = {"timestamp": utc_timestamp(), "event": event, **data}
        line = json.dumps(record, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8") + b"\n"
        path = self.root / EVENTS_FILENAME
        if path.is_symlink():
            raise WorkerError("unsafe_repository_path", "events.log cannot be a symbolic link")
        with self._event_lock:
            descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o600)
            try:
                info = os.fstat(descriptor)
                if not stat.S_ISREG(info.st_mode):
                    raise WorkerError("unsafe_repository_path", "events.log must be a regular file")
                view = memoryview(line)
                while view:
                    written = os.write(descriptor, view)
                    if written <= 0:
                        raise WorkerError("event_log_failed", "events.log write was incomplete")
                    view = view[written:]
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
            if os.name == "posix":
                os.chmod(path, 0o600)


def read_journal_status(root: Path | str, volume_id: str | None = None) -> dict:
    """Read journal state without provisioning, locking, or modifying the volume."""
    root = Path(root)
    result = {
        "root": str(root),
        "initialized": False,
        "volume_bound": False,
        "jobs": [],
        "gaps": [],
        "package_bytes": 0,
    }
    marker = root / VOLUME_FILENAME
    try:
        value = _read_volume(marker)
        result["volume_bound"] = True
        result["volume_id"] = value["volume_id"]
    except WorkerError as exc:
        result["volume_error"] = exc.code
        return result
    journal = root / JOURNAL_FILENAME
    if journal.is_symlink() or not journal.is_file():
        return result
    result["initialized"] = True
    try:
        uri = f"file:{journal.as_posix()}?mode=ro"
        connection = sqlite3.connect(uri, uri=True, timeout=10.0)
        connection.row_factory = sqlite3.Row
        try:
            rows = connection.execute("SELECT * FROM jobs ORDER BY backup_id").fetchall()
            artifacts = connection.execute("SELECT * FROM artifacts ORDER BY backup_id, name").fetchall()
        finally:
            connection.close()
    except sqlite3.Error:
        result["journal_error"] = "journal_unavailable"
        return result
    artifacts_by_backup: dict[str, list[dict]] = {}
    for row in artifacts:
        artifacts_by_backup.setdefault(row["backup_id"], []).append(dict(row))
    jobs = []
    for row in rows:
        job = Journal._job_dict(row)
        job["artifacts"] = artifacts_by_backup.get(job["backup_id"], [])
        jobs.append(job)
    result["jobs"] = jobs
    result["package_bytes"] = sum(job["package_bytes"] for job in jobs)
    groups: dict[tuple[str, str, str], set[int]] = {}
    maxima: dict[tuple[str, str, str], int] = {}
    for job in jobs:
        identity = (job["site_id"], job["source_id"], job["agent_id"])
        groups.setdefault(identity, set())
        if job["state"] == "VERIFIED":
            groups[identity].add(job["sequence_number"])
            maxima[identity] = max(maxima.get(identity, 0), job["sequence_number"])
    for identity, verified in sorted(groups.items()):
        maximum = maxima.get(identity, 0)
        missing = [number for number in range(1, maximum + 1) if number not in verified]
        if missing:
            result["gaps"].append(
                {
                    "site_id": identity[0],
                    "source_id": identity[1],
                    "agent_id": identity[2],
                    "max_verified_sequence": maximum,
                    "missing_sequences": missing,
                }
            )
    if volume_id is not None and result.get("volume_id") != volume_id:
        result["volume_error"] = "volume_mismatch"
    return result
