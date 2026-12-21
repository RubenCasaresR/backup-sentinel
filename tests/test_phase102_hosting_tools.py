#!/usr/bin/env python3
"""Lightweight local checks for Phase 10.2 hosting diagnostics; no external services."""
import datetime as dt
import hashlib
import json
import shutil
import subprocess
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
UTILITY = ROOT / "scripts/neubox_ftps_check.py"
PHP_DIAGNOSTIC = ROOT / "agent/bin/neubox-diagnose.php"


def run_utility(*arguments):
    return subprocess.run(
        [sys.executable, str(UTILITY), *arguments],
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )


def test_php_diagnostic_static_contract():
    text = PHP_DIAGNOSTIC.read_text(encoding="utf-8")
    assert "PHP_SAPI !== 'cli'" in text
    assert "http_response_code(404)" in text
    assert "--work-dir" in text
    for marker in ("$_GET", "$_POST", "$_REQUEST", "$_COOKIE", "eval(", "exec(", "shell_exec(", "system(", "passthru(", "proc_open(", "popen(", "curl_exec(", "fsockopen(", "stream_socket_client("):
        assert marker not in text, marker
    assert "hash('sha256'" in text
    assert "random_bytes(" in text
    assert "'network_used' => false" in text
    assert "'business_data_accessed' => false" in text
    assert "'paths_redacted' => true" in text
    assert "'connection_tested' => false" in text


def test_php_diagnostic_lints_when_php_is_available():
    php = shutil.which("php")
    if php is None:
        pytest.skip("php binary is not available in this environment")
    result = subprocess.run(
        [php, "-l", str(PHP_DIAGNOSTIC)],
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert "No syntax errors detected" in result.stdout


def test_ftps_plan_does_not_read_credentials_or_connect(tmp_path):
    result = run_utility(
        "--host",
        "localhost",
        "--port",
        "21",
        "--username",
        "fixture",
        "--password-file",
        str(tmp_path / "missing-password"),
        "--ca-file",
        str(tmp_path / "missing-ca"),
        "--remote-dir",
        "/authorized",
        "--fixture",
        "fixture.bin",
        "--expected-sha256",
        "0" * 64,
        "--authorization-file",
        str(tmp_path / "missing-authorization"),
    )
    assert result.returncode == 0, result.stdout + result.stderr
    report = json.loads(result.stdout)
    assert report["state"] == "plan"
    assert report["network_used"] is False
    assert report["execute_requires_authorization"] is True
    assert report["read_only_verified"] is False


def test_ftps_execute_requires_authorization_file(tmp_path):
    password = tmp_path / "password"
    password.write_text("fixture-secret\n", encoding="utf-8")
    password.chmod(0o600)
    result = run_utility(
        "--host",
        "localhost",
        "--port",
        "21",
        "--username",
        "fixture",
        "--password-file",
        str(password),
        "--ca-file",
        str(tmp_path / "missing-ca"),
        "--remote-dir",
        "/authorized",
        "--fixture",
        "fixture.bin",
        "--expected-sha256",
        "0" * 64,
        "--authorization-file",
        str(tmp_path / "missing-authorization"),
        "--execute",
    )
    assert result.returncode == 1
    report = json.loads(result.stdout)
    assert report["state"] == "failed"
    assert report["error_code"] == "authorization_file_invalid"
    assert "fixture-secret" not in result.stdout
    assert "fixture-secret" not in result.stderr


def _certificates(tmp_path):
    ca_key = tmp_path / "ca.key"
    ca_cert = tmp_path / "ca.crt"
    server_key = tmp_path / "server.key"
    server_csr = tmp_path / "server.csr"
    server_cert = tmp_path / "server.crt"
    extension = tmp_path / "server.ext"
    subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-keyout",
            str(ca_key),
            "-out",
            str(ca_cert),
            "-days",
            "1",
            "-subj",
            "/CN=Backup Sentinel Test CA",
            "-addext",
            "basicConstraints=critical,CA:TRUE",
            "-addext",
            "keyUsage=critical,keyCertSign,cRLSign",
        ],
        check=True,
        capture_output=True,
        timeout=30,
    )
    subprocess.run(
        [
            "openssl",
            "req",
            "-new",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-keyout",
            str(server_key),
            "-out",
            str(server_csr),
            "-subj",
            "/CN=localhost",
        ],
        check=True,
        capture_output=True,
        timeout=30,
    )
    extension.write_text(
        "subjectAltName=DNS:localhost\nbasicConstraints=CA:FALSE\nextendedKeyUsage=serverAuth\n",
        encoding="ascii",
    )
    subprocess.run(
        [
            "openssl",
            "x509",
            "-req",
            "-in",
            str(server_csr),
            "-CA",
            str(ca_cert),
            "-CAkey",
            str(ca_key),
            "-CAcreateserial",
            "-out",
            str(server_cert),
            "-days",
            "1",
            "-extfile",
            str(extension),
        ],
        check=True,
        capture_output=True,
        timeout=30,
    )
    return ca_cert, server_cert, server_key


def _authorization(path, port, remote_dir, fixture, expiry):
    data = {
        "format": "backup-sentinel-ftps-authorization/1",
        "authorized": True,
        "host": "localhost",
        "port": port,
        "remote_dir": remote_dir,
        "fixture": fixture,
        "purpose": "read-only-fixture",
        "expires_at": expiry,
    }
    path.write_text(json.dumps(data), encoding="utf-8")
    path.chmod(0o600)


def test_ftps_local_fixture_is_verified_without_remote_writes(tmp_path):
    pytest.importorskip("pyftpdlib")
    from pyftpdlib.authorizers import DummyAuthorizer
    from pyftpdlib.handlers import TLS_FTPHandler
    from pyftpdlib.servers import FTPServer

    remote = tmp_path / "remote"
    authorized = remote / "authorized"
    authorized.mkdir(parents=True)
    fixture = b"phase-10.2-fictional-ftps-fixture\n" * 8
    fixture_path = authorized / "fixture.bin"
    fixture_path.write_bytes(fixture)
    fixture_hash = hashlib.sha256(fixture).hexdigest()

    ca_cert, server_cert, server_key = _certificates(tmp_path)
    password = tmp_path / "password"
    password.write_text("fixture-secret\n", encoding="utf-8")
    password.chmod(0o600)
    ca_copy = tmp_path / "trusted-ca.crt"
    shutil.copy2(ca_cert, ca_copy)
    ca_copy.chmod(0o600)

    authorizer = DummyAuthorizer()
    authorizer.add_user("fixture", "fixture-secret", str(remote), perm="elr")

    class Handler(TLS_FTPHandler):
        pass

    Handler.authorizer = authorizer
    Handler.certfile = str(server_cert)
    Handler.keyfile = str(server_key)
    Handler.tls_control_required = True
    Handler.tls_data_required = True

    server = FTPServer(("127.0.0.1", 0), Handler)
    port = server.socket.getsockname()[1]
    thread = threading.Thread(
        target=server.serve_forever,
        kwargs={"timeout": 0.1, "blocking": True, "handle_exit": True},
        daemon=True,
    )
    thread.start()
    try:
        expiry = (dt.datetime.now(dt.UTC) + dt.timedelta(hours=1)).isoformat().replace("+00:00", "Z")
        authorization = tmp_path / "authorization.json"
        _authorization(authorization, port, "/authorized", "fixture.bin", expiry)
        common = [
            "--host",
            "localhost",
            "--port",
            str(port),
            "--username",
            "fixture",
            "--password-file",
            str(password),
            "--ca-file",
            str(ca_copy),
            "--remote-dir",
            "/authorized",
            "--fixture",
            "fixture.bin",
            "--authorization-file",
            str(authorization),
            "--timeout",
            "10",
        ]
        result = run_utility(
            *common,
            "--expected-sha256",
            fixture_hash,
            "--execute",
        )
        assert result.returncode == 0, result.stdout + result.stderr
        report = json.loads(result.stdout)
        assert report["state"] == "verified"
        assert report["tls"] == "verified"
        assert report["data_channel"] == "protected"
        assert report["passive"] is True
        assert report["listing"]["mlsd"] is True
        assert report["listing"]["entries"] >= 1
        assert report["listing"]["read_only_verified"] is False
        assert report["fixture_bytes"] == len(fixture)
        assert report["fixture_sha256"] == fixture_hash
        assert report["remote_writes_performed"] is False
        assert report["remote_deletes_performed"] is False
        assert "fixture-secret" not in result.stdout
        assert "fixture-secret" not in result.stderr
        assert fixture_path.read_bytes() == fixture
        assert sorted(path.name for path in authorized.iterdir()) == ["fixture.bin"]

        mismatch = run_utility(
            *common,
            "--expected-sha256",
            "0" * 64,
            "--execute",
        )
        assert mismatch.returncode == 1
        mismatch_report = json.loads(mismatch.stdout)
        assert mismatch_report["state"] == "failed"
        assert mismatch_report["error_code"] == "sha256_mismatch"
        assert mismatch_report["remote_writes_performed"] is False
        assert mismatch_report["remote_deletes_performed"] is False
        assert fixture_path.read_bytes() == fixture
    finally:
        server.close_all()
        thread.join(timeout=5)
        assert not thread.is_alive()


def test_ftps_local_fixture_rejects_untrusted_ca(tmp_path):
    pytest.importorskip("pyftpdlib")
    from pyftpdlib.authorizers import DummyAuthorizer
    from pyftpdlib.handlers import TLS_FTPHandler
    from pyftpdlib.servers import FTPServer

    remote = tmp_path / "remote"
    authorized = remote / "authorized"
    authorized.mkdir(parents=True)
    fixture = b"untrusted-ca-fixture"
    (authorized / "fixture.bin").write_bytes(fixture)
    _, server_cert, server_key = _certificates(tmp_path)
    wrong_dir = tmp_path / "wrong"
    wrong_dir.mkdir()
    wrong_ca, _, _ = _certificates(wrong_dir)
    password = tmp_path / "password"
    password.write_text("fixture-secret\n", encoding="utf-8")
    password.chmod(0o600)
    wrong_copy = tmp_path / "wrong-ca.crt"
    shutil.copy2(wrong_ca, wrong_copy)
    wrong_copy.chmod(0o600)

    authorizer = DummyAuthorizer()
    authorizer.add_user("fixture", "fixture-secret", str(remote), perm="elr")

    class Handler(TLS_FTPHandler):
        pass

    Handler.authorizer = authorizer
    Handler.certfile = str(server_cert)
    Handler.keyfile = str(server_key)
    Handler.tls_control_required = True
    Handler.tls_data_required = True
    server = FTPServer(("127.0.0.1", 0), Handler)
    port = server.socket.getsockname()[1]
    thread = threading.Thread(
        target=server.serve_forever,
        kwargs={"timeout": 0.1, "blocking": True, "handle_exit": True},
        daemon=True,
    )
    thread.start()
    try:
        expiry = (dt.datetime.now(dt.UTC) + dt.timedelta(hours=1)).isoformat().replace("+00:00", "Z")
        authorization = tmp_path / "authorization.json"
        _authorization(authorization, port, "/authorized", "fixture.bin", expiry)
        result = run_utility(
            "--host",
            "localhost",
            "--port",
            str(port),
            "--username",
            "fixture",
            "--password-file",
            str(password),
            "--ca-file",
            str(wrong_copy),
            "--remote-dir",
            "/authorized",
            "--fixture",
            "fixture.bin",
            "--expected-sha256",
            hashlib.sha256(fixture).hexdigest(),
            "--authorization-file",
            str(authorization),
            "--timeout",
            "10",
            "--execute",
        )
        assert result.returncode == 1
        report = json.loads(result.stdout)
        assert report["state"] == "failed"
        assert report["error_code"] in ("tls_validation_failed", "tls_failed")
        assert report["tls"] == "not_verified"
        assert report["remote_writes_performed"] is False
    finally:
        server.close_all()
        thread.join(timeout=5)
