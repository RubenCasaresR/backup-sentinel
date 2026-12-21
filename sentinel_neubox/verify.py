"""Offline package, manifest, signature, and artifact verification."""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import stat
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from .decrypt import KeyEnvelopeDecoder, SecretStreamDecryptor, derive_public_key
from .protocol import (
    ARTIFACT_SPECS,
    KEY_ENVELOPE_MESSAGE_BYTES,
    MANIFEST_FILENAME,
    MANIFEST_MAX_BYTES,
    MANIFEST_MAX_DEPTH,
    SIGNATURE_BYTES,
    SIGNATURE_FILENAME,
    CryptoError,
    KeyEnvelopeError,
    ManifestError,
    NeuboxError,
    PackageError,
    ProtocolError,
    SignatureError,
    artifact_aad_bytes,
    decode_canonical_json_document,
    validate_manifest,
    verify_manifest_signature,
)

_UNSAFE_ENTRY_RE = re.compile(r"[\x00-\x1f\x7f/\\]")


def _assert_private_entry(info: os.stat_result, label: str) -> None:
    if stat.S_ISLNK(info.st_mode):
        raise PackageError(f"{label} must not be a symbolic link")
    if os.name == "posix" and (stat.S_IMODE(info.st_mode) != 0o600 or info.st_uid != os.geteuid()):
        raise PackageError(f"{label} must be owned by the current user with mode 0600")


def _assert_private_directory(info: os.stat_result, label: str) -> None:
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
        raise PackageError(f"{label} is not a regular directory")
    if os.name == "posix" and (stat.S_IMODE(info.st_mode) != 0o700 or info.st_uid != os.geteuid()):
        raise PackageError(f"{label} must be owned by the current user with mode 0700")


def _coerce_signing_key(value: Any) -> bytes:
    if isinstance(value, (bytes, bytearray)):
        key = bytes(value)
        if len(key) != 32:
            raise SignatureError("signing public key must be 32 bytes")
        return key
    if isinstance(value, str) and re.fullmatch(r"[0-9a-fA-F]{64}", value):
        return bytes.fromhex(value)
    raise SignatureError("trusted signing key has an unsupported representation")


class ManifestVerifier:
    """Resolve a trusted Ed25519 key, verify the manifest signature, then validate schema."""

    def __init__(
        self,
        signing_keys: Any = None,
        signing_public_key: Any = None,
        *,
        trusted_keys: Any = None,
    ) -> None:
        self.signing_keys = signing_keys if signing_keys is not None else trusted_keys
        self.signing_public_key = signing_public_key

    def _resolve_key(
        self,
        manifest: Any,
        expected_identity: Mapping[str, Any] | tuple[str, str, str] | None,
    ) -> bytes:
        if not isinstance(manifest, dict):
            raise SignatureError("manifest root must be an object")
        signature = manifest.get("signature")
        if not isinstance(signature, dict) or not isinstance(signature.get("key_id"), str):
            raise SignatureError("manifest has no usable signature key identifier")
        key_id = signature["key_id"]
        site_id = manifest.get("site_id")
        source_id = manifest.get("source_id")
        agent_id = manifest.get("agent_id")
        if expected_identity is not None:
            if isinstance(expected_identity, Mapping):
                # Identity binding is enforced again by validate_manifest; here it influences lookup.
                site_id = expected_identity.get("site_id", site_id)
                source_id = expected_identity.get("source_id", source_id)
                agent_id = expected_identity.get("agent_id", agent_id)
            elif isinstance(expected_identity, tuple) and len(expected_identity) == 3:
                site_id, source_id, agent_id = expected_identity

        candidates: list[Any] = []
        store = self.signing_keys
        if callable(store):
            try:
                resolved = store(
                    key_id=key_id,
                    site_id=site_id,
                    source_id=source_id,
                    agent_id=agent_id,
                    manifest=manifest,
                )
            except SignatureError:
                raise
            except Exception as exc:
                raise SignatureError("trusted signing key resolver failed") from exc
            if resolved is not None:
                candidates.append(resolved)
        elif isinstance(store, Mapping):
            tuple_key = (site_id, source_id, agent_id, key_id)
            if tuple_key in store:
                candidates.append(store[tuple_key])
            if key_id in store:
                value = store[key_id]
                if isinstance(value, Mapping):
                    nested = value.get(tuple_key)
                    if nested is not None:
                        candidates.append(nested)
                    nested_identity = value.get((site_id, source_id, agent_id))
                    if nested_identity is not None:
                        candidates.append(nested_identity)
                else:
                    candidates.append(value)
            identity_key = (site_id, source_id, agent_id)
            if identity_key in store:
                value = store[identity_key]
                if isinstance(value, Mapping) and key_id in value:
                    candidates.append(value[key_id])
                else:
                    candidates.append(value)
        elif isinstance(store, (bytes, bytearray, str)):
            candidates.append(store)

        direct = self.signing_public_key
        if callable(direct):
            try:
                resolved = direct(key_id=key_id, manifest=manifest)
            except SignatureError:
                raise
            except Exception as exc:
                raise SignatureError("signing public key resolver failed") from exc
            if resolved is not None:
                candidates.append(resolved)
        elif isinstance(direct, Mapping):
            tuple_key = (site_id, source_id, agent_id, key_id)
            if tuple_key in direct:
                candidates.append(direct[tuple_key])
            if key_id in direct:
                value = direct[key_id]
                if not isinstance(value, Mapping):
                    candidates.append(value)
        elif direct is not None:
            candidates.append(direct)

        if not candidates:
            raise SignatureError("no trusted signing key is configured for this manifest")
        key = _coerce_signing_key(candidates[0])
        for additional in candidates[1:]:
            if _coerce_signing_key(additional) != key:
                raise SignatureError("conflicting trusted signing keys for manifest")
        if expected_identity is not None and isinstance(expected_identity, Mapping):
            for field in ("site_id", "source_id", "agent_id"):
                if field in expected_identity and expected_identity[field] is not None and manifest.get(field) != expected_identity[field]:
                    raise ManifestError(f"manifest identity does not match expected {field}")
        return key

    def verify(
        self,
        manifest_bytes: bytes,
        signature_bytes: bytes,
        *,
        expected_job_id: str | None = None,
        expected_type: str | None = None,
        expected_sequence: int | None = None,
        expected_identity: Mapping[str, Any] | tuple[str, str, str] | None = None,
        now: float | None = None,
    ) -> dict[str, Any]:
        if not isinstance(manifest_bytes, (bytes, bytearray)):
            raise ManifestError("manifest must be bytes")
        if len(manifest_bytes) > MANIFEST_MAX_BYTES:
            raise ManifestError("manifest exceeds the 64 KiB protocol limit")
        if not isinstance(signature_bytes, (bytes, bytearray)) or len(signature_bytes) != SIGNATURE_BYTES:
            raise SignatureError("manifest signature must be 64 bytes")
        try:
            manifest = decode_canonical_json_document(
                bytes(manifest_bytes), max_bytes=MANIFEST_MAX_BYTES, max_depth=MANIFEST_MAX_DEPTH
            )
        except ProtocolError as exc:
            raise ManifestError("manifest is not canonical JSON") from exc
        public_key = self._resolve_key(manifest, expected_identity)
        verify_manifest_signature(bytes(manifest_bytes), bytes(signature_bytes), public_key)
        validated = validate_manifest(
            manifest,
            expected_job_id=expected_job_id,
            expected_type=expected_type,
            expected_sequence=expected_sequence,
            expected_identity=expected_identity,
            now=now,
        )
        return validated

    def verify_manifest(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        return self.verify(*args, **kwargs)


class ArtifactVerifier:
    """Verify one encrypted artifact against its signed manifest entry."""

    def verify_file(
        self,
        path: Path | str,
        artifact: Mapping[str, Any],
        backup_id: str,
        encryption_key_id: str | None = None,
    ) -> dict[str, Any]:
        if not isinstance(artifact, Mapping):
            raise ManifestError("artifact entry must be an object")
        name = artifact.get("name")
        if not isinstance(name, str) or name not in ARTIFACT_SPECS:
            raise ManifestError("artifact name is not allowed")
        if artifact.get("kind") != ARTIFACT_SPECS[name]["kind"]:
            raise ManifestError("artifact kind is invalid")
        if artifact.get("plaintext_format") != ARTIFACT_SPECS[name]["plaintext_format"]:
            raise ManifestError("artifact plaintext_format is invalid")
        artifact_encryption = artifact.get("encryption")
        if not isinstance(artifact_encryption, Mapping):
            raise ManifestError("artifact encryption is invalid")
        artifact_key_id = artifact_encryption.get("encryption_key_id")
        if encryption_key_id is not None and artifact_key_id != encryption_key_id:
            raise ManifestError("artifact encryption_key_id does not match")
        plaintext_size = artifact.get("plaintext_size_bytes")
        expected_cipher_size = artifact.get("ciphertext_size_bytes")
        expected_sha = artifact.get("ciphertext_sha256")
        if not isinstance(plaintext_size, int) or isinstance(plaintext_size, bool):
            raise ManifestError("artifact plaintext_size_bytes is invalid")
        if not isinstance(expected_cipher_size, int) or isinstance(expected_cipher_size, bool):
            raise ManifestError("artifact ciphertext_size_bytes is invalid")
        if not isinstance(expected_sha, str):
            raise ManifestError("artifact ciphertext_sha256 is invalid")
        if artifact_encryption.get("aad_sha256") != hashlib.sha256(
            artifact_aad_bytes(
                backup_id,
                name,
                str(artifact_key_id),
                str(artifact.get("plaintext_format")),
                plaintext_size,
            )
        ).hexdigest():
            raise ManifestError("artifact AAD hash does not match the manifest fields")
        source = Path(path)
        try:
            info = os.lstat(source)
        except OSError as exc:
            raise PackageError("sealed artifact is missing") from exc
        if not stat.S_ISREG(info.st_mode):
            raise PackageError("sealed artifact must be a regular file without symbolic links")
        _assert_private_entry(info, "sealed artifact")
        if info.st_size != expected_cipher_size:
            raise PackageError("ciphertext size does not match the signed manifest")
        digest = hashlib.sha256()
        try:
            with source.open("rb") as handle:
                while True:
                    chunk = handle.read(1048576)
                    if not chunk:
                        break
                    digest.update(chunk)
        except OSError as exc:
            raise PackageError("unable to read sealed artifact") from exc
        if digest.hexdigest() != expected_sha:
            raise PackageError("ciphertext hash does not match the signed manifest")
        try:
            SecretStreamDecryptor.validate_structure_file(source, plaintext_size)
        except ProtocolError as exc:
            raise PackageError("ciphertext framing is invalid") from exc
        return {
            "name": name,
            "kind": artifact.get("kind"),
            "plaintext_format": artifact.get("plaintext_format"),
            "ciphertext_size_bytes": expected_cipher_size,
            "ciphertext_sha256": expected_sha,
            "plaintext_size_bytes": plaintext_size,
            "encryption_key_id": artifact_key_id,
        }

    def verify(
        self,
        path: Path | str,
        artifact: Mapping[str, Any],
        backup_id: str,
        encryption_key_id: str | None = None,
    ) -> dict[str, Any]:
        return self.verify_file(path, artifact, backup_id, encryption_key_id)

    verify_artifact = verify_file


class PackageVerifier:
    """Verify a sealed private NEUBOX package and optionally decrypt it offline."""

    def __init__(
        self,
        signing_keys: Any = None,
        signing_public_key: Any = None,
        *,
        trusted_keys: Any = None,
    ) -> None:
        self.manifest_verifier = ManifestVerifier(
            signing_keys=signing_keys,
            signing_public_key=signing_public_key,
            trusted_keys=trusted_keys,
        )
        self.artifact_verifier = ArtifactVerifier()

    @staticmethod
    def _secure_entries(package_dir: Path) -> list[str]:
        try:
            info = os.lstat(package_dir)
        except OSError as exc:
            raise PackageError("sealed package directory is missing") from exc
        _assert_private_directory(info, "sealed package directory")
        try:
            entries = sorted(os.listdir(package_dir))
        except OSError as exc:
            raise PackageError("unable to list sealed package directory") from exc
        for entry in entries:
            if _UNSAFE_ENTRY_RE.search(entry) or len(entry.encode("utf-8")) > 128:
                raise PackageError("sealed package contains an invalid entry name")
            path = package_dir / entry
            try:
                entry_info = os.lstat(path)
            except OSError as exc:
                raise PackageError("unable to inspect sealed package entry") from exc
            if not stat.S_ISREG(entry_info.st_mode):
                raise PackageError("sealed package entries must be regular files without symbolic links")
            _assert_private_entry(entry_info, "sealed package entry")
        return entries

    @staticmethod
    def _read_regular(path: Path, max_bytes: int, label: str, error_cls: type[NeuboxError]) -> bytes:
        try:
            info = os.lstat(path)
        except OSError as exc:
            raise error_cls(f"{label} is missing") from exc
        if not stat.S_ISREG(info.st_mode):
            raise error_cls(f"{label} must be a regular file without symbolic links")
        try:
            _assert_private_entry(info, label)
        except PackageError as exc:
            raise error_cls(str(exc)) from exc
        if info.st_size > max_bytes:
            raise error_cls(f"{label} exceeds its size limit")
        try:
            with path.open("rb") as handle:
                data = handle.read(max_bytes + 1)
        except OSError as exc:
            raise error_cls(f"unable to read {label}") from exc
        if len(data) > max_bytes:
            raise error_cls(f"{label} exceeds its size limit")
        return data

    def _verify_package(
        self,
        package_dir: Path | str,
        *,
        expected_job_id: str | None,
        expected_type: str | None,
        expected_sequence: int | None,
        expected_identity: Mapping[str, Any] | tuple[str, str, str] | None,
        now: float | None,
    ) -> tuple[dict[str, Any], dict[str, Any], bytes, bytes]:
        package_path = Path(package_dir)
        entries = self._secure_entries(package_path)
        if MANIFEST_FILENAME not in entries or SIGNATURE_FILENAME not in entries:
            raise PackageError("sealed package is missing manifest or signature")
        manifest_bytes = self._read_regular(
            package_path / MANIFEST_FILENAME, MANIFEST_MAX_BYTES, "manifest", ManifestError
        )
        signature_bytes = self._read_regular(
            package_path / SIGNATURE_FILENAME, SIGNATURE_BYTES, "manifest signature", SignatureError
        )
        if len(signature_bytes) != SIGNATURE_BYTES:
            raise SignatureError("manifest signature must be 64 bytes")
        manifest = self.manifest_verifier.verify(
            manifest_bytes,
            signature_bytes,
            expected_job_id=expected_job_id,
            expected_type=expected_type,
            expected_sequence=expected_sequence,
            expected_identity=expected_identity,
            now=now,
        )
        expected_entries = {MANIFEST_FILENAME, SIGNATURE_FILENAME}
        expected_entries.update(artifact["name"] for artifact in manifest["artifacts"])
        if set(entries) != expected_entries or len(entries) != len(expected_entries):
            raise PackageError("sealed package entries do not match the signed manifest")
        artifacts_summary = []
        for artifact in manifest["artifacts"]:
            path = package_path / artifact["name"]
            artifacts_summary.append(
                self.artifact_verifier.verify_file(
                    path,
                    artifact,
                    manifest["backup_id"],
                    manifest["encryption"]["encryption_key_id"],
                )
            )
        summary = {
            "verified": True,
            "package_dir": str(package_path),
            "backup_id": manifest["backup_id"],
            "job_id": expected_job_id if expected_job_id is not None else manifest["backup_id"],
            "job_type": expected_type if expected_type is not None else manifest["backup_type"],
            "sequence_number": manifest["sequence_number"],
            "signing_key_id": manifest["signature"]["key_id"],
            "encryption_key_id": manifest["encryption"]["encryption_key_id"],
            "manifest_file": MANIFEST_FILENAME,
            "manifest_size": len(manifest_bytes),
            "manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(),
            "signature_file": SIGNATURE_FILENAME,
            "signature_size": len(signature_bytes),
            "signature_sha256": hashlib.sha256(signature_bytes).hexdigest(),
            "artifacts": artifacts_summary,
            "encrypted": True,
            "signed": True,
            "publishable": False,
            "decryption_verified": False,
            "decryption_note": "ciphertext decryption requires the offline X25519 recovery private key",
        }
        return summary, manifest, manifest_bytes, signature_bytes

    def verify(
        self,
        package_dir: Path | str,
        *,
        expected_job_id: str | None = None,
        expected_type: str | None = None,
        expected_sequence: int | None = None,
        expected_identity: Mapping[str, Any] | tuple[str, str, str] | None = None,
        now: float | None = None,
    ) -> dict[str, Any]:
        summary, _, _, _ = self._verify_package(
            package_dir,
            expected_job_id=expected_job_id,
            expected_type=expected_type,
            expected_sequence=expected_sequence,
            expected_identity=expected_identity,
            now=now,
        )
        return summary

    verify_package = verify

    def verify_and_decrypt(
        self,
        package_dir: Path | str,
        *,
        recovery_secret_key: bytes,
        recipient_public_key: bytes | None = None,
        output_dir: Path | str | None = None,
        expected_job_id: str | None = None,
        expected_type: str | None = None,
        expected_sequence: int | None = None,
        expected_identity: Mapping[str, Any] | tuple[str, str, str] | None = None,
        now: float | None = None,
    ) -> dict[str, Any]:
        if not isinstance(recovery_secret_key, (bytes, bytearray)) or len(recovery_secret_key) != 32:
            raise KeyEnvelopeError("X25519 recovery secret key must be 32 bytes")
        derived_public_key = derive_public_key(bytes(recovery_secret_key))
        if recipient_public_key is not None:
            if not isinstance(recipient_public_key, (bytes, bytearray)) or len(recipient_public_key) != 32:
                raise KeyEnvelopeError("X25519 recipient public key must be 32 bytes")
            if bytes(recipient_public_key) != derived_public_key:
                raise KeyEnvelopeError("recipient public key does not match recovery secret key")
            public_key = bytes(recipient_public_key)
        else:
            public_key = derived_public_key
        summary, manifest, _, _ = self._verify_package(
            Path(package_dir),
            expected_job_id=expected_job_id,
            expected_type=expected_type,
            expected_sequence=expected_sequence,
            expected_identity=expected_identity,
            now=now,
        )
        target_path = Path(output_dir) if output_dir is not None else None
        target_exists = False
        if target_path is not None:
            if os.path.lexists(target_path):
                try:
                    target_info = os.lstat(target_path)
                except OSError as exc:
                    raise PackageError("plaintext output path cannot be inspected") from exc
                if stat.S_ISLNK(target_info.st_mode) or not stat.S_ISDIR(target_info.st_mode):
                    raise PackageError("plaintext output path must be an empty directory or absent")
                try:
                    if os.listdir(target_path):
                        raise PackageError("plaintext output directory must be empty")
                except OSError as exc:
                    raise PackageError("unable to inspect plaintext output directory") from exc
                if os.name == "posix" and target_info.st_uid != os.geteuid():
                    raise PackageError("plaintext output directory must be owned by the current user")
                if os.name == "posix":
                    os.chmod(target_path, 0o700)
                target_exists = True
            temp_parent = target_path.parent
            if not temp_parent.is_dir():
                raise PackageError("plaintext output parent directory is missing")
        else:
            temp_parent = None
        temp_dir = Path(tempfile.mkdtemp(prefix=".neubox-decrypt-", dir=str(temp_parent) if temp_parent else None))
        os.chmod(temp_dir, 0o700)
        moved: list[Path] = []
        try:
            plaintext_artifacts = []
            for artifact in manifest["artifacts"]:
                name = artifact["name"]
                spec = ARTIFACT_SPECS[name]
                content_key = KeyEnvelopeDecoder.open(
                    artifact["encryption"]["key_envelope"],
                    public_key,
                    bytes(recovery_secret_key),
                    expected_recipient_key_id=manifest["encryption"]["encryption_key_id"],
                )
                if len(content_key) != KEY_ENVELOPE_MESSAGE_BYTES:
                    raise KeyEnvelopeError("key envelope content key has an invalid length")
                aad = artifact_aad_bytes(
                    manifest["backup_id"],
                    name,
                    manifest["encryption"]["encryption_key_id"],
                    spec["plaintext_format"],
                    artifact["plaintext_size_bytes"],
                )
                destination = temp_dir / spec["plaintext_name"]
                result = SecretStreamDecryptor.decrypt_file(
                    Path(summary["package_dir"]) / name,
                    destination,
                    content_key,
                    aad,
                    expected_plaintext_size=artifact["plaintext_size_bytes"],
                    expected_ciphertext_sha256=artifact["ciphertext_sha256"],
                    expected_ciphertext_size=artifact["ciphertext_size_bytes"],
                )
                if result["plaintext_size"] != artifact["plaintext_size_bytes"]:
                    raise CryptoError("decrypted plaintext size does not match the manifest")
                plaintext_artifacts.append(
                    {
                        "name": name,
                        "plaintext_file": spec["plaintext_name"],
                        "plaintext_size_bytes": result["plaintext_size"],
                        "ciphertext_sha256": artifact["ciphertext_sha256"],
                    }
                )
            if target_path is not None:
                if not target_exists:
                    if os.path.lexists(target_path):
                        raise PackageError("plaintext output path appeared during decryption")
                    os.rename(temp_dir, target_path)
                    temp_dir = target_path
                else:
                    for item in sorted(temp_dir.iterdir()):
                        if item.is_symlink() or not item.is_file():
                            raise PackageError("unexpected temporary output entry")
                        destination = target_path / item.name
                        if os.path.lexists(destination):
                            raise PackageError("plaintext output file already exists")
                        os.replace(item, destination)
                        moved.append(destination)
                    shutil.rmtree(temp_dir)
                    temp_dir = target_path
                os.chmod(target_path, 0o700)
        except Exception:
            for moved_file in moved:
                try:
                    moved_file.unlink()
                except OSError:
                    pass
            if temp_dir.exists() and temp_dir != target_path or temp_dir == target_path and target_path is not None and not target_exists:
                shutil.rmtree(temp_dir, ignore_errors=True)
            raise
        finally:
            if output_dir is None:
                shutil.rmtree(temp_dir, ignore_errors=True)
        summary = dict(summary)
        summary["decryption_verified"] = True
        summary["decryption_note"] = "ciphertext decrypted and plaintext verified offline"
        summary["plaintext_artifacts"] = plaintext_artifacts
        summary["output_dir"] = str(target_path) if target_path is not None else None
        summary["restored"] = target_path is not None
        return summary


def verify_package(
    package_dir: Path | str,
    signing_keys: Any = None,
    signing_public_key: Any = None,
    **kwargs: Any,
) -> dict[str, Any]:
    return PackageVerifier(signing_keys=signing_keys, signing_public_key=signing_public_key).verify(
        package_dir, **kwargs
    )
