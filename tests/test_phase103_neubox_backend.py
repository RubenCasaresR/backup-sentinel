"""Phase 10.3 backend integration tests for the isolated NEUBOX lab."""

from __future__ import annotations

import io
import json
import os
import shutil
import sqlite3
import stat
import sys
import uuid
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_neubox_end_to_end import NeuboxLab
from test_phase1032_php_core import Fixture
from test_phase10332_crypto import write_private

from backend.app.lab.neubox import (
    create_restore_request,
    execute_restore,
    list_neubox_artifacts,
    main,
    prepare_neubox_lab,
    restore_status,
    sync_neubox_packages,
    verify_neubox_packages,
    verify_restore,
)
from backend.app.lab.neubox_workspace import NeuboxLabWorkspace
from backend.app.lab.workspace import LabError

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def neubox_env():
    fixture = Fixture()
    workspace_root = ROOT / ".lab" / f"neubox-test-{uuid.uuid4().hex[:12]}"
    lab = NeuboxLab(fixture, workspace_root=workspace_root)
    lab.start()
    workspace = NeuboxLabWorkspace.from_environment(str(workspace_root))
    recovery_key = fixture.private / "recovery.secret"
    write_private(recovery_key, lab.crypto.recipient_secret)
    try:
        yield lab, workspace, recovery_key
    finally:
        lab.stop()
        shutil.rmtree(fixture.root, ignore_errors=True)
        shutil.rmtree(workspace_root, ignore_errors=True)


def _prepare(lab, workspace, recovery_key):
    prepared = prepare_neubox_lab(
        workspace,
        worker_config=lab.config_path,
        recovery_key_file=recovery_key,
        authorized=True,
    )
    assert prepared["status"] == "PREPARED", prepared
    assert stat.S_IMODE(os.stat(workspace.trust_metadata).st_mode) == 0o600
    assert stat.S_IMODE(os.stat(workspace.recovery_key).st_mode) == 0o600
    return prepared


def _db_rows(workspace, query, parameters=()):
    connection = sqlite3.connect(workspace.database_path)
    connection.row_factory = sqlite3.Row
    try:
        return [dict(row) for row in connection.execute(query, parameters).fetchall()]
    finally:
        connection.close()


def _expected_zip(plaintext: bytes):
    with zipfile.ZipFile(io.BytesIO(plaintext)) as archive:
        return {
            info.filename: (archive.read(info.filename), stat.S_IFMT(info.external_attr >> 16) & 0o170000)
            for info in archive.infolist()
            if not info.is_dir()
        }


def test_backend_sync_registers_catalog_idempotently_and_restores_files(neubox_env):
    lab, workspace, recovery_key = neubox_env
    job_id, plaintexts, _package = lab.seal_and_publish("FILES", 7)
    _prepare(lab, workspace, recovery_key)
    synced = sync_neubox_packages(workspace, worker_config=lab.config_path, authorized=True)
    assert synced["status"] == "OK", json.dumps(synced, indent=2, default=str)
    assert synced["registered_count"] == 1
    assert synced["failed_count"] == 0
    assert synced["gaps"] == [
        {
            "site_id": "site_fixture",
            "source_id": "source_fixture",
            "agent_id": "agent_fixture",
            "max_verified_sequence": 7,
            "missing_sequences": [1, 2, 3, 4, 5, 6],
        }
    ]
    package = synced["packages"][0]
    assert package["artifact_id"] == job_id
    assert package["backup_type"] == "FILES"
    assert package["registered"] is True
    assert package["catalog_status"] == "VERIFIED"
    assert package["execution_mode"] == "LOCAL_LAB"

    artifacts = list_neubox_artifacts(workspace)
    assert artifacts["count"] == 1
    artifact = artifacts["artifacts"][0]
    assert artifact["id"] == job_id
    assert artifact["eligible_for_local_restore"] is True
    assert artifact["job_status"] == "COMPLETED"
    artifact_rows = _db_rows(workspace, "SELECT * FROM backup_artifacts")
    assert len(artifact_rows) == 1
    assert artifact_rows[0]["execution_mode"] == "LOCAL_LAB"
    assert artifact_rows[0]["catalog_status"] == "VERIFIED"
    assert artifact_rows[0]["verification_status"] == "VERIFIED"
    storage = _db_rows(workspace, "SELECT * FROM storage_locations")
    assert storage[0]["operation_mode"] == "LOCAL_LAB"
    assert storage[0]["backup_bytes"] == package["manifest_size"]
    audits = _db_rows(workspace, "SELECT action, entity_type, details FROM audit_events")
    assert [row["action"] for row in audits] == ["neubox.package_registered"]
    assert json.loads(audits[0]["details"])["database_executed"] is False

    repeated = sync_neubox_packages(workspace, worker_config=lab.config_path, authorized=True)
    assert repeated["status"] == "OK", repeated
    assert repeated["registered_count"] == 0
    assert repeated["reused_count"] == 1
    assert list_neubox_artifacts(workspace)["count"] == 1
    assert len(_db_rows(workspace, "SELECT id FROM backup_jobs")) == 1
    assert len(_db_rows(workspace, "SELECT id FROM audit_events")) == 1

    verified_packages = verify_neubox_packages(workspace)
    assert verified_packages["status"] == "OK", verified_packages
    assert verified_packages["verified_count"] == 1

    request = create_restore_request(workspace, artifact_id=job_id, destination="restore/files-a", authorized=True)
    assert request["status"] == "REQUESTED"
    assert request["created"] is True
    reused_request = create_restore_request(workspace, artifact_id=job_id, destination="restore/files-a", authorized=True)
    assert reused_request["reused"] is True
    assert reused_request["id"] == request["id"]

    executed = execute_restore(workspace, request_id=request["id"], authorized=True)
    assert executed["status"] == "COMPLETED", executed
    assert executed["files_restored"] == len(_expected_zip(plaintexts["files.zip"]))
    assert executed["database_executed"] is False
    assert executed["verification"]["tree_matches_manifest"] is True
    assert executed["verification"]["permissions"] == "VERIFIED"
    destination = workspace.restored / "restore" / "files-a"
    assert destination.is_dir() and not destination.is_symlink()
    expected = _expected_zip(plaintexts["files.zip"])
    actual = {}
    for directory, _dirs, files in os.walk(destination):
        for name in files:
            path = Path(directory) / name
            actual[path.relative_to(destination).as_posix()] = path.read_bytes()
            assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    assert actual == {name: content for name, (content, _kind) in expected.items()}
    assert not list(workspace.staging.glob("neubox-*"))
    rows = _db_rows(workspace, "SELECT status, verification_result, files_restored, recovery_report_reference FROM restore_requests")
    assert rows[0]["status"] == "COMPLETED"
    assert rows[0]["verification_result"] == "VERIFIED"
    assert rows[0]["files_restored"] == executed["files_restored"]
    artifact_row = _db_rows(workspace, "SELECT catalog_status, recovery_status FROM backup_artifacts")[0]
    assert artifact_row["catalog_status"] == "RESTORED"
    assert artifact_row["recovery_status"] == "COMPLETED"

    verified = verify_restore(workspace, request_id=request["id"])
    assert verified["status"] == "PASS", verified
    repeated_execute = execute_restore(workspace, request_id=request["id"], authorized=True)
    assert repeated_execute["reused"] is True
    assert repeated_execute["executed"] is False
    status = restore_status(workspace)
    assert status["request_count"] == 1
    assert status["requests_by_status"] == {"COMPLETED": 1}
    assert status["requests"][0]["report_present"] is True
    assert status["database_executed"] is False
    audit_actions = [row["action"] for row in _db_rows(workspace, "SELECT action FROM audit_events")]
    assert sorted(audit_actions) == sorted(
        [
            "neubox.package_registered",
            "neubox.restore.requested",
            "neubox.restore.completed",
        ]
    )


def test_full_package_restores_files_without_executing_database(neubox_env):
    lab, workspace, recovery_key = neubox_env
    job_id, plaintexts, _package = lab.seal_and_publish("FULL", 8)
    _prepare(lab, workspace, recovery_key)
    synced = sync_neubox_packages(workspace, worker_config=lab.config_path, authorized=True)
    assert synced["status"] == "OK", synced
    artifact = list_neubox_artifacts(workspace)["artifacts"][0]
    assert artifact["backup_type"] == "FULL"
    assert set(synced["packages"][0]["artifacts"]) == {"files.zip.enc", "database.sql.enc"}

    request = create_restore_request(workspace, artifact_id=job_id, destination="restore/full-a", authorized=True)
    executed = execute_restore(workspace, request_id=request["id"], authorized=True)
    assert executed["status"] == "COMPLETED", executed
    assert executed["files_restored"] == len(_expected_zip(plaintexts["files.zip"]))
    assert executed["database_executed"] is False
    report = json.loads((workspace.reports / f"{request['id']}.json").read_text())
    assert report["database_handling"]["executed"] is False
    assert report["database_handling"]["database_artifact_present"] is True
    assert report["database_handling"]["database_restored"] is False
    assert report["database_executed"] is False
    assert report["source_independence"]["origin_ftps_used"] is False
    assert not list(workspace.staging.glob("neubox-*"))
    assert not list(workspace.restored.rglob("database.sql*"))


def test_database_only_package_fails_explicitly_without_restore(neubox_env):
    lab, workspace, recovery_key = neubox_env
    job_id, _plaintexts, _package = lab.seal_and_publish("DATABASE", 9)
    _prepare(lab, workspace, recovery_key)
    synced = sync_neubox_packages(workspace, worker_config=lab.config_path, authorized=True)
    assert synced["status"] == "OK", synced
    assert synced["packages"][0]["backup_type"] == "DATABASE"
    assert synced["packages"][0]["artifacts"] == ["database.sql.enc"]
    request = create_restore_request(workspace, artifact_id=job_id, destination="restore/db-only", authorized=True)
    executed = execute_restore(workspace, request_id=request["id"], authorized=True)
    assert executed["status"] == "FAILED"
    assert executed["failure_code"] == "database_only_restore_unsupported"
    assert executed["database_executed"] is False
    assert not (workspace.restored / "restore" / "db-only").exists()
    rows = _db_rows(workspace, "SELECT status, verification_result, failure_code FROM restore_requests")
    assert rows[0]["status"] == "FAILED"
    assert rows[0]["verification_result"] == "FAILED"
    assert rows[0]["failure_code"] == "database_only_restore_unsupported"
    artifact_row = _db_rows(workspace, "SELECT recovery_status FROM backup_artifacts")[0]
    assert artifact_row["recovery_status"] == "FAILED"
    assert not list(workspace.staging.glob("neubox-*"))
    audit_actions = [row["action"] for row in _db_rows(workspace, "SELECT action FROM audit_events")]
    assert sorted(audit_actions) == sorted(
        [
            "neubox.package_registered",
            "neubox.restore.requested",
            "neubox.restore.failed",
        ]
    )


def test_store_tampering_fails_restore_without_destination_or_plaintext(neubox_env):
    lab, workspace, recovery_key = neubox_env
    job_id, _plaintexts, _package = lab.seal_and_publish("FILES", 10)
    _prepare(lab, workspace, recovery_key)
    synced = sync_neubox_packages(workspace, worker_config=lab.config_path, authorized=True)
    assert synced["status"] == "OK", synced
    stored = workspace.packages / job_id / "files.zip.enc"
    data = bytearray(stored.read_bytes())
    data[len(data) // 2] ^= 0x01
    stored.write_bytes(bytes(data))
    os.chmod(stored, 0o600)
    request = create_restore_request(workspace, artifact_id=job_id, destination="restore/tampered", authorized=True)
    executed = execute_restore(workspace, request_id=request["id"], authorized=True)
    assert executed["status"] == "FAILED"
    assert executed["failure_code"] == "package_verification_failed"
    assert executed["database_executed"] is False
    assert not (workspace.restored / "restore" / "tampered").exists()
    assert not list(workspace.staging.glob("neubox-*"))
    assert _db_rows(workspace, "SELECT status FROM restore_requests")[0]["status"] == "FAILED"


def test_prepare_requires_explicit_hold_authorization_and_rejects_wrong_repository(neubox_env):
    lab, workspace, recovery_key = neubox_env
    with pytest.raises(LabError) as error:
        prepare_neubox_lab(workspace, worker_config=lab.config_path, recovery_key_file=recovery_key)
    assert error.value.code == "hold_active"
    wrong = json.loads(Path(lab.config_path).read_text())
    wrong["repository"]["root"] = str(workspace.staging / "elsewhere")
    wrong_path = lab.fixture.private / "wrong-receiver.json"
    write_private(wrong_path, json.dumps(wrong).encode())
    with pytest.raises(LabError) as error:
        prepare_neubox_lab(workspace, worker_config=wrong_path, recovery_key_file=recovery_key, authorized=True)
    assert error.value.code == "repository_mismatch"
    assert not workspace.trust_metadata.exists()
    assert not workspace.recovery_key.exists()


def test_cli_runs_prepare_sync_restore_and_verify_with_json_and_exit_codes(neubox_env, capsys):
    lab, workspace, recovery_key = neubox_env
    job_id, _plaintexts, _package = lab.seal_and_publish("FILES", 11)

    code = main(["--root", str(workspace.root), "status"])
    captured = capsys.readouterr()
    assert code == 0
    assert json.loads(captured.out)["status"] == "OK"
    assert not captured.err

    code = main(
        [
            "--root",
            str(workspace.root),
            "prepare",
            "--worker-config",
            str(lab.config_path),
            "--recovery-key",
            str(recovery_key),
        ]
    )
    captured = capsys.readouterr()
    assert code == 2 and not captured.out
    assert json.loads(captured.err)["code"] == "hold_active"
    assert not workspace.trust_metadata.exists()

    for arguments in (
        ("sync", "--worker-config", str(lab.config_path)),
        ("request", "--artifact-id", str(uuid.uuid4()), "--destination", "restore/no-hold"),
        ("execute", "--request-id", str(uuid.uuid4())),
    ):
        code = main(["--root", str(workspace.root), *arguments])
        captured = capsys.readouterr()
        assert code == 2 and not captured.out
        assert json.loads(captured.err)["code"] == "hold_active"

    code = main(
        [
            "--root",
            str(workspace.root),
            "prepare",
            "--worker-config",
            str(lab.config_path),
            "--recovery-key",
            str(recovery_key),
            "--authorized",
        ]
    )
    captured = capsys.readouterr()
    assert code == 0 and not captured.err
    assert json.loads(captured.out)["status"] == "PREPARED"

    code = main(
        [
            "--root",
            str(workspace.root),
            "sync",
            "--worker-config",
            str(lab.config_path),
            "--authorized",
        ]
    )
    captured = capsys.readouterr()
    synced = json.loads(captured.out)
    assert code == 0 and not captured.err and synced["status"] == "OK", synced
    assert synced["registered_count"] == 1
    assert synced["packages"][0]["artifact_id"] == job_id

    code = main(["--root", str(workspace.root), "artifacts"])
    captured = capsys.readouterr()
    artifacts = json.loads(captured.out)
    assert code == 0 and not captured.err
    assert artifacts["count"] == 1 and artifacts["artifacts"][0]["id"] == job_id

    code = main(["--root", str(workspace.root), "verify-packages"])
    captured = capsys.readouterr()
    assert code == 0 and not captured.err
    assert json.loads(captured.out)["status"] == "OK"

    code = main(
        [
            "--root",
            str(workspace.root),
            "request",
            "--artifact-id",
            job_id,
            "--destination",
            "restore/cli-a",
            "--authorized",
        ]
    )
    captured = capsys.readouterr()
    request = json.loads(captured.out)
    assert code == 0 and not captured.err and request["status"] == "REQUESTED"
    request_id = request["id"]

    code = main(
        [
            "--root",
            str(workspace.root),
            "execute",
            "--request-id",
            request_id,
            "--authorized",
        ]
    )
    captured = capsys.readouterr()
    executed = json.loads(captured.out)
    assert code == 0 and not captured.err and executed["status"] == "COMPLETED", executed
    assert executed["files_restored"] > 0
    assert executed["database_executed"] is False

    code = main(["--root", str(workspace.root), "verify", "--request-id", request_id])
    captured = capsys.readouterr()
    verified = json.loads(captured.out)
    assert code == 0 and not captured.err and verified["status"] == "PASS"
    assert verified["package_verified"] is True and verified["ack_verified"] is True

    code = main(["--root", str(workspace.root), "status"])
    captured = capsys.readouterr()
    status = json.loads(captured.out)
    assert code == 0 and not captured.err
    assert status["request_count"] == 1
    assert status["requests_by_status"] == {"COMPLETED": 1}
    assert recovery_key.read_bytes() not in json.dumps(status).encode()


def test_tampered_ack_fails_package_verification_and_restore(neubox_env):
    lab, workspace, recovery_key = neubox_env
    job_id, _plaintexts, _package = lab.seal_and_publish("FILES", 12)
    _prepare(lab, workspace, recovery_key)
    assert sync_neubox_packages(workspace, worker_config=lab.config_path, authorized=True)["status"] == "OK"
    signature_path = workspace.acks / f"account-a-{job_id}.sig"
    data = bytearray(signature_path.read_bytes())
    data[0] ^= 0x01
    signature_path.write_bytes(bytes(data))
    os.chmod(signature_path, 0o600)

    verified = verify_neubox_packages(workspace)
    assert verified["status"] == "ATTENTION"
    assert verified["verified_count"] == 0
    assert verified["failed"][0]["error"]["code"] == "ack_invalid"

    request = create_restore_request(workspace, artifact_id=job_id, destination="restore/bad-ack", authorized=True)
    executed = execute_restore(workspace, request_id=request["id"], authorized=True)
    assert executed["status"] == "FAILED"
    assert executed["failure_code"] == "ack_invalid"
    assert executed["database_executed"] is False
    assert not (workspace.restored / "restore" / "bad-ack").exists()
    assert not list(workspace.staging.glob("neubox-*"))


def test_missing_recovery_key_fails_restore_without_decrypting(neubox_env):
    lab, workspace, recovery_key = neubox_env
    job_id, _plaintexts, _package = lab.seal_and_publish("FILES", 13)
    _prepare(lab, workspace, recovery_key)
    assert sync_neubox_packages(workspace, worker_config=lab.config_path, authorized=True)["status"] == "OK"
    workspace.recovery_key.unlink()
    request = create_restore_request(workspace, artifact_id=job_id, destination="restore/no-key", authorized=True)
    executed = execute_restore(workspace, request_id=request["id"], authorized=True)
    assert executed["status"] == "FAILED"
    assert executed["failure_code"] == "recovery_key_missing"
    assert not (workspace.restored / "restore" / "no-key").exists()
    assert not list(workspace.staging.glob("neubox-*"))


def test_existing_destination_and_symlinked_parent_are_never_overwritten(neubox_env):
    lab, workspace, recovery_key = neubox_env
    job_id, _plaintexts, _package = lab.seal_and_publish("FILES", 14)
    _prepare(lab, workspace, recovery_key)
    assert sync_neubox_packages(workspace, worker_config=lab.config_path, authorized=True)["status"] == "OK"
    restore_root = workspace.restored / "restore"
    restore_root.mkdir(mode=0o700, exist_ok=True)
    os.chmod(restore_root, 0o700)
    occupied = restore_root / "occupied"
    occupied.mkdir(mode=0o700)
    marker = occupied / "keep.txt"
    marker.write_text("keep\n", encoding="utf-8")
    os.chmod(marker, 0o600)
    existing_request = create_restore_request(
        workspace, artifact_id=job_id, destination="restore/occupied", authorized=True
    )
    with pytest.raises(LabError) as error:
        execute_restore(workspace, request_id=existing_request["id"], authorized=True)
    assert error.value.code == "destination_already_exists"
    assert marker.read_text(encoding="utf-8") == "keep\n"

    outside = lab.fixture.root / "outside"
    outside.mkdir(mode=0o700)
    link = restore_root / "escape"
    os.symlink(outside, link)
    request = create_restore_request(
        workspace, artifact_id=job_id, destination="restore/escape/pwned", authorized=True
    )
    with pytest.raises(LabError) as error:
        execute_restore(workspace, request_id=request["id"], authorized=True)
    assert error.value.code == "unsafe_restore_destination"
    assert list(outside.iterdir()) == []
    link.unlink()


def test_verify_restore_detects_destination_tampering_and_prepare_conflicts(neubox_env):
    lab, workspace, recovery_key = neubox_env
    job_id, _plaintexts, _package = lab.seal_and_publish("FILES", 15)
    _prepare(lab, workspace, recovery_key)
    assert sync_neubox_packages(workspace, worker_config=lab.config_path, authorized=True)["status"] == "OK"
    other_key = lab.fixture.private / "other-recovery.secret"
    write_private(other_key, bytes(reversed(lab.crypto.recipient_secret)))
    with pytest.raises(LabError) as error:
        prepare_neubox_lab(workspace, worker_config=lab.config_path, recovery_key_file=other_key, authorized=True)
    assert error.value.code == "trust_conflict"
    assert workspace.recovery_key.read_bytes() == lab.crypto.recipient_secret

    request = create_restore_request(workspace, artifact_id=job_id, destination="restore/verify-a", authorized=True)
    executed = execute_restore(workspace, request_id=request["id"], authorized=True)
    assert executed["status"] == "COMPLETED", executed
    destination = workspace.restored / "restore" / "verify-a"
    restored_file = next(
        path for path in destination.rglob("*") if path.is_file() and path.stat().st_size > 0
    )
    original = restored_file.read_bytes()
    restored_file.write_bytes(bytes([original[0] ^ 0xFF]) + original[1:])
    os.chmod(restored_file, 0o600)
    with pytest.raises(LabError) as error:
        verify_restore(workspace, request_id=request["id"])
    assert error.value.code == "restore_checksum_mismatch"
