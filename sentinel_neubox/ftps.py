"""Strict read-only FTPS client for NEUBOX ready directories."""

from __future__ import annotations

import ftplib
import re
import ssl
from contextlib import contextmanager, suppress
from dataclasses import dataclass

from .config import AccountSettings
from .errors import WorkerError

_REST_UNSUPPORTED_CODES = {"500", "501", "502", "504"}
_UNSAFE_TEXT_RE = re.compile(r"[\x00-\x1f\x7f]")


class FtpsError(WorkerError):
    def __init__(self, code: str, message: str, *, retryable: bool = False, ftp_code: str | None = None) -> None:
        super().__init__(code, message)
        self.retryable = retryable
        self.ftp_code = ftp_code


@dataclass(frozen=True)
class RemoteEntry:
    name: str
    kind: str
    size: int | None


def _validate_remote_component(value: str, label: str) -> str:
    if not isinstance(value, str) or not value or "/" in value or "\\" in value or _UNSAFE_TEXT_RE.search(value):
        raise FtpsError("remote_name_invalid", f"{label} is not a safe single path component")
    if value in (".", ".."):
        raise FtpsError("remote_name_invalid", f"{label} cannot be a relative navigation entry")
    return value


def _validate_remote_path(value: str, label: str) -> str:
    if not isinstance(value, str) or not value or value.startswith("/") or value.endswith("/"):
        raise FtpsError("remote_name_invalid", f"{label} is not a safe relative path")
    for part in value.split("/"):
        _validate_remote_component(part, label)
    return value


def _ftp_code(error: BaseException) -> str:
    match = re.match(r"(\d{3})", str(error))
    return match.group(1) if match else "000"


class FtpsClient:
    """One FTPS connection anchored at the configured remote root."""

    def __init__(self, account: AccountSettings) -> None:
        self.account = account
        self._ftp: ftplib.FTP_TLS | None = None
        self.tls_version: str | None = None

    def _require(self) -> ftplib.FTP_TLS:
        if self._ftp is None:
            raise FtpsError("ftp_not_connected", "FTPS connection is not open")
        return self._ftp

    def connect(self) -> FtpsClient:
        if self._ftp is not None:
            raise FtpsError("ftp_already_connected", "FTPS connection is already open")
        try:
            context = ssl.create_default_context(ssl.Purpose.SERVER_AUTH, cafile=str(self.account.ca_file))
        except (ssl.SSLError, OSError) as exc:
            raise FtpsError("tls_context_failed", "FTPS trust store could not be loaded") from exc
        context.check_hostname = True
        context.verify_mode = ssl.CERT_REQUIRED
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.verify_flags |= ssl.VERIFY_X509_STRICT
        ftp = ftplib.FTP_TLS(context=context)
        ftp.encoding = "utf-8"
        try:
            ftp.connect(self.account.host, self.account.port, timeout=self.account.timeout)
            ftp.auth()
            ftp.login(self.account.username, self.account.password)
            ftp.prot_p()
            ftp.cwd(self.account.remote_root)
            ftp.voidcmd("TYPE I")
            sock = ftp.sock
            version = sock.version() if isinstance(sock, ssl.SSLSocket) else None
            if not version or version not in {"TLSv1.2", "TLSv1.3"}:
                raise FtpsError("tls_version_rejected", "FTPS control channel did not negotiate TLS 1.2 or newer")
            self.tls_version = version
        except FtpsError:
            self._close_quietly(ftp)
            raise
        except ssl.SSLCertVerificationError as exc:
            self._close_quietly(ftp)
            raise FtpsError("tls_verification_failed", "FTPS certificate or hostname verification failed") from exc
        except ftplib.error_perm as exc:
            self._close_quietly(ftp)
            raise FtpsError("ftp_authentication_failed", "FTPS server rejected authentication or root", ftp_code=_ftp_code(exc)) from exc
        except (ftplib.Error, ssl.SSLError, OSError, EOFError) as exc:
            self._close_quietly(ftp)
            raise FtpsError("ftp_connection_failed", "FTPS connection could not be established", retryable=True) from exc
        self._ftp = ftp
        return self

    def close(self) -> None:
        ftp = self._ftp
        self._ftp = None
        if ftp is not None:
            try:
                ftp.quit()
            except (ftplib.Error, OSError, EOFError):
                pass
            self._close_quietly(ftp)

    @staticmethod
    def _close_quietly(ftp) -> None:
        with suppress(ftplib.Error, OSError, EOFError):
            ftp.close()

    def __enter__(self):
        return self.connect()

    def __exit__(self, exc_type, exc, traceback):
        self.close()
        return False

    def _run(self, operation, *, retryable: bool, message: str):
        try:
            return operation()
        except (FtpsError, WorkerError):
            raise
        except ftplib.error_perm as exc:
            code = _ftp_code(exc)
            if code in {"530", "550"}:
                raise FtpsError("ftp_remote_rejected", message, ftp_code=code) from exc
            raise FtpsError("ftp_protocol_error", message, retryable=retryable, ftp_code=code) from exc
        except (ftplib.Error, ssl.SSLError, OSError, EOFError, UnicodeError) as exc:
            raise FtpsError("ftp_io_error", message, retryable=retryable) from exc

    def list_directory(self, relative: str | None = None) -> list[RemoteEntry]:
        ftp = self._require()
        if relative is not None:
            _validate_remote_path(relative, "remote directory")

        def operation():
            entries = []
            target = relative if relative is not None else ""
            for name, facts in ftp.mlsd(target, facts=["type", "size"]):
                if name in (".", ".."):
                    continue
                kind = facts.get("type")
                if not isinstance(kind, str) or not kind:
                    raise FtpsError("ftp_listing_invalid", "FTPS listing entry has no type")
                if kind in {"cdir", "pdir"}:
                    continue
                size_value = None
                if kind == "file":
                    raw_size = facts.get("size")
                    if not isinstance(raw_size, str) or not raw_size.isdigit():
                        raise FtpsError("ftp_listing_invalid", "FTPS file entry has no valid size")
                    size_value = int(raw_size, 10)
                entries.append(RemoteEntry(name=name, kind=kind, size=size_value))
            return sorted(entries, key=lambda item: item.name)

        return self._run(operation, retryable=True, message="FTPS directory listing failed")

    def size(self, relative: str) -> int:
        _validate_remote_path(relative, "remote file")
        ftp = self._require()

        def operation():
            ftp.voidcmd("TYPE I")
            value = ftp.size(relative)
            if not isinstance(value, int) or value < 0:
                raise FtpsError("ftp_listing_invalid", "FTPS SIZE returned an invalid value")
            return value

        return self._run(operation, retryable=True, message="FTPS SIZE failed")

    def read_bytes(self, relative: str, *, max_bytes: int) -> bytes:
        _validate_remote_path(relative, "remote file")
        ftp = self._require()
        if max_bytes < 1:
            raise FtpsError("remote_size_rejected", "remote file limit is invalid")
        size = self.size(relative)
        if size > max_bytes:
            raise FtpsError("remote_file_too_large", "remote file exceeds the configured byte limit")
        buffer = bytearray()

        def receive(chunk: bytes) -> None:
            if len(buffer) + len(chunk) > size or len(buffer) + len(chunk) > max_bytes:
                raise FtpsError("remote_size_mismatch", "FTPS transfer exceeded the declared file size")
            buffer.extend(chunk)

        def operation():
            ftp.voidcmd("TYPE I")
            ftp.retrbinary(f"RETR {relative}", receive, blocksize=min(max(size, 1024), 65536))

        self._run(operation, retryable=True, message="FTPS file read failed")
        if len(buffer) != size:
            raise FtpsError("remote_size_mismatch", "FTPS transfer size differed from SIZE", retryable=True)
        return bytes(buffer)

    def retr_into(self, relative: str, *, offset: int, expected_size: int, limit: int, block_bytes: int, sink) -> int:
        """Download at an offset; ``REST`` 500/501/502/504 surfaces as rest_unsupported."""
        _validate_remote_path(relative, "remote file")
        ftp = self._require()
        if offset < 0 or expected_size < 0 or limit < expected_size or offset > expected_size:
            raise FtpsError("invalid_resume_state", "invalid download offset or size limit")
        if offset == expected_size:
            return 0
        data_socket = None
        transferred = 0
        try:
            ftp.voidcmd("TYPE I")
            if offset > 0:
                try:
                    ftp.sendcmd(f"REST {offset}")
                except ftplib.error_perm as exc:
                    code = _ftp_code(exc)
                    if code in _REST_UNSUPPORTED_CODES:
                        raise FtpsError("rest_unsupported", "FTPS server does not support REST", retryable=True, ftp_code=code) from exc
                    raise FtpsError("ftp_rest_rejected", "FTPS REST was rejected", ftp_code=code) from exc
            data_socket = ftp.transfercmd(f"RETR {relative}")
            while True:
                chunk = data_socket.recv(min(block_bytes, 65536))
                if not chunk:
                    break
                transferred += len(chunk)
                if offset + transferred > expected_size or offset + transferred > limit:
                    raise FtpsError("remote_size_mismatch", "FTPS transfer exceeded the declared artifact size")
                sink(chunk)
            data_socket.close()
            data_socket = None
            ftp.voidresp()
            return transferred
        except FtpsError:
            raise
        except ftplib.error_perm as exc:
            raise FtpsError("ftp_retrieve_rejected", "FTPS RETR was rejected", ftp_code=_ftp_code(exc)) from exc
        except WorkerError:
            raise
        except (ftplib.Error, ssl.SSLError, OSError, EOFError) as exc:
            raise FtpsError("ftp_io_error", "FTPS artifact transfer failed", retryable=True) from exc
        finally:
            if data_socket is not None:
                try:
                    data_socket.close()
                except OSError:
                    pass


@contextmanager
def ftps_session(account: AccountSettings):
    client = FtpsClient(account)
    with client:
        yield client
