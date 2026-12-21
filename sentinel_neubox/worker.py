"""Bounded NEUBOX FTPS consumer: probe, resume, verify, publish, acknowledge."""

from __future__ import annotations

import hashlib
import os
import re
import stat
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from nacl.signing import SigningKey

from sentinel_core.durable import atomic_bytes, publish

from .ack import (
    AckError,
    build_ack,
    read_ack,
    utc_timestamp,
    write_ack,
)
from .config import AccountSettings, WorkerSettings, load_settings, public_settings
from .errors import WorkerError, error_summary
from .ftps import FtpsError, RemoteEntry, ftps_session
from .protocol import (
    ARTIFACT_SPECS,
    MANIFEST_FILENAME,
    MANIFEST_MAX_BYTES,
    SIGNATURE_BYTES,
    SIGNATURE_FILENAME,
    decode_canonical_json_document,
)
from .repository import (
    Journal,
    WorkerLock,
    check_volume,
    ensure_volume,
    read_journal_status,
)
from .verify import ManifestVerifier, PackageVerifier

MAX_READY_PACKAGES = 512
_ALLOWED_PACKAGE_ENTRIES = {
    MANIFEST_FILENAME,
    SIGNATURE_FILENAME,
    *ARTIFACT_SPECS.keys(),
}
_UUIDV4_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
_TIMESTAMP_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$")


@dataclass(frozen=True)
class Probe:
    backup_id: str
    manifest: dict
    manifest_bytes: bytes
    signature_bytes: bytes
    manifest_sha256: str
    signature_sha256: str
    package_bytes: int
    content_bytes: int
    backup_type: str
    sequence_number: int
    site_id: str
    source_id: str
    agent_id: str
    listing: dict[str, int]

    @property
    def identity(self) -> tuple[str, str, str]:
        return (self.site_id, self.source_id, self.agent_id)


def _manifest_timestamp(value: str) -> datetime:
    if not isinstance(value, str) or _TIMESTAMP_RE.fullmatch(value) is None:
        raise WorkerError("manifest_timestamp_invalid", "manifest timestamp is not canonical UTC")
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    except ValueError as exc:
        raise WorkerError("manifest_timestamp_invalid", "manifest timestamp is invalid") from exc


def _assert_owned_regular(path: Path, label: str, *, mode: int | None = 0o600) -> os.stat_result:
    try:
        info = os.lstat(path)
    except OSError as exc:
        raise WorkerError("unsafe_local_file", f"{label} is missing") from exc
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
        raise WorkerError("unsafe_local_file", f"{label} must be a regular non-symlink file")
    if os.name == "posix":
        if info.st_uid != os.geteuid():
            raise WorkerError("unsafe_local_file", f"{label} must be owned by the current user")
        if mode is not None and stat.S_IMODE(info.st_mode) != mode:
            raise WorkerError("unsafe_local_file", f"{label} has unsafe permissions")
    return info


def _assert_owned_directory(path: Path, label: str) -> os.stat_result:
    try:
        info = os.lstat(path)
    except OSError as exc:
        raise WorkerError("unsafe_local_directory", f"{label} is missing") from exc
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
        raise WorkerError("unsafe_local_directory", f"{label} must be a regular non-symlink directory")
    if os.name == "posix" and (info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o700):
        raise WorkerError("unsafe_local_directory", f"{label} must be owned by the current user with mode 0700")
    return info


def _ensure_private_subdir(root: Path, name: str) -> Path:
    target = root / name
    if target.exists() or target.is_symlink():
        _assert_owned_directory(target, name)
    else:
        os.mkdir(target, 0o700)
        os.chmod(target, 0o700)
    return target


def _ensure_layout(root: Path) -> None:
    for name in (".incomplete", "packages", "acks"):
        _ensure_private_subdir(root, name)


def _write_private(path: Path, data: bytes) -> None:
    if path.is_symlink():
        raise WorkerError("unsafe_local_file", "staged file cannot be a symbolic link")
    atomic_bytes(path, data)
    os.chmod(path, 0o600)


def _read_private(path: Path, max_bytes: int, label: str) -> bytes:
    info = _assert_owned_regular(path, label)
    if info.st_size < 0 or info.st_size > max_bytes:
        raise WorkerError("unsafe_local_file", f"{label} exceeds its size limit")
    try:
        return path.read_bytes()
    except OSError as exc:
        raise WorkerError("unsafe_local_file", f"{label} is unreadable") from exc


def _fsync_directory(path: Path) -> None:
    descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _entry_map(entries: list[RemoteEntry], allowed: set[str], label: str) -> dict[str, int]:
    seen: set[str] = set()
    result: dict[str, int] = {}
    for entry in entries:
        if entry.name in seen:
            raise WorkerError("remote_listing_invalid", f"{label} contains a duplicate entry name")
        seen.add(entry.name)
        if entry.name not in allowed:
            raise WorkerError("unexpected_remote_entry", f"{label} contains an unexpected entry")
        if entry.kind != "file":
            raise WorkerError("unexpected_remote_entry", f"{label} entries must be regular files")
        if not isinstance(entry.size, int) or isinstance(entry.size, bool) or entry.size < 0:
            raise WorkerError("remote_listing_invalid", f"{label} file entry has no valid size")
        result[entry.name] = entry.size
    return result


def _root_directories(entries: list[RemoteEntry]) -> list[str]:
    if len(entries) > MAX_READY_PACKAGES:
        raise WorkerError("too_many_remote_packages", "ready root exceeds the bounded package count")
    names: set[str] = set()
    result: list[str] = []
    for entry in entries:
        if entry.name in names:
            raise WorkerError("remote_listing_invalid", "ready root contains a duplicate name")
        names.add(entry.name)
        if _UUIDV4_RE.fullmatch(entry.name) is None or entry.kind != "dir":
            raise WorkerError("unexpected_remote_entry", "ready root contains an unexpected or unsafe entry")
        result.append(entry.name)
    return sorted(result)


def _probe_package(client, account: AccountSettings, backup_id: str) -> Probe:
    if _UUIDV4_RE.fullmatch(backup_id) is None:
        raise WorkerError("unexpected_remote_entry", "remote package directory is not a canonical UUIDv4")
    entries = client.list_directory(backup_id)
    listing = _entry_map(entries, _ALLOWED_PACKAGE_ENTRIES, f"package {backup_id}")
    if len(listing) > 4 or MANIFEST_FILENAME not in listing or SIGNATURE_FILENAME not in listing:
        raise WorkerError("package_incomplete", "remote package is missing manifest.json or manifest.sig")
    if listing[MANIFEST_FILENAME] > MANIFEST_MAX_BYTES:
        raise WorkerError("package_limit_exceeded", "remote manifest exceeds the 64 KiB protocol limit")
    if listing[SIGNATURE_FILENAME] != SIGNATURE_BYTES:
        raise WorkerError("package_incomplete", "remote manifest.sig must be exactly 64 bytes")
    manifest_bytes = client.read_bytes(f"{backup_id}/{MANIFEST_FILENAME}", max_bytes=MANIFEST_MAX_BYTES)
    signature_bytes = client.read_bytes(f"{backup_id}/{SIGNATURE_FILENAME}", max_bytes=SIGNATURE_BYTES)
    if len(manifest_bytes) != listing[MANIFEST_FILENAME] or len(signature_bytes) != listing[SIGNATURE_FILENAME]:
        raise WorkerError("remote_size_mismatch", "remote metadata size changed during preflight")
    verifier = ManifestVerifier(trusted_keys=account.signing_keys)
    manifest = verifier.verify(
        manifest_bytes,
        signature_bytes,
        expected_job_id=backup_id,
        expected_identity={
            "site_id": account.site_id,
            "source_id": account.source_id,
            "agent_id": account.agent_id,
        },
        now=time.time(),
    )
    expected_artifacts = {artifact["name"] for artifact in manifest["artifacts"]}
    expected_names = {MANIFEST_FILENAME, SIGNATURE_FILENAME} | expected_artifacts
    if set(listing) != expected_names:
        raise WorkerError("package_scope_mismatch", "remote package entries do not match the signed manifest")
    content_bytes = 0
    for artifact in manifest["artifacts"]:
        name = artifact["name"]
        ciphertext_size = artifact["ciphertext_size_bytes"]
        plaintext_size = artifact["plaintext_size_bytes"]
        if listing[name] != ciphertext_size:
            raise WorkerError("remote_size_mismatch", "remote artifact size does not match the signed manifest")
        if ciphertext_size > account.max_artifact_bytes or plaintext_size > account.max_artifact_bytes:
            raise WorkerError("package_limit_exceeded", "artifact exceeds the configured artifact size limit")
        content_bytes += ciphertext_size
    package_bytes = len(manifest_bytes) + len(signature_bytes) + content_bytes
    if package_bytes > account.max_package_bytes:
        raise WorkerError("package_limit_exceeded", "package exceeds the configured package size limit")
    completed = _manifest_timestamp(manifest["completed_at_utc"])
    age_seconds = time.time() - completed.timestamp()
    if age_seconds > account.max_age_seconds:
        raise WorkerError("manifest_too_old", "manifest is older than the configured maximum age")
    return Probe(
        backup_id=backup_id,
        manifest=manifest,
        manifest_bytes=manifest_bytes,
        signature_bytes=signature_bytes,
        manifest_sha256=hashlib.sha256(manifest_bytes).hexdigest(),
        signature_sha256=hashlib.sha256(signature_bytes).hexdigest(),
        package_bytes=package_bytes,
        content_bytes=content_bytes,
        backup_type=manifest["backup_type"],
        sequence_number=manifest["sequence_number"],
        site_id=manifest["site_id"],
        source_id=manifest["source_id"],
        agent_id=manifest["agent_id"],
        listing=listing,
    )


def _preflight(account: AccountSettings) -> tuple[list[Probe], list[dict]]:
    failures: list[dict] = []
    probes: list[Probe] = []
    with ftps_session(account) as client:
        ready_directories = _root_directories(client.list_directory())
        for backup_id in ready_directories:
            try:
                probes.append(_probe_package(client, account, backup_id))
            except WorkerError as error:
                summary = error_summary(error)
                failures.append({"backup_id": backup_id, "error": summary})
            except Exception as error:  # noqa: BLE001
                failures.append({"backup_id": backup_id, "error": error_summary(error)})
    return probes, failures


def _retry_preflight(account: AccountSettings) -> tuple[list[Probe], list[dict]]:
    last: FtpsError | None = None
    for attempt in range(1, account.attempts + 1):
        try:
            return _preflight(account)
        except FtpsError as error:
            last = error
            if not error.retryable or attempt >= account.attempts:
                raise
            time.sleep(min(0.05 * attempt, 0.5))
    raise last if last is not None else WorkerError("ftp_connection_failed", "FTPS preflight failed")


def _manifest_artifacts_map(manifest: dict) -> dict[str, dict]:
    return {artifact["name"]: artifact for artifact in manifest["artifacts"]}


def _assert_probe_matches_job(probe: Probe, job: dict, account: AccountSettings) -> None:
    if job["account_id"] != account.id:
        raise WorkerError("backup_collision", "remote package account differs from the journal record")
    if (
        job["site_id"] != probe.site_id
        or job["source_id"] != probe.source_id
        or job["agent_id"] != probe.agent_id
        or job["sequence_number"] != probe.sequence_number
        or job["manifest_sha256"] != probe.manifest_sha256
        or job["signature_sha256"] != probe.signature_sha256
        or job["manifest_size"] != len(probe.manifest_bytes)
        or job["signature_size"] != len(probe.signature_bytes)
        or job["package_bytes"] != probe.package_bytes
        or job["content_bytes"] != probe.content_bytes
        or job["backup_type"] != probe.backup_type
    ):
        raise WorkerError("backup_collision", "remote package differs from the existing journal record")


def _assert_manifest_matches_job(manifest: dict, summary: dict, job: dict, artifacts: list[dict]) -> None:
    if (
        summary.get("backup_id") != job["backup_id"]
        or summary.get("manifest_sha256") != job["manifest_sha256"]
        or summary.get("signature_sha256") != job["signature_sha256"]
        or summary.get("manifest_size") != job["manifest_size"]
        or summary.get("signature_size") != job["signature_size"]
        or summary.get("sequence_number") != job["sequence_number"]
        or manifest["site_id"] != job["site_id"]
        or manifest["source_id"] != job["source_id"]
        or manifest["agent_id"] != job["agent_id"]
        or manifest["backup_id"] != job["backup_id"]
        or manifest["backup_type"] != job["backup_type"]
    ):
        raise WorkerError("local_package_invalid", "local package metadata differs from the journal record")
    expected = {}
    for artifact in manifest["artifacts"]:
        expected[artifact["name"]] = artifact
    if len(artifacts) != len(expected):
        raise WorkerError("local_package_invalid", "journal artifact set differs from the signed manifest")
    for row in artifacts:
        artifact = expected.get(row["name"])
        if artifact is None:
            raise WorkerError("local_package_invalid", "journal contains an unexpected artifact")
        if (
            row["ciphertext_size_bytes"] != artifact["ciphertext_size_bytes"]
            or row["ciphertext_sha256"] != artifact["ciphertext_sha256"]
            or row["plaintext_size_bytes"] != artifact["plaintext_size_bytes"]
        ):
            raise WorkerError("local_package_invalid", "journal artifact metadata differs from the signed manifest")
    content_bytes = sum(summary_item["ciphertext_size_bytes"] for summary_item in summary["artifacts"])
    if (
        content_bytes != job["content_bytes"]
        or summary["manifest_size"] + summary["signature_size"] + content_bytes != job["package_bytes"]
    ):
        raise WorkerError("local_package_invalid", "local package byte accounting differs from the journal")


def _verify_local_package(account: AccountSettings, job: dict, package_dir: Path) -> tuple[dict, dict]:
    _assert_owned_directory(package_dir, "sealed package directory")
    verifier = PackageVerifier(trusted_keys=account.signing_keys)
    summary = verifier.verify(
        package_dir,
        expected_job_id=job["backup_id"],
        expected_type=job["backup_type"],
        expected_sequence=job["sequence_number"],
        expected_identity=account.identity,
        now=time.time(),
    )
    manifest_bytes = _read_private(package_dir / MANIFEST_FILENAME, MANIFEST_MAX_BYTES, "manifest.json")
    signature_bytes = _read_private(package_dir / SIGNATURE_FILENAME, SIGNATURE_BYTES, "manifest.sig")
    if len(signature_bytes) != SIGNATURE_BYTES:
        raise WorkerError("local_package_invalid", "local manifest signature has an invalid length")
    try:
        manifest = decode_canonical_json_document(manifest_bytes, max_bytes=MANIFEST_MAX_BYTES)
    except Exception as exc:
        raise WorkerError("local_package_invalid", "local manifest is not canonical JSON") from exc
    artifacts = job.get("_artifacts")
    if not isinstance(artifacts, list):
        raise WorkerError("local_package_invalid", "journal artifact rows are unavailable")
    _assert_manifest_matches_job(manifest, summary, job, artifacts)
    return summary, manifest


def _job_artifacts_for_verification(job: dict, journal: Journal) -> dict:
    complete = dict(job)
    complete["_artifacts"] = journal.list_artifacts(job["backup_id"])
    return complete


def _worker_public_key(settings: WorkerSettings) -> bytes:
    return SigningKey(settings.ack_private_key).verify_key.encode()


def _ack_payload_matches(payload: dict, manifest: dict, manifest_sha256: str, *, account: AccountSettings) -> bool:
    try:
        expected = build_ack(
            manifest=manifest,
            manifest_sha256=manifest_sha256,
            verified_at=payload["verified_at"],
            site_id=account.site_id,
            source_id=account.source_id,
            agent_id=account.agent_id,
        )
    except (KeyError, TypeError, ValueError, WorkerError):
        return False
    return payload == expected


def _read_valid_ack(settings: WorkerSettings, account: AccountSettings, manifest: dict, manifest_sha256: str) -> dict | None:
    try:
        payload = read_ack(
            settings.repository.root / "acks",
            account.id,
            manifest["backup_id"],
            _worker_public_key(settings),
        )
    except AckError:
        return None
    if payload is None or not _ack_payload_matches(payload, manifest, manifest_sha256, account=account):
        return None
    return payload


def _ensure_ack(
    settings: WorkerSettings,
    account: AccountSettings,
    job: dict,
    manifest: dict,
    *,
    preferred_timestamp: str | None = None,
) -> tuple[dict, str]:
    existing = _read_valid_ack(settings, account, manifest, job["manifest_sha256"])
    if existing is not None:
        if job["state"] == "VERIFIED" and existing["verified_at"] != job.get("verified_at"):
            raise WorkerError("ack_conflict", "stored acknowledgement time conflicts with the verified journal")
        return existing, "preserved"
    timestamp = job.get("verified_at") or preferred_timestamp or utc_timestamp()
    payload = build_ack(
        manifest=manifest,
        manifest_sha256=job["manifest_sha256"],
        verified_at=timestamp,
        site_id=account.site_id,
        source_id=account.source_id,
        agent_id=account.agent_id,
    )
    write_ack(
        settings.repository.root / "acks",
        account.id,
        job["backup_id"],
        payload,
        settings.ack_private_key,
    )
    return payload, "rewritten"


def _ack_reference(account: AccountSettings, backup_id: str) -> str:
    return f"acks/{account.id}-{backup_id}.json"


def _artifact_offset(journal: Journal, backup_id: str, name: str) -> int:
    rows = journal.list_artifacts(backup_id)
    for row in rows:
        if row["name"] == name:
            return max(0, int(row["received_bytes"]))
    raise WorkerError("journal_missing", "journal artifact row is missing")


def _reconcile_artifact_file(
    stage_dir: Path,
    journal: Journal,
    backup_id: str,
    name: str,
    expected_size: int,
) -> int:
    path = stage_dir / name
    offset = _artifact_offset(journal, backup_id, name)
    if offset > expected_size:
        offset = expected_size + 1
    if path.exists() or path.is_symlink():
        _assert_owned_regular(path, f"staging artifact {name}", mode=None)
        descriptor = os.open(path, os.O_RDWR | os.O_NOFOLLOW)
        try:
            fstat = os.fstat(descriptor)
            if not stat.S_ISREG(fstat.st_mode):
                raise WorkerError("unsafe_local_file", "staging artifact must be a regular file")
            if os.name == "posix":
                if fstat.st_uid != os.geteuid():
                    raise WorkerError("unsafe_local_file", "staging artifact must be owned by the current user")
                os.fchmod(descriptor, 0o600)
            size = fstat.st_size
            if offset > expected_size:
                os.ftruncate(descriptor, 0)
                os.fsync(descriptor)
                journal.update_artifact(backup_id, name, received_bytes=0, state="RECEIVING", error_code=None)
                return 0
            if size > offset:
                os.ftruncate(descriptor, offset)
                os.fsync(descriptor)
            elif size < offset:
                os.ftruncate(descriptor, 0)
                os.fsync(descriptor)
                offset = 0
                journal.update_artifact(backup_id, name, received_bytes=0, state="RECEIVING", error_code=None)
            return offset
        finally:
            os.close(descriptor)
    if offset > 0:
        journal.update_artifact(backup_id, name, received_bytes=0, state="RECEIVING", error_code=None)
    descriptor = os.open(path, os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        os.fchmod(descriptor, 0o600)
        os.fsync(descriptor)
    finally:
        os.close(descriptor)
    return 0


def _reset_artifact_file(stage_dir: Path, journal: Journal, backup_id: str, name: str) -> None:
    path = stage_dir / name
    if path.exists() or path.is_symlink():
        _assert_owned_regular(path, f"staging artifact {name}", mode=None)
        descriptor = os.open(path, os.O_RDWR | os.O_NOFOLLOW)
        try:
            if not stat.S_ISREG(os.fstat(descriptor).st_mode):
                raise WorkerError("unsafe_local_file", "staging artifact must be a regular file")
            os.ftruncate(descriptor, 0)
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
    journal.update_artifact(backup_id, name, received_bytes=0, state="RECEIVING", error_code=None)


def _reconcile_stage(stage_dir: Path, journal: Journal, probe: Probe, backup_id: str) -> None:
    _assert_owned_directory(stage_dir, "incomplete package directory")
    expected_entries = {MANIFEST_FILENAME, SIGNATURE_FILENAME} | {a["name"] for a in probe.manifest["artifacts"]}
    actual_entries = set(os.listdir(stage_dir))
    if not actual_entries.issubset(expected_entries):
        raise WorkerError("unsafe_staging", "incomplete package contains an unexpected entry")
    for name, expected_bytes in (
        (MANIFEST_FILENAME, probe.manifest_bytes),
        (SIGNATURE_FILENAME, probe.signature_bytes),
    ):
        path = stage_dir / name
        if path.exists() or path.is_symlink():
            current = _read_private(path, len(expected_bytes), name)
            if current != expected_bytes:
                raise WorkerError("staging_conflict", "staged metadata differs from the remotely verified package")
        else:
            _write_private(path, expected_bytes)
    for artifact in probe.manifest["artifacts"]:
        _reconcile_artifact_file(
            stage_dir,
            journal,
            backup_id,
            artifact["name"],
            artifact["ciphertext_size_bytes"],
        )


def _check_quota_and_space(settings: WorkerSettings, journal: Journal, probe: Probe, needed_bytes: int) -> None:
    other = journal.total_package_bytes(exclude_backup_id=probe.backup_id)
    if other + probe.package_bytes > settings.repository.max_bytes:
        raise WorkerError("storage_quota_exceeded", "repository byte quota would be exceeded")
    try:
        statvfs = os.statvfs(settings.repository.root)
        free_bytes = statvfs.f_bavail * statvfs.f_frsize
    except OSError as exc:
        raise WorkerError("repository_capacity_unavailable", "repository free space could not be measured") from exc
    needed = max(0, int(needed_bytes))
    if free_bytes < settings.repository.reserve_bytes + needed:
        raise WorkerError("insufficient_disk_space", "repository free space or reserve would be exhausted")


def _stage_size(stage_dir: Path, names: set[str]) -> int:
    total = 0
    for name in names:
        path = stage_dir / name
        if path.exists() and not path.is_symlink():
            try:
                info = os.lstat(path)
            except OSError:
                continue
            if stat.S_ISREG(info.st_mode):
                total += info.st_size
    return total


def _download_artifact(
    settings: WorkerSettings,
    account: AccountSettings,
    journal: Journal,
    probe: Probe,
    stage_dir: Path,
    artifact: dict,
    backup_id: str,
) -> None:
    name = artifact["name"]
    expected_size = artifact["ciphertext_size_bytes"]
    path = stage_dir / name
    attempts_left = account.attempts
    rest_fallback_available = True
    while True:
        offset = _reconcile_artifact_file(stage_dir, journal, backup_id, name, expected_size)
        if offset == expected_size:
            info = _assert_owned_regular(path, f"staging artifact {name}")
            if info.st_size != expected_size:
                _reset_artifact_file(stage_dir, journal, backup_id, name)
                offset = 0
            else:
                return
        descriptor = None
        received = 0
        try:
            descriptor = os.open(path, os.O_RDWR | os.O_NOFOLLOW)
            fstat = os.fstat(descriptor)
            if not stat.S_ISREG(fstat.st_mode):
                raise WorkerError("unsafe_local_file", "staging artifact must be a regular file")
            os.fchmod(descriptor, 0o600)
            if fstat.st_size > offset:
                os.ftruncate(descriptor, offset)
            os.lseek(descriptor, offset, os.SEEK_SET)
            active_fd = descriptor
            active_offset = offset
            active_name = name

            def sink(chunk: bytes, fd=active_fd, base_offset=active_offset, artifact_name=active_name) -> None:
                nonlocal received
                view = memoryview(chunk)
                while view:
                    written = os.write(fd, view)
                    if written <= 0:
                        raise WorkerError("download_write_failed", "staging artifact write was incomplete")
                    view = view[written:]
                received += len(chunk)
                os.fsync(fd)
                journal.update_artifact(
                    backup_id,
                    artifact_name,
                    received_bytes=base_offset + received,
                    state="RECEIVING",
                    error_code=None,
                )

            with ftps_session(account) as client:
                remote_ref = f"{backup_id}/{name}"
                remote_size = client.size(remote_ref)
                if remote_size != expected_size:
                    raise WorkerError("remote_size_mismatch", "remote artifact size changed before download")
                client.retr_into(
                    remote_ref,
                    offset=offset,
                    expected_size=expected_size,
                    limit=min(expected_size, account.max_artifact_bytes),
                    block_bytes=account.block_bytes,
                    sink=sink,
                )
            os.fsync(descriptor)
            if offset + received != expected_size or os.fstat(descriptor).st_size != expected_size:
                raise FtpsError("download_incomplete", "FTPS transfer ended before the declared size", retryable=True)
            journal.update_artifact(
                backup_id,
                name,
                received_bytes=expected_size,
                state="RECEIVING",
                error_code=None,
            )
            return
        except FtpsError as error:
            if error.code == "rest_unsupported" and offset > 0 and rest_fallback_available:
                rest_fallback_available = False
                _reset_artifact_file(stage_dir, journal, backup_id, name)
                continue
            attempts_left -= 1
            if error.retryable and attempts_left > 0:
                time.sleep(min(0.05 * (account.attempts - attempts_left), 0.5))
                continue
            raise
        except WorkerError:
            raise
        except OSError as exc:
            raise WorkerError("download_write_failed", "local artifact staging failed") from exc
        finally:
            if descriptor is not None:
                os.close(descriptor)


def _revalidate_remote(account: AccountSettings, probe: Probe) -> None:
    def operation():
        with ftps_session(account) as client:
            ready = _root_directories(client.list_directory())
            if probe.backup_id not in ready:
                raise WorkerError("remote_changed", "remote package disappeared before publication")
            listing = _entry_map(
                client.list_directory(probe.backup_id),
                _ALLOWED_PACKAGE_ENTRIES,
                f"package {probe.backup_id}",
            )
            if listing != probe.listing:
                raise WorkerError("remote_changed", "remote package listing changed during download")
            manifest_bytes = client.read_bytes(f"{probe.backup_id}/{MANIFEST_FILENAME}", max_bytes=MANIFEST_MAX_BYTES)
            signature_bytes = client.read_bytes(f"{probe.backup_id}/{SIGNATURE_FILENAME}", max_bytes=SIGNATURE_BYTES)
            if manifest_bytes != probe.manifest_bytes or signature_bytes != probe.signature_bytes:
                raise WorkerError("remote_changed", "remote package metadata changed during download")

    for attempt in range(1, account.attempts + 1):
        try:
            operation()
            return
        except FtpsError as error:
            if not error.retryable or attempt >= account.attempts:
                raise
            time.sleep(min(0.05 * attempt, 0.5))


def _verify_stage(stage_dir: Path, account: AccountSettings, job: dict, journal: Journal) -> tuple[dict, dict]:
    for name in (MANIFEST_FILENAME, SIGNATURE_FILENAME):
        _assert_owned_regular(stage_dir / name, name)
    for artifact in job["_artifacts"]:
        info = _assert_owned_regular(stage_dir / artifact["name"], artifact["name"])
        if info.st_size != artifact["ciphertext_size_bytes"]:
            raise WorkerError("local_package_invalid", "staged artifact size does not match the journal")
        if artifact["received_bytes"] != artifact["ciphertext_size_bytes"]:
            raise WorkerError("local_package_invalid", "staged artifact offset is incomplete")
    return _verify_local_package(account, job, stage_dir)


def _published_summary(job: dict, probe_or_manifest_type: str, *, downloaded: bool, replayed: bool, reconciled: bool, ack: dict, ack_action: str) -> dict:
    return {
        "backup_id": job["backup_id"],
        "account_id": job["account_id"],
        "site_id": job["site_id"],
        "source_id": job["source_id"],
        "agent_id": job["agent_id"],
        "sequence_number": job["sequence_number"],
        "backup_type": probe_or_manifest_type,
        "status": "VERIFIED",
        "manifest_sha256": job["manifest_sha256"],
        "signature_sha256": job["signature_sha256"],
        "package_bytes": job["package_bytes"],
        "content_bytes": job["content_bytes"],
        "package_reference": job["package_reference"],
        "ack_reference": job["ack_reference"],
        "receipt_id": ack["receipt_id"],
        "verified_at": job["verified_at"],
        "downloaded": downloaded,
        "replayed": replayed,
        "reconciled": reconciled,
        "ack": ack_action,
    }


def _process_package(
    settings: WorkerSettings,
    account: AccountSettings,
    journal: Journal,
    probe: Probe,
    existing: dict | None,
) -> dict:
    backup_id = probe.backup_id
    root = settings.repository.root
    stage_dir = root / ".incomplete" / backup_id
    final_dir = root / "packages" / backup_id
    if existing is not None:
        _assert_probe_matches_job(probe, existing, account)
        existing = _job_artifacts_for_verification(existing, journal)
        if existing["state"] == "VERIFIED":
            _verify_local_package(account, existing, final_dir)
            ack, action = _ensure_ack(settings, account, existing, probe.manifest)
            journal.append_event("package.replayed", backup_id=backup_id, account_id=account.id)
            return _published_summary(existing, existing["backup_type"], downloaded=False, replayed=True, reconciled=False, ack=ack, ack_action=action)
        if stage_dir.exists() or stage_dir.is_symlink():
            _assert_owned_directory(stage_dir, "incomplete package directory")
        if final_dir.exists() or final_dir.is_symlink():
            if stage_dir.exists() or stage_dir.is_symlink():
                raise WorkerError("local_package_conflict", "both final and incomplete package directories exist")
            _verify_local_package(account, existing, final_dir)
            ack, action = _ensure_ack(settings, account, existing, probe.manifest)
            journal.mark_verified(
                backup_id,
                verified_at=ack["verified_at"],
                package_reference=f"packages/{backup_id}",
                ack_reference=_ack_reference(account, backup_id),
            )
            existing["state"] = "VERIFIED"
            existing["verified_at"] = ack["verified_at"]
            existing["package_reference"] = f"packages/{backup_id}"
            existing["ack_reference"] = _ack_reference(account, backup_id)
            journal.append_event("package.reconciled", backup_id=backup_id, account_id=account.id)
            return _published_summary(existing, existing["backup_type"], downloaded=False, replayed=False, reconciled=True, ack=ack, ack_action=action)
        journal.mark_receiving(backup_id)
        _check_quota_and_space(settings, journal, probe, probe.package_bytes)
    else:
        maximum = journal.max_verified_sequence(probe.site_id, probe.source_id, probe.agent_id)
        collision = journal.find_sequence_job(probe.site_id, probe.source_id, probe.agent_id, probe.sequence_number)
        if collision is not None and collision["backup_id"] != backup_id:
            if probe.sequence_number <= maximum:
                raise WorkerError("sequence_replay", "sequence number was already accepted for another package")
            raise WorkerError("sequence_collision", "sequence number is already assigned to another package")
        if probe.sequence_number <= maximum:
            raise WorkerError("sequence_rollback", "new package sequence is not above the verified high-water mark")
        _check_quota_and_space(settings, journal, probe, probe.package_bytes)
        received_at = utc_timestamp()
        job = {
            "backup_id": backup_id,
            "account_id": account.id,
            "site_id": probe.site_id,
            "source_id": probe.source_id,
            "agent_id": probe.agent_id,
            "sequence_number": probe.sequence_number,
            "manifest_sha256": probe.manifest_sha256,
            "signature_sha256": probe.signature_sha256,
            "manifest_size": len(probe.manifest_bytes),
            "signature_size": len(probe.signature_bytes),
            "package_bytes": probe.package_bytes,
            "content_bytes": probe.content_bytes,
            "backup_type": probe.backup_type,
            "state": "RECEIVING",
            "error_code": None,
            "error_message": None,
            "received_at": received_at,
            "verified_at": None,
            "package_reference": None,
            "ack_reference": None,
        }
        artifacts = [
            {
                "name": artifact["name"],
                "ciphertext_size_bytes": artifact["ciphertext_size_bytes"],
                "ciphertext_sha256": artifact["ciphertext_sha256"],
                "plaintext_size_bytes": artifact["plaintext_size_bytes"],
                "received_bytes": 0,
                "state": "RECEIVING",
                "error_code": None,
            }
            for artifact in sorted(probe.manifest["artifacts"], key=lambda item: item["name"])
        ]
        journal.insert_job(job, artifacts)
        existing = journal.get_job(backup_id)
    assert existing is not None
    if stage_dir.exists() or stage_dir.is_symlink():
        _assert_owned_directory(stage_dir, "incomplete package directory")
    else:
        os.mkdir(stage_dir, 0o700)
        os.chmod(stage_dir, 0o700)
    _reconcile_stage(stage_dir, journal, probe, backup_id)
    expected_names = {MANIFEST_FILENAME, SIGNATURE_FILENAME} | {a["name"] for a in probe.manifest["artifacts"]}
    staged = _stage_size(stage_dir, expected_names)
    needed = max(0, probe.package_bytes - staged)
    _check_quota_and_space(settings, journal, probe, needed)
    for artifact in sorted(probe.manifest["artifacts"], key=lambda item: item["name"]):
        try:
            _download_artifact(settings, account, journal, probe, stage_dir, artifact, backup_id)
        except Exception as error:
            summary = error_summary(error)
            if existing["state"] != "VERIFIED":
                journal.mark_failed(backup_id, summary["code"], summary["message"], artifact_name=artifact["name"])
            raise
    if journal.total_package_bytes(exclude_backup_id=backup_id) + probe.package_bytes > settings.repository.max_bytes:
        raise WorkerError("storage_quota_exceeded", "repository byte quota would be exceeded")
    _revalidate_remote(account, probe)
    current = _job_artifacts_for_verification(journal.get_job(backup_id), journal)
    _verify_stage(stage_dir, account, current, journal)
    if final_dir.exists() or final_dir.is_symlink():
        raise WorkerError("package_collision", "final package path appeared before publication")
    try:
        publish(stage_dir, final_dir)
    except OSError as exc:
        raise WorkerError("publish_failed", "atomic package publication failed") from exc
    _assert_owned_directory(final_dir, "published package directory")
    current = _job_artifacts_for_verification(journal.get_job(backup_id), journal)
    _verify_local_package(account, current, final_dir)
    existing_ack = _read_valid_ack(settings, account, probe.manifest, probe.manifest_sha256)
    timestamp = existing_ack["verified_at"] if existing_ack is not None else utc_timestamp()
    ack = build_ack(
        manifest=probe.manifest,
        manifest_sha256=probe.manifest_sha256,
        verified_at=timestamp,
        site_id=account.site_id,
        source_id=account.source_id,
        agent_id=account.agent_id,
    )
    write_ack(root / "acks", account.id, backup_id, ack, settings.ack_private_key)
    journal.mark_verified(
        backup_id,
        verified_at=ack["verified_at"],
        package_reference=f"packages/{backup_id}",
        ack_reference=_ack_reference(account, backup_id),
    )
    verified_job = journal.get_job(backup_id)
    journal.append_event(
        "package.verified",
        backup_id=backup_id,
        account_id=account.id,
        sequence_number=verified_job["sequence_number"],
        package_bytes=verified_job["package_bytes"],
        manifest_sha256=verified_job["manifest_sha256"],
        ack_receipt_id=ack["receipt_id"],
    )
    return _published_summary(
        verified_job,
        verified_job["backup_type"],
        downloaded=True,
        replayed=False,
        reconciled=False,
        ack=ack,
        ack_action="written",
    )


def _record_failure_summary(account: AccountSettings, journal: Journal, backup_id: str, summary: dict) -> dict:
    existing = journal.get_job(backup_id)
    if existing is not None and existing["state"] != "VERIFIED":
        journal.mark_failed(backup_id, summary["code"], summary["message"])
    journal.append_event(
        "package.failed",
        backup_id=backup_id,
        account_id=account.id,
        error_code=summary["code"],
    )
    return {
        "backup_id": backup_id,
        "account_id": account.id,
        "status": "FAILED",
        "error": summary,
    }


def _process_account(settings: WorkerSettings, account: AccountSettings, journal: Journal) -> dict:
    report = {
        "account_id": account.id,
        "identity": {
            "site_id": account.site_id,
            "source_id": account.source_id,
            "agent_id": account.agent_id,
        },
        "status": "OK",
        "verified": [],
        "failed": [],
    }
    try:
        probes, preflight_failures = _retry_preflight(account)
    except Exception as error:  # noqa: BLE001
        summary = error_summary(error)
        journal.append_event("account.failed", account_id=account.id, error_code=summary["code"])
        report["status"] = "FAILED"
        report["error"] = summary
        return report
    for failure in preflight_failures:
        item = _record_failure_summary(account, journal, failure["backup_id"], failure["error"])
        report["failed"].append(item)
    probes.sort(key=lambda item: (item.identity, item.sequence_number, item.backup_id))
    for probe in probes:
        existing = journal.get_job(probe.backup_id)
        try:
            result = _process_package(settings, account, journal, probe, existing)
            report["verified"].append(result)
        except Exception as error:  # noqa: BLE001
            summary = error_summary(error)
            report["failed"].append(_record_failure_summary(account, journal, probe.backup_id, summary))
    if report["failed"]:
        report["status"] = "ATTENTION"
    return report


def _worker_report(settings: WorkerSettings, accounts: list[dict]) -> dict:
    failed = sum(len(account.get("failed", [])) for account in accounts)
    verified = sum(len(account.get("verified", [])) for account in accounts)
    account_failures = sum(1 for account in accounts if account["status"] == "FAILED")
    return {
        "status": "OK" if failed == 0 and account_failures == 0 else "ATTENTION",
        "volume_id": settings.repository.volume_id,
        "accounts": accounts,
        "verified_count": verified,
        "failed_count": failed,
        "account_failure_count": account_failures,
    }


def run_once(settings: WorkerSettings) -> dict:
    root = settings.repository.root
    ensure_volume(root, settings.repository.volume_id)
    with WorkerLock(root):
        _ensure_layout(root)
        with Journal(root, settings.repository.volume_id) as journal:
            journal.append_event("worker.started", volume_id=settings.repository.volume_id, accounts=len(settings.accounts))
            accounts_by_id = {account.id: account for account in settings.accounts}
            reports: list[dict] = []
            if settings.concurrency <= 1 or len(settings.accounts) <= 1:
                for account in settings.accounts:
                    reports.append(_process_account(settings, account, journal))
            else:
                with ThreadPoolExecutor(max_workers=min(settings.concurrency, len(settings.accounts))) as pool:
                    futures = {
                        pool.submit(_process_account, settings, account, journal): account.id
                        for account in settings.accounts
                    }
                    by_id = {}
                    for future in as_completed(futures):
                        account_id = futures[future]
                        account = accounts_by_id[account_id]
                        try:
                            by_id[account_id] = future.result()
                        except BaseException as error:  # noqa: BLE001
                            summary = error_summary(error)
                            journal.append_event("account.failed", account_id=account_id, error_code=summary["code"])
                            by_id[account_id] = {
                                "account_id": account_id,
                                "identity": {
                                    "site_id": account.site_id,
                                    "source_id": account.source_id,
                                    "agent_id": account.agent_id,
                                },
                                "status": "FAILED",
                                "verified": [],
                                "failed": [],
                                "error": summary,
                            }
                    reports = [by_id[account.id] for account in settings.accounts]
            report = _worker_report(settings, reports)
            journal.append_event(
                "worker.finished",
                status=report["status"],
                verified_count=report["verified_count"],
                failed_count=report["failed_count"],
            )
            return report


def verify_local(settings: WorkerSettings) -> dict:
    root = settings.repository.root
    check_volume(root, settings.repository.volume_id)
    journal_path = root / "journal.sqlite"
    if journal_path.is_symlink() or not journal_path.is_file():
        raise WorkerError("repository_missing", "journal.sqlite is missing")
    accounts = {account.id: account for account in settings.accounts}
    with WorkerLock(root), Journal(root, settings.repository.volume_id) as journal:
        failures: list[dict] = []
        verified_jobs: list[dict] = []
        total_jobs = journal.list_jobs()
        by_reference: set[str] = set()
        for job in total_jobs:
            if job["state"] != "VERIFIED":
                continue
            try:
                account = accounts.get(job["account_id"])
                if account is None:
                    raise WorkerError("account_unavailable", "configured trust for the journal account is unavailable")
                complete = _job_artifacts_for_verification(job, journal)
                package_dir = root / "packages" / job["backup_id"]
                _, manifest = _verify_local_package(account, complete, package_dir)
                ack = _read_valid_ack(settings, account, manifest, job["manifest_sha256"])
                if ack is None:
                    raise WorkerError("ack_invalid", "stored acknowledgement is missing or invalid")
                if ack["verified_at"] != job["verified_at"]:
                    raise WorkerError("ack_conflict", "acknowledgement time differs from the journal")
                if job["ack_reference"] != _ack_reference(account, job["backup_id"]):
                    raise WorkerError("ack_conflict", "acknowledgement reference differs from the journal")
                if job["package_reference"] != f"packages/{job['backup_id']}":
                    raise WorkerError("local_package_invalid", "package reference differs from the journal")
                by_reference.add(job["backup_id"])
                verified_jobs.append(
                    {
                        "backup_id": job["backup_id"],
                        "account_id": job["account_id"],
                        "sequence_number": job["sequence_number"],
                        "manifest_sha256": job["manifest_sha256"],
                        "receipt_id": ack["receipt_id"],
                        "package_reference": job["package_reference"],
                    }
                )
            except Exception as error:  # noqa: BLE001
                failures.append({"backup_id": job["backup_id"], "error": error_summary(error)})
        packages_dir = root / "packages"
        if packages_dir.is_dir() and not packages_dir.is_symlink():
            for entry in sorted(packages_dir.iterdir()):
                if entry.name.startswith("."):
                    continue
                if entry.name not in by_reference:
                    failures.append(
                        {
                            "backup_id": entry.name,
                            "error": {"code": "orphan_package", "message": "package directory has no verified journal job"},
                        }
                    )
        total_package_bytes = journal.total_package_bytes()
        if total_package_bytes > settings.repository.max_bytes:
            failures.append(
                {
                    "backup_id": None,
                    "error": {"code": "storage_quota_exceeded", "message": "journal package bytes exceed repository quota"},
                }
            )
        return {
            "status": "OK" if not failures else "FAILED",
            "volume_id": settings.repository.volume_id,
            "verified_jobs": verified_jobs,
            "verified_count": len(verified_jobs),
            "failed_count": len(failures),
            "failed": failures,
            "package_bytes": total_package_bytes,
            "quota_bytes": settings.repository.max_bytes,
            "gaps": journal.sequence_gaps(),
        }


def settings_report(settings: WorkerSettings) -> dict:
    status = read_journal_status(settings.repository.root, settings.repository.volume_id)
    if "volume_error" in status and status.get("volume_error") not in {"volume_unbound", "repository_missing"}:
        raise WorkerError(status["volume_error"], "configured repository volume is invalid")
    return {
        "status": "OK",
        "config": public_settings(settings),
        "repository": {
            "volume_bound": status.get("volume_bound", False),
            "initialized": status.get("initialized", False),
            "volume_id": status.get("volume_id"),
            "jobs_count": len(status.get("jobs", [])),
            "package_bytes": status.get("package_bytes", 0),
            "gaps": status.get("gaps", []),
            "error": status.get("volume_error") or status.get("journal_error"),
        },
    }


def status_report(settings: WorkerSettings) -> dict:
    status = read_journal_status(settings.repository.root, settings.repository.volume_id)
    status["status"] = "OK" if "volume_error" not in status and "journal_error" not in status else "ATTENTION"
    return status


def execute_cli_command(command: str, config_path: Path | str) -> tuple[int, dict]:
    try:
        settings = load_settings(config_path)
        if command == "settings-check":
            result = settings_report(settings)
            return 0, result
        if command == "once":
            result = run_once(settings)
            return (0 if result["status"] == "OK" else 1), result
        if command == "status":
            result = status_report(settings)
            return (0 if result["status"] == "OK" else 1), result
        if command == "verify-local":
            result = verify_local(settings)
            return (0 if result["status"] == "OK" else 1), result
        raise WorkerError("invalid_command", "unsupported command")
    except WorkerError as error:
        return 2, {"status": "ERROR", "error": error_summary(error)}
    except Exception as error:  # noqa: BLE001
        return 2, {"status": "ERROR", "error": error_summary(error)}
