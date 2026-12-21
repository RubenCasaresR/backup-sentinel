import json
import os
import shutil
import stat
import subprocess
import tempfile
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
WRAPPER = REPO / "agent" / "php" / "bin" / "run-cron.sh"

MOCK_PHP = r'''#!/usr/bin/python3
import json
import os
import shutil
import sys
from pathlib import Path

def parse_args(args):
    opts = {}
    for arg in args:
        if not arg.startswith("--") or "=" not in arg:
            sys.exit(2)
        key, value = arg[2:].split("=", 1)
        opts[key] = value
    return opts

def append_call(cmd):
    path = os.environ.get("MOCK_CALL_LOG")
    if path:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(cmd + "\n")

def main():
    argv = sys.argv[1:]
    if argv and argv[0].endswith("backup-sentinel-agent.php"):
        argv = argv[1:]
    if not argv:
        sys.exit(2)
    cmd = argv[0]
    append_call(cmd)
    opts = parse_args(argv[1:])
    config = opts.get("config", "")
    private = Path(config).parent
    lock = private / "state" / "run.lock"
    job_id = "11111111-1111-4111-8111-111111111111"
    token = "a" * 64
    if cmd == "prepare":
        if lock.exists():
            sys.exit(4)
        lock.mkdir(mode=0o700, parents=True)
        os.chmod(lock.parent, 0o700)
        os.chmod(lock, 0o700)
        for name, value in {
            "job_id": job_id,
            "token": token,
            "created_at": "2026-12-17T12:00:00Z",
            "type": opts.get("type", "DATABASE"),
        }.items():
            path = lock / name
            path.write_text(value + "\n", encoding="utf-8")
            os.chmod(path, 0o600)
        work = private / "work" / job_id
        staging = private / "staging" / job_id
        work.mkdir(mode=0o700, parents=True)
        staging.mkdir(mode=0o700, parents=True)
        os.chmod(work.parent, 0o700)
        os.chmod(staging.parent, 0o700)
        os.chmod(work, 0o700)
        os.chmod(staging, 0o700)
        plan = [
            "SCHEMA_VERSION=1",
            "JOB_ID=" + job_id,
            "TYPE=" + opts.get("type", "DATABASE"),
            "DATABASE=" + os.environ.get("MOCK_DATABASE", "fixture_db"),
            "OPTIONS_PROFILE=" + os.environ.get("MOCK_PROFILE", "mariadb-dump-full-v1"),
            "DUMP_BINARY=" + os.environ.get("MOCK_DUMP_BINARY", ""),
            "MAX_DUMP_BYTES=" + os.environ.get("MOCK_MAX_DUMP_BYTES", "4096"),
            "MAX_DURATION_SECONDS=" + os.environ.get("MOCK_DURATION", "30"),
            "DUMP_SQL_FILE=dump.sql.part",
            "DUMP_EXIT_FILE=dump.exit",
            "DUMP_JOB_FILE=dump.job",
            "DUMP_STDERR_FILE=dump.stderr",
        ]
        (work / "dump-plan.env").write_text("\n".join(plan) + "\n", encoding="utf-8")
        os.chmod(work / "dump-plan.env", 0o600)
        (work / "database.cnf").write_text(
            "[client]\nuser=fixture_user\npassword=wrapper-secret-pass\nhost=localhost\n",
            encoding="utf-8",
        )
        os.chmod(work / "database.cnf", 0o600)
        sys.exit(int(os.environ.get("MOCK_PREPARE_EXIT", "0")))
    if cmd in ("finalize", "fail", "cleanup"):
        if not lock.is_dir():
            sys.exit(5)
        job_file = lock / "job_id"
        token_file = lock / "token"
        if not job_file.is_file() or not token_file.is_file():
            sys.exit(5)
        if job_file.read_text().strip() != opts.get("job") or token_file.read_text().strip() != opts.get("token"):
            sys.exit(4)
        if cmd == "finalize":
            code = int(os.environ.get("MOCK_FINALIZE_EXIT", "0"))
            if code == 0:
                staging = private / "staging" / opts["job"]
                (staging / "private-metadata.json").write_text('{"publishable":false}\n', encoding="utf-8")
            sys.exit(code)
        if cmd == "fail":
            sys.exit(int(os.environ.get("MOCK_FAIL_EXIT", "0")))
        if cmd == "cleanup":
            code = int(os.environ.get("MOCK_CLEANUP_EXIT", "0"))
            if code != 0:
                sys.exit(code)
            work = private / "work" / opts["job"]
            if work.exists():
                shutil.rmtree(work)
            for name in ["job_id", "token", "created_at", "type"]:
                p = lock / name
                if p.exists():
                    p.unlink()
            lock.rmdir()
            sys.exit(0)
    sys.exit(2)

main()
'''

MOCK_DUMP = r'''#!/bin/sh
printf '%s\n' "$@" > "${MOCK_DUMP_LOG:?}"
mode=${MOCK_DUMP_MODE:-success}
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
    oversize)
        trap '' XFSZ
        i=0
        while [ "$i" -lt 100 ]; do
            printf 'SELECT 1;\n' 2>/dev/null
            i=$((i + 1))
        done
        printf -- '-- Dump completed on 2026-12-17 12:00:00\n' 2>/dev/null
        exit 0
        ;;
    *)
        exit 9
        ;;
esac
'''


class WrapperFixture:
    def __init__(self):
        self.root = Path(tempfile.mkdtemp(prefix="bs1032_wrap_", dir="/tmp"))
        os.chmod(self.root, 0o700)
        self.private = self.root / "private_agent"
        self.private.mkdir(mode=0o700)
        os.chmod(self.private, 0o700)
        self.config = self.private / "agent.json"
        self.config.write_text('{"fixture":true}\n', encoding="utf-8")
        os.chmod(self.config, 0o600)
        self.bin = self.root / "mock_bin"
        self.bin.mkdir(mode=0o700)
        os.chmod(self.bin, 0o700)
        self.php = self.bin / "mock-php"
        self.php.write_text(MOCK_PHP, encoding="utf-8")
        os.chmod(self.php, 0o700)
        self.dump = self.bin / "mariadb-dump"
        self.dump.write_text(MOCK_DUMP, encoding="utf-8")
        os.chmod(self.dump, 0o700)
        self.call_log = self.root / "calls.log"
        self.dump_log = self.root / "dump-args.log"
        self.private_root_arg = str(self.private)
        self.config_arg = str(self.config)

    def env(self, extra=None):
        env = os.environ.copy()
        env.update(
            {
                "BACKUP_SENTINEL_TEST_MODE": "1",
                "BACKUP_SENTINEL_TEST_ROOT": str(self.root),
                "MOCK_CALL_LOG": str(self.call_log),
                "MOCK_DUMP_LOG": str(self.dump_log),
                "MOCK_DUMP_BINARY": str(self.dump),
                "MOCK_PROFILE": "mariadb-dump-full-v1",
                "MOCK_MAX_DUMP_BYTES": "4096",
            }
        )
        if extra:
            for key, value in extra.items():
                if value is None:
                    env.pop(key, None)
                else:
                    env[key] = value
        return env

    def run(self, *extra_args, extra_env=None, backup_type="DATABASE"):
        args = [
            "/bin/sh",
            str(WRAPPER),
            f"--config={self.config_arg}",
            f"--private-root={self.private_root_arg}",
            f"--type={backup_type}",
            f"--php={self.php}",
        ]
        args.extend(extra_args)
        return subprocess.run(args, capture_output=True, text=True, env=self.env(extra_env), cwd=str(self.root))

    def calls(self):
        if not self.call_log.exists():
            return []
        return [line.strip() for line in self.call_log.read_text(encoding="utf-8").splitlines() if line.strip()]

    def dump_args(self):
        if not self.dump_log.exists():
            return []
        return self.dump_log.read_text(encoding="utf-8").splitlines()

    def lock(self):
        return self.private / "state" / "run.lock"


@pytest.fixture
def wf():
    f = WrapperFixture()
    yield f
    shutil.rmtree(f.root, ignore_errors=True)


def test_wrapper_full_success_and_argument_profile(wf):
    result = wf.run(backup_type="FULL")
    assert result.returncode == 0, result.stderr
    assert result.stdout == ""
    assert result.stderr == ""
    assert wf.calls() == ["prepare", "finalize", "cleanup"]
    assert not wf.lock().exists()
    args = wf.dump_args()
    assert args[0].startswith("--defaults-file=")
    assert args[0].endswith("/database.cnf")
    assert "--single-transaction" in args
    assert "--quick" in args
    assert "--skip-lock-tables" in args
    assert "--hex-blob" in args
    assert "--triggers" in args
    assert "--routines" in args
    assert "--events" in args
    assert "--skip-triggers" not in args
    assert "--force" not in args
    assert "--databases" in args
    assert "fixture_db" in args
    assert not any("wrapper-secret-pass" in arg or "password" in arg for arg in args)


def test_wrapper_basic_profile(wf):
    result = wf.run(extra_env={"MOCK_PROFILE": "mariadb-dump-basic-v1"}, backup_type="DATABASE")
    assert result.returncode == 0, result.stderr
    args = wf.dump_args()
    assert "--skip-triggers" in args
    assert "--triggers" not in args
    assert "--routines" not in args
    assert "--events" not in args
    assert "--hex-blob" in args
    assert "--force" not in args


def test_wrapper_dump_failure_calls_fail_and_cleanup(wf):
    result = wf.run(extra_env={"MOCK_DUMP_MODE": "fail"})
    assert result.returncode == 1
    assert "backup-sentinel: dump_exit_nonzero" in result.stderr
    assert "wrapper-secret-pass" not in result.stdout + result.stderr
    assert "dump-stderr-secret-do-not-leak" not in result.stdout + result.stderr
    assert wf.calls() == ["prepare", "fail", "cleanup"]
    assert not wf.lock().exists()


def test_wrapper_missing_marker_and_size_limit_call_fail(wf):
    result = wf.run(extra_env={"MOCK_DUMP_MODE": "nomarker"})
    assert result.returncode == 1
    assert "backup-sentinel: dump_validation_failed" in result.stderr
    assert wf.calls() == ["prepare", "fail", "cleanup"]
    assert not wf.lock().exists()

    shutil.rmtree(wf.root)
    wf2 = WrapperFixture()
    try:
        result = wf2.run(extra_env={"MOCK_DUMP_MODE": "oversize", "MOCK_MAX_DUMP_BYTES": "100"})
        assert result.returncode == 1
        assert "backup-sentinel: dump_size_limit_exceeded" in result.stderr
        assert wf2.calls() == ["prepare", "fail", "cleanup"]
        assert not wf2.lock().exists()
    finally:
        shutil.rmtree(wf2.root, ignore_errors=True)


def test_wrapper_finalize_failure_calls_fail_and_cleanup(wf):
    result = wf.run(extra_env={"MOCK_FINALIZE_EXIT": "1"})
    assert result.returncode == 1
    assert "backup-sentinel: finalize_failed" in result.stderr
    assert wf.calls() == ["prepare", "finalize", "fail", "cleanup"]
    assert not wf.lock().exists()


def test_wrapper_cleanup_failure_leaves_lock(wf):
    result = wf.run(extra_env={"MOCK_CLEANUP_EXIT": "1"})
    assert result.returncode == 1
    assert "backup-sentinel: cleanup_failed" in result.stderr
    assert wf.calls() == ["prepare", "finalize", "cleanup"]
    assert wf.lock().exists()


def test_wrapper_lock_busy_does_not_break_lock(wf):
    lock = wf.lock()
    lock.mkdir(parents=True)
    os.chmod(lock, 0o700)
    (lock / "sentinel").write_text("keep\n", encoding="utf-8")
    result = wf.run()
    assert result.returncode == 4
    assert "backup-sentinel: lock_busy" in result.stderr
    assert (lock / "sentinel").read_text(encoding="utf-8") == "keep\n"
    assert wf.calls() == ["prepare"]


def test_wrapper_rejects_insecure_modes_and_arguments(wf):
    os.chmod(wf.private, 0o755)
    result = wf.run()
    assert result.returncode == 3
    assert "backup-sentinel: private_dir_insecure" in result.stderr
    os.chmod(wf.private, 0o700)

    os.chmod(wf.config, 0o644)
    result = wf.run()
    assert result.returncode == 3
    assert "backup-sentinel: config_file_insecure" in result.stderr
    os.chmod(wf.config, 0o600)

    result = wf.run("--type=FILES")
    assert result.returncode == 2
    assert "backup-sentinel: usage_invalid" in result.stderr

    result = wf.run("--bogus=1")
    assert result.returncode == 2
    assert "backup-sentinel: usage_invalid" in result.stderr

    result = wf.run(extra_env={"BACKUP_SENTINEL_TEST_MODE": None})
    assert result.returncode == 3
    assert "backup-sentinel: php_override_not_allowed" in result.stderr


def test_wrapper_rejects_dump_binary_outside_test_root(wf):
    result = wf.run(extra_env={"MOCK_DUMP_BINARY": "/bin/true"})
    assert result.returncode == 3
    assert "backup-sentinel: dump_binary_outside_test_root" in result.stderr
    assert wf.lock().exists()
