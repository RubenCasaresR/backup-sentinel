"""Signed local acknowledgement for verified NEUBOX packages.

The acknowledgement is evidence of local storage and verification only. It
never authorizes deletion of remote objects.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import uuid
from datetime import UTC, datetime
from pathlib import Path

from nacl.exceptions import BadSignatureError
from nacl.signing import SigningKey, VerifyKey

from sentinel_core.durable import atomic_bytes

from .keys import load_ed25519_private_key
from .protocol import (
    NeuboxError,
    canonical_json_document,
    decode_canonical_json_document,
)

ACK_FORMAT = "backup-sentinel-neubox-ack/1"
ACK_SIGNING_DOMAIN = b"backup-sentinel-neubox-ack/1\n"
ACK_SIGNATURE_BYTES = 64
ACK_MAX_BYTES = 16384
ACK_DISPOSITION = "stored_verified"
_ACK_NAMESPACE = uuid.UUID("6f1c26d2-5b1f-4db1-8e4e-9d98f1c56984")
_TIMESTAMP_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")

ACK_FIELDS = frozenset(
    {
        "format",
        "receipt_id",
        "site_id",
        "source_id",
        "agent_id",
        "backup_id",
        "sequence_number",
        "manifest_sha256",
        "artifact_sha256",
        "verified_at",
        "disposition",
        "cleanup_authorized",
    }
)


class AckError(NeuboxError):
    """Acknowledgement signature, schema, or storage failure."""

    code = "ack_invalid"


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def utc_timestamp(value: datetime | None = None) -> str:
    current = datetime.now(UTC) if value is None else value.astimezone(UTC)
    return current.strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_timestamp(value) -> datetime:
    if not isinstance(value, str) or _TIMESTAMP_RE.fullmatch(value) is None:
        raise AckError("acknowledgement timestamp is not canonical UTC")
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    except ValueError as exc:
        raise AckError("acknowledgement timestamp is invalid") from exc


def artifact_summary_sha256(manifest: dict, manifest_sha256: str) -> str:
    artifacts = []
    for item in sorted(manifest["artifacts"], key=lambda entry: entry["name"]):
        artifacts.append(
            {
                "name": item["name"],
                "ciphertext_sha256": item["ciphertext_sha256"],
                "ciphertext_size_bytes": item["ciphertext_size_bytes"],
            }
        )
    document = canonical_json_document(
        {
            "backup_id": manifest["backup_id"],
            "manifest_sha256": manifest_sha256,
            "artifacts": artifacts,
        }
    )
    return hashlib.sha256(document).hexdigest()


def receipt_id_for(
    *,
    site_id: str,
    source_id: str,
    agent_id: str,
    backup_id: str,
    manifest_sha256: str,
    artifact_sha256: str,
) -> str:
    payload = canonical_json_document(
        {
            "site_id": site_id,
            "source_id": source_id,
            "agent_id": agent_id,
            "backup_id": backup_id,
            "manifest_sha256": manifest_sha256,
            "artifact_sha256": artifact_sha256,
        }
    )
    return str(uuid.uuid5(_ACK_NAMESPACE, payload.decode("utf-8")))


def build_ack(
    *,
    manifest: dict,
    manifest_sha256: str,
    verified_at: str,
    site_id: str | None = None,
    source_id: str | None = None,
    agent_id: str | None = None,
) -> dict:
    parse_timestamp(verified_at)
    artifact_sha256 = artifact_summary_sha256(manifest, manifest_sha256)
    identity = {
        "site_id": manifest["site_id"] if site_id is None else site_id,
        "source_id": manifest["source_id"] if source_id is None else source_id,
        "agent_id": manifest["agent_id"] if agent_id is None else agent_id,
    }
    return {
        "format": ACK_FORMAT,
        "receipt_id": receipt_id_for(
            backup_id=manifest["backup_id"],
            manifest_sha256=manifest_sha256,
            artifact_sha256=artifact_sha256,
            **identity,
        ),
        **identity,
        "backup_id": manifest["backup_id"],
        "sequence_number": manifest["sequence_number"],
        "manifest_sha256": manifest_sha256,
        "artifact_sha256": artifact_sha256,
        "verified_at": verified_at,
        "disposition": ACK_DISPOSITION,
        "cleanup_authorized": False,
    }


def validate_ack_structure(value) -> dict:
    if not isinstance(value, dict) or set(value.keys()) != ACK_FIELDS:
        raise AckError("acknowledgement fields are invalid")
    if value["format"] != ACK_FORMAT:
        raise AckError("acknowledgement format is invalid")
    if not isinstance(value["receipt_id"], str) or not _UUID_RE.fullmatch(value["receipt_id"]):
        raise AckError("acknowledgement receipt_id is invalid")
    for field in ("site_id", "source_id", "agent_id"):
        if not isinstance(value[field], str) or not value[field]:
            raise AckError(f"acknowledgement {field} is invalid")
    if not isinstance(value["backup_id"], str) or not _UUID_RE.fullmatch(value["backup_id"]):
        raise AckError("acknowledgement backup_id is invalid")
    if not _is_int(value["sequence_number"]) or value["sequence_number"] < 1:
        raise AckError("acknowledgement sequence_number is invalid")
    for field in ("manifest_sha256", "artifact_sha256"):
        if not isinstance(value[field], str) or not _SHA256_RE.fullmatch(value[field]):
            raise AckError(f"acknowledgement {field} is invalid")
    parse_timestamp(value["verified_at"])
    if value["disposition"] != ACK_DISPOSITION:
        raise AckError("acknowledgement disposition is invalid")
    if value["cleanup_authorized"] is not False:
        raise AckError("acknowledgement must never authorize remote cleanup")
    expected = receipt_id_for(
        site_id=value["site_id"],
        source_id=value["source_id"],
        agent_id=value["agent_id"],
        backup_id=value["backup_id"],
        manifest_sha256=value["manifest_sha256"],
        artifact_sha256=value["artifact_sha256"],
    )
    if value["receipt_id"] != expected:
        raise AckError("acknowledgement receipt_id is not deterministic")
    return value


def sign_ack_body(payload: dict, signing_key) -> tuple[bytes, bytes]:
    validated = validate_ack_structure(payload)
    body = canonical_json_document(validated)
    seed = (
        load_ed25519_private_key(signing_key)
        if not isinstance(signing_key, (bytes, bytearray)) or len(signing_key) != 32
        else bytes(signing_key)
    )
    try:
        signature = SigningKey(seed).sign(ACK_SIGNING_DOMAIN + body).signature
    except (TypeError, ValueError) as exc:
        raise AckError("acknowledgement signing key is invalid") from exc
    if len(signature) != ACK_SIGNATURE_BYTES:
        raise AckError("acknowledgement signature has an invalid length")
    return body, signature


def verify_ack_bytes(body: bytes, signature: bytes, public_key) -> dict:
    if not isinstance(body, (bytes, bytearray)) or len(body) > ACK_MAX_BYTES:
        raise AckError("acknowledgement body exceeds its size limit")
    if not isinstance(signature, (bytes, bytearray)) or len(signature) != ACK_SIGNATURE_BYTES:
        raise AckError("acknowledgement signature must be 64 bytes")
    key_value = public_key
    if isinstance(key_value, str):
        from .keys import load_ed25519_public_key

        key_value = load_ed25519_public_key(key_value)
    try:
        VerifyKey(bytes(key_value)).verify(ACK_SIGNING_DOMAIN + bytes(body), bytes(signature))
    except (BadSignatureError, TypeError, ValueError) as exc:
        raise AckError("acknowledgement signature is invalid") from exc
    try:
        value = decode_canonical_json_document(bytes(body), max_bytes=ACK_MAX_BYTES)
    except NeuboxError as exc:
        raise AckError("acknowledgement body is not canonical JSON") from exc
    return validate_ack_structure(value)


def ack_paths(directory: Path, account_id: str, backup_id: str) -> tuple[Path, Path]:
    directory = Path(directory)
    stem = f"{account_id}-{backup_id}"
    return directory / f"{stem}.json", directory / f"{stem}.sig"


def read_ack(directory: Path, account_id: str, backup_id: str, public_key) -> dict | None:
    body_path, signature_path = ack_paths(directory, account_id, backup_id)
    for path in (body_path, signature_path):
        try:
            info = os.lstat(path)
        except OSError:
            return None
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
            return None
        if info.st_size > ACK_MAX_BYTES:
            return None
        if os.name == "posix" and (stat.S_IMODE(info.st_mode) != 0o600 or info.st_uid != os.geteuid()):
            return None
    try:
        return verify_ack_bytes(body_path.read_bytes(), signature_path.read_bytes(), public_key)
    except (OSError, AckError):
        return None


def write_ack(directory: Path, account_id: str, backup_id: str, payload: dict, signing_key) -> dict:
    directory = Path(directory)
    if directory.is_symlink():
        raise AckError("acknowledgement directory must not be a symbolic link")
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(directory, 0o700)
    body, signature = sign_ack_body(payload, signing_key)
    body_path, signature_path = ack_paths(directory, account_id, backup_id)
    for path in (body_path, signature_path):
        if path.exists() and (path.is_symlink() or not path.is_file()):
            raise AckError("acknowledgement path is unsafe")
    atomic_bytes(signature_path, signature)
    atomic_bytes(body_path, body)
    os.chmod(signature_path, 0o600)
    os.chmod(body_path, 0o600)
    return json.loads(body.decode("utf-8"))
