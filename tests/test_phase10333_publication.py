import base64
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from php_native import PHP_EXE, native_php_command, native_php_env
from test_phase1032_php_core import AGENT_BIN, Fixture, _chmod
from test_phase10332_crypto import (
    JOB_B,
    CryptoFixture,
    resign_package,
    seal_job,
    write_private,
)

from sentinel_neubox.protocol import canonical_json_document
from sentinel_neubox.verify import PackageVerifier

REPO = Path(__file__).resolve().parents[1]
HELPER = REPO / "agent" / "php" / "tests" / "publication_helper.php"


@pytest.fixture
def fixture():
    f = Fixture()
    try:
        yield f
    finally:
        shutil.rmtree(f.root, ignore_errors=True)


def run_publication_helper(*args, expect=None, env=None):
    result = subprocess.run(
        [str(PHP_EXE), str(HELPER), *[str(arg) for arg in args]],
        check=False,
        capture_output=True,
        text=True,
        env=env or native_php_env(),
    )
    if expect is not None and result.returncode != expect:
        raise AssertionError(
            f"helper exit {result.returncode} (expected {expect})\n"
            f"STDOUT: {result.stdout}\nSTDERR: {result.stderr}"
        )
    payload = None
    error = None
    if result.stdout.strip():
        payload = json.loads(result.stdout.strip().splitlines()[-1])
    if result.stderr.strip():
        error = json.loads(result.stderr.strip().splitlines()[-1])
    return result, payload, error


def helper_command(fixture, job_id, *extra):
    return [
        str(PHP_EXE),
        str(HELPER),
        "publish",
        f"--config={fixture.config_path}",
        f"--job={job_id}",
        *[str(extra_arg) for extra_arg in extra],
    ]


def sealed_job(fixture, backup_type="FILES", sequence=7):
    crypto = CryptoFixture(fixture)
    job_id, token, sealed, package, plaintexts, state_before = seal_job(
        fixture, crypto, backup_type, sequence
    )
    return crypto, job_id, token, sealed, package, plaintexts, state_before


def publish_cli(fixture, job_id, token, expect=0, env_extra=None):
    return fixture.cli(
        "publish",
        f"--config={fixture.config_path}",
        f"--job={job_id}",
        f"--token={token}",
        expect=expect,
        env_extra=env_extra,
    )


def ready_root(fixture):
    return fixture.transfer / "ready"


def published_dir(fixture, job_id):
    return ready_root(fixture) / job_id


def state_file(fixture, job_id):
    return fixture.state / "jobs" / job_id / "state.json"


def load_state(fixture, job_id):
    return json.loads(state_file(fixture, job_id).read_text(encoding="utf-8"))


def rewrite_state(fixture, job_id, mutate):
    state = load_state(fixture, job_id)
    mutate(state)
    write_private(state_file(fixture, job_id), canonical_json_document(state, max_depth=24))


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


def audit_events(fixture):
    return [
        json.loads(line)
        for line in fixture.audit_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def verify_python_offline(crypto, package, job_id, backup_type, sequence):
    verifier = PackageVerifier(trusted_keys=crypto.trusted_tuple)
    return verifier.verify(
        package,
        expected_job_id=job_id,
        expected_type=backup_type,
        expected_sequence=sequence,
        expected_identity=("site_fixture", "source_fixture", "agent_fixture"),
    )


def test_01_valid_publication_files_creates_complete_atomic_layout_and_state(fixture):
    _crypto, job_id, token, sealed, package, _plaintexts, _ = sealed_job(fixture, "FILES", 7)
    assert not ready_root(fixture).exists()
    _, published, error = publish_cli(fixture, job_id, token)
    assert error is None, published
    assert published["ok"] is True
    assert published["command"] == "publish"
    assert published["job_id"] == job_id
    assert published["type"] == "FILES"
    assert published["state"] == "published"
    assert published["already_published"] is False
    assert published["publishable"] is False
    assert published["encrypted"] is True
    assert published["signed"] is True

    publication = published["publication"]
    sealed_summary = sealed["sealed"]
    assert publication["verified"] is True
    assert publication["backend"] == "shared_directory_lab"
    assert publication["publication_dir"] == f"ready/{job_id}"
    assert publication["backup_id"] == job_id
    assert publication["sequence_number"] == 7
    assert publication["manifest_sha256"] == sealed_summary["manifest_sha256"]
    assert publication["signature_sha256"] == sealed_summary["signature_sha256"]
    assert publication["encrypted"] is True
    assert publication["signed"] is True
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", publication["published_at"])
    assert publication["artifacts"] == [
        {
            "name": artifact["name"],
            "ciphertext_size_bytes": artifact["ciphertext_size_bytes"],
            "ciphertext_sha256": artifact["ciphertext_sha256"],
        }
        for artifact in sealed_summary["artifacts"]
    ]

    target = published_dir(fixture, job_id)
    expected_names = {"manifest.json", "manifest.sig", "files.zip.enc"}
    assert stat.S_IMODE(os.stat(ready_root(fixture)).st_mode) == 0o700
    assert_private_tree(target, expected_names)
    for name in expected_names:
        assert (target / name).read_bytes() == (package / name).read_bytes()
    assert_no_candidates(fixture, job_id)
    assert (package / "manifest.json").is_file()
    assert fixture.lock_dir().exists()

    state = load_state(fixture, job_id)
    assert state["state"] == "published"
    assert state["publication"] == publication
    events = [event for event in audit_events(fixture) if event["event"] == "job.published"]
    assert len(events) == 1
    assert events[0]["context"]["already_published"] is False
    assert events[0]["context"]["sequence_number"] == 7


def test_02_incomplete_package_is_rejected_before_any_ready_directory(fixture):
    _crypto, job_id, token, _sealed, package, _plaintexts, _ = sealed_job(fixture, "FILES", 7)
    (package / "files.zip.enc").unlink()
    _, _, error = publish_cli(fixture, job_id, token, expect=1)
    assert error["error"]["code"] == "package_verification_failed"
    assert not ready_root(fixture).exists()
    assert load_state(fixture, job_id)["state"] == "sealed_private"
    assert_no_candidates(fixture, job_id)
    assert fixture.lock_dir().exists()


def test_03_altered_artifact_is_rejected_before_any_ready_directory(fixture):
    _crypto, job_id, token, _sealed, package, _plaintexts, _ = sealed_job(fixture, "FILES", 7)
    artifact = package / "files.zip.enc"
    tampered = bytearray(artifact.read_bytes())
    tampered[-1] ^= 0x01
    artifact.write_bytes(bytes(tampered))
    _chmod(artifact, 0o600)
    _, _, error = publish_cli(fixture, job_id, token, expect=1)
    assert error["error"]["code"] == "package_verification_failed"
    assert not ready_root(fixture).exists()
    assert load_state(fixture, job_id)["state"] == "sealed_private"
    assert_no_candidates(fixture, job_id)


def test_04_invalid_signed_manifest_is_rejected_before_publication(fixture):
    crypto, job_id, token, _sealed, package, _plaintexts, _ = sealed_job(fixture, "FILES", 7)

    def mutate(manifest):
        manifest["schema_version"] = 2

    resign_package(package, crypto.signing, mutate)
    _, _, error = publish_cli(fixture, job_id, token, expect=1)
    assert error["error"]["code"] == "manifest_invalid"
    assert not ready_root(fixture).exists()
    assert load_state(fixture, job_id)["state"] == "sealed_private"
    assert_no_candidates(fixture, job_id)


def test_05_invalid_manifest_signature_is_rejected_before_publication(fixture):
    _crypto, job_id, token, _sealed, package, _plaintexts, _ = sealed_job(fixture, "FILES", 7)
    signature = bytearray((package / "manifest.sig").read_bytes())
    signature[0] ^= 0x01
    (package / "manifest.sig").write_bytes(bytes(signature))
    _chmod(package / "manifest.sig", 0o600)
    _, _, error = publish_cli(fixture, job_id, token, expect=1)
    assert error["error"]["code"] == "signature_invalid"
    assert not ready_root(fixture).exists()
    assert load_state(fixture, job_id)["state"] == "sealed_private"
    assert_no_candidates(fixture, job_id)


def test_06_inconsistent_job_identity_is_rejected_before_publication(fixture):
    _crypto, job_id, token, _sealed, _package, _plaintexts, _ = sealed_job(fixture, "FILES", 7)

    def mutate(state):
        state["sealed"]["backup_id"] = JOB_B

    rewrite_state(fixture, job_id, mutate)
    _, _, error = publish_cli(fixture, job_id, token, expect=1)
    assert error["error"]["code"] == "package_verification_failed"
    assert not ready_root(fixture).exists()
    assert_no_candidates(fixture, job_id)
    assert fixture.lock_dir().exists()


def test_07_collision_with_existing_target_is_preserved_and_not_overwritten(fixture):
    _crypto, job_id, token, _sealed, _package, _plaintexts, _ = sealed_job(fixture, "FILES", 7)
    ready = ready_root(fixture)
    ready.mkdir(mode=0o700)
    _chmod(ready, 0o700)
    target = published_dir(fixture, job_id)
    target.mkdir(mode=0o700)
    _chmod(target, 0o700)
    sentinel = target / "unexpected.txt"
    write_private(sentinel, b"do-not-overwrite")
    original_inode = os.stat(target).st_ino

    _, _, error = publish_cli(fixture, job_id, token, expect=7)
    assert error["error"]["code"] == "publish_target_exists"
    assert target.is_dir() and not target.is_symlink()
    assert os.stat(target).st_ino == original_inode
    assert set(os.listdir(target)) == {"unexpected.txt"}
    assert sentinel.read_bytes() == b"do-not-overwrite"
    assert set(os.listdir(ready)) == {job_id}
    assert_no_candidates(fixture, job_id)
    assert load_state(fixture, job_id)["state"] == "sealed_private"
    assert fixture.lock_dir().exists()


def test_08_idempotent_retry_returns_already_published_without_touching_target(fixture):
    _crypto, job_id, token, _sealed, _package, _plaintexts, _ = sealed_job(fixture, "FILES", 7)
    _, first, error = publish_cli(fixture, job_id, token)
    assert error is None, first
    assert first["already_published"] is False
    target = published_dir(fixture, job_id)
    original_inode = os.stat(target).st_ino
    original_bytes = {name: (target / name).read_bytes() for name in os.listdir(target)}

    _, second, error = publish_cli(fixture, job_id, token)
    assert error is None, second
    assert second["already_published"] is True
    assert second["state"] == "published"
    assert second["publication"] == first["publication"]
    assert os.stat(target).st_ino == original_inode
    assert {name: (target / name).read_bytes() for name in os.listdir(target)} == original_bytes
    assert_no_candidates(fixture, job_id)
    events = [event for event in audit_events(fixture) if event["event"] == "job.published"]
    assert [event["context"]["already_published"] for event in events] == [False, True]


def test_09_interruption_before_finalization_leaves_no_target_and_cleans_candidate(fixture):
    _crypto, job_id, token, _sealed, _package, _plaintexts, _ = sealed_job(fixture, "FILES", 7)
    _result, _, error = run_publication_helper(
        "publish",
        f"--config={fixture.config_path}",
        f"--job={job_id}",
        "--interrupt_before_promote=1",
        expect=1,
    )
    assert error["error"]["code"] == "simulated_interruption"
    target = published_dir(fixture, job_id)
    assert not target.exists()
    assert not ready_root(fixture).exists() or list(ready_root(fixture).iterdir()) == []
    assert_no_candidates(fixture, job_id)
    assert load_state(fixture, job_id)["state"] == "sealed_private"
    assert fixture.lock_dir().exists()

    _, published, error = publish_cli(fixture, job_id, token)
    assert error is None, published
    assert published["already_published"] is False
    assert target.is_dir()
    assert_private_tree(target, {"manifest.json", "manifest.sig", "files.zip.enc"})
    assert load_state(fixture, job_id)["state"] == "published"
    assert_no_candidates(fixture, job_id)


def test_10_simulated_write_error_cleans_candidate_and_preserves_state(fixture):
    crypto, job_id, token, _sealed, _package, _plaintexts, _ = sealed_job(fixture, "FILES", 7)
    _, _, error = run_publication_helper(
        "publish",
        f"--config={fixture.config_path}",
        f"--job={job_id}",
        "--fail_after=files.zip.enc",
        expect=1,
    )
    assert error["error"]["code"] == "simulated_write_failed"
    target = published_dir(fixture, job_id)
    assert not target.exists()
    assert not ready_root(fixture).exists() or list(ready_root(fixture).iterdir()) == []
    assert_no_candidates(fixture, job_id)
    assert load_state(fixture, job_id)["state"] == "sealed_private"
    assert fixture.lock_dir().exists()

    _, published, error = publish_cli(fixture, job_id, token)
    assert error is None, published
    assert published["already_published"] is False
    verify_python_offline(crypto, target, job_id, "FILES", 7)


def test_11_insufficient_space_and_unavailable_space_fail_before_ready_creation(fixture):
    _crypto, job_id, token, sealed, _package, _plaintexts, _ = sealed_job(fixture, "FILES", 7)
    for free_value in ("1", "unavailable"):
        _, _, error = run_publication_helper(
            "publish",
            f"--config={fixture.config_path}",
            f"--job={job_id}",
            f"--free={free_value}",
            expect=1,
        )
        assert error["error"]["code"] == "insufficient_space"
        assert not ready_root(fixture).exists()
        assert_no_candidates(fixture, job_id)
        assert load_state(fixture, job_id)["state"] == "sealed_private"

    publication_required = sum(
        artifact["ciphertext_size_bytes"] for artifact in sealed["sealed"]["artifacts"]
    ) + sealed["sealed"]["manifest_size"] + sealed["sealed"]["signature_size"] + 1048576
    _, _, error = run_publication_helper(
        "publish",
        f"--config={fixture.config_path}",
        f"--job={job_id}",
        f"--free={publication_required - 1}",
        expect=1,
    )
    assert error["error"]["code"] == "insufficient_space"
    assert not ready_root(fixture).exists()

    _, published, error = publish_cli(fixture, job_id, token)
    assert error is None, published
    assert published["publication"]["verified"] is True


def test_12_incorrect_package_permissions_are_rejected(fixture):
    _crypto, job_id, token, _sealed, package, _plaintexts, _ = sealed_job(fixture, "FILES", 7)
    artifact = package / "files.zip.enc"
    original = artifact.read_bytes()
    _chmod(artifact, 0o644)
    _, _, error = publish_cli(fixture, job_id, token, expect=1)
    assert error["error"]["code"] == "package_verification_failed"
    assert not ready_root(fixture).exists()
    assert_no_candidates(fixture, job_id)

    _chmod(artifact, 0o600)
    assert artifact.read_bytes() == original
    _, published, error = publish_cli(fixture, job_id, token)
    assert error is None, published
    assert (published_dir(fixture, job_id) / "files.zip.enc").stat().st_mode & 0o777 == 0o600


def test_13_symlinks_in_package_are_rejected(fixture):
    _crypto, job_id, token, _sealed, package, _plaintexts, _ = sealed_job(fixture, "FILES", 7)
    artifact = package / "files.zip.enc"
    outside = fixture.root / "outside-artifact.bin"
    write_private(outside, artifact.read_bytes())
    artifact.unlink()
    os.symlink(outside, artifact)
    _, _, error = publish_cli(fixture, job_id, token, expect=1)
    assert error["error"]["code"] == "package_verification_failed"
    assert not ready_root(fixture).exists()
    assert_no_candidates(fixture, job_id)
    assert load_state(fixture, job_id)["state"] == "sealed_private"


def test_14_hardlinks_in_package_are_rejected_before_publication(fixture):
    _crypto, job_id, token, _sealed, package, _plaintexts, _ = sealed_job(fixture, "FILES", 7)
    outside = fixture.root / "linked-artifact.bin"
    os.link(package / "files.zip.enc", outside)
    try:
        assert os.stat(package / "files.zip.enc").st_nlink == 2
        _, _, error = publish_cli(fixture, job_id, token, expect=5)
        assert error["error"]["code"] == "hardlink_rejected"
        assert not ready_root(fixture).exists()
        assert_no_candidates(fixture, job_id)
        assert load_state(fixture, job_id)["state"] == "sealed_private"
    finally:
        outside.unlink(missing_ok=True)
    _, published, error = publish_cli(fixture, job_id, token)
    assert error is None, published
    assert published["publication"]["verified"] is True


def test_15_path_traversal_and_extra_entries_are_rejected(fixture):
    crypto, job_id, token, _sealed, package, _plaintexts, _ = sealed_job(fixture, "FILES", 7)
    extra = package / "unexpected.bin"
    write_private(extra, b"unexpected")
    _, _, error = publish_cli(fixture, job_id, token, expect=1)
    assert error["error"]["code"] == "package_verification_failed"
    assert not ready_root(fixture).exists()
    extra.unlink()

    def mutate(manifest):
        manifest["artifacts"][0]["name"] = "../files.zip.enc"

    resign_package(package, crypto.signing, mutate)
    _, _, error = publish_cli(fixture, job_id, token, expect=1)
    assert error["error"]["code"] == "manifest_invalid"
    assert not (fixture.transfer / "files.zip.enc").exists()
    assert not (fixture.root / "files.zip.enc").exists()
    assert not ready_root(fixture).exists()
    assert_no_candidates(fixture, job_id)
    assert load_state(fixture, job_id)["state"] == "sealed_private"

    _, _, error = fixture.cli(
        "publish",
        f"--config={fixture.config_path}",
        "--job=../escape",
        f"--token={token}",
        expect=4,
    )
    assert error["error"]["code"] == "lock_not_owned"
    assert not (fixture.transfer / "escape").exists()
    assert not (fixture.root / "escape").exists()


def test_16_special_files_are_rejected(fixture):
    _crypto, job_id, token, _sealed, package, _plaintexts, _ = sealed_job(fixture, "FILES", 7)
    artifact = package / "files.zip.enc"
    artifact.unlink()
    os.mkfifo(artifact)
    _chmod(artifact, 0o600)
    _, _, error = publish_cli(fixture, job_id, token, expect=1)
    assert error["error"]["code"] == "package_verification_failed"
    assert not ready_root(fixture).exists()
    assert_no_candidates(fixture, job_id)
    assert load_state(fixture, job_id)["state"] == "sealed_private"


def test_17_concurrent_publications_do_not_corrupt_target_or_state(fixture):
    crypto, job_id, token, _sealed, _package, _plaintexts, _ = sealed_job(fixture, "FILES", 7)
    env = native_php_env()
    processes = []
    for index in range(3):
        marker = fixture.root / f"promote-marker-{index}"
        processes.append(
            subprocess.Popen(
                helper_command(
                    fixture,
                    job_id,
                    "--pause_before_promote_ms=600",
                    f"--marker={marker}",
                ),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                env=env,
                cwd=str(fixture.root),
            )
        )
    helper_results = []
    for process in processes:
        stdout, stderr = process.communicate(timeout=30)
        assert process.returncode == 0, f"concurrent helper failed: {stdout}\n{stderr}"
        helper_results.append(json.loads(stdout.strip().splitlines()[-1]))
    assert sorted(item["already_published"] for item in helper_results) == [False, True, True]
    target = published_dir(fixture, job_id)
    assert_private_tree(target, {"manifest.json", "manifest.sig", "files.zip.enc"})
    verify_python_offline(crypto, target, job_id, "FILES", 7)
    assert_no_candidates(fixture, job_id)
    assert load_state(fixture, job_id)["state"] == "sealed_private"

    command = native_php_command(
        AGENT_BIN,
        "publish",
        f"--config={fixture.config_path}",
        f"--job={job_id}",
        f"--token={token}",
    )
    cli_processes = [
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
    for process in cli_processes:
        stdout, stderr = process.communicate(timeout=30)
        assert process.returncode == 0, f"concurrent CLI failed: {stdout}\n{stderr}"
        payload = json.loads(stdout.strip().splitlines()[-1])
        assert payload["state"] == "published"
        assert payload["already_published"] is True
        assert payload["publication"]["verified"] is True

    state = load_state(fixture, job_id)
    assert state["state"] == "published"
    assert_private_tree(target, {"manifest.json", "manifest.sig", "files.zip.enc"})
    verify_python_offline(crypto, target, job_id, "FILES", 7)
    assert_no_candidates(fixture, job_id)
    assert fixture.lock_dir().exists()
    events = [event for event in audit_events(fixture) if event["event"] == "job.published"]
    assert len(events) == 4
    assert all(event["context"]["already_published"] is True for event in events)


def test_18_private_data_never_reaches_destination_audit_or_cli_output(fixture):
    plaintext_secret = "PUBLICATION_PLAINTEXT_SECRET_7f4c9c1e"
    (fixture.source / "site" / "publication-secret.txt").write_text(
        plaintext_secret + "\n", encoding="utf-8"
    )
    crypto, job_id, token, _sealed, _package, _plaintexts, _ = sealed_job(fixture, "FULL", 7)
    _, published, error = publish_cli(fixture, job_id, token)
    assert error is None, published
    target = published_dir(fixture, job_id)
    expected_names = {"manifest.json", "manifest.sig", "files.zip.enc", "database.sql.enc"}
    assert_private_tree(target, expected_names)
    transient = fixture.transfer / (job_id + ".tmp")
    assert not transient.exists()

    destination_bytes = b"".join(
        path.read_bytes() for path in sorted(target.iterdir()) if path.is_file()
    )
    forbidden_bytes = [
        plaintext_secret.encode(),
        b"CREATE TABLE users",
        b"fixture-pass-123456",
        crypto.signing.encode(),
        crypto.recipient_secret,
    ]
    for forbidden in forbidden_bytes:
        assert forbidden not in destination_bytes
    assert not any(name.endswith((".zip", ".sql", ".json.plain")) for name in os.listdir(target))

    observable_text = (
        json.dumps(published)
        + fixture.audit_path.read_text(encoding="utf-8")
    )
    for forbidden in (
        plaintext_secret,
        "fixture-pass-123456",
        crypto.signing.encode().hex(),
        base64.b64encode(crypto.signing.encode()).decode("ascii"),
        crypto.recipient_secret.hex(),
    ):
        assert forbidden not in observable_text


def test_19_target_visibility_is_exclusive_until_candidate_is_complete(fixture):
    crypto, job_id, token, _sealed, _package, _plaintexts, _ = sealed_job(fixture, "FILES", 7)
    marker = fixture.root / "before-promote-marker"
    process = subprocess.Popen(
        helper_command(
            fixture,
            job_id,
            "--pause_before_promote_ms=1500",
            f"--marker={marker}",
        ),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=native_php_env(),
        cwd=str(fixture.root),
    )
    deadline = time.monotonic() + 10
    while not marker.exists() and time.monotonic() < deadline and process.poll() is None:
        time.sleep(0.01)
    try:
        assert marker.exists(), "helper did not reach beforePromote hook"
        assert process.poll() is None, "helper exited before visibility observation"
        ready = ready_root(fixture)
        assert ready.is_dir()
        assert stat.S_IMODE(os.stat(ready).st_mode) == 0o700
        assert list(ready.iterdir()) == []
        assert not published_dir(fixture, job_id).exists()
        candidates = list(fixture.staging_dir(job_id).glob(".publishing.*"))
        assert len(candidates) == 1
        assert_private_tree(candidates[0], {"manifest.json", "manifest.sig", "files.zip.enc"})
        stdout, stderr = process.communicate(timeout=20)
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate()
    assert process.returncode == 0, f"{stdout}\n{stderr}"
    payload = json.loads(stdout.strip().splitlines()[-1])
    assert payload["already_published"] is False
    target = published_dir(fixture, job_id)
    assert_private_tree(target, {"manifest.json", "manifest.sig", "files.zip.enc"})
    verify_python_offline(crypto, target, job_id, "FILES", 7)
    assert_no_candidates(fixture, job_id)

    _, cli_payload, error = publish_cli(fixture, job_id, token)
    assert error is None, cli_payload
    assert cli_payload["already_published"] is True
    assert load_state(fixture, job_id)["state"] == "published"


def test_20_full_package_offline_verification_and_published_cleanup_lifecycle(fixture, tmp_path):
    crypto, job_id, token, _sealed, _package, plaintexts, _ = sealed_job(fixture, "FULL", 9)
    _, published, error = publish_cli(fixture, job_id, token)
    assert error is None, published
    target = published_dir(fixture, job_id)
    assert_private_tree(
        target,
        {"manifest.json", "manifest.sig", "files.zip.enc", "database.sql.enc"},
    )

    summary = verify_python_offline(crypto, target, job_id, "FULL", 9)
    assert summary["verified"] is True
    assert summary["encrypted"] is True
    assert summary["signed"] is True
    assert summary["publishable"] is False
    assert summary["job_type"] == "FULL"
    assert summary["sequence_number"] == 9

    restored = tmp_path / "restored-full"
    verifier = PackageVerifier(trusted_keys=crypto.trusted_tuple)
    decrypted = verifier.verify_and_decrypt(
        target,
        recovery_secret_key=crypto.recipient_secret,
        recipient_public_key=crypto.recipient_public,
        output_dir=restored,
        expected_job_id=job_id,
        expected_type="FULL",
        expected_sequence=9,
        expected_identity=("site_fixture", "source_fixture", "agent_fixture"),
    )
    assert decrypted["verified"] is True
    assert decrypted["decryption_verified"] is True
    assert decrypted["restored"] is True
    assert set(os.listdir(restored)) == set(plaintexts)
    for name, content in plaintexts.items():
        assert (restored / name).read_bytes() == content
        assert stat.S_IMODE(os.stat(restored / name).st_mode) == 0o600

    _, verified, error = fixture.cli(
        "verify", f"--config={fixture.config_path}", f"--job={job_id}"
    )
    assert error is None, verified
    verification = verified["verification"]
    assert verification["verified"] is True
    assert verification["capture_state"] == "published"
    assert verification["encrypted"] is True
    assert verification["signed"] is True
    assert verification["publishable"] is False
    assert verification["sealed"]["verified"] is True
    state_publication = load_state(fixture, job_id)["publication"]
    assert verification["publication"] == state_publication
    assert state_publication["verified"] is True
    assert state_publication["publication_dir"] == f"ready/{job_id}"

    _, cleaned, error = fixture.cli(
        "cleanup",
        f"--config={fixture.config_path}",
        f"--job={job_id}",
        f"--token={token}",
    )
    assert error is None, cleaned
    assert cleaned["state"] == "published"
    assert cleaned["artifacts_preserved"] is True
    assert cleaned["lock_released"] is True
    assert cleaned["verify"]["publication"]["verified"] is True
    assert not fixture.lock_dir().exists()
    assert not fixture.work_dir(job_id).exists()
    assert (fixture.staging_dir(job_id) / "sealed" / "manifest.json").is_file()
    assert_private_tree(
        target,
        {"manifest.json", "manifest.sig", "files.zip.enc", "database.sql.enc"},
    )
    assert verify_python_offline(crypto, target, job_id, "FULL", 9)["verified"] is True
    _, _, error = publish_cli(fixture, job_id, token, expect=5)
    assert error["error"]["code"] == "lock_missing"
    assert not fixture.lock_dir().exists()
    assert published_dir(fixture, job_id).is_dir()


def test_cross_device_transfer_root_is_rejected_before_ready_creation(fixture):
    if not Path("/dev/shm").is_dir() or os.stat("/tmp").st_dev == os.stat("/dev/shm").st_dev:
        pytest.skip("cross-device validation requires a separate local tmpfs")
    crypto, job_id, token, _sealed, _package, _plaintexts, _ = sealed_job(fixture, "FILES", 7)
    cross_root = Path(tempfile.mkdtemp(prefix="bs1033_cross_", dir="/dev/shm"))
    _chmod(cross_root, 0o700)
    try:
        fixture.write_config(
            fixture.make_config(
                lambda config: config.update(
                    {"crypto": crypto.crypto, "transfer_root": str(cross_root)}
                )
            )
        )
        _, _, error = publish_cli(fixture, job_id, token, expect=5)
        assert error["error"]["code"] == "publication_cross_device"
        assert not (cross_root / "ready").exists()
        assert_no_candidates(fixture, job_id)
        assert load_state(fixture, job_id)["state"] == "sealed_private"
        assert fixture.lock_dir().exists()
    finally:
        fixture.write_config(fixture.make_config(lambda config: config.update({"crypto": crypto.crypto})))
        shutil.rmtree(cross_root, ignore_errors=True)
    _, published, error = publish_cli(fixture, job_id, token)
    assert error is None, published
    verify_python_offline(crypto, published_dir(fixture, job_id), job_id, "FILES", 7)


def test_lab_gate_blocks_non_fixture_profile_missing_test_mode_and_unsafe_ready(fixture):
    crypto, job_id, token, _sealed, _package, _plaintexts, _ = sealed_job(fixture, "FILES", 7)

    production_config = fixture.make_config(
        lambda config: (
            config.update({"crypto": crypto.crypto, "runtime_profile": "production"}),
            config["database"].update({"enabled": False}),
        )
    )
    fixture.write_config(production_config)
    _, _, error = publish_cli(fixture, job_id, token, expect=5)
    assert error["error"]["code"] == "publication_test_only"
    assert not ready_root(fixture).exists()

    fixture.write_config(fixture.make_config(lambda config: config.update({"crypto": crypto.crypto})))
    _, _, error = publish_cli(
        fixture,
        job_id,
        token,
        expect=3,
        env_extra={"BACKUP_SENTINEL_TEST_MODE": None},
    )
    assert error["error"]["code"] == "fixture_mode_not_allowed"
    assert not ready_root(fixture).exists()

    ready = ready_root(fixture)
    decoy = fixture.root / "decoy-ready"
    decoy.mkdir(mode=0o700)
    _chmod(decoy, 0o700)
    os.symlink(decoy, ready)
    _, _, error = publish_cli(fixture, job_id, token, expect=3)
    assert error["error"]["code"] == "publication_path_invalid"
    assert list(decoy.iterdir()) == []
    ready.unlink()

    ready.mkdir(mode=0o700)
    _chmod(ready, 0o755)
    _, _, error = publish_cli(fixture, job_id, token, expect=3)
    assert error["error"]["code"] == "publication_path_invalid"
    assert list(ready.iterdir()) == []
    _chmod(ready, 0o700)

    _, published, error = publish_cli(fixture, job_id, token)
    assert error is None, published
    assert published["publication"]["verified"] is True


def test_published_target_tampering_blocks_verify_and_cleanup_until_restored(fixture):
    _crypto, job_id, token, _sealed, _package, _plaintexts, _ = sealed_job(fixture, "FILES", 7)
    _, _, error = publish_cli(fixture, job_id, token)
    assert error is None
    target = published_dir(fixture, job_id)
    artifact = target / "files.zip.enc"
    original = artifact.read_bytes()

    tampered = bytearray(original)
    tampered[-1] ^= 0x01
    artifact.write_bytes(bytes(tampered))
    _chmod(artifact, 0o600)
    _, _, error = fixture.cli("verify", f"--config={fixture.config_path}", f"--job={job_id}", expect=1)
    assert error["error"]["code"] == "package_verification_failed"
    _, _, error = fixture.cli(
        "cleanup",
        f"--config={fixture.config_path}",
        f"--job={job_id}",
        f"--token={token}",
        expect=1,
    )
    assert error["error"]["code"] == "package_verification_failed"
    assert fixture.lock_dir().exists()
    assert load_state(fixture, job_id)["state"] == "published"

    artifact.write_bytes(original)
    _chmod(artifact, 0o600)
    _, verified, error = fixture.cli("verify", f"--config={fixture.config_path}", f"--job={job_id}")
    assert error is None, verified
    assert verified["verification"]["publication"]["verified"] is True

    _chmod(artifact, 0o644)
    _, _, error = fixture.cli("verify", f"--config={fixture.config_path}", f"--job={job_id}", expect=1)
    assert error["error"]["code"] == "package_verification_failed"
    _chmod(artifact, 0o600)
    _, cleaned, error = fixture.cli(
        "cleanup",
        f"--config={fixture.config_path}",
        f"--job={job_id}",
        f"--token={token}",
    )
    assert error is None, cleaned
    assert cleaned["artifacts_preserved"] is True
    assert not fixture.lock_dir().exists()


def test_publish_requires_lock_and_sealed_state(fixture):
    _crypto, job_id, token, _sealed, _package, _plaintexts, _ = sealed_job(fixture, "FILES", 7)
    _, _, error = publish_cli(fixture, job_id, "0" * 64, expect=4)
    assert error["error"]["code"] == "lock_not_owned"
    assert not ready_root(fixture).exists()
    assert load_state(fixture, job_id)["state"] == "sealed_private"

    _, cleaned, error = fixture.cli(
        "cleanup",
        f"--config={fixture.config_path}",
        f"--job={job_id}",
        f"--token={token}",
    )
    assert error is None, cleaned
    assert not fixture.lock_dir().exists()

    _, prepared, error = fixture.prepare("FILES")
    assert error is None, prepared
    job2 = prepared["job_id"]
    job2_token = prepared["token"]
    assert prepared["state"] == "capture_complete_private"
    _, _, error = publish_cli(fixture, job2, job2_token, expect=7)
    assert error["error"]["code"] == "state_conflict"
    assert not published_dir(fixture, job2).exists()
    assert fixture.lock_dir().exists()
    _, cleaned2, error = fixture.cli(
        "cleanup",
        f"--config={fixture.config_path}",
        f"--job={job2}",
        f"--token={job2_token}",
    )
    assert error is None, cleaned2
    assert not fixture.lock_dir().exists()
