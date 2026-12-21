import json
import os
import stat
import subprocess
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_phase1032_php_core import REPO, _chmod, fixture

WRAPPER = REPO / "agent" / "php" / "bin" / "run-cron.sh"

NATIVE_DUMP = r'''#!/bin/sh
printf '%s\n' "$@" > "${NATIVE_DUMP_LOG:?}"
mode=${NATIVE_DUMP_MODE:-success}
case "$mode" in
    success)
        printf 'CREATE TABLE users (id INT);\n-- Dump completed on 2026-12-17 12:00:00\n'
        exit 0
        ;;
    fail)
        printf 'CREATE TABLE broken (id INT);\n'
        printf 'dump-stderr-secret-do-not-leak\n' >&2
        exit 3
        ;;
    nomarker)
        printf 'CREATE TABLE users (id INT);\n'
        exit 0
        ;;
    wait)
        : > "${NATIVE_DUMP_STARTED:?}"
        i=0
        while [ ! -e "${NATIVE_DUMP_RELEASE:?}" ] && [ "$i" -lt 300 ]; do
            sleep 0.05
            i=$((i + 1))
        done
        [ -e "${NATIVE_DUMP_RELEASE:?}" ] || exit 8
        printf 'CREATE TABLE users (id INT);\n-- Dump completed on 2026-12-17 12:00:00\n'
        exit 0
        ;;
    *)
        exit 9
        ;;
esac
'''


def install_native_dump(fixture):
    _chmod(fixture.dump_binary, 0o700)
    fixture.dump_binary.write_text(NATIVE_DUMP, encoding="utf-8")
    _chmod(fixture.dump_binary, 0o700)
    log = fixture.root / "dump-args.log"
    return log


def wrapper_env(fixture, dump_log, extra=None):
    env_values = {
        "BACKUP_SENTINEL_TEST_ROOT": str(fixture.root),
        "NATIVE_DUMP_LOG": str(dump_log),
    }
    if extra:
        env_values.update(extra)
    return fixture.env(env_values)


def wrapper_command(fixture, backup_type="DATABASE", extra_args=(), php_override=None):
    command = [
        "/bin/sh",
        str(WRAPPER),
        f"--config={fixture.config_path}",
        f"--private-root={fixture.private}",
        f"--type={backup_type}",
    ]
    if php_override is not None:
        command.append(f"--php={php_override}")
    command.extend(extra_args)
    return command


def run_wrapper(fixture, dump_log, backup_type="DATABASE", extra_args=(), extra_env=None, php_override=None):
    return subprocess.run(
        wrapper_command(fixture, backup_type, extra_args, php_override),
        capture_output=True,
        text=True,
        env=wrapper_env(fixture, dump_log, extra_env),
        cwd=str(fixture.root),
    )


def jobs(fixture):
    root = fixture.state / "jobs"
    if not root.is_dir():
        return []
    return sorted(path for path in root.iterdir() if path.is_dir())


def test_native_wrapper_file_mode_is_private():
    mode = stat.S_IMODE(os.stat(WRAPPER).st_mode)
    assert mode == 0o700, f"wrapper mode is {oct(mode)}"


def test_native_wrapper_full_success_and_dump_profile(fixture):
    dump_log = install_native_dump(fixture)
    result = run_wrapper(fixture, dump_log, backup_type="FULL")
    assert result.returncode == 0, result.stderr
    assert result.stdout == ""
    assert result.stderr == ""
    assert not fixture.lock_dir().exists()
    assert not fixture.work.exists() or list(fixture.work.iterdir()) == []

    staged = jobs(fixture)
    assert len(staged) == 1
    job_id = staged[0].name
    state = json.loads((staged[0] / "state.json").read_text(encoding="utf-8"))
    assert state["state"] == "capture_complete_private"
    assert state["type"] == "FULL"
    staging = fixture.staging_dir(job_id)
    assert (staging / "files.zip").is_file()
    assert (staging / "files-index.json").is_file()
    assert (staging / "database.sql").is_file()
    assert (staging / "private-metadata.json").is_file()
    for name in ("database.sql", "files.zip", "private-metadata.json", "files-index.json"):
        assert stat.S_IMODE(os.stat(staging / name).st_mode) == 0o600
    metadata = json.loads((staging / "private-metadata.json").read_text(encoding="utf-8"))
    assert metadata["publishable"] is False
    assert not (fixture.private / "ready").exists()

    args = dump_log.read_text(encoding="utf-8").splitlines()
    assert args
    assert args[0].startswith("--defaults-file=")
    assert args[0].endswith("/database.cnf")
    for flag in (
        "--single-transaction",
        "--quick",
        "--skip-lock-tables",
        "--hex-blob",
        "--triggers",
        "--routines",
        "--events",
        "--databases",
    ):
        assert flag in args
    assert "--skip-triggers" not in args
    assert "--force" not in args
    assert fixture.database_name in args
    assert not any("fixture-pass-123456" in arg or "fixture_user" in arg or "password" in arg for arg in args)
    assert "fixture-pass-123456" not in result.stdout + result.stderr


def test_native_wrapper_basic_profile(fixture):
    dump_log = install_native_dump(fixture)
    config = fixture.make_config(
        lambda cfg: cfg["database"].update({"options_profile": "mariadb-dump-basic-v1"})
    )
    fixture.write_config(config)
    result = run_wrapper(fixture, dump_log, backup_type="DATABASE")
    assert result.returncode == 0, result.stderr
    assert result.stdout == ""
    assert result.stderr == ""
    args = dump_log.read_text(encoding="utf-8").splitlines()
    assert "--skip-triggers" in args
    assert "--triggers" not in args
    assert "--routines" not in args
    assert "--events" not in args
    assert "--hex-blob" in args
    assert "--force" not in args
    assert not fixture.lock_dir().exists()
    assert len(jobs(fixture)) == 1


def test_native_wrapper_dump_failure_calls_native_fail_and_cleanup(fixture):
    dump_log = install_native_dump(fixture)
    result = run_wrapper(fixture, dump_log, extra_env={"NATIVE_DUMP_MODE": "fail"})
    assert result.returncode == 1
    assert "backup-sentinel: dump_exit_nonzero" in result.stderr
    assert "fixture-pass-123456" not in result.stdout + result.stderr
    assert "dump-stderr-secret-do-not-leak" not in result.stdout + result.stderr
    assert not fixture.lock_dir().exists()
    staged = jobs(fixture)
    assert len(staged) == 1
    job_id = staged[0].name
    state = json.loads((staged[0] / "state.json").read_text(encoding="utf-8"))
    assert state["state"] == "failed"
    assert state["error"]["code"] == "dump_exit_nonzero"
    assert state["cleanup"]["artifacts_preserved"] is False
    assert not fixture.work_dir(job_id).exists()
    assert not fixture.staging_dir(job_id).exists()
    assert list(fixture.root.rglob("database.sql")) == []


def test_native_wrapper_missing_marker_calls_native_fail_and_cleanup(fixture):
    dump_log = install_native_dump(fixture)
    result = run_wrapper(fixture, dump_log, extra_env={"NATIVE_DUMP_MODE": "nomarker"})
    assert result.returncode == 1
    assert "backup-sentinel: dump_validation_failed" in result.stderr
    assert not fixture.lock_dir().exists()
    staged = jobs(fixture)
    assert len(staged) == 1
    job_id = staged[0].name
    state = json.loads((staged[0] / "state.json").read_text(encoding="utf-8"))
    assert state["state"] == "failed"
    assert state["error"]["code"] == "dump_validation_failed"
    assert not fixture.work_dir(job_id).exists()
    assert not fixture.staging_dir(job_id).exists()
    assert list(fixture.root.rglob("database.sql")) == []


def test_native_wrapper_holds_lock_during_native_dump(fixture):
    dump_log = install_native_dump(fixture)
    started = fixture.root / "dump-started"
    release = fixture.root / "dump-release"
    env = wrapper_env(
        fixture,
        dump_log,
        {
            "NATIVE_DUMP_MODE": "wait",
            "NATIVE_DUMP_STARTED": str(started),
            "NATIVE_DUMP_RELEASE": str(release),
        },
    )
    process = subprocess.Popen(
        wrapper_command(fixture, backup_type="DATABASE"),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
        cwd=str(fixture.root),
    )
    try:
        deadline = time.monotonic() + 10
        while not started.exists() and process.poll() is None and time.monotonic() < deadline:
            time.sleep(0.05)
        assert started.exists(), "native dump script did not start"
        assert process.poll() is None
        lock = fixture.lock_dir()
        assert lock.is_dir()
        lock_job = (lock / "job_id").read_text(encoding="utf-8").strip()
        assert len(lock_job) == 36
        _, payload, error = fixture.cli(
            "prepare",
            f"--config={fixture.config_path}",
            "--type=FILES",
            expect=4,
        )
        assert payload is None
        assert error["error"]["code"] == "lock_busy"
        assert (lock / "job_id").read_text(encoding="utf-8").strip() == lock_job
        release.write_text("release\n", encoding="utf-8")
        stdout, stderr = process.communicate(timeout=30)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=10)
    assert process.returncode == 0, stderr
    assert stdout == ""
    assert stderr == ""
    assert not fixture.lock_dir().exists()
    staged = jobs(fixture)
    assert len(staged) == 1
    assert staged[0].name == lock_job
    state = json.loads((staged[0] / "state.json").read_text(encoding="utf-8"))
    assert state["state"] == "capture_complete_private"
    assert (fixture.staging_dir(lock_job) / "database.sql").is_file()
    assert (fixture.private / "staging" / lock_job / "private-metadata.json").is_file()
    assert not fixture.work_dir(lock_job).exists()


def test_native_wrapper_rejects_exe_php_override(fixture):
    dump_log = install_native_dump(fixture)
    result = run_wrapper(
        fixture,
        dump_log,
        php_override=str(fixture.root / "php.exe"),
    )
    assert result.returncode == 3
    assert "backup-sentinel: php_windows_binary_not_allowed" in result.stderr
    assert result.stdout == ""
    assert not dump_log.exists()
    assert not fixture.lock_dir().exists()
    assert list(fixture.state.rglob("state.json")) == []
