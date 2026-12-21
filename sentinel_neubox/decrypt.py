"""Offline X25519 key-envelope and secretstream decryption for NEUBOX packages."""

from __future__ import annotations

import hashlib
import io
import os
import stat
import struct
from collections.abc import Mapping
from pathlib import Path
from typing import Any, BinaryIO

from nacl import bindings

from .protocol import (
    KEY_ENVELOPE_MESSAGE_BYTES,
    KEY_ENVELOPE_SEALED_BYTES,
    KEY_ENVELOPE_SUITE,
    SECRETSTREAM_ABYTES,
    SECRETSTREAM_CHUNK_BYTES,
    SECRETSTREAM_HEADER_BYTES,
    SECRETSTREAM_KEY_BYTES,
    SECRETSTREAM_MAX_PLAINTEXT_BYTES,
    SECRETSTREAM_TAG_FINAL,
    SECRETSTREAM_TAG_MESSAGE,
    CryptoError,
    KeyEnvelopeError,
    PackageError,
    ProtocolError,
    ciphertext_size,
    decode_key_envelope_base64,
)


def derive_public_key(recipient_secret_key: bytes) -> bytes:
    if not isinstance(recipient_secret_key, (bytes, bytearray)) or len(recipient_secret_key) != 32:
        raise KeyEnvelopeError("X25519 recipient secret key must be 32 bytes")
    try:
        public_key = bindings.crypto_scalarmult_base(bytes(recipient_secret_key))
    except Exception as exc:
        raise KeyEnvelopeError("unable to derive X25519 recipient public key") from exc
    if not isinstance(public_key, bytes) or len(public_key) != 32:
        raise KeyEnvelopeError("unable to derive X25519 recipient public key")
    return public_key


class KeyEnvelopeDecoder:
    """Validate and open sodium box-seal key envelopes."""

    @staticmethod
    def decode(envelope: Mapping[str, Any]) -> bytes:
        if not isinstance(envelope, Mapping):
            raise KeyEnvelopeError("key envelope must be an object")
        if set(envelope.keys()) != {"format", "recipient_key_id", "sealed_key_base64"}:
            raise KeyEnvelopeError("key envelope has unexpected or missing fields")
        if envelope.get("format") != KEY_ENVELOPE_SUITE:
            raise KeyEnvelopeError("key envelope suite is unsupported")
        recipient_key_id = envelope.get("recipient_key_id")
        if not isinstance(recipient_key_id, str) or not recipient_key_id:
            raise KeyEnvelopeError("key envelope recipient_key_id is invalid")
        try:
            return decode_key_envelope_base64(envelope.get("sealed_key_base64"))
        except ProtocolError as exc:
            raise KeyEnvelopeError(str(exc)) from exc

    @staticmethod
    def open_raw(sealed: bytes, recipient_public_key: bytes, recipient_secret_key: bytes) -> bytes:
        if not isinstance(sealed, (bytes, bytearray)) or len(sealed) != KEY_ENVELOPE_SEALED_BYTES:
            raise KeyEnvelopeError("sealed key envelope must be 80 bytes")
        if not isinstance(recipient_public_key, (bytes, bytearray)) or len(recipient_public_key) != 32:
            raise KeyEnvelopeError("X25519 recipient public key must be 32 bytes")
        if not isinstance(recipient_secret_key, (bytes, bytearray)) or len(recipient_secret_key) != 32:
            raise KeyEnvelopeError("X25519 recipient secret key must be 32 bytes")
        try:
            opened = bindings.crypto_box_seal_open(
                bytes(sealed),
                bytes(recipient_public_key),
                bytes(recipient_secret_key),
            )
        except Exception as exc:
            raise KeyEnvelopeError("key envelope authentication failed") from exc
        if not isinstance(opened, bytes) or len(opened) != KEY_ENVELOPE_MESSAGE_BYTES:
            raise KeyEnvelopeError("key envelope content key has an invalid length")
        return opened

    @classmethod
    def open(
        cls,
        envelope: Mapping[str, Any],
        recipient_public_key: bytes,
        recipient_secret_key: bytes,
        *,
        expected_recipient_key_id: str | None = None,
    ) -> bytes:
        sealed = cls.decode(envelope)
        if expected_recipient_key_id is not None and envelope.get("recipient_key_id") != expected_recipient_key_id:
            raise KeyEnvelopeError("key envelope recipient_key_id does not match")
        return cls.open_raw(sealed, recipient_public_key, recipient_secret_key)

    open_envelope = open


class SecretStreamDecryptor:
    """Deterministic framed XChaCha20-Poly1305 secretstream decryption."""

    @staticmethod
    def _validate_key_and_aad(key: bytes, aad: bytes) -> None:
        if not isinstance(key, (bytes, bytearray)) or len(key) != SECRETSTREAM_KEY_BYTES:
            raise ProtocolError("secretstream key must be 32 bytes")
        if not isinstance(aad, (bytes, bytearray)):
            raise ProtocolError("secretstream AAD must be bytes")

    @staticmethod
    def validate_structure_bytes(wire: bytes, plaintext_size: int | None = None) -> dict[str, int]:
        if not isinstance(wire, (bytes, bytearray)):
            raise ProtocolError("ciphertext must be bytes")
        data = bytes(wire)
        if plaintext_size is not None:
            if not isinstance(plaintext_size, int) or isinstance(plaintext_size, bool):
                raise ProtocolError("plaintext size must be an integer")
            expected_size = ciphertext_size(plaintext_size)
            if len(data) != expected_size:
                raise ProtocolError("ciphertext size does not match the framing formula")
            frames = plaintext_size // SECRETSTREAM_CHUNK_BYTES + 1
            remainder = plaintext_size % SECRETSTREAM_CHUNK_BYTES
            offset = SECRETSTREAM_HEADER_BYTES
            for index in range(frames):
                expected_frame = (SECRETSTREAM_CHUNK_BYTES if index < frames - 1 else remainder) + SECRETSTREAM_ABYTES
                if offset + 4 > len(data):
                    raise ProtocolError("secretstream frame prefix is truncated")
                frame_length = struct.unpack(">I", data[offset:offset + 4])[0]
                if frame_length != expected_frame:
                    raise ProtocolError("secretstream frame length does not match deterministic framing")
                offset += 4 + expected_frame
                if offset > len(data):
                    raise ProtocolError("secretstream frame ciphertext is truncated")
            if offset != len(data):
                raise ProtocolError("ciphertext contains unexpected trailing bytes")
            return {"plaintext_size": plaintext_size, "ciphertext_size": len(data), "frames": frames}
        if len(data) < SECRETSTREAM_HEADER_BYTES + 4 + SECRETSTREAM_ABYTES:
            raise ProtocolError("secretstream ciphertext is truncated")
        offset = SECRETSTREAM_HEADER_BYTES
        frames = 0
        total_plain = 0
        while True:
            if offset + 4 > len(data):
                raise ProtocolError("secretstream frame prefix is truncated or missing final")
            frame_length = struct.unpack(">I", data[offset:offset + 4])[0]
            offset += 4
            if frame_length < SECRETSTREAM_ABYTES or frame_length > SECRETSTREAM_CHUNK_BYTES + SECRETSTREAM_ABYTES:
                raise ProtocolError("secretstream frame length is outside the allowed range")
            if offset + frame_length > len(data):
                raise ProtocolError("secretstream frame ciphertext is truncated")
            offset += frame_length
            frames += 1
            plain_length = frame_length - SECRETSTREAM_ABYTES
            if plain_length > 0:
                total_plain += plain_length
            if frame_length < SECRETSTREAM_CHUNK_BYTES + SECRETSTREAM_ABYTES:
                if offset != len(data):
                    raise ProtocolError("secretstream has data after TAG_FINAL")
                break
        return {"plaintext_size": total_plain, "ciphertext_size": len(data), "frames": frames}

    @staticmethod
    def validate_structure_file(path: Path | str, plaintext_size: int) -> dict[str, int]:
        target = Path(path)
        try:
            info = os.lstat(target)
        except OSError as exc:
            raise ProtocolError("ciphertext artifact is missing") from exc
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
            raise ProtocolError("ciphertext artifact must be a regular file without symlinks")
        if not isinstance(plaintext_size, int) or isinstance(plaintext_size, bool):
            raise ProtocolError("plaintext size must be an integer")
        expected_size = ciphertext_size(plaintext_size)
        if info.st_size != expected_size:
            raise ProtocolError("ciphertext size does not match the framing formula")
        frames = plaintext_size // SECRETSTREAM_CHUNK_BYTES + 1
        remainder = plaintext_size % SECRETSTREAM_CHUNK_BYTES
        try:
            with target.open("rb") as handle:
                handle.seek(SECRETSTREAM_HEADER_BYTES)
                for index in range(frames):
                    expected_frame = (SECRETSTREAM_CHUNK_BYTES if index < frames - 1 else remainder) + SECRETSTREAM_ABYTES
                    prefix = handle.read(4)
                    if len(prefix) != 4:
                        raise ProtocolError("secretstream frame prefix is truncated")
                    if struct.unpack(">I", prefix)[0] != expected_frame:
                        raise ProtocolError("secretstream frame length does not match deterministic framing")
                    if os.fstat(handle.fileno()).st_size != expected_size:
                        raise ProtocolError("ciphertext file changed while validating")
                    handle.seek(expected_frame, os.SEEK_CUR)
                if handle.tell() != expected_size or handle.read(1) != b"":
                    raise ProtocolError("ciphertext contains unexpected trailing bytes")
        except ProtocolError:
            raise
        except OSError as exc:
            raise ProtocolError("unable to inspect ciphertext structure") from exc
        return {"plaintext_size": plaintext_size, "ciphertext_size": expected_size, "frames": frames}

    @staticmethod
    def _read_exact(handle: BinaryIO, length: int, message: str) -> bytes:
        chunks = bytearray()
        while len(chunks) < length:
            part = handle.read(length - len(chunks))
            if not part:
                raise ProtocolError(message)
            chunks.extend(part)
        return bytes(chunks)

    @classmethod
    def _decrypt_stream(
        cls,
        input_handle: BinaryIO,
        output_handle: BinaryIO,
        key: bytes,
        aad: bytes,
        expected_plaintext_size: int | None,
    ) -> dict[str, Any]:
        cls._validate_key_and_aad(key, aad)
        hash_ctx = hashlib.sha256()
        ciphertext_size_total = 0
        if expected_plaintext_size is not None:
            if not isinstance(expected_plaintext_size, int) or isinstance(expected_plaintext_size, bool):
                raise ProtocolError("plaintext size must be an integer")
            expected_ciphertext_size = ciphertext_size(expected_plaintext_size)
            frames = expected_plaintext_size // SECRETSTREAM_CHUNK_BYTES + 1
            remainder = expected_plaintext_size % SECRETSTREAM_CHUNK_BYTES
            frame_lengths = [
                (SECRETSTREAM_CHUNK_BYTES if index < frames - 1 else remainder) + SECRETSTREAM_ABYTES
                for index in range(frames)
            ]
        else:
            expected_ciphertext_size = None
            frame_lengths = None
            frames = None

        header = cls._read_exact(input_handle, SECRETSTREAM_HEADER_BYTES, "secretstream header is truncated")
        hash_ctx.update(header)
        ciphertext_size_total += len(header)
        state = bindings.crypto_secretstream_xchacha20poly1305_state()
        try:
            bindings.crypto_secretstream_xchacha20poly1305_init_pull(state, header, bytes(key))
        except Exception as exc:
            raise CryptoError("unable to initialize secretstream decryption") from exc

        plaintext_size_total = 0
        index = 0
        while True:
            if frame_lengths is not None and index >= len(frame_lengths):
                raise ProtocolError("secretstream has data after TAG_FINAL")
            prefix = input_handle.read(4)
            if len(prefix) != 4:
                raise ProtocolError("secretstream frame prefix is truncated or missing final")
            hash_ctx.update(prefix)
            ciphertext_size_total += 4
            declared_length = struct.unpack(">I", prefix)[0]
            if declared_length < SECRETSTREAM_ABYTES or declared_length > SECRETSTREAM_CHUNK_BYTES + SECRETSTREAM_ABYTES:
                raise ProtocolError("secretstream frame length is outside the allowed range")
            if frame_lengths is not None and declared_length != frame_lengths[index]:
                raise ProtocolError("secretstream frame length does not match deterministic framing")
            ciphertext = cls._read_exact(
                input_handle, declared_length, "secretstream frame ciphertext is truncated"
            )
            hash_ctx.update(ciphertext)
            ciphertext_size_total += declared_length
            try:
                opened = bindings.crypto_secretstream_xchacha20poly1305_pull(state, ciphertext, bytes(aad))
            except Exception as exc:
                raise CryptoError("secretstream authentication failed") from exc
            if not isinstance(opened, tuple) or len(opened) != 2:
                raise CryptoError("secretstream authentication failed")
            plaintext, tag = opened
            if not isinstance(plaintext, (bytes, bytearray)):
                raise CryptoError("secretstream authentication failed")
            plaintext = bytes(plaintext)
            plaintext_size_total += len(plaintext)
            if plaintext_size_total > SECRETSTREAM_MAX_PLAINTEXT_BYTES:
                raise ProtocolError("plaintext exceeds the protocol limit")
            if declared_length == SECRETSTREAM_CHUNK_BYTES + SECRETSTREAM_ABYTES:
                if tag != SECRETSTREAM_TAG_MESSAGE:
                    raise ProtocolError("full secretstream frame must use TAG_MESSAGE")
                if len(plaintext) != SECRETSTREAM_CHUNK_BYTES:
                    raise ProtocolError("full secretstream frame plaintext length is invalid")
                output_handle.write(plaintext)
                index += 1
                continue
            if tag != SECRETSTREAM_TAG_FINAL:
                raise ProtocolError("final secretstream frame is missing or invalid")
            if len(plaintext) != declared_length - SECRETSTREAM_ABYTES:
                raise ProtocolError("final secretstream frame plaintext length is invalid")
            output_handle.write(plaintext)
            index += 1
            if input_handle.read(1) != b"":
                raise ProtocolError("secretstream has data after TAG_FINAL")
            break

        if frame_lengths is not None and index != len(frame_lengths):
            raise ProtocolError("secretstream final frame is missing")
        if expected_ciphertext_size is not None and ciphertext_size_total != expected_ciphertext_size:
            raise ProtocolError("ciphertext size does not match the framing formula")
        if expected_plaintext_size is not None and plaintext_size_total != expected_plaintext_size:
            raise ProtocolError("plaintext size does not match the manifest")
        return {
            "plaintext_size": plaintext_size_total,
            "ciphertext_size": ciphertext_size_total,
            "ciphertext_sha256": hash_ctx.hexdigest(),
        }

    @classmethod
    def decrypt_bytes(
        cls,
        ciphertext: bytes,
        key: bytes,
        aad: bytes,
        *,
        expected_plaintext_size: int | None = None,
    ) -> bytes:
        if not isinstance(ciphertext, (bytes, bytearray)):
            raise ProtocolError("ciphertext must be bytes")
        if expected_plaintext_size is not None:
            cls.validate_structure_bytes(ciphertext, expected_plaintext_size)
        input_handle = io.BytesIO(bytes(ciphertext))
        output_handle = io.BytesIO()
        cls._decrypt_stream(input_handle, output_handle, key, aad, expected_plaintext_size)
        return output_handle.getvalue()

    decrypt = decrypt_bytes
    decrypt_stream = decrypt_bytes

    @classmethod
    def decrypt_file(
        cls,
        source: Path | str,
        destination: Path | str,
        key: bytes,
        aad: bytes,
        *,
        expected_plaintext_size: int | None = None,
        expected_ciphertext_sha256: str | None = None,
        expected_ciphertext_size: int | None = None,
    ) -> dict[str, Any]:
        source_path = Path(source)
        destination_path = Path(destination)
        try:
            source_info = os.lstat(source_path)
        except OSError as exc:
            raise ProtocolError("ciphertext artifact is missing") from exc
        if stat.S_ISLNK(source_info.st_mode) or not stat.S_ISREG(source_info.st_mode):
            raise ProtocolError("ciphertext artifact must be a regular file without symlinks")
        if os.path.lexists(destination_path):
            raise PackageError("plaintext destination already exists")
        if destination_path.parent.exists() is False:
            raise PackageError("plaintext destination parent is missing")
        created = False
        output_handle: BinaryIO | None = None
        try:
            descriptor = os.open(destination_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            created = True
            output_handle = os.fdopen(descriptor, "wb")
            with source_path.open("rb") as input_handle:
                result = cls._decrypt_stream(
                    input_handle, output_handle, key, aad, expected_plaintext_size
                )
                if expected_ciphertext_size is not None and result["ciphertext_size"] != expected_ciphertext_size:
                    raise ProtocolError("ciphertext size does not match the manifest")
                if expected_ciphertext_sha256 is not None and result["ciphertext_sha256"] != expected_ciphertext_sha256:
                    raise CryptoError("ciphertext hash does not match the manifest")
            output_handle.flush()
            os.fsync(output_handle.fileno())
            output_handle.close()
            output_handle = None
            os.chmod(destination_path, 0o600)
            return result
        except Exception:
            if output_handle is not None:
                output_handle.close()
            if created:
                try:
                    destination_path.unlink()
                except OSError:
                    pass
            raise
