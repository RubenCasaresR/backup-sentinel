"""Offline protocol primitives for Backup Sentinel NEUBOX packages."""

from __future__ import annotations

import base64
import json
import re
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

from nacl.signing import VerifyKey


class NeuboxError(Exception):
    """Base class for all NEUBOX package errors."""


class ProtocolError(NeuboxError):
    """Malformed package, JSON, framing metadata, or protocol constants."""


class CryptoError(NeuboxError):
    """Cryptographic primitive or authentication failure."""


class SignatureError(NeuboxError):
    """Manifest signature verification failure."""


class ManifestError(NeuboxError):
    """Manifest schema or semantic validation failure."""


class KeyEnvelopeError(NeuboxError):
    """Key envelope encoding or decryption failure."""


class PackageError(NeuboxError):
    """Package layout, file, or output handling failure."""


SCHEMA_VERSION = 1
MANIFEST_FORMAT = "backup-sentinel-neubox-manifest/1"
MANIFEST_DOMAIN = "backup-sentinel-neubox-manifest/1"
MANIFEST_FILENAME = "manifest.json"
SIGNATURE_FILENAME = "manifest.sig"
MANIFEST_MAX_BYTES = 65536
MANIFEST_MAX_DEPTH = 24
MAX_ARTIFACTS = 4
MAX_WARNINGS = 64
MAX_SAFE_INTEGER = 9007199254740991

SECRETSTREAM_SUITE = "sodium-secretstream-xchacha20poly1305/v1"
SECRETSTREAM_CHUNK_BYTES = 1048576
SECRETSTREAM_HEADER_BYTES = 24
SECRETSTREAM_ABYTES = 17
SECRETSTREAM_KEY_BYTES = 32
SECRETSTREAM_MAX_PLAINTEXT_BYTES = 8589934592
SECRETSTREAM_TAG_MESSAGE = 0
SECRETSTREAM_TAG_FINAL = 3

AAD_FORMAT = "backup-sentinel-secretstream-aad/1"
KEY_ENVELOPE_SUITE = "sodium-box-seal-x25519-xsalsa20poly1305/v1"
KEY_ENVELOPE_MESSAGE_BYTES = 32
KEY_ENVELOPE_SEALED_BYTES = 80
SIGNATURE_ALGORITHM = "Ed25519"
SIGNATURE_BYTES = 64

ARTIFACT_SPECS = {
    "files.zip.enc": {
        "kind": "FILES",
        "plaintext_format": "zip",
        "plaintext_name": "files.zip",
    },
    "database.sql.enc": {
        "kind": "DATABASE",
        "plaintext_format": "mariadb-dump-sql",
        "plaintext_name": "database.sql",
    },
}

_IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_-]{0,62}$")
_UUIDV4_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$"
)
_VERSION_RE = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_TIMESTAMP_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$")
_BASE64_RE = re.compile(r"^[A-Za-z0-9+/]+={0,2}$")


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def canonical_json(value: Any, *, max_depth: int = 32) -> bytes:
    """Encode a value using backup-sentinel-canonical-json/1."""
    return _encode_value(value, 0, max_depth).encode("utf-8")


def canonical_json_document(value: Any, *, max_depth: int = 32) -> bytes:
    return canonical_json(value, max_depth=max_depth) + b"\n"


def _encode_value(value: Any, depth: int, max_depth: int) -> str:
    if depth > max_depth:
        raise ProtocolError("JSON nesting depth exceeded")
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        if value < -MAX_SAFE_INTEGER or value > MAX_SAFE_INTEGER:
            raise ProtocolError("integer exceeds the canonical range")
        return str(value)
    if isinstance(value, float):
        raise ProtocolError("floating-point values are not allowed")
    if isinstance(value, str):
        return _encode_string(value)
    if isinstance(value, list):
        return "[" + ",".join(_encode_value(item, depth + 1, max_depth) for item in value) + "]"
    if isinstance(value, dict):
        encoded = []
        for key in sorted(value.keys()):
            if not isinstance(key, str):
                raise ProtocolError("JSON object keys must be strings")
            encoded.append(_encode_string(key) + ":" + _encode_value(value[key], depth + 1, max_depth))
        return "{" + ",".join(encoded) + "}"
    raise ProtocolError(f"unsupported canonical JSON type: {type(value).__name__}")


def _encode_string(value: str) -> str:
    parts = ['"']
    for character in value:
        code_point = ord(character)
        if code_point == 0x22:
            parts.append('\\"')
        elif code_point == 0x5C:
            parts.append("\\\\")
        elif code_point == 0x08:
            parts.append("\\b")
        elif code_point == 0x09:
            parts.append("\\t")
        elif code_point == 0x0A:
            parts.append("\\n")
        elif code_point == 0x0C:
            parts.append("\\f")
        elif code_point == 0x0D:
            parts.append("\\r")
        elif code_point < 0x20 or code_point == 0x7F:
            parts.append(f"\\u{code_point:04x}")
        elif code_point <= 0x7E:
            parts.append(character)
        elif 0xD800 <= code_point <= 0xDFFF:
            raise ProtocolError("lone surrogate is not valid Unicode")
        elif code_point <= 0xFFFF:
            parts.append(f"\\u{code_point:04x}")
        else:
            adjusted = code_point - 0x10000
            high = 0xD800 + (adjusted >> 10)
            low = 0xDC00 + (adjusted & 0x3FF)
            parts.append(f"\\u{high:04x}\\u{low:04x}")
    parts.append('"')
    return "".join(parts)


def _reject_duplicate_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ProtocolError("duplicate JSON object key")
        result[key] = value
    return result


def _parse_int_strict(token: str) -> int:
    if token == "-0":
        raise ProtocolError("negative zero is not canonical")
    value = int(token, 10)
    if value < -MAX_SAFE_INTEGER or value > MAX_SAFE_INTEGER:
        raise ProtocolError("integer exceeds the canonical range")
    return value


def _reject_float(token: str) -> Any:
    raise ProtocolError("floating-point values are not allowed")


def _reject_constant(token: str) -> Any:
    raise ProtocolError("non-finite JSON constants are not allowed")


def decode_json_strict(data: bytes, *, max_bytes: int = MANIFEST_MAX_BYTES) -> Any:
    if not isinstance(data, (bytes, bytearray)):
        raise ProtocolError("JSON input must be bytes")
    raw = bytes(data)
    if len(raw) > max_bytes:
        raise ProtocolError("JSON input exceeds the size limit")
    try:
        text = raw.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise ProtocolError("JSON input is not valid UTF-8") from exc
    if text.startswith("\ufeff"):
        raise ProtocolError("UTF-8 BOM is not allowed")
    try:
        return json.loads(
            text,
            object_pairs_hook=_reject_duplicate_pairs,
            parse_float=_reject_float,
            parse_int=_parse_int_strict,
            parse_constant=_reject_constant,
        )
    except ProtocolError:
        raise
    except (ValueError, TypeError, RecursionError) as exc:
        raise ProtocolError("JSON input is invalid") from exc


def decode_canonical_json_document(
    data: bytes,
    *,
    max_bytes: int = MANIFEST_MAX_BYTES,
    max_depth: int = MANIFEST_MAX_DEPTH,
) -> Any:
    value = decode_json_strict(data, max_bytes=max_bytes)
    canonical = canonical_json_document(value, max_depth=max_depth)
    if canonical != bytes(data):
        raise ProtocolError("JSON document is not in canonical form")
    return value


def manifest_signing_message(manifest_bytes: bytes) -> bytes:
    return MANIFEST_DOMAIN.encode("ascii") + b"\n" + manifest_bytes


def verify_manifest_signature(manifest_bytes: bytes, signature: bytes, public_key: bytes) -> None:
    if not isinstance(manifest_bytes, (bytes, bytearray)) or not isinstance(signature, (bytes, bytearray)):
        raise SignatureError("signature inputs must be bytes")
    if not isinstance(public_key, (bytes, bytearray)) or len(public_key) != 32:
        raise SignatureError("signing public key must be 32 bytes")
    signature_bytes = bytes(signature)
    if len(signature_bytes) != SIGNATURE_BYTES:
        raise SignatureError("manifest signature must be 64 bytes")
    try:
        VerifyKey(bytes(public_key)).verify(
            manifest_signing_message(bytes(manifest_bytes)),
            signature_bytes,
        )
    except Exception as exc:
        raise SignatureError("manifest signature is invalid") from exc


def artifact_aad_bytes(
    backup_id: str,
    artifact_name: str,
    key_id: str,
    plaintext_format: str,
    plaintext_size_bytes: int,
) -> bytes:
    if not _is_int(plaintext_size_bytes):
        raise ProtocolError("plaintext_size_bytes must be an integer")
    return canonical_json_document(
        {
            "schema_version": 1,
            "aad_format": AAD_FORMAT,
            "backup_id": backup_id,
            "artifact_name": artifact_name,
            "key_id": key_id,
            "plaintext_format": plaintext_format,
            "plaintext_size_bytes": plaintext_size_bytes,
        },
        max_depth=16,
    )


def artifact_aad_sha256(
    backup_id: str,
    artifact_name: str,
    key_id: str,
    plaintext_format: str,
    plaintext_size_bytes: int,
) -> str:
    import hashlib

    return hashlib.sha256(
        artifact_aad_bytes(backup_id, artifact_name, key_id, plaintext_format, plaintext_size_bytes)
    ).hexdigest()


def ciphertext_size(plaintext_size: int) -> int:
    if not _is_int(plaintext_size) or plaintext_size < 0 or plaintext_size > SECRETSTREAM_MAX_PLAINTEXT_BYTES:
        raise ProtocolError("plaintext size exceeds the secretstream limit")
    frames = plaintext_size // SECRETSTREAM_CHUNK_BYTES + 1
    return (
        SECRETSTREAM_HEADER_BYTES
        + frames * 4
        + plaintext_size
        + frames * SECRETSTREAM_ABYTES
    )


def decode_key_envelope_base64(encoded: str) -> bytes:
    if not isinstance(encoded, str) or not encoded or len(encoded) > 256:
        raise ProtocolError("sealed key is not canonical base64")
    if _BASE64_RE.fullmatch(encoded) is None:
        raise ProtocolError("sealed key is not canonical base64")
    try:
        decoded = base64.b64decode(encoded.encode("ascii"), validate=True)
    except Exception as exc:
        raise ProtocolError("sealed key is not canonical base64") from exc
    if base64.b64encode(decoded).decode("ascii") != encoded:
        raise ProtocolError("sealed key is not canonical base64")
    if len(decoded) != KEY_ENVELOPE_SEALED_BYTES:
        raise ProtocolError("sealed key has an invalid length")
    return decoded


def _invalid_manifest(message: str) -> None:
    raise ManifestError(message)


def _exact_keys(value: Any, expected: set[str], label: str) -> None:
    if not isinstance(value, dict):
        _invalid_manifest(f"{label} must be an object")
    if set(value.keys()) != expected:
        _invalid_manifest(f"{label} has unexpected or missing fields")


def _parse_timestamp(value: Any, label: str) -> float:
    if not isinstance(value, str) or _TIMESTAMP_RE.fullmatch(value) is None:
        _invalid_manifest(f"{label} is not a strict UTC timestamp")
    try:
        parsed = datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    except ValueError as exc:
        raise ManifestError(f"{label} is not a valid UTC timestamp") from exc
    return parsed.timestamp()


def validate_manifest(
    manifest: Any,
    *,
    expected_job_id: str | None = None,
    expected_type: str | None = None,
    expected_sequence: int | None = None,
    expected_identity: Mapping[str, Any] | tuple[str, str, str] | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    """Validate the closed manifest schema after signature verification."""
    _exact_keys(
        manifest,
        {
            "schema_version", "manifest_format", "agent_version", "backup_id", "site_id",
            "source_id", "agent_id", "sequence_number", "created_at_utc", "completed_at_utc",
            "backup_type", "status", "artifacts", "encryption", "signature", "restore",
            "warnings", "errors", "tools",
        },
        "manifest",
    )
    if not _is_int(manifest["schema_version"]) or manifest["schema_version"] != SCHEMA_VERSION:
        _invalid_manifest("manifest schema_version is invalid")
    if manifest["manifest_format"] != MANIFEST_FORMAT:
        _invalid_manifest("manifest_format is invalid")
    if not isinstance(manifest["agent_version"], str) or _VERSION_RE.fullmatch(manifest["agent_version"]) is None:
        _invalid_manifest("agent_version is invalid")
    backup_id = manifest["backup_id"]
    if not isinstance(backup_id, str) or _UUIDV4_RE.fullmatch(backup_id) is None:
        _invalid_manifest("backup_id is not a canonical UUIDv4")
    if expected_job_id is not None and backup_id != expected_job_id:
        _invalid_manifest("backup_id does not match the expected job")
    for field in ("site_id", "source_id", "agent_id"):
        value = manifest[field]
        if not isinstance(value, str) or _IDENTIFIER_RE.fullmatch(value) is None:
            _invalid_manifest(f"{field} is invalid")
    identity: dict[str, Any] = {}
    if expected_identity is not None:
        if isinstance(expected_identity, Mapping):
            identity = dict(expected_identity)
        elif isinstance(expected_identity, tuple) and len(expected_identity) == 3:
            identity = {
                "site_id": expected_identity[0],
                "source_id": expected_identity[1],
                "agent_id": expected_identity[2],
            }
        else:
            _invalid_manifest("expected_identity must be a mapping or three-item tuple")
        for field in ("site_id", "source_id", "agent_id", "signing_key_id", "encryption_key_id"):
            if field in identity and identity[field] is not None:
                if field == "signing_key_id":
                    actual = manifest["signature"].get("key_id") if isinstance(manifest.get("signature"), dict) else None
                elif field == "encryption_key_id":
                    actual = manifest["encryption"].get("encryption_key_id") if isinstance(manifest.get("encryption"), dict) else None
                else:
                    actual = manifest[field]
                if actual != identity[field]:
                    _invalid_manifest(f"manifest identity does not match expected {field}")
    sequence = manifest["sequence_number"]
    if not _is_int(sequence) or sequence < 1 or sequence > MAX_SAFE_INTEGER:
        _invalid_manifest("sequence_number is invalid")
    if expected_sequence is not None and sequence != expected_sequence:
        _invalid_manifest("sequence_number does not match the expected value")
    created_ts = _parse_timestamp(manifest["created_at_utc"], "created_at_utc")
    completed_ts = _parse_timestamp(manifest["completed_at_utc"], "completed_at_utc")
    if completed_ts < created_ts:
        _invalid_manifest("completed_at_utc must not precede created_at_utc")
    current = float(datetime.now(UTC).timestamp() if now is None else now)
    if created_ts > current + 120 or completed_ts > current + 120:
        _invalid_manifest("manifest timestamp is too far in the future")
    backup_type = manifest["backup_type"]
    if backup_type not in ("FILES", "DATABASE", "FULL"):
        _invalid_manifest("backup_type is invalid")
    if expected_type is not None and backup_type != expected_type:
        _invalid_manifest("backup_type does not match the expected job type")
    if manifest["status"] != "complete":
        _invalid_manifest("manifest status must be complete")

    encryption = manifest["encryption"]
    _exact_keys(encryption, {"artifact_suite", "encryption_key_id", "key_envelope_suite"}, "encryption")
    if not isinstance(encryption["encryption_key_id"], str) or _IDENTIFIER_RE.fullmatch(encryption["encryption_key_id"]) is None:
        _invalid_manifest("encryption_key_id is invalid")
    if encryption["artifact_suite"] != SECRETSTREAM_SUITE:
        _invalid_manifest("artifact_suite is invalid")
    if encryption["key_envelope_suite"] != KEY_ENVELOPE_SUITE:
        _invalid_manifest("key_envelope_suite is invalid")
    encryption_key_id = encryption["encryption_key_id"]

    artifacts = manifest["artifacts"]
    if not isinstance(artifacts, list) or not 1 <= len(artifacts) <= MAX_ARTIFACTS:
        _invalid_manifest("artifacts must be a non-empty bounded list")
    required_names = {
        "FILES": {"files.zip.enc"},
        "DATABASE": {"database.sql.enc"},
        "FULL": {"files.zip.enc", "database.sql.enc"},
    }[backup_type]
    seen_names: set[str] = set()
    for artifact in artifacts:
        _exact_keys(
            artifact,
            {
                "name", "kind", "plaintext_format", "ciphertext_size_bytes",
                "ciphertext_sha256", "plaintext_size_bytes", "encryption",
            },
            "artifact",
        )
        name = artifact["name"]
        if not isinstance(name, str) or name not in ARTIFACT_SPECS or name in seen_names:
            _invalid_manifest("artifact name is not allowed or is duplicated")
        seen_names.add(name)
        spec = ARTIFACT_SPECS[name]
        if artifact["kind"] != spec["kind"] or artifact["plaintext_format"] != spec["plaintext_format"]:
            _invalid_manifest("artifact kind or plaintext_format is invalid")
        plain_size = artifact["plaintext_size_bytes"]
        cipher_size = artifact["ciphertext_size_bytes"]
        if not _is_int(plain_size) or plain_size < 0 or plain_size > SECRETSTREAM_MAX_PLAINTEXT_BYTES:
            _invalid_manifest("artifact plaintext size is invalid")
        if not _is_int(cipher_size) or cipher_size != ciphertext_size(plain_size):
            _invalid_manifest("artifact ciphertext size does not match the framing formula")
        if not isinstance(artifact["ciphertext_sha256"], str) or _SHA256_RE.fullmatch(artifact["ciphertext_sha256"]) is None:
            _invalid_manifest("artifact ciphertext hash is invalid")
        artifact_encryption = artifact["encryption"]
        _exact_keys(
            artifact_encryption,
            {
                "format", "encryption_key_id", "chunk_size_bytes", "header_bytes",
                "aad_format", "aad_sha256", "key_envelope",
            },
            "artifact encryption",
        )
        if artifact_encryption["format"] != SECRETSTREAM_SUITE:
            _invalid_manifest("artifact encryption format is invalid")
        if artifact_encryption["encryption_key_id"] != encryption_key_id:
            _invalid_manifest("artifact encryption_key_id does not match")
        if not _is_int(artifact_encryption["chunk_size_bytes"]) or artifact_encryption["chunk_size_bytes"] != SECRETSTREAM_CHUNK_BYTES:
            _invalid_manifest("artifact chunk_size_bytes is invalid")
        if not _is_int(artifact_encryption["header_bytes"]) or artifact_encryption["header_bytes"] != SECRETSTREAM_HEADER_BYTES:
            _invalid_manifest("artifact header_bytes is invalid")
        if artifact_encryption["aad_format"] != AAD_FORMAT:
            _invalid_manifest("artifact aad_format is invalid")
        expected_aad = artifact_aad_sha256(
            backup_id,
            name,
            encryption_key_id,
            spec["plaintext_format"],
            plain_size,
        )
        if not isinstance(artifact_encryption["aad_sha256"], str) or not _SHA256_RE.fullmatch(artifact_encryption["aad_sha256"]):
            _invalid_manifest("artifact aad_sha256 is invalid")
        if artifact_encryption["aad_sha256"] != expected_aad:
            _invalid_manifest("artifact aad_sha256 does not match the manifest fields")
        envelope = artifact_encryption["key_envelope"]
        _exact_keys(envelope, {"format", "recipient_key_id", "sealed_key_base64"}, "key envelope")
        if envelope["format"] != KEY_ENVELOPE_SUITE:
            _invalid_manifest("key envelope format is invalid")
        if envelope["recipient_key_id"] != encryption_key_id:
            _invalid_manifest("key envelope recipient_key_id does not match")
        try:
            decode_key_envelope_base64(envelope["sealed_key_base64"])
        except ProtocolError as exc:
            raise ManifestError("key envelope encoding is invalid") from exc
    if seen_names != required_names:
        _invalid_manifest("manifest artifacts do not match the backup type")

    signature = manifest["signature"]
    _exact_keys(signature, {"algorithm", "key_id", "signed_object", "signature_domain"}, "signature")
    if signature["algorithm"] != SIGNATURE_ALGORITHM:
        _invalid_manifest("signature algorithm is invalid")
    if not isinstance(signature["key_id"], str) or _IDENTIFIER_RE.fullmatch(signature["key_id"]) is None:
        _invalid_manifest("signature key_id is invalid")
    if signature["signed_object"] != MANIFEST_FILENAME:
        _invalid_manifest("signature signed_object is invalid")
    if signature["signature_domain"] != MANIFEST_DOMAIN:
        _invalid_manifest("signature_domain is invalid")

    restore = manifest["restore"]
    _exact_keys(restore, {"scope", "requires_isolated_target", "files_consistency", "database_consistency"}, "restore")
    if restore["scope"] != "site":
        _invalid_manifest("restore scope is invalid")
    if restore["requires_isolated_target"] is not True:
        _invalid_manifest("requires_isolated_target must be true")
    if restore["files_consistency"] != "live-filesystem-best-effort":
        _invalid_manifest("files_consistency is invalid")
    if restore["database_consistency"] != "single-transaction-innodb-when-supported":
        _invalid_manifest("database_consistency is invalid")

    warnings = manifest["warnings"]
    if not isinstance(warnings, list) or len(warnings) > MAX_WARNINGS:
        _invalid_manifest("warnings must be a bounded list")
    for warning in warnings:
        if not isinstance(warning, str) or warning == "" or len(warning.encode("utf-8")) > 512:
            _invalid_manifest("warning entry is invalid")
        if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in warning):
            _invalid_manifest("warning entry contains control characters")
    errors = manifest["errors"]
    if errors != []:
        _invalid_manifest("errors must be empty for a complete manifest")

    tools = manifest["tools"]
    _exact_keys(tools, {"php", "ziparchive", "mariadb_dump"}, "tools")
    if not isinstance(tools["php"], str) or _VERSION_RE.fullmatch(tools["php"]) is None:
        _invalid_manifest("tools.php is invalid")
    if tools["ziparchive"] not in ("available", "unavailable", "not_used"):
        _invalid_manifest("tools.ziparchive is invalid")
    if tools["mariadb_dump"] not in ("configured", "not_used", "unavailable"):
        _invalid_manifest("tools.mariadb_dump is invalid")

    return manifest
