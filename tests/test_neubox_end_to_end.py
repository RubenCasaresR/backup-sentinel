"""End-to-end NEUBOX-to-local receiver tests with real PHP packages and FTPS."""

from __future__ import annotations

import datetime as dt
import ftplib
import hashlib
import ipaddress
import json
import os
import shutil
import socket
import ssl
import stat
import subprocess
import sys
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
from nacl.signing import SigningKey

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_phase1032_php_core import Fixture, _chmod
from test_phase10332_crypto import (
    CryptoFixture,
    resign_package,
    seal_job,
    write_private,
)

from sentinel_neubox import worker as worker_module
from sentinel_neubox.config import load_settings
from sentinel_neubox.errors import WorkerError
from sentinel_neubox.ftps import FtpsClient
from sentinel_neubox.worker import execute_cli_command, run_once, verify_local

ROOT = Path(__file__).resolve().parents[1]
SERVER_SCRIPT = ROOT / "infrastructure" / "lab" / "ftps_server.py"
PASSWORD = "fixture-ftps-password-neubox"
_write_private = write_private


def _private_directory(path: Path) -> None:
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    _chmod(path, 0o700)


def _write_certificates(base: Path) -> tuple[Path, Path, Path]:
    _private_directory(base)
    now = dt.datetime.now(dt.UTC)
    ca_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Backup Sentinel NEUBOX Test CA")])
    ca_cert = (
        x509.CertificateBuilder()
        .subject_name(ca_name)
        .issuer_name(ca_name)
        .public_key(ca_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(hours=1))
        .not_valid_after(now + dt.timedelta(days=2))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                content_commitment=False,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=True,
                crl_sign=True,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()), critical=False)
        .sign(ca_key, hashes.SHA256())
    )
    server_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    server_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    server_cert = (
        x509.CertificateBuilder()
        .subject_name(server_name)
        .issuer_name(ca_name)
        .public_key(server_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(hours=1))
        .not_valid_after(now + dt.timedelta(days=2))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                content_commitment=False,
                key_encipherment=True,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=False,
                crl_sign=False,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .add_extension(
            x509.SubjectAlternativeName([x509.DNSName("localhost"), x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]),
            critical=False,
        )
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(server_key.public_key()), critical=False)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False)
        .sign(ca_key, hashes.SHA256())
    )
    ca_path = base / "ca.pem"
    cert_path = base / "server.crt"
    key_path = base / "server.key"
    _write_private(ca_path, ca_cert.public_bytes(serialization.Encoding.PEM))
    _write_private(cert_path, server_cert.public_bytes(serialization.Encoding.PEM))
    _write_private(
        key_path,
        server_key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ),
    )
    return ca_path, cert_path, key_path


def _free_passive_range() -> tuple[int, int]:
    for first in range(34000, 45000, 20):
        sockets = []
        try:
            for port in range(first, first + 20):
                sock = socket.socket()
                sock.bind(("127.0.0.1", port))
                sockets.append(sock)
        except OSError:
            continue
        finally:
            for sock in sockets:
                sock.close()
        if len(sockets) == 20:
            return first, first + 19
    raise RuntimeError("no free passive port range")


class NeuboxLab:
    def __init__(self, fixture: Fixture, *, workspace_root: Path | None = None) -> None:
        self.fixture = fixture
        self.crypto = CryptoFixture(fixture)
        self.base = fixture.private / "neubox_receiver"
        _private_directory(self.base)
        ca_path, cert_path, key_path = _write_certificates(self.base / "tls")
        self.ca_path = self.base / "ca.pem"
        shutil.copyfile(ca_path, self.ca_path)
        _chmod(self.ca_path, 0o600)
        self.password_path = self.base / "ftps.secret"
        _write_private(self.password_path, (PASSWORD + "\n").encode())
        self.ack_key = SigningKey.generate()
        self.ack_private_path = self.base / "ack.key"
        _write_private(self.ack_private_path, self.ack_key.encode())
        self.repository = (
            Path(workspace_root) / "repository" if workspace_root is not None else self.base / "repository"
        )
        self.config_path = self.base / "receiver.json"
        self.port = self._free_port()
        self.passive = _free_passive_range()
        self.server_config_path = self.base / "server.json"
        salt = os.urandom(16)
        password_hash = hashlib.pbkdf2_hmac("sha256", PASSWORD.encode(), salt, 600000).hex()
        server_config = {
            "host": "127.0.0.1",
            "port": self.port,
            "passive_first": self.passive[0],
            "passive_last": self.passive[1],
            "certfile": str(cert_path),
            "keyfile": str(key_path),
            "accounts": {
                "lab-a": {
                    "home": str(fixture.transfer),
                    "enabled": True,
                    "salt": salt.hex(),
                    "password_hash": password_hash,
                }
            },
            "rest_supported": True,
        }
        _write_private(self.server_config_path, json.dumps(server_config).encode())
        self.remote_root = "/ready"
        self.config = {
            "format": 1,
            "repository": {
                "root": str(self.repository),
                "max_bytes": 8 * 1024 * 1024,
                "reserve_bytes": 0,
                "volume_id": str(uuid.uuid4()),
            },
            "accounts": [
                {
                    "id": "account-a",
                    "site_id": "site_fixture",
                    "source_id": "source_fixture",
                    "agent_id": "agent_fixture",
                    "host": "localhost",
                    "port": self.port,
                    "username": "lab-a",
                    "password_file": str(self.password_path),
                    "ca_file": str(self.ca_path),
                    "remote_root": self.remote_root,
                    "signing_keys": {"manifest-v1": str(self.crypto.signing_public_file)},
                    "max_package_bytes": 4 * 1024 * 1024,
                    "max_artifact_bytes": 4 * 1024 * 1024,
                    "block_bytes": 4096,
                    "attempts": 2,
                    "timeout": 10,
                    "max_age_seconds": 86400,
                }
            ],
            "concurrency": 1,
            "ack_private_key": str(self.ack_private_path),
        }
        _write_private(self.config_path, json.dumps(self.config).encode())
        self.log_path = self.base / "server.log"
        self.process = None

    @staticmethod
    def _free_port() -> int:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            return sock.getsockname()[1]

    def start(self) -> None:
        output = self.log_path.open("ab")
        self.process = subprocess.Popen(
            [sys.executable, str(SERVER_SCRIPT), "--config", str(self.server_config_path)],
            stdout=output,
            stderr=output,
            cwd=str(ROOT),
        )
        output.close()
        context = ssl.create_default_context(cafile=str(self.ca_path))
        for _ in range(100):
            if self.process.poll() is not None:
                raise RuntimeError(self.log_path.read_text(errors="replace")[-3000:])
            try:
                ftp = ftplib.FTP_TLS(context=context, timeout=0.5)
                ftp.connect("localhost", self.port)
                ftp.auth()
                ftp.close()
                return
            except (OSError, EOFError, ftplib.Error):
                time.sleep(0.05)
        raise RuntimeError("FTPS readiness timeout")

    def stop(self) -> None:
        if self.process is not None and self.process.poll() is None:
            self.process.kill()
            self.process.wait(timeout=10)

    def settings(self):
        return load_settings(self.config_path)

    def ready_root(self) -> Path:
        return self.fixture.transfer / "ready"

    def publish(self, job_id: str, package: Path) -> Path:
        self.ready_root().mkdir(mode=0o700, exist_ok=True)
        _chmod(self.ready_root(), 0o700)
        target = self.ready_root() / job_id
        target.mkdir(mode=0o700)
        _chmod(target, 0o700)
        for entry in package.iterdir():
            destination = target / entry.name
            shutil.copyfile(entry, destination)
            _chmod(destination, 0o600)
        return target

    def seal_and_publish(self, backup_type="FILES", sequence=7, publish=True):
        job_id, _token, _sealed, package, plaintexts, _state = seal_job(
            self.fixture, self.crypto, backup_type, sequence
        )
        if publish:
            self.publish(job_id, package)
        return job_id, plaintexts, package

    def ack_public(self) -> bytes:
        return self.ack_key.verify_key.encode()


@pytest.fixture
def lab():
    fixture = Fixture()
    laboratory = NeuboxLab(fixture)
    laboratory.start()
    try:
        yield laboratory
    finally:
        laboratory.stop()
        shutil.rmtree(fixture.root, ignore_errors=True)


def test_01_valid_package_is_received_verified_and_acknowledged(lab):
    job_id, _plaintexts, _package = lab.seal_and_publish("FILES", 7)
    report = run_once(lab.settings())

    assert report["status"] == "OK", report
    assert report["verified_count"] == 1, report
    assert report["failed_count"] == 0, report
    account = report["accounts"][0]
    assert account["status"] == "OK"
    verified = account["verified"][0]
    assert verified["backup_id"] == job_id
    assert verified["sequence_number"] == 7
    assert verified["status"] == "VERIFIED"
    assert verified["ack"] == "written"
    assert verified["downloaded"] is True
    assert verified["replayed"] is False
    assert verified["reconciled"] is False

    stored = lab.repository / "packages" / job_id
    assert stored.is_dir() and not stored.is_symlink()
    assert set(os.listdir(stored)) == {"manifest.json", "manifest.sig", "files.zip.enc"}
    for name in os.listdir(stored):
        assert stat.S_IMODE(os.stat(stored / name).st_mode) == 0o600

    ack_json = lab.repository / "acks" / f"account-a-{job_id}.json"
    ack_sig = lab.repository / "acks" / f"account-a-{job_id}.sig"
    assert ack_json.is_file() and ack_sig.is_file()
    payload = json.loads(ack_json.read_bytes())
    assert payload["receipt_id"] == verified["receipt_id"]
    assert payload["backup_id"] == job_id
    assert payload["cleanup_authorized"] is False

    second = run_once(lab.settings())
    assert second["status"] == "OK", second
    replay = second["accounts"][0]["verified"][0]
    assert replay["receipt_id"] == verified["receipt_id"]
    assert replay["replayed"] is True
    assert replay["downloaded"] is False
    assert json.loads(ack_json.read_bytes()) == payload

    local = verify_local(lab.settings())
    assert local["status"] == "OK", local
    assert local["verified_count"] == 1


def test_02_receiver_restart_reconciles_without_redownload_when_download_complete(lab):
    job_id, _plaintexts, _package = lab.seal_and_publish("FILES", 7)
    first = run_once(lab.settings())
    assert first["status"] == "OK", first
    second = run_once(lab.settings())
    assert second["status"] == "OK", second
    replay = second["accounts"][0]["verified"][0]
    assert replay["replayed"] is True
    assert replay["downloaded"] is False
    assert (lab.repository / "packages" / job_id).is_dir()


def test_03_corrupt_package_is_rejected_without_verified_state_or_final_publish(lab):
    job_id, _plaintexts, _package = lab.seal_and_publish("FILES", 7)
    artifact = lab.ready_root() / job_id / "files.zip.enc"
    data = bytearray(artifact.read_bytes())
    data[len(data) // 2] ^= 0x01
    _write_private(artifact, bytes(data))
    report = run_once(lab.settings())

    assert report["status"] == "ATTENTION", report
    assert report["verified_count"] == 0
    assert report["failed_count"] == 1
    assert report["accounts"][0]["failed"][0]["error"]["code"] == "package_verification_failed"
    assert not (lab.repository / "packages" / job_id).exists()
    assert not (lab.repository / "acks" / f"account-a-{job_id}.json").exists()
    status_code, status = execute_cli_command("status", lab.config_path)
    assert status_code == 0
    assert status["jobs"][0]["state"] == "FAILED"


class _InterruptingClient:
    def __init__(self, client):
        self._client = client

    def __getattr__(self, name):
        return getattr(self._client, name)

    def retr_into(self, relative, **kwargs):
        def interrupt_after_first_chunk(chunk):
            kwargs["sink"](chunk)
            raise WorkerError("simulated_transfer_interruption", "simulated FTPS interruption")

        return self._client.retr_into(relative, **{**kwargs, "sink": interrupt_after_first_chunk})


def _interrupt_first_transfer(monkeypatch):
    real_session = worker_module.ftps_session

    @contextmanager
    def interrupting_session(account):
        with real_session(account) as client:
            yield _InterruptingClient(client)

    monkeypatch.setattr(worker_module, "ftps_session", interrupting_session)
    return real_session


def _small_block_lab(lab) -> None:
    lab.config["accounts"][0]["block_bytes"] = 1024
    _write_private(lab.config_path, json.dumps(lab.config).encode())
    (lab.fixture.source / "site" / "large.bin").write_bytes(os.urandom(6000))


def test_04_partial_download_is_resumed_with_rest_without_replaying_prefix(lab, monkeypatch):
    _small_block_lab(lab)
    settings = lab.settings()
    job_id, _plaintexts, _package = lab.seal_and_publish("FILES", 7)
    real_session = _interrupt_first_transfer(monkeypatch)
    first = run_once(settings)
    assert first["status"] == "ATTENTION", first
    assert first["accounts"][0]["failed"][0]["error"]["code"] == "simulated_transfer_interruption"
    stage = settings.repository.root / ".incomplete" / job_id
    partial = stage / "files.zip.enc"
    partial_size = partial.stat().st_size
    full_size = (lab.ready_root() / job_id / "files.zip.enc").stat().st_size
    assert 0 < partial_size < full_size

    monkeypatch.setattr(worker_module, "ftps_session", real_session)
    offsets = []
    original_retr_into = FtpsClient.retr_into

    def recording_retr_into(self, relative, **kwargs):
        offsets.append(kwargs["offset"])
        return original_retr_into(self, relative, **kwargs)

    monkeypatch.setattr(FtpsClient, "retr_into", recording_retr_into)
    second = run_once(settings)
    assert second["status"] == "OK", second["accounts"][0]["failed"]
    assert offsets == [partial_size]
    verified = second["accounts"][0]["verified"][0]
    assert verified["backup_id"] == job_id
    assert verified["downloaded"] is True
    assert verified["ack"] == "written"
    assert not stage.exists()
    assert (settings.repository.root / "packages" / job_id / "files.zip.enc").stat().st_size == full_size
    assert verify_local(settings)["status"] == "OK"


def test_05_unsupported_rest_falls_back_to_full_download_after_partial_stage(monkeypatch):
    fixture = Fixture()
    lab = NeuboxLab(fixture)
    server_config = json.loads(lab.server_config_path.read_bytes())
    server_config["rest_supported"] = False
    _write_private(lab.server_config_path, json.dumps(server_config).encode())
    lab.start()
    try:
        _small_block_lab(lab)
        settings = lab.settings()
        job_id, _plaintexts, _package = lab.seal_and_publish("FILES", 7)
        real_session = _interrupt_first_transfer(monkeypatch)
        first = run_once(settings)
        assert first["status"] == "ATTENTION", first
        stage = settings.repository.root / ".incomplete" / job_id
        partial_size = (stage / "files.zip.enc").stat().st_size
        assert partial_size > 0

        monkeypatch.setattr(worker_module, "ftps_session", real_session)
        offsets = []
        original_retr_into = FtpsClient.retr_into

        def recording_retr_into(self, relative, **kwargs):
            offsets.append(kwargs["offset"])
            return original_retr_into(self, relative, **kwargs)

        monkeypatch.setattr(FtpsClient, "retr_into", recording_retr_into)
        second = run_once(settings)
        assert second["status"] == "OK", second
        assert offsets == [partial_size, 0]
        assert second["accounts"][0]["verified"][0]["backup_id"] == job_id
        assert second["accounts"][0]["verified"][0]["downloaded"] is True
        assert not stage.exists()
        assert verify_local(settings)["status"] == "OK"
    finally:
        lab.stop()
        shutil.rmtree(fixture.root, ignore_errors=True)


def test_06_unexpected_remote_entry_is_rejected_before_download_or_ack(lab):
    job_id, _plaintexts, _package = lab.seal_and_publish("FILES", 7)
    (lab.ready_root() / job_id / "unexpected.txt").write_bytes(b"unexpected")
    report = run_once(lab.settings())
    assert report["status"] == "ATTENTION", report
    assert report["verified_count"] == 0
    assert report["failed_count"] == 1
    assert report["accounts"][0]["failed"][0]["error"]["code"] == "unexpected_remote_entry"
    assert not (lab.repository / "packages" / job_id).exists()
    assert not (lab.repository / ".incomplete" / job_id).exists()
    assert not (lab.repository / "acks" / f"account-a-{job_id}.json").exists()


def test_07_remote_manifest_change_during_download_is_rejected_without_publication(lab, monkeypatch):
    job_id, _plaintexts, _package = lab.seal_and_publish("FILES", 7)
    original_download = worker_module._download_artifact
    mutated = False

    def download_then_change_manifest(*args, **kwargs):
        nonlocal mutated
        original_download(*args, **kwargs)
        if not mutated:
            mutated = True
            target = lab.ready_root() / job_id / "manifest.json"
            data = bytearray(target.read_bytes())
            data[-1] ^= 0x01
            _write_private(target, bytes(data))

    monkeypatch.setattr(worker_module, "_download_artifact", download_then_change_manifest)
    report = run_once(lab.settings())
    assert report["status"] == "ATTENTION", report
    assert report["verified_count"] == 0
    assert report["accounts"][0]["failed"][0]["error"]["code"] == "remote_changed"
    assert (lab.repository / ".incomplete" / job_id).is_dir()
    assert not (lab.repository / "packages" / job_id).exists()
    assert not (lab.repository / "acks" / f"account-a-{job_id}.json").exists()


def test_08_resigned_manifest_for_same_backup_id_is_rejected_as_collision(lab):
    job_id, _plaintexts, _package = lab.seal_and_publish("FILES", 7)
    assert run_once(lab.settings())["status"] == "OK"
    remote = lab.ready_root() / job_id
    resigned = lab.base / "resigned"
    shutil.copytree(remote, resigned)

    def mutate(manifest):
        manifest["sequence_number"] = int(manifest["sequence_number"]) + 1

    resign_package(resigned, lab.crypto.signing, mutate)
    for name in ("manifest.json", "manifest.sig"):
        _write_private(remote / name, (resigned / name).read_bytes())
    report = run_once(lab.settings())
    assert report["status"] == "ATTENTION", report
    assert report["verified_count"] == 0
    failed = report["accounts"][0]["failed"]
    assert len(failed) == 1
    assert failed[0]["backup_id"] == job_id
    assert failed[0]["error"]["code"] == "backup_collision"
    assert (lab.repository / "packages" / job_id).is_dir()
    assert (lab.repository / "acks" / f"account-a-{job_id}.json").is_file()


def _seal_publish_and_cleanup(lab, sequence: int) -> str:
    job_id, token, _sealed, package, _plaintexts, _state = seal_job(lab.fixture, lab.crypto, "FILES", sequence)
    lab.publish(job_id, package)
    _result, cleaned, error = lab.fixture.cli(
        "cleanup",
        f"--config={lab.fixture.config_path}",
        f"--job={job_id}",
        f"--token={token}",
    )
    assert error is None, cleaned
    return job_id


def test_09_sequence_replay_and_rollback_are_rejected_with_distinct_codes(lab):
    accepted_id = _seal_publish_and_cleanup(lab, 7)
    assert run_once(lab.settings())["status"] == "OK"
    replay_id = _seal_publish_and_cleanup(lab, 7)
    replay_report = run_once(lab.settings())
    assert replay_report["status"] == "ATTENTION", replay_report
    replay_failed = {item["backup_id"]: item["error"]["code"] for item in replay_report["accounts"][0]["failed"]}
    assert replay_failed == {replay_id: "sequence_replay"}
    assert replay_report["accounts"][0]["verified"][0]["backup_id"] == accepted_id

    rollback_id = _seal_publish_and_cleanup(lab, 6)
    rollback_report = run_once(lab.settings())
    assert rollback_report["status"] == "ATTENTION", rollback_report
    failed_codes = {item["backup_id"]: item["error"]["code"] for item in rollback_report["accounts"][0]["failed"]}
    assert failed_codes == {replay_id: "sequence_replay", rollback_id: "sequence_rollback"}
    for rejected_id in (replay_id, rollback_id):
        assert not (lab.repository / "packages" / rejected_id).exists()
        assert not (lab.repository / ".incomplete" / rejected_id).exists()
        assert not (lab.repository / "acks" / f"account-a-{rejected_id}.json").exists()


def test_10_untrusted_ca_is_rejected_before_download_or_ack(lab):
    wrong_ca, _wrong_cert, _wrong_key = _write_certificates(lab.base / "untrusted_tls")
    lab.config["accounts"][0]["ca_file"] = str(wrong_ca)
    _write_private(lab.config_path, json.dumps(lab.config).encode())
    job_id, _plaintexts, _package = lab.seal_and_publish("FILES", 7)
    report = run_once(lab.settings())
    assert report["status"] == "ATTENTION", report
    assert report["account_failure_count"] == 1
    account = report["accounts"][0]
    assert account["status"] == "FAILED"
    assert account["error"]["code"] == "tls_verification_failed"
    assert not (lab.repository / "packages" / job_id).exists()
    assert not (lab.repository / ".incomplete" / job_id).exists()
    assert not (lab.repository / "acks" / f"account-a-{job_id}.json").exists()


def test_11_repository_quota_exceeded_is_rejected_before_staging_or_ack(lab):
    lab.config["repository"]["max_bytes"] = 100
    lab.config["repository"]["reserve_bytes"] = 0
    _write_private(lab.config_path, json.dumps(lab.config).encode())
    job_id, _plaintexts, _package = lab.seal_and_publish("FILES", 7)
    report = run_once(lab.settings())
    assert report["status"] == "ATTENTION", report
    assert report["verified_count"] == 0
    assert report["failed_count"] == 1
    assert report["accounts"][0]["failed"][0]["error"]["code"] == "storage_quota_exceeded"
    assert not (lab.repository / "packages" / job_id).exists()
    assert not (lab.repository / ".incomplete" / job_id).exists()
    assert not (lab.repository / "acks" / f"account-a-{job_id}.json").exists()
