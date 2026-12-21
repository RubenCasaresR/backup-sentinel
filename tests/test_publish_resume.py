import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from php_native import PHP_EXE, native_php_command, native_php_env
from test_phase1032_php_core import AGENT_BIN, Fixture, _chmod
from test_phase10332_crypto import (
    JOB_B,
    CryptoFixture,
    seal_job,
    write_private,
)

from sentinel_neubox.protocol import canonical_json_document
from sentinel_neubox.verify import PackageVerifier

REPO = Path(__file__).resolve().parents[1]
HELPER = REPO / "agent" / "php" / "tests" / "publication_helper.php"
DUMP_MARKER = (
    b"CREATE TABLE users (id INT);\n"
    b"-- Dump completed on 2026-12-17 12:00:00\n"
)


@pytest.fixture
def fixture():
    f = Fixture()
    try:
        yield f
    finally:
        shutil.rmtree(f.root, ignore_errors=True)


def state_file(fixture, job_id):
    return fixture.state / "jobs" / job_id / "state.json"


def load_state(fixture, job_id):
    return json.loads(state_file(fixture, job_id).read_text(encoding="utf-8"))


def rewrite_state(fixture, job_id, mutate):
    state = load_state(fixture, job_id)
    mutate(state)
    write_private(state_file(fixture, job_id), canonical_json_document(state, max_depth=24))


def audit_events(fixture):
    return [
        json.loads(line)
        for line in fixture.audit_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def published_events(fixture):
    return [event for event in audit_events(fixture) if event["event"] == "job.published"]


def resume_cli(fixture, job_id, expect=0, env_extra=None):
    return fixture.cli(
        "resume-publish",
        f"--config={fixture.config_path}",
        f"--job={job_id}",
        expect=expect,
        env_extra=env_extra,
    )


def cleanup_release(fixture, job_id, token):
    _, cleaned, error = fixture.cli(
        "cleanup",
        f"--config={fixture.config_path}",
        f"--job={job_id}",
        f"--token={token}",
    )
    assert error is None, cleaned
    assert cleaned["state"] == "sealed_private"
    assert cleaned["artifacts_preserved"] is True
    assert cleaned["lock_released"] is True
    assert not fixture.lock_dir().exists()


def sealed_job_cleaned(fixture, backup_type="FILES", sequence=7):
    crypto = CryptoFixture(fixture)
    job_id, token, sealed, package, plaintexts, _ = seal_job(
        fixture, crypto, backup_type, sequence
    )
    cleanup_release(fixture, job_id, token)
    return crypto, job_id, sealed, package, plaintexts


def ready_root(fixture):
    return fixture.transfer / "ready"


def published_dir(fixture, job_id):
    return ready_root(fixture) / job_id


def assert_no_candidates(fixture, job_id):
    assert list(fixture.staging_dir(job_id).glob(".publishing.*")) == []


def assert_private_tree(directory, expected_names):
    assert directory.is_dir() and not directory.is_symlink()
    assert stat.S_IMODE(os.stat(directory).st_mode) == 0o700
    assert set(os.listdir(directory)) == set(expected_names)
    for name in expected_names:
        path = directory / name
        assert path.is_file() and not path.is_symlink()
        assert stat.S_IMODE(os.stat(path).st_mode) == 0o600


def verify_python_offline(crypto, package, job_id, backup_type, sequence):
    verifier = PackageVerifier(trusted_keys=crypto.trusted_tuple)
    return verifier.verify(
        package,
        expected_job_id=job_id,
        expected_type=backup_type,
        expected_sequence=sequence,
        expected_identity=("site_fixture", "source_fixture", "agent_fixture"),
    )


def setup_exact_incident(fixture):
    crypto = CryptoFixture(fixture)

    _, first, error = fixture.prepare("FILES")
    assert error is None, first
    _, first_sealed, error = fixture.cli(
        "seal-auto",
        f"--config={fixture.config_path}",
        f"--job={first['job_id']}",
        f"--token={first['token']}",
    )
    assert error is None, first_sealed
    assert first_sealed["sequence_number"] == 1
    cleanup_release(fixture, first["job_id"], first["token"])

    secret = "RESUME_PLAINTEXT_SECRET_8a1f0c2d"
    (fixture.source / "site" / "resume-secret.txt").write_text(secret + "\n", encoding="utf-8")

    _, prepared, error = fixture.prepare("FULL")
    assert error is None, prepared
    job_id = prepared["job_id"]
    token = prepared["token"]
    fixture.write_dump_result(job_id, DUMP_MARKER)
    _, finalized, error = fixture.cli(
        "finalize",
        f"--config={fixture.config_path}",
        f"--job={job_id}",
        f"--token={token}",
    )
    assert error is None, finalized
    assert finalized["state"] == "capture_complete_private"
    _, sealed, error = fixture.cli(
        "seal-auto",
        f"--config={fixture.config_path}",
        f"--job={job_id}",
        f"--token={token}",
    )
    assert error is None, sealed
    assert sealed["state"] == "sealed_private"
    assert sealed["sequence_number"] == 2
    assert sealed["encrypted"] is True
    assert sealed["signed"] is True

    _chmod(fixture.transfer, 0o755)
    _, _, error = fixture.cli(
        "publish",
        f"--config={fixture.config_path}",
        f"--job={job_id}",
        f"--token={token}",
        expect=3,
    )
    assert error["error"]["code"] == "publication_path_invalid"
    assert load_state(fixture, job_id)["state"] == "sealed_private"
    assert fixture.lock_dir().exists()

    cleanup_release(fixture, job_id, token)
    assert not fixture.work_dir(job_id).exists()
    assert (fixture.staging_dir(job_id) / "sealed" / "manifest.json").is_file()
    _chmod(fixture.transfer, 0o700)
    return crypto, job_id, sealed, secret


def test_exact_incident_full_sequence_two_resume_and_idempotent_retry(fixture):
    crypto, job_id, sealed, secret = setup_exact_incident(fixture)
    sequence_path = fixture.state / "sequence.json"
    sequence_before = sequence_path.read_bytes()
    assert json.loads(sequence_before)["last_sequence"] == 2
    assert json.loads(sequence_before)["last_job_id"] == job_id
    state_before = state_file(fixture, job_id).read_bytes()
    source = fixture.staging_dir(job_id) / "sealed"
    expected_names = {"manifest.json", "manifest.sig", "files.zip.enc", "database.sql.enc"}
    assert_private_tree(source, expected_names)
    source_bytes = {name: (source / name).read_bytes() for name in expected_names}
    sealed_summary = sealed["sealed"]

    _, published, error = resume_cli(fixture, job_id)
    assert error is None, published
    assert published["ok"] is True
    assert published["command"] == "resume-publish"
    assert published["job_id"] == job_id
    assert published["type"] == "FULL"
    assert published["state"] == "published"
    assert published["already_published"] is False
    assert published["publishable"] is False
    assert published["encrypted"] is True
    assert published["signed"] is True
    publication = published["publication"]
    assert publication["verified"] is True
    assert publication["backend"] == "shared_directory_lab"
    assert publication["publication_dir"] == f"ready/{job_id}"
    assert publication["sequence_number"] == 2
    assert publication["manifest_sha256"] == sealed_summary["manifest_sha256"]
    assert publication["signature_sha256"] == sealed_summary["signature_sha256"]

    target = published_dir(fixture, job_id)
    assert stat.S_IMODE(os.stat(ready_root(fixture)).st_mode) == 0o700
    assert_private_tree(target, expected_names)
    assert {name: (target / name).read_bytes() for name in expected_names} == source_bytes
    assert_private_tree(source, expected_names)
    assert not fixture.lock_dir().exists()
    assert not fixture.work_dir(job_id).exists()
    assert_no_candidates(fixture, job_id)
    assert sequence_path.read_bytes() == sequence_before
    state_after = load_state(fixture, job_id)
    assert state_after["state"] == "published"
    assert state_after["publication"] == publication
    assert state_after["cleanup"]["artifacts_preserved"] is True
    assert state_after["sealed"] == json.loads(state_before)["sealed"]
    assert verify_python_offline(crypto, target, job_id, "FULL", 2)["verified"] is True

    events = published_events(fixture)
    assert len(events) == 1
    assert events[0]["context"]["resumed"] is True
    assert events[0]["context"]["already_published"] is False
    assert events[0]["context"]["sequence_number"] == 2
    observable = json.dumps(published) + fixture.audit_path.read_text(encoding="utf-8")
    assert secret not in observable
    assert b"fixture-pass-123456" not in b"".join(
        path.read_bytes() for path in target.iterdir() if path.is_file()
    )

    original_inode = os.stat(target).st_ino
    target_bytes = {name: (target / name).read_bytes() for name in expected_names}
    state_bytes = state_file(fixture, job_id).read_bytes()
    _, second, error = resume_cli(fixture, job_id)
    assert error is None, second
    assert second["command"] == "resume-publish"
    assert second["already_published"] is True
    assert second["state"] == "published"
    assert second["publication"] == publication
    assert os.stat(target).st_ino == original_inode
    assert {name: (target / name).read_bytes() for name in expected_names} == target_bytes
    assert state_file(fixture, job_id).read_bytes() == state_bytes
    assert sequence_path.read_bytes() == sequence_before
    assert not fixture.lock_dir().exists()
    assert_no_candidates(fixture, job_id)
    events = published_events(fixture)
    assert [event["context"]["already_published"] for event in events] == [False, True]
    assert all(event["context"]["resumed"] is True for event in events)


def test_resume_rejects_incomplete_job_without_leaking_lock(fixture):
    _, prepared, error = fixture.prepare("FILES")
    assert error is None, prepared
    _, cleaned, error = fixture.cli(
        "cleanup",
        f"--config={fixture.config_path}",
        f"--job={prepared['job_id']}",
        f"--token={prepared['token']}",
    )
    assert error is None, cleaned
    assert cleaned["state"] == "capture_complete_private"
    assert not fixture.lock_dir().exists()
    before = state_file(fixture, prepared["job_id"]).read_bytes()

    _, _, error = resume_cli(fixture, prepared["job_id"], expect=7)
    assert error["error"]["code"] == "state_conflict"
    assert state_file(fixture, prepared["job_id"]).read_bytes() == before
    assert not fixture.lock_dir().exists()
    assert not ready_root(fixture).exists()
    assert not (fixture.state / "sequence.json").exists()


def test_resume_rejects_tampered_ciphertext_and_retries_after_restore(fixture):
    crypto, job_id, _sealed, package, _ = sealed_job_cleaned(fixture, "FILES", 7)
    artifact = package / "files.zip.enc"
    original = artifact.read_bytes()
    changed = bytearray(original)
    changed[-1] ^= 0x01
    write_private(artifact, bytes(changed))
    before = state_file(fixture, job_id).read_bytes()

    _, _, error = resume_cli(fixture, job_id, expect=1)
    assert error["error"]["code"] == "package_verification_failed"
    assert load_state(fixture, job_id)["state"] == "sealed_private"
    assert state_file(fixture, job_id).read_bytes() == before
    assert not fixture.lock_dir().exists()
    assert not ready_root(fixture).exists()
    assert_no_candidates(fixture, job_id)
    assert artifact.read_bytes() == bytes(changed)

    write_private(artifact, original)
    _, published, error = resume_cli(fixture, job_id)
    assert error is None, published
    assert published["already_published"] is False
    verify_python_offline(crypto, published_dir(fixture, job_id), job_id, "FILES", 7)
    assert not fixture.lock_dir().exists()
    assert (package / "files.zip.enc").read_bytes() == original


def test_resume_rejects_signature_identity_sequence_and_metadata_tampering(fixture):
    _crypto, job_id, _sealed, package, _ = sealed_job_cleaned(fixture, "FILES", 7)
    original_state = state_file(fixture, job_id).read_bytes()
    signature_path = package / "manifest.sig"
    original_signature = signature_path.read_bytes()

    changed_signature = bytearray(original_signature)
    changed_signature[0] ^= 0x01
    write_private(signature_path, bytes(changed_signature))
    _, _, error = resume_cli(fixture, job_id, expect=1)
    assert error["error"]["code"] == "signature_invalid"
    assert not fixture.lock_dir().exists()
    assert not ready_root(fixture).exists()
    write_private(signature_path, original_signature)

    def set_backup_id(state):
        state["sealed"]["backup_id"] = JOB_B

    rewrite_state(fixture, job_id, set_backup_id)
    _, _, error = resume_cli(fixture, job_id, expect=1)
    assert error["error"]["code"] == "package_verification_failed"
    assert not fixture.lock_dir().exists()
    assert not ready_root(fixture).exists()
    write_private(state_file(fixture, job_id), original_state)

    def set_sequence(state):
        state["sealed"]["sequence_number"] = 8

    rewrite_state(fixture, job_id, set_sequence)
    _, _, error = resume_cli(fixture, job_id, expect=1)
    assert error["error"]["code"] in {"manifest_invalid", "package_verification_failed"}
    assert not fixture.lock_dir().exists()
    assert not ready_root(fixture).exists()
    write_private(state_file(fixture, job_id), original_state)

    def corrupt_metadata_summary(state):
        state["metadata"]["metadata_sha256"] = "0" * 64

    rewrite_state(fixture, job_id, corrupt_metadata_summary)
    _, _, error = resume_cli(fixture, job_id, expect=1)
    assert error["error"]["code"] == "metadata_invalid"
    assert not fixture.lock_dir().exists()
    assert not ready_root(fixture).exists()
    write_private(state_file(fixture, job_id), original_state)

    _, published, error = resume_cli(fixture, job_id)
    assert error is None, published
    assert published["publication"]["sequence_number"] == 7
    assert not fixture.lock_dir().exists()
    assert not (fixture.state / "sequence.json").exists()


def test_resume_preserves_existing_target_collision_without_overwrite(fixture):
    _crypto, job_id, _sealed, _package, _ = sealed_job_cleaned(fixture, "FILES", 7)
    before = state_file(fixture, job_id).read_bytes()
    ready = ready_root(fixture)
    ready.mkdir(mode=0o700)
    _chmod(ready, 0o700)
    target = published_dir(fixture, job_id)
    target.mkdir(mode=0o700)
    _chmod(target, 0o700)
    sentinel = target / "unexpected.txt"
    write_private(sentinel, b"do-not-overwrite")
    original_inode = os.stat(target).st_ino

    _, _, error = resume_cli(fixture, job_id, expect=7)
    assert error["error"]["code"] == "publish_target_exists"
    assert not fixture.lock_dir().exists()
    assert state_file(fixture, job_id).read_bytes() == before
    assert load_state(fixture, job_id)["state"] == "sealed_private"
    assert os.stat(target).st_ino == original_inode
    assert set(os.listdir(target)) == {"unexpected.txt"}
    assert sentinel.read_bytes() == b"do-not-overwrite"
    assert_no_candidates(fixture, job_id)

    shutil.rmtree(target)
    _, published, error = resume_cli(fixture, job_id)
    assert error is None, published
    assert published["already_published"] is False
    assert published_dir(fixture, job_id).is_dir()
    assert not fixture.lock_dir().exists()


def test_resume_reconciles_valid_already_promoted_target_without_touching_it(fixture):
    _crypto, job_id, _sealed, _package, _ = sealed_job_cleaned(fixture, "FILES", 7)
    result = subprocess.run(
        [
            str(PHP_EXE),
            str(HELPER),
            "publish",
            f"--config={fixture.config_path}",
            f"--job={job_id}",
        ],
        check=False,
        capture_output=True,
        text=True,
        env=native_php_env(),
    )
    assert result.returncode == 0, result.stdout + result.stderr
    helper_payload = json.loads(result.stdout.strip().splitlines()[-1])
    assert helper_payload["already_published"] is False
    target = published_dir(fixture, job_id)
    original_inode = os.stat(target).st_ino
    original_bytes = {name: (target / name).read_bytes() for name in os.listdir(target)}
    assert load_state(fixture, job_id)["state"] == "sealed_private"

    _, published, error = resume_cli(fixture, job_id)
    assert error is None, published
    assert published["already_published"] is True
    assert published["state"] == "published"
    assert os.stat(target).st_ino == original_inode
    assert {name: (target / name).read_bytes() for name in os.listdir(target)} == original_bytes
    assert load_state(fixture, job_id)["state"] == "published"
    assert not fixture.lock_dir().exists()
    assert_no_candidates(fixture, job_id)
    events = published_events(fixture)
    assert len(events) == 1
    assert events[0]["context"]["already_published"] is True
    assert events[0]["context"]["resumed"] is True


def test_resume_published_tampering_is_not_overwritten_and_lock_is_released(fixture):
    _crypto, job_id, _sealed, _package, _ = sealed_job_cleaned(fixture, "FILES", 7)
    _, first, error = resume_cli(fixture, job_id)
    assert error is None, first
    state_before = state_file(fixture, job_id).read_bytes()
    target = published_dir(fixture, job_id)
    artifact = target / "files.zip.enc"
    original = artifact.read_bytes()
    changed = bytearray(original)
    changed[-1] ^= 0x01
    write_private(artifact, bytes(changed))
    inode = os.stat(target).st_ino

    _, _, error = resume_cli(fixture, job_id, expect=1)
    assert error["error"]["code"] == "package_verification_failed"
    assert not fixture.lock_dir().exists()
    assert state_file(fixture, job_id).read_bytes() == state_before
    assert load_state(fixture, job_id)["state"] == "published"
    assert artifact.read_bytes() == bytes(changed)
    assert os.stat(target).st_ino == inode
    assert_no_candidates(fixture, job_id)

    write_private(artifact, original)
    _, second, error = resume_cli(fixture, job_id)
    assert error is None, second
    assert second["already_published"] is True
    assert second["publication"] == first["publication"]
    assert os.stat(target).st_ino == inode
    assert not fixture.lock_dir().exists()


def test_resume_fails_lock_busy_and_never_replaces_another_job_lock(fixture):
    _crypto, job_id, _sealed, package, _ = sealed_job_cleaned(fixture, "FILES", 7)
    before = state_file(fixture, job_id).read_bytes()
    artifact_before = (package / "files.zip.enc").read_bytes()
    _, other, error = fixture.prepare("FILES")
    assert error is None, other
    lock_job = (fixture.lock_dir() / "job_id").read_text(encoding="utf-8")
    lock_token = (fixture.lock_dir() / "token").read_text(encoding="utf-8")
    assert lock_job == other["job_id"]

    _, _, error = resume_cli(fixture, job_id, expect=4)
    assert error["error"]["code"] == "lock_busy"
    assert fixture.lock_dir().exists()
    assert (fixture.lock_dir() / "job_id").read_text(encoding="utf-8") == lock_job
    assert (fixture.lock_dir() / "token").read_text(encoding="utf-8") == lock_token
    assert stat.S_IMODE(os.stat(fixture.lock_dir()).st_mode) == 0o700
    assert state_file(fixture, job_id).read_bytes() == before
    assert (package / "files.zip.enc").read_bytes() == artifact_before
    assert not ready_root(fixture).exists()

    _, cleaned, error = fixture.cli(
        "cleanup",
        f"--config={fixture.config_path}",
        f"--job={other['job_id']}",
        f"--token={other['token']}",
    )
    assert error is None, cleaned
    assert not fixture.lock_dir().exists()
    _, published, error = resume_cli(fixture, job_id)
    assert error is None, published
    assert published["already_published"] is False
    assert not fixture.lock_dir().exists()


def test_resume_still_enforces_transfer_root_0700_and_releases_lock_on_error(fixture):
    _crypto, job_id, _sealed, package, _ = sealed_job_cleaned(fixture, "FILES", 7)
    before = state_file(fixture, job_id).read_bytes()
    artifact_before = (package / "files.zip.enc").read_bytes()
    _chmod(fixture.transfer, 0o755)
    try:
        _, _, error = resume_cli(fixture, job_id, expect=3)
        assert error["error"]["code"] == "publication_path_invalid"
        assert not fixture.lock_dir().exists()
        assert state_file(fixture, job_id).read_bytes() == before
        assert load_state(fixture, job_id)["state"] == "sealed_private"
        assert not ready_root(fixture).exists()
        assert (package / "files.zip.enc").read_bytes() == artifact_before
        assert_no_candidates(fixture, job_id)
    finally:
        _chmod(fixture.transfer, 0o700)

    _, published, error = resume_cli(fixture, job_id)
    assert error is None, published
    assert published["publication"]["verified"] is True
    assert stat.S_IMODE(os.stat(ready_root(fixture)).st_mode) == 0o700
    assert_private_tree(published_dir(fixture, job_id), {"manifest.json", "manifest.sig", "files.zip.enc"})
    assert not fixture.lock_dir().exists()


def test_concurrent_resume_attempts_do_not_corrupt_target_state_or_audit(fixture):
    crypto, job_id, _sealed, _package, _ = sealed_job_cleaned(fixture, "FILES", 7)
    command = native_php_command(
        AGENT_BIN,
        "resume-publish",
        f"--config={fixture.config_path}",
        f"--job={job_id}",
    )
    processes = [
        subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=fixture.env(),
            cwd=str(fixture.root),
        )
        for _ in range(4)
    ]
    successes = []
    busy = 0
    for process in processes:
        stdout, stderr = process.communicate(timeout=30)
        if process.returncode == 0:
            payload = json.loads(stdout.strip().splitlines()[-1])
            assert payload["command"] == "resume-publish"
            assert payload["state"] == "published"
            assert payload["publication"]["verified"] is True
            successes.append(payload)
        elif process.returncode == 4:
            error = json.loads(stderr.strip().splitlines()[-1])
            assert error["error"]["code"] == "lock_busy"
            busy += 1
        else:
            raise AssertionError(f"unexpected resume exit {process.returncode}: {stdout}\n{stderr}")
    assert len(successes) >= 1
    assert len(successes) + busy == 4
    assert sum(1 for item in successes if item["already_published"] is False) <= 1
    target = published_dir(fixture, job_id)
    assert_private_tree(target, {"manifest.json", "manifest.sig", "files.zip.enc"})
    verify_python_offline(crypto, target, job_id, "FILES", 7)
    assert load_state(fixture, job_id)["state"] == "published"
    assert not fixture.lock_dir().exists()
    assert_no_candidates(fixture, job_id)
    assert len(published_events(fixture)) == len(successes)

    _, retry, error = resume_cli(fixture, job_id)
    assert error is None, retry
    assert retry["already_published"] is True
    assert not fixture.lock_dir().exists()
    assert len(published_events(fixture)) == len(successes) + 1
    assert all(event["context"]["resumed"] is True for event in published_events(fixture))
