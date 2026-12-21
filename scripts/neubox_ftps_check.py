#!/usr/bin/env python3
"""Explicit FTPS fixture check. Read-only by intent; no remote writes or deletes."""
import argparse
import datetime as dt
import ftplib
import hashlib
import json
import os
import re
import socket
import ssl
import stat
import sys
import tempfile
from pathlib import Path, PurePosixPath

AUTH_FORMAT = "backup-sentinel-ftps-authorization/1"
AUTH_FIELDS = {
    "format",
    "authorized",
    "host",
    "port",
    "remote_dir",
    "fixture",
    "purpose",
    "expires_at",
}
MAX_FIXTURE_BYTES = 1024 * 1024
MAX_LISTING_ENTRIES = 1000


class ToolError(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def _private_file(path, label):
    candidate = Path(path)
    if not candidate.is_file() or candidate.is_symlink():
        raise ToolError(f"{label}_file_invalid")
    if stat.S_IMODE(candidate.stat().st_mode) != 0o600:
        raise ToolError(f"{label}_permissions")
    return candidate


def _json_file(path, label):
    candidate = _private_file(path, label)
    try:
        data = json.loads(candidate.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise ToolError(f"{label}_json_invalid") from error
    if not isinstance(data, dict):
        raise ToolError(f"{label}_json_invalid")
    return data


def _authorization(path, host, port, remote_dir, fixture):
    data = _json_file(path, "authorization")
    if set(data) != AUTH_FIELDS:
        raise ToolError("authorization_fields")
    if data.get("format") != AUTH_FORMAT or data.get("authorized") is not True:
        raise ToolError("authorization_rejected")
    if data.get("purpose") != "read-only-fixture":
        raise ToolError("authorization_purpose")
    if data.get("host") != host or data.get("port") != port:
        raise ToolError("authorization_scope")
    if data.get("remote_dir") != remote_dir or data.get("fixture") != fixture:
        raise ToolError("authorization_scope")
    expires = data.get("expires_at")
    if not isinstance(expires, str) or not expires.endswith("Z"):
        raise ToolError("authorization_expiry")
    try:
        expiry = dt.datetime.fromisoformat(expires)
    except ValueError as error:
        raise ToolError("authorization_expiry") from error
    if expiry.tzinfo is None or expiry <= dt.datetime.now(dt.UTC):
        raise ToolError("authorization_expired")
    return data


def _validate_host(value):
    if not isinstance(value, str) or re.fullmatch(r"[A-Za-z0-9.-]+", value) is None:
        raise ToolError("host_invalid")
    return value


def _validate_remote_dir(value):
    if (
        not isinstance(value, str)
        or not value.startswith("/")
        or value == "/"
        or "\r" in value
        or "\n" in value
        or "\x00" in value
        or "//" in value
    ):
        raise ToolError("remote_dir_invalid")
    normalized = str(PurePosixPath(value))
    if normalized != value or any(part in (".", "..") for part in value.split("/")):
        raise ToolError("remote_dir_invalid")
    return value


def _validate_fixture(value):
    if (
        not isinstance(value, str)
        or not value
        or len(value) > 512
        or value.startswith("/")
        or "\r" in value
        or "\n" in value
        or "\x00" in value
        or "\\" in value
    ):
        raise ToolError("fixture_invalid")
    normalized = str(PurePosixPath(value))
    if normalized != value or any(part in (".", "..") for part in value.split("/")):
        raise ToolError("fixture_invalid")
    return value


def _validate_sha256(value):
    if not isinstance(value, str) or re.fullmatch(r"[a-fA-F0-9]{64}", value) is None:
        raise ToolError("sha256_invalid")
    return value.lower()


def _validate_username(value):
    if not isinstance(value, str) or not value or any(c in value for c in "\r\n\x00"):
        raise ToolError("username_invalid")
    return value


def _password(path):
    candidate = _private_file(path, "password")
    try:
        value = candidate.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeError) as error:
        raise ToolError("password_read_failed") from error
    if not value or "\x00" in value:
        raise ToolError("password_empty")
    return value


def _connect(host, port, username, password, ca_file, timeout):
    context = ssl.create_default_context(cafile=str(ca_file))
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.check_hostname = True
    context.verify_mode = ssl.CERT_REQUIRED
    ftp = ftplib.FTP_TLS(context=context, timeout=timeout)
    try:
        ftp.connect(host, port)
        ftp.auth()
        ftp.login(username, password)
        ftp.prot_p()
        ftp.set_pasv(True)
        return ftp
    except BaseException:
        try:
            ftp.close()
        except (OSError, EOFError, ftplib.Error):
            pass
        raise


def _listing(ftp):
    entries = []
    for name, facts in ftp.mlsd():
        entries.append((name, facts))
        if len(entries) > MAX_LISTING_ENTRIES:
            raise ToolError("listing_limit")
    permissions = []
    for _, facts in entries:
        value = facts.get("perm")
        if isinstance(value, str):
            permissions.append(value)
    if not permissions:
        advertised = "not_advertised"
    elif any(any(flag in value for flag in "wadf") for value in permissions):
        advertised = "write_capable_advertised"
    else:
        advertised = "read_only_advertised"
    return {
        "mlsd": True,
        "entries": len(entries),
        "permissions_advertised": advertised,
        "read_only_verified": False,
        "write_test_performed": False,
    }


def _download(ftp, remote_dir, fixture):
    remote_path = str(PurePosixPath(remote_dir) / PurePosixPath(fixture))
    with tempfile.TemporaryDirectory(prefix="bs-ftps-") as temporary:
        target = Path(temporary) / "fixture.bin"
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        received = 0
        try:
            with os.fdopen(fd, "wb") as output:
                def receive(chunk):
                    nonlocal received
                    received += len(chunk)
                    if received > MAX_FIXTURE_BYTES:
                        raise ToolError("fixture_too_large")
                    output.write(chunk)
                ftp.retrbinary("RETR " + remote_path, receive, blocksize=65536)
                output.flush()
                os.fsync(output.fileno())
            with target.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
        finally:
            if target.exists():
                target.unlink()
        return received, digest


def _base_report():
    return {
        "schema": "backup-sentinel-ftps-check/1",
        "tls": "verified",
        "data_channel": "protected",
        "passive": True,
        "read_only_verified": False,
        "write_test_performed": False,
        "network_used": True,
        "remote_writes_performed": False,
        "remote_deletes_performed": False,
        "paths_redacted": True,
    }


def _execute(args):
    host = _validate_host(args.host)
    remote_dir = _validate_remote_dir(args.remote_dir)
    fixture = _validate_fixture(args.fixture)
    expected = _validate_sha256(args.expected_sha256)
    username = _validate_username(args.username)
    if not 1 <= args.port <= 65535 or not 1 <= args.timeout <= 120:
        raise ToolError("argument_range")
    _authorization(args.authorization_file, host, args.port, remote_dir, fixture)
    password = _password(args.password_file)
    ca_file = _private_file(args.ca_file, "ca")
    ftp = _connect(host, args.port, username, password, ca_file, args.timeout)
    try:
        listing = _listing(ftp)
        size, digest = _download(ftp, remote_dir, fixture)
    finally:
        try:
            ftp.quit()
        except (OSError, EOFError, ftplib.Error):
            try:
                ftp.close()
            except (OSError, EOFError, ftplib.Error):
                pass
    if size <= 0:
        raise ToolError("fixture_empty")
    if digest != expected:
        raise ToolError("sha256_mismatch")
    report = _base_report()
    report.update(
        {
            "state": "verified",
            "listing": listing,
            "fixture_bytes": size,
            "fixture_sha256": digest,
            "expected_sha256": expected,
        }
    )
    return report


def _parser():
    parser = argparse.ArgumentParser(
        description="Verify one authorized FTPS fixture without remote writes or deletes."
    )
    parser.add_argument("--host", required=True)
    parser.add_argument("--port", type=int, default=21)
    parser.add_argument("--username", required=True)
    parser.add_argument("--password-file", required=True)
    parser.add_argument("--ca-file", required=True)
    parser.add_argument("--remote-dir", required=True)
    parser.add_argument("--fixture", required=True)
    parser.add_argument("--expected-sha256", required=True)
    parser.add_argument("--authorization-file", required=True)
    parser.add_argument("--timeout", type=int, default=20)
    parser.add_argument("--execute", action="store_true")
    return parser


def _error_report(code, network_used):
    return {
        "schema": "backup-sentinel-ftps-check/1",
        "state": "failed",
        "error_code": code,
        "tls": "not_verified",
        "data_channel": "not_verified",
        "read_only_verified": False,
        "write_test_performed": False,
        "network_used": network_used,
        "remote_writes_performed": False,
        "remote_deletes_performed": False,
        "paths_redacted": True,
    }


def _error_code(error):
    if isinstance(error, ToolError):
        return error.code
    if isinstance(error, ssl.SSLCertVerificationError):
        return "tls_validation_failed"
    if isinstance(error, ssl.SSLError):
        return "tls_failed"
    if isinstance(error, (socket.timeout, TimeoutError)):
        return "timeout"
    if isinstance(error, ftplib.error_perm):
        text = str(error)
        if text.startswith("530"):
            return "authentication_failed"
        if text.startswith("550"):
            return "remote_path_denied"
        if text.startswith(("534", "536")):
            return "tls_policy_rejected"
        if text.startswith(("500", "502", "504")):
            return "ftps_feature_unsupported"
        return "ftps_rejected"
    if isinstance(error, (OSError, EOFError, ftplib.Error)):
        return "network_failure"
    return "ftps_check_failed"


def main(argv=None):
    args = _parser().parse_args(argv)
    try:
        if not args.execute:
            report = {
                "schema": "backup-sentinel-ftps-check/1",
                "state": "plan",
                "tls": "required_explicit",
                "data_channel": "required_protected",
                "read_only_verified": False,
                "write_test_performed": False,
                "network_used": False,
                "remote_writes_performed": False,
                "remote_deletes_performed": False,
                "paths_redacted": True,
                "execute_requires_authorization": True,
            }
        else:
            report = _execute(args)
        print(json.dumps(report, sort_keys=True))
        return 0
    except (ToolError, OSError, EOFError, ValueError, RuntimeError, ftplib.Error) as error:
        print(json.dumps(_error_report(_error_code(error), args.execute), sort_keys=True))
        return 1


if __name__ == "__main__":
    sys.exit(main())
