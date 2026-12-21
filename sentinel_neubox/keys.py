"""Strict Ed25519 key loading for NEUBOX acknowledgements and trust stores."""

from __future__ import annotations

import os
import re
import stat
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

from .protocol import SignatureError

_PRIVATE_MAX_BYTES = 65536
_PUBLIC_MAX_BYTES = 16384
_HEX_64 = re.compile(r"^[0-9a-fA-F]{64}$")


def _read_bounded(path: Path, *, max_bytes: int, private: bool) -> bytes:
    path = Path(path)
    try:
        info = os.lstat(path)
    except OSError as exc:
        raise SignatureError(f"key file is missing: {path.name}") from exc
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
        raise SignatureError(f"key file must be a regular file: {path.name}")
    if info.st_size < 0 or info.st_size > max_bytes:
        raise SignatureError(f"key file exceeds its size limit: {path.name}")
    if os.name == "posix":
        mode = stat.S_IMODE(info.st_mode)
        if info.st_uid != os.geteuid():
            raise SignatureError(f"key file must be owned by the current user: {path.name}")
        if private and mode != 0o600:
            raise SignatureError(f"private key file must have mode 0600: {path.name}")
        if not private and mode & 0o022:
            raise SignatureError(f"public key file must not be group or world writable: {path.name}")
    try:
        return path.read_bytes()
    except OSError as exc:
        raise SignatureError(f"unable to read key file: {path.name}") from exc


def load_ed25519_private_key(value_or_path) -> bytes:
    """Return the 32-byte Ed25519 seed from raw, hex, or PEM private key material."""
    if isinstance(value_or_path, (str, os.PathLike)):
        data = _read_bounded(Path(value_or_path), max_bytes=_PRIVATE_MAX_BYTES, private=True)
    elif isinstance(value_or_path, (bytes, bytearray)):
        data = bytes(value_or_path)
    else:
        raise SignatureError("private key representation is unsupported")
    if len(data) == 32:
        return data
    if len(data) == _PRIVATE_MAX_BYTES + 1:
        raise SignatureError("private key exceeds its size limit")
    try:
        text = data.decode("ascii")
    except UnicodeDecodeError as exc:
        raise SignatureError("private key encoding is unsupported") from exc
    if _HEX_64.fullmatch(text.strip()):
        return bytes.fromhex(text.strip())
    if "-----BEGIN" not in text:
        raise SignatureError("private key must be 32 raw bytes, 64 hex characters, or PEM")
    try:
        key = serialization.load_pem_private_key(data, password=None)
    except (TypeError, ValueError) as exc:
        raise SignatureError("private key PEM is invalid or encrypted") from exc
    if not isinstance(key, Ed25519PrivateKey):
        raise SignatureError("private key must be Ed25519")
    return key.private_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PrivateFormat.Raw,
        encryption_algorithm=serialization.NoEncryption(),
    )


def load_ed25519_public_key(value_or_path) -> bytes:
    """Return the 32-byte Ed25519 public key from raw, hex, or PEM material."""
    if isinstance(value_or_path, (bytes, bytearray)):
        data = bytes(value_or_path)
        if len(data) == 32:
            return data
        source_name = "inline public key"
    elif isinstance(value_or_path, str):
        text = value_or_path.strip()
        if _HEX_64.fullmatch(text):
            return bytes.fromhex(text)
        if text.startswith("ssh-ed25519 "):
            try:
                key = serialization.load_ssh_public_key(text.encode("ascii"))
            except (ValueError, UnicodeEncodeError) as exc:
                raise SignatureError("public key OpenSSH encoding is invalid") from exc
            if not isinstance(key, Ed25519PublicKey):
                raise SignatureError("public key must be Ed25519")
            return key.public_bytes(
                encoding=serialization.Encoding.Raw,
                format=serialization.PublicFormat.Raw,
            )
        data = text.encode("utf-8")
        source_name = "inline public key"
    else:
        raise SignatureError("public key representation is unsupported")
    if len(data) == 32:
        return data
    try:
        key = serialization.load_pem_public_key(data)
    except (TypeError, ValueError) as exc:
        raise SignatureError(f"{source_name} is not a valid Ed25519 public key") from exc
    if not isinstance(key, Ed25519PublicKey):
        raise SignatureError("public key must be Ed25519")
    return key.public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )


def load_ed25519_public_file(path) -> bytes:
    data = _read_bounded(Path(path), max_bytes=_PUBLIC_MAX_BYTES, private=False)
    return load_ed25519_public_key(data)
