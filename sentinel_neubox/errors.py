"""Structured errors shared by the NEUBOX receiver worker."""

from __future__ import annotations

from .protocol import (
    CryptoError,
    KeyEnvelopeError,
    ManifestError,
    NeuboxError,
    PackageError,
    ProtocolError,
    SignatureError,
)


class WorkerError(NeuboxError):
    """A bounded, user-reportable receiver failure without secret material."""

    def __init__(self, code: str, message: str, details: dict | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}

    def __str__(self) -> str:
        return f"{self.code}: {self.message}"


def error_summary(error: BaseException) -> dict:
    if isinstance(error, WorkerError):
        return {"code": error.code, "message": error.message}
    code = getattr(error, "code", None)
    if isinstance(code, str) and code:
        code = code[:80]
    elif isinstance(error, SignatureError):
        code = "signature_invalid"
    elif isinstance(error, PackageError):
        code = "package_verification_failed"
    elif isinstance(error, ManifestError):
        code = "manifest_invalid"
    elif isinstance(error, KeyEnvelopeError):
        code = "key_envelope_invalid"
    elif isinstance(error, CryptoError):
        code = "crypto_error"
    elif isinstance(error, ProtocolError):
        code = "protocol_error"
    else:
        code = type(error).__name__.lower()
    message = getattr(error, "message", None)
    if not isinstance(message, str) or not message:
        message = str(error)
    return {"code": code[:80], "message": message[:500]}
