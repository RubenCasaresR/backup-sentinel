"""Strict receiver configuration and credential-file validation."""

from __future__ import annotations

import json
import os
import re
import ssl
import stat
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from .errors import WorkerError
from .keys import load_ed25519_private_key, load_ed25519_public_file

_CONFIG_MAX_BYTES = 1024 * 1024
_IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_-]{0,62}$")
_HOST_RE = re.compile(r"^[^\s\x00-\x1f\x7f/\\]{1,253}$")
_USERNAME_RE = re.compile(r"^[^\s\x00-\x1f\x7f]{1,128}$")
_TOP_LEVEL_KEYS = {"format", "repository", "accounts", "concurrency", "ack_private_key"}
_REPOSITORY_KEYS = {"root", "max_bytes", "reserve_bytes", "volume_id"}
_ACCOUNT_KEYS = {
    "id",
    "site_id",
    "source_id",
    "agent_id",
    "host",
    "port",
    "username",
    "password_file",
    "ca_file",
    "remote_root",
    "signing_keys",
    "max_package_bytes",
    "max_artifact_bytes",
    "block_bytes",
    "attempts",
    "timeout",
    "max_age_seconds",
}


@dataclass(frozen=True)
class RepositorySettings:
    root: Path
    max_bytes: int
    reserve_bytes: int
    volume_id: str


@dataclass(frozen=True)
class AccountSettings:
    id: str
    site_id: str
    source_id: str
    agent_id: str
    host: str
    port: int
    username: str
    password_file: Path
    ca_file: Path
    remote_root: str
    signing_keys: dict[str, bytes]
    max_package_bytes: int
    max_artifact_bytes: int
    block_bytes: int
    attempts: int
    timeout: int
    max_age_seconds: int
    password: str = field(repr=False, compare=False)

    @property
    def identity(self) -> tuple[str, str, str]:
        return (self.site_id, self.source_id, self.agent_id)


@dataclass(frozen=True)
class WorkerSettings:
    config_path: Path
    repository: RepositorySettings
    accounts: tuple[AccountSettings, ...]
    concurrency: int
    ack_private_key: bytes = field(repr=False)
    ack_private_key_path: Path


def _reject_duplicate_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _reject_float(_token):
    raise ValueError("floating-point values are not allowed")


def _reject_constant(_token):
    raise ValueError("non-finite JSON constants are not allowed")


def _strict_object(value, expected: set[str], label: str) -> dict:
    if not isinstance(value, dict):
        raise WorkerError("invalid_settings", f"{label} must be an object")
    actual = set(value.keys())
    missing = sorted(expected - actual)
    extra = sorted(actual - expected)
    if missing or extra:
        raise WorkerError(
            "invalid_settings",
            f"{label} has missing or unknown fields",
            {"missing": missing, "unknown": extra},
        )
    return value


def _require_int(value, label: str, minimum: int, maximum: int) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or not minimum <= value <= maximum:
        raise WorkerError("invalid_settings", f"{label} must be an integer between {minimum} and {maximum}")
    return value


def _require_string(value, label: str, *, minimum: int = 0, maximum: int = 4096) -> str:
    if not isinstance(value, str) or not minimum <= len(value) <= maximum:
        raise WorkerError("invalid_settings", f"{label} has an invalid length or type")
    if "\x00" in value:
        raise WorkerError("invalid_settings", f"{label} contains a NUL byte")
    return value


def _identifier(value, label: str) -> str:
    if not isinstance(value, str) or _IDENTIFIER_RE.fullmatch(value) is None:
        raise WorkerError("invalid_settings", f"{label} must be a safe identifier")
    return value


def _resolve_path(base: Path, value, label: str) -> Path:
    text = _require_string(value, label, minimum=1, maximum=4096)
    if "\r" in text or "\n" in text:
        raise WorkerError("invalid_settings", f"{label} contains control characters")
    candidate = Path(text)
    if not candidate.is_absolute():
        candidate = base / candidate
    try:
        info = os.lstat(candidate)
    except OSError as exc:
        raise WorkerError("invalid_settings", f"{label} is missing") from exc
    if stat.S_ISLNK(info.st_mode):
        raise WorkerError("invalid_settings", f"{label} cannot be a symbolic link")
    return candidate


def _private_file(path: Path, label: str, *, max_bytes: int = 65536) -> bytes:
    try:
        info = os.lstat(path)
    except OSError as exc:
        raise WorkerError("invalid_settings", f"{label} is missing") from exc
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
        raise WorkerError("invalid_settings", f"{label} must be a regular file")
    if info.st_size < 0 or info.st_size > max_bytes:
        raise WorkerError("invalid_settings", f"{label} exceeds its size limit")
    if os.name == "posix":
        if info.st_uid != os.geteuid():
            raise WorkerError("invalid_settings", f"{label} must be owned by the current user")
        if stat.S_IMODE(info.st_mode) != 0o600:
            raise WorkerError("invalid_settings", f"{label} must have mode 0600")
    try:
        return path.read_bytes()
    except OSError as exc:
        raise WorkerError("invalid_settings", f"{label} is not readable") from exc


def _public_file(path: Path, label: str, *, max_bytes: int = 1048576) -> bytes:
    try:
        info = os.lstat(path)
    except OSError as exc:
        raise WorkerError("invalid_settings", f"{label} is missing") from exc
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
        raise WorkerError("invalid_settings", f"{label} must be a regular file")
    if info.st_size < 0 or info.st_size > max_bytes:
        raise WorkerError("invalid_settings", f"{label} exceeds its size limit")
    if os.name == "posix":
        if info.st_uid != os.geteuid():
            raise WorkerError("invalid_settings", f"{label} must be owned by the current user")
        if stat.S_IMODE(info.st_mode) & 0o022:
            raise WorkerError("invalid_settings", f"{label} must not be group or world writable")
    try:
        return path.read_bytes()
    except OSError as exc:
        raise WorkerError("invalid_settings", f"{label} is not readable") from exc


def _load_password(path: Path) -> str:
    raw = _private_file(path, "password_file", max_bytes=4096)
    try:
        value = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise WorkerError("invalid_settings", "password_file must be UTF-8") from exc
    value = value.rstrip("\r\n")
    if not 1 <= len(value) <= 1024:
        raise WorkerError("invalid_settings", "password_file must contain a bounded non-empty password")
    if any(character in value for character in ("\x00", "\r", "\n")):
        raise WorkerError("invalid_settings", "password_file contains unsafe control characters")
    return value


def _remote_root(value) -> str:
    text = _require_string(value, "accounts.remote_root", minimum=1, maximum=1024)
    if not text.startswith("/") or "\\" in text or any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in text):
        raise WorkerError("invalid_settings", "remote_root must be an absolute safe POSIX path")
    try:
        normalized = str(PurePosixPath(text))
    except ValueError as exc:
        raise WorkerError("invalid_settings", "remote_root is invalid") from exc
    if normalized != text:
        raise WorkerError("invalid_settings", "remote_root must be canonical")
    if any(part in (".", "..") for part in PurePosixPath(text).parts):
        raise WorkerError("invalid_settings", "remote_root contains traversal components")
    return text


def _load_account(base: Path, raw, index: int) -> AccountSettings:
    data = _strict_object(raw, _ACCOUNT_KEYS, f"accounts[{index}]")
    account_id = _identifier(data["id"], f"accounts[{index}].id")
    label = f"account {account_id}"
    site_id = _identifier(data["site_id"], f"{label}.site_id")
    source_id = _identifier(data["source_id"], f"{label}.source_id")
    agent_id = _identifier(data["agent_id"], f"{label}.agent_id")
    host = _require_string(data["host"], f"{label}.host", minimum=1, maximum=253)
    if _HOST_RE.fullmatch(host) is None:
        raise WorkerError("invalid_settings", f"{label}.host is invalid")
    port = _require_int(data["port"], f"{label}.port", 1, 65535)
    username = _require_string(data["username"], f"{label}.username", minimum=1, maximum=128)
    if _USERNAME_RE.fullmatch(username) is None:
        raise WorkerError("invalid_settings", f"{label}.username is invalid")
    password_file = _resolve_path(base, data["password_file"], f"{label}.password_file")
    password = _load_password(password_file)
    ca_file = _resolve_path(base, data["ca_file"], f"{label}.ca_file")
    ca_bytes = _public_file(ca_file, f"{label}.ca_file")
    if not ca_bytes:
        raise WorkerError("invalid_settings", f"{label}.ca_file is empty")
    try:
        context = ssl.create_default_context(ssl.Purpose.SERVER_AUTH, cafile=str(ca_file))
        context.verify_flags |= ssl.VERIFY_X509_STRICT
    except (ssl.SSLError, OSError) as exc:
        raise WorkerError("invalid_settings", f"{label}.ca_file is not a valid CA bundle") from exc
    remote_root = _remote_root(data["remote_root"])
    raw_keys = data["signing_keys"]
    if not isinstance(raw_keys, dict) or not 1 <= len(raw_keys) <= 16:
        raise WorkerError("invalid_settings", f"{label}.signing_keys must map 1 to 16 key ids to public-key files")
    signing_keys: dict[str, bytes] = {}
    for key_id, raw_path in raw_keys.items():
        key_id = _identifier(key_id, f"{label} signing key id")
        path = _resolve_path(base, raw_path, f"{label}.signing_keys.{key_id}")
        try:
            signing_keys[key_id] = load_ed25519_public_file(path)
        except Exception as exc:
            raise WorkerError("invalid_settings", f"{label}.signing_keys.{key_id} is not a valid Ed25519 key") from exc
    max_package_bytes = _require_int(data["max_package_bytes"], f"{label}.max_package_bytes", 1, 1 << 40)
    max_artifact_bytes = _require_int(data["max_artifact_bytes"], f"{label}.max_artifact_bytes", 1, max_package_bytes)
    block_bytes = _require_int(data["block_bytes"], f"{label}.block_bytes", 1024, 4 * 1024 * 1024)
    attempts = _require_int(data["attempts"], f"{label}.attempts", 1, 20)
    timeout = _require_int(data["timeout"], f"{label}.timeout", 1, 600)
    max_age_seconds = _require_int(data["max_age_seconds"], f"{label}.max_age_seconds", 1, 10 * 365 * 24 * 3600)
    return AccountSettings(
        id=account_id,
        site_id=site_id,
        source_id=source_id,
        agent_id=agent_id,
        host=host,
        port=port,
        username=username,
        password_file=password_file,
        ca_file=ca_file,
        remote_root=remote_root,
        signing_keys=signing_keys,
        max_package_bytes=max_package_bytes,
        max_artifact_bytes=max_artifact_bytes,
        block_bytes=block_bytes,
        attempts=attempts,
        timeout=timeout,
        max_age_seconds=max_age_seconds,
        password=password,
    )


def load_settings(path: Path | str) -> WorkerSettings:
    config_path = Path(path)
    if not config_path.is_absolute():
        config_path = Path.cwd() / config_path
    raw = _private_file(config_path, "config", max_bytes=_CONFIG_MAX_BYTES)
    try:
        value = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_reject_duplicate_pairs,
            parse_float=_reject_float,
            parse_constant=_reject_constant,
        )
    except (UnicodeDecodeError, ValueError) as exc:
        raise WorkerError("invalid_settings", "config must be strict UTF-8 JSON") from exc
    data = _strict_object(value, _TOP_LEVEL_KEYS, "config")
    if data["format"] != 1 or isinstance(data["format"], bool):
        raise WorkerError("invalid_settings", "config format must be 1")
    repo = _strict_object(data["repository"], _REPOSITORY_KEYS, "repository")
    root_text = _require_string(repo["root"], "repository.root", minimum=1, maximum=4096)
    root = Path(root_text)
    if not root.is_absolute():
        raise WorkerError("invalid_settings", "repository.root must be absolute")
    if root.is_symlink():
        raise WorkerError("invalid_settings", "repository.root cannot be a symbolic link")
    max_bytes = _require_int(repo["max_bytes"], "repository.max_bytes", 1, 1 << 50)
    reserve_bytes = _require_int(repo["reserve_bytes"], "repository.reserve_bytes", 0, max_bytes)
    volume_id = _identifier(repo["volume_id"], "repository.volume_id")
    concurrency = _require_int(data["concurrency"], "concurrency", 1, 4)
    ack_private_key_path = _resolve_path(config_path.parent, data["ack_private_key"], "ack_private_key")
    try:
        ack_private_key = load_ed25519_private_key(ack_private_key_path)
    except Exception as exc:
        raise WorkerError("invalid_settings", "ack_private_key is not a valid private Ed25519 key") from exc
    raw_accounts = data["accounts"]
    if not isinstance(raw_accounts, list) or not 1 <= len(raw_accounts) <= 32:
        raise WorkerError("invalid_settings", "accounts must be a non-empty bounded list")
    accounts = tuple(_load_account(config_path.parent, item, index) for index, item in enumerate(raw_accounts))
    if len({account.id for account in accounts}) != len(accounts):
        raise WorkerError("invalid_settings", "account id values must be unique")
    if len({account.identity for account in accounts}) != len(accounts):
        raise WorkerError("invalid_settings", "account identity tuples must be unique")
    return WorkerSettings(
        config_path=config_path,
        repository=RepositorySettings(
            root=root,
            max_bytes=max_bytes,
            reserve_bytes=reserve_bytes,
            volume_id=volume_id,
        ),
        accounts=accounts,
        concurrency=concurrency,
        ack_private_key=ack_private_key,
        ack_private_key_path=ack_private_key_path,
    )


def public_settings(settings: WorkerSettings) -> dict:
    return {
        "config": str(settings.config_path),
        "repository": {
            "root": str(settings.repository.root),
            "max_bytes": settings.repository.max_bytes,
            "reserve_bytes": settings.repository.reserve_bytes,
            "volume_id": settings.repository.volume_id,
        },
        "concurrency": settings.concurrency,
        "ack_private_key": str(settings.ack_private_key_path),
        "accounts": [
            {
                "id": account.id,
                "identity": {
                    "site_id": account.site_id,
                    "source_id": account.source_id,
                    "agent_id": account.agent_id,
                },
                "host": account.host,
                "port": account.port,
                "username": account.username,
                "remote_root": account.remote_root,
                "signing_key_ids": sorted(account.signing_keys),
                "max_package_bytes": account.max_package_bytes,
                "max_artifact_bytes": account.max_artifact_bytes,
                "block_bytes": account.block_bytes,
                "attempts": account.attempts,
                "timeout": account.timeout,
                "max_age_seconds": account.max_age_seconds,
            }
            for account in settings.accounts
        ],
    }
