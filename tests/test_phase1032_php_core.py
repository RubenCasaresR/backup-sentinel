import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from php_native import PHP_EXE, native_php_command, native_php_env

REPO = Path(__file__).resolve().parents[1]
AGENT_BIN = REPO / "agent" / "php" / "bin" / "backup-sentinel-agent.php"


def _chmod(path: Path, mode: int) -> None:
    os.chmod(path, mode)


class Fixture:
    def __init__(self, runtime_profile: str = "fixture") -> None:
        self.root = Path(tempfile.mkdtemp(prefix="bs1032_"))
        if str(self.root).startswith("/mnt/"):
            raise RuntimeError(f"fixture root must be native Linux, got {self.root}")
        os.chmod(self.root, 0o700)
        self.private = self.root / "private_agent"
        self.logs = self.private / "logs"
        self.web = self.root / "web_public"
        self.source = self.root / "source_data"
        self.transfer = self.root / "transfer_out"
        self.bin = self.root / "bin_tools"
        self.state = self.private / "state"
        self.work = self.private / "work"
        self.staging = self.private / "staging"
        for d in [self.private, self.logs, self.web, self.source, self.transfer, self.bin]:
            d.mkdir(parents=True, exist_ok=True)
            _chmod(d, 0o700)
        (self.source / "site").mkdir(exist_ok=True)
        (self.source / "extra").mkdir(exist_ok=True)
        (self.source / "site" / "sub").mkdir(exist_ok=True)
        (self.source / "site" / "index.php").write_text("<?php echo 'fixture';\n", encoding="utf-8")
        (self.source / "site" / "sub" / "app.js").write_text("console.log('fixture');\n", encoding="utf-8")
        (self.source / "site" / "empty.txt").write_bytes(b"")
        (self.source / "site" / "skip.txt").write_text("excluded\n", encoding="utf-8")
        (self.source / "extra" / "note.txt").write_text("extra data\n", encoding="utf-8")
        (self.source / "extra" / "tmp").mkdir(exist_ok=True)
        (self.source / "extra" / "tmp" / "ignored.log").write_text("ignore\n", encoding="utf-8")
        self.config_path = self.private / "agent.json"
        self.options_path = self.private / "database.cnf"
        self.inventory_path = self.private / "inventory.json"
        self.audit_path = self.logs / "audit.log"
        self.dump_binary = self.bin / "fake-mariadb-dump"
        self.dump_binary.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        _chmod(self.dump_binary, 0o700)
        self.database_name = "fixture_db"
        self.expected_objects = {
            "tables": ["orders", "users"],
            "views": ["v_users"],
            "triggers": [],
            "routines": ["routine_one"],
            "events": [],
            "sequences": [],
        }
        self.inventory = {
            "schema_version": 1,
            "inventory_profile": "backup-sentinel-fixture-db-inventory/1",
            "database": self.database_name,
            "visibility_complete": True,
            "objects": self.expected_objects,
            "non_transactional_tables": [],
        }
        self.options_path.write_text(
            "[client]\nuser=fixture_user\npassword=fixture-pass-123456\nhost=localhost\n",
            encoding="utf-8",
        )
        self.inventory_path.write_text(json.dumps(self.inventory, indent=2), encoding="utf-8")
        for f in [self.options_path, self.inventory_path]:
            _chmod(f, 0o600)
        self.runtime_profile = runtime_profile
        self.config = self.make_config()
        self.write_config()

    def make_config(self, mutate=None):
        runtime_profile = self.runtime_profile
        database_enabled = runtime_profile != "files_only"
        if runtime_profile == "files_only":
            runtime_profile = "fixture"
            database_enabled = False
        config = {
            "schema_version": 1,
            "config_profile": "backup-sentinel-neubox-config/1",
            "agent_version": "0.1.0",
            "runtime_profile": runtime_profile,
            "site_id": "site_fixture",
            "source_id": "source_fixture",
            "agent_id": "agent_fixture",
            "private_root": str(self.private),
            "web_roots": [str(self.web)],
            "transfer_root": str(self.transfer),
            "source_root": str(self.source),
            "allowed_directories": ["site", "extra"],
            "exclusions": ["site/skip.txt", "extra/tmp"],
            "limits": {
                "max_files": 1000,
                "max_file_bytes": 1048576,
                "max_total_bytes": 8388608,
                "max_zip_members": 1000,
                "max_uncompressed_bytes": 16777216,
                "max_manifest_bytes": 1048576,
                "max_depth": 32,
                "max_duration_seconds": 120,
                "max_memory_bytes": 134217728,
                "chunk_size_bytes": 1048576,
            },
            "policy": {
                "symlink_policy": "reject",
                "on_unreadable": "fail",
                "on_changed": "fail",
            },
            "database": {
                "enabled": database_enabled,
                "name": self.database_name,
                "options_file": str(self.options_path) if database_enabled else "",
                "dump_binary": str(self.dump_binary) if database_enabled else "",
                "options_profile": "mariadb-dump-full-v1",
                "max_dump_bytes": 8388608,
                "expected_objects": self.expected_objects,
                "inventory_file": str(self.inventory_path) if database_enabled else "",
                "require_innodb": True,
            },
            "audit": {
                "log_file": str(self.audit_path),
                "max_bytes": 1048576,
            },
        }
        if self.runtime_profile == "production":
            config["runtime_profile"] = "production"
            config["database"]["inventory_file"] = ""
        if mutate is not None:
            mutate(config)
        return config

    def write_config(self, config=None, raw=None):
        if raw is not None:
            self.config_path.write_text(raw, encoding="utf-8")
        else:
            self.config_path.write_text(json.dumps(config or self.config, indent=2), encoding="utf-8")
        _chmod(self.config_path, 0o600)

    def env(self, extra=None):
        return native_php_env(extra)

    def cli(self, *args, env_extra=None, expect=0, php_options=(), preexec_fn=None):
        result = subprocess.run(
            native_php_command(AGENT_BIN, *args, php_options=php_options),
            capture_output=True,
            text=True,
            env=self.env(env_extra),
            cwd=str(self.root),
            preexec_fn=preexec_fn,
        )
        if expect is not None and result.returncode != expect:
            raise AssertionError(
                f"CLI exit {result.returncode} (expected {expect})\nSTDOUT: {result.stdout}\nSTDERR: {result.stderr}"
            )
        success = None
        error = None
        out_lines = [line for line in result.stdout.splitlines() if line.strip()]
        if out_lines:
            try:
                success = json.loads(out_lines[-1])
            except json.JSONDecodeError:
                success = None
        err_lines = [
            line
            for line in result.stderr.splitlines()
            if line.strip()
            and not line.startswith("MIB search path:")
            and not line.startswith("Cannot find module (")
        ]
        json_err = None
        for line in reversed(err_lines):
            if line.startswith("{"):
                json_err = line
                break
        if json_err is not None:
            error = json.loads(json_err)
            result = subprocess.CompletedProcess(result.args, result.returncode, result.stdout, json_err + "\n")
        elif err_lines:
            error = "\n".join(err_lines)
        return result, success, error

    def prepare(self, backup_type="FILES", expect=0, env_extra=None):
        result, success, error = self.cli(
            "prepare",
            f"--config={self.config_path}",
            f"--type={backup_type}",
            expect=expect,
            env_extra=env_extra,
        )
        return result, success, error

    def work_dir(self, job_id):
        return self.work / job_id

    def staging_dir(self, job_id):
        return self.staging / job_id

    def lock_dir(self):
        return self.state / "run.lock"

    def write_dump_result(self, job_id, sql_bytes, exit_code="0", job_marker=None, stderr=b""):
        work = self.work_dir(job_id)
        files = {
            "dump.sql.part": sql_bytes,
            "dump.exit": (exit_code + "\n").encode("utf-8"),
            "dump.job": ((job_marker if job_marker is not None else job_id) + "\n").encode("utf-8"),
            "dump.stderr": stderr,
        }
        for name, content in files.items():
            path = work / name
            path.write_bytes(content)
            _chmod(path, 0o600)


@pytest.fixture
def fixture():
    f = Fixture()
    yield f
    shutil.rmtree(f.root, ignore_errors=True)


def test_probe_reports_local_capabilities_without_neubox_claim(fixture):
    result, payload, error = fixture.cli("probe", f"--config={fixture.config_path}")
    assert error is None
    assert payload["scope"] == "local_runtime_only"
    assert payload["neubox_compatibility_claimed"] is False
    assert payload["config_loaded"] is True
    assert payload["extensions"]["json"] == "available"
    assert payload["extensions"]["zip"] == "available"
    assert payload["php"]["cli_sapi"] is True
    assert payload["php"]["version_ok_8_2"] is True
    assert payload["crypto"]["publication_crypto_ready"] is False
    text = result.stdout
    assert "fixture-pass-123456" not in text
    assert "fixture_user" not in text


def test_files_prepare_verify_cleanup_and_no_ready(fixture):
    result, payload, error = fixture.prepare("FILES")
    assert error is None
    job_id = payload["job_id"]
    token = payload["token"]
    assert payload["state"] == "capture_complete_private"
    assert payload["metadata"]["publishable"] is False
    assert payload["metadata"]["encrypted"] is False
    assert payload["metadata"]["signed"] is False
    assert payload["files"]["files_count"] == 4
    assert fixture.lock_dir().is_dir()
    assert not (fixture.private / "ready").exists()
    assert not (fixture.root / "ready").exists()
    meta = fixture.staging_dir(job_id) / "private-metadata.json"
    meta_obj = json.loads(meta.read_text(encoding="utf-8"))
    assert meta_obj["capture_state"] == "capture_complete_private"
    assert meta_obj["publishable"] is False
    assert meta_obj["visibility"] == "private_only"
    assert "ciphertext" not in meta.read_text(encoding="utf-8")
    with zipfile.ZipFile(fixture.staging_dir(job_id) / "files.zip") as zf:
        names = sorted(zf.namelist())
        assert names == ["extra/note.txt", "site/empty.txt", "site/index.php", "site/sub/app.js"]
        assert sorted(names) == sorted(zf.namelist())
    result, verified, error = fixture.cli(
        "verify", f"--config={fixture.config_path}", f"--job={job_id}"
    )
    assert error is None
    assert verified["verification"]["verified"] is True
    assert verified["verification"]["files"]["files_count"] == 4
    result, cleaned, error = fixture.cli(
        "cleanup",
        f"--config={fixture.config_path}",
        f"--job={job_id}",
        f"--token={token}",
    )
    assert error is None
    assert cleaned["lock_released"] is True
    assert cleaned["artifacts_preserved"] is True
    assert not fixture.lock_dir().exists()
    assert not fixture.work_dir(job_id).exists()
    assert fixture.staging_dir(job_id).joinpath("files.zip").exists()
    log = fixture.audit_path.read_text(encoding="utf-8")
    assert token not in log
    assert "fixture-pass-123456" not in log
    assert "job.capture_complete_private" in log
    assert "job.cleanup" in log


def test_lock_busy_second_prepare_rejected_without_breaking_first(fixture):
    _, first, _ = fixture.prepare("FILES")
    second, payload, error = fixture.prepare("FILES", expect=4)
    assert payload is None
    assert error["error"]["code"] == "lock_busy"
    # The first lock remains owned by the first job.
    store_lock = fixture.lock_dir()
    assert (store_lock / "job_id").read_text(encoding="utf-8").strip() == first["job_id"]
    # Wrong token cannot cleanup or finalize.
    result, payload, error = fixture.cli(
        "cleanup",
        f"--config={fixture.config_path}",
        f"--job={first['job_id']}",
        f"--token={'0' * 64}",
        expect=4,
    )
    assert error["error"]["code"] == "lock_not_owned"
    assert fixture.lock_dir().exists()


def test_symlink_in_source_rejected_and_lock_released(fixture):
    target = fixture.source / "site" / "index.php"
    link = fixture.source / "site" / "link.php"
    try:
        os.symlink(target, link)
    except (OSError, NotImplementedError):
        pytest.skip("symlink creation not permitted on this filesystem")
    result, payload, error = fixture.prepare("FILES", expect=5)
    assert payload is None
    assert error["error"]["code"] == "symlink_rejected"
    assert not fixture.lock_dir().exists()
    jobs_root = fixture.state / "jobs"
    assert jobs_root.exists()
    assert not (fixture.staging / "files.zip").exists()


def test_file_size_limit_fails_closed(fixture):
    config = fixture.make_config(lambda c: c["limits"].update({"max_file_bytes": 10, "max_total_bytes": 100}))
    fixture.write_config(config)
    result, payload, error = fixture.prepare("FILES", expect=5)
    assert error["error"]["code"] == "file_size_limit_exceeded"
    assert not fixture.lock_dir().exists()


def test_invalid_config_unknown_field_duplicate_and_webroot(fixture):
    config = fixture.make_config(lambda c: c.update({"unexpected": True}))
    fixture.write_config(config)
    _, _, error = fixture.cli("probe", f"--config={fixture.config_path}", expect=3)
    assert error["error"]["code"] == "config_invalid"

    raw = json.dumps(fixture.config, indent=2)
    raw = raw.replace('"site_id": "site_fixture",', '"site_id": "site_fixture", "site_id": "site_other",', 1)
    fixture.write_config(raw=raw)
    _, _, error = fixture.cli("probe", f"--config={fixture.config_path}", expect=1)
    assert error["error"]["code"] == "json_duplicate_key"

    web_private = fixture.web / "public_html" / "private_agent"
    web_private.mkdir(parents=True, exist_ok=True)
    _chmod(web_private, 0o700)
    bad = fixture.make_config(lambda c: c.update({"private_root": str(web_private)}))
    fixture.write_config(bad)
    _, _, error = fixture.cli("probe", f"--config={fixture.config_path}", expect=3)
    assert error["error"]["code"] == "path_web_visible"


def test_database_options_reject_disallowed_directives(fixture):
    fixture.options_path.write_text(
        "[client]\nuser=fixture_user\npassword=fixture-pass-123456\nexec=/bin/sh\n",
        encoding="utf-8",
    )
    _, _, error = fixture.cli("prepare", f"--config={fixture.config_path}", "--type=DATABASE", expect=3)
    assert error["error"]["code"] == "database_options_invalid"


def test_database_fixture_prepare_finalize_verify_cleanup(fixture):
    result, prepared, error = fixture.prepare("DATABASE")
    assert error is None
    job_id = prepared["job_id"]
    token = prepared["token"]
    assert prepared["state"] == "dump_pending"
    assert prepared["files"] is None
    assert prepared["database_plan"]["database_name"] == "fixture_db"
    assert "fixture-pass-123456" not in result.stdout
    work = fixture.work_dir(job_id)
    assert (work / "database.cnf").is_file()
    assert (work / "dump-plan.env").is_file()
    assert "fixture-pass-123456" not in (work / "dump-plan.env").read_text(encoding="utf-8")
    assert "password=fixture-pass-123456" in (work / "database.cnf").read_text(encoding="utf-8")

    marker = b"CREATE TABLE users (id INT);\n-- Dump completed on 2026-12-17 12:00:00\n"
    fixture.write_dump_result(job_id, marker)
    result, finalized, error = fixture.cli(
        "finalize",
        f"--config={fixture.config_path}",
        f"--job={job_id}",
        f"--token={token}",
    )
    assert error is None
    assert finalized["state"] == "capture_complete_private"
    assert finalized["metadata"]["publishable"] is False
    assert finalized["database"]["marker_valid"] is True
    assert fixture.staging_dir(job_id).joinpath("database.sql").is_file()
    assert not fixture.staging_dir(job_id).joinpath("files.zip").exists()
    result, verified, error = fixture.cli("verify", f"--config={fixture.config_path}", f"--job={job_id}")
    assert error is None
    assert verified["verification"]["database"]["database_name"] == "fixture_db"
    result, cleaned, error = fixture.cli(
        "cleanup",
        f"--config={fixture.config_path}",
        f"--job={job_id}",
        f"--token={token}",
    )
    assert error is None
    assert cleaned["lock_released"] is True
    assert not fixture.work_dir(job_id).exists()
    assert fixture.staging_dir(job_id).joinpath("database.sql").is_file()
    # Cannot finalize twice: lock is gone.
    result, payload, error = fixture.cli(
        "finalize",
        f"--config={fixture.config_path}",
        f"--job={job_id}",
        f"--token={token}",
        expect=5,
    )
    assert error["error"]["code"] == "lock_missing"


def test_finalize_rejects_bad_marker_and_nonzero_exit_then_fail_cleanup(fixture):
    _, prepared, _ = fixture.prepare("DATABASE")
    job_id = prepared["job_id"]
    token = prepared["token"]
    fixture.write_dump_result(job_id, b"CREATE TABLE t (id INT);\n")
    result, payload, error = fixture.cli(
        "finalize",
        f"--config={fixture.config_path}",
        f"--job={job_id}",
        f"--token={token}",
        expect=5,
    )
    assert error["error"]["code"] == "dump_marker_invalid"
    assert fixture.lock_dir().exists()
    result, payload, error = fixture.cli(
        "finalize",
        f"--config={fixture.config_path}",
        f"--job={job_id}",
        f"--token={token}",
        expect=5,
    )
    assert error["error"]["code"] == "dump_marker_invalid"
    result, failed, error = fixture.cli(
        "fail",
        f"--config={fixture.config_path}",
        f"--job={job_id}",
        f"--token={token}",
        "--reason=dump_marker_invalid",
    )
    assert error is None
    assert failed["state"] == "failed"
    result, failed_again, error = fixture.cli(
        "fail",
        f"--config={fixture.config_path}",
        f"--job={job_id}",
        f"--token={token}",
        "--reason=dump_marker_invalid",
    )
    assert error is None
    assert failed_again["idempotent"] is True
    result, cleaned, error = fixture.cli(
        "cleanup",
        f"--config={fixture.config_path}",
        f"--job={job_id}",
        f"--token={token}",
    )
    assert error is None
    assert cleaned["artifacts_preserved"] is False
    assert not fixture.lock_dir().exists()
    assert not fixture.work_dir(job_id).exists()
    assert not fixture.staging_dir(job_id).exists()


def test_marker_alone_insufficient_when_exit_nonzero(fixture):
    _, prepared, _ = fixture.prepare("DATABASE")
    job_id = prepared["job_id"]
    token = prepared["token"]
    marker = b"SELECT 1;\n-- Dump completed on 2026-12-17 12:00:00\n"
    fixture.write_dump_result(job_id, marker, exit_code="1")
    _, _, error = fixture.cli(
        "finalize",
        f"--config={fixture.config_path}",
        f"--job={job_id}",
        f"--token={token}",
        expect=5,
    )
    assert error["error"]["code"] == "dump_exit_nonzero"


def test_inventory_incomplete_and_mismatch_fail_before_lock(fixture):
    bad = json.loads(json.dumps(fixture.inventory))
    bad["visibility_complete"] = False
    fixture.inventory_path.write_text(json.dumps(bad), encoding="utf-8")
    _, _, error = fixture.prepare("DATABASE", expect=5)
    assert error["error"]["code"] == "database_inventory_incomplete"
    assert not fixture.lock_dir().exists()

    bad = json.loads(json.dumps(fixture.inventory))
    bad["objects"]["tables"] = ["orders"]
    fixture.inventory_path.write_text(json.dumps(bad), encoding="utf-8")
    _, _, error = fixture.prepare("DATABASE", expect=5)
    assert error["error"]["code"] == "database_inventory_mismatch"
    assert not fixture.lock_dir().exists()

    bad = json.loads(json.dumps(fixture.inventory))
    bad["non_transactional_tables"] = ["legacy_myisam"]
    fixture.inventory_path.write_text(json.dumps(bad), encoding="utf-8")
    _, _, error = fixture.prepare("DATABASE", expect=5)
    assert error["error"]["code"] == "database_non_transactional_unsupported"
    assert not fixture.lock_dir().exists()


def test_full_capture_contains_files_and_database(fixture):
    _, prepared, error = fixture.prepare("FULL")
    assert error is None
    assert prepared["state"] == "dump_pending"
    job_id = prepared["job_id"]
    token = prepared["token"]
    marker = b"CREATE TABLE users (id INT);\n-- Dump completed on 2026-12-17 12:00:00\n"
    fixture.write_dump_result(job_id, marker)
    result, finalized, error = fixture.cli(
        "finalize",
        f"--config={fixture.config_path}",
        f"--job={job_id}",
        f"--token={token}",
    )
    assert error is None
    assert finalized["files"]["files_count"] == 4
    assert finalized["database"]["sql_size"] == len(marker)
    assert fixture.staging_dir(job_id).joinpath("files.zip").is_file()
    assert fixture.staging_dir(job_id).joinpath("database.sql").is_file()
    _, verified, error = fixture.cli("verify", f"--config={fixture.config_path}", f"--job={job_id}")
    assert error is None
    assert verified["verification"]["files"]["files_count"] == 4
    assert verified["verification"]["database"]["marker_valid"] is True


def test_run_files_one_shot_and_run_database_requires_wrapper(fixture):
    _, payload, error = fixture.cli(
        "run", f"--config={fixture.config_path}", "--type=FILES"
    )
    assert error is None
    assert payload["command"] == "run"
    assert payload["state"] == "capture_complete_private"
    assert payload["cleaned"] is True
    assert payload["verify"]["verified"] is True
    assert payload["verify"]["files"]["files_count"] == 4
    assert not fixture.lock_dir().exists()
    assert fixture.staging_dir(payload["job_id"]).joinpath("files.zip").is_file()
    assert not fixture.work_dir(payload["job_id"]).exists()

    _, payload, error = fixture.cli(
        "run", f"--config={fixture.config_path}", "--type=DATABASE", expect=5
    )
    assert payload is None
    assert error["error"]["code"] == "wrapper_required"
    assert not fixture.lock_dir().exists()


def test_verify_and_cleanup_reject_tampered_zip(fixture):
    _, prepared, _ = fixture.prepare("FILES")
    job_id = prepared["job_id"]
    token = prepared["token"]
    zip_path = fixture.staging_dir(job_id) / "files.zip"
    zip_path.write_bytes(zip_path.read_bytes() + b"tamper")
    _, _, error = fixture.cli(
        "verify", f"--config={fixture.config_path}", f"--job={job_id}", expect=1
    )
    assert error["error"]["code"] == "file_verification_failed"
    _, _, error = fixture.cli(
        "cleanup",
        f"--config={fixture.config_path}",
        f"--job={job_id}",
        f"--token={token}",
        expect=1,
    )
    assert error["error"]["code"] == "file_verification_failed"
    assert fixture.lock_dir().exists()
    assert fixture.staging_dir(job_id).joinpath("private-metadata.json").is_file()


def test_verify_rejects_metadata_extra_field(fixture):
    _, prepared, _ = fixture.prepare("FILES")
    job_id = prepared["job_id"]
    meta_path = fixture.staging_dir(job_id) / "private-metadata.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta["signature"] = "not-allowed"
    meta_path.write_text(
        json.dumps(meta, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n",
        encoding="utf-8",
    )
    _, _, error = fixture.cli(
        "verify", f"--config={fixture.config_path}", f"--job={job_id}", expect=1
    )
    assert error["error"]["code"] == "metadata_invalid"


def test_verify_rejects_sql_tamper(fixture):
    _, prepared, _ = fixture.prepare("DATABASE")
    db_job = prepared["job_id"]
    db_token = prepared["token"]
    marker = b"SELECT 1;\n-- Dump completed on 2026-12-17 12:00:00\n"
    fixture.write_dump_result(db_job, marker)
    _, _, error = fixture.cli(
        "finalize",
        f"--config={fixture.config_path}",
        f"--job={db_job}",
        f"--token={db_token}",
    )
    assert error is None
    sql_path = fixture.staging_dir(db_job) / "database.sql"
    sql_path.write_bytes(sql_path.read_bytes() + b"x")
    _, _, error = fixture.cli(
        "verify", f"--config={fixture.config_path}", f"--job={db_job}", expect=1
    )
    assert error["error"]["code"] == "database_verification_failed"


def test_cleanup_active_job_conflict_keeps_lock_and_work(fixture):
    _, prepared, _ = fixture.prepare("DATABASE")
    job_id = prepared["job_id"]
    token = prepared["token"]
    _, _, error = fixture.cli(
        "cleanup",
        f"--config={fixture.config_path}",
        f"--job={job_id}",
        f"--token={token}",
        expect=7,
    )
    assert error["error"]["code"] == "state_conflict"
    assert fixture.lock_dir().exists()
    assert fixture.work_dir(job_id).exists()


def test_config_rejects_symlink_relative_ids_and_web_overlap(fixture):
    _, _, error = fixture.cli("probe", "--config=relative/agent.json", expect=3)
    assert error["error"]["code"] == "path_invalid"

    link = fixture.private / "agent-link.json"
    try:
        os.symlink(fixture.config_path, link)
    except (OSError, NotImplementedError):
        link = None
    if link is not None:
        _, _, error = fixture.cli("probe", f"--config={link}", expect=3)
        assert error["error"]["code"] == "path_invalid"

    bad = fixture.make_config(lambda c: c.update({"site_id": "bad id\n"}))
    fixture.write_config(bad)
    _, _, error = fixture.cli("probe", f"--config={fixture.config_path}", expect=3)
    assert error["error"]["code"] == "config_invalid"

    bad = fixture.make_config(
        lambda c: c.update({"allowed_directories": ["site", "site/sub"]})
    )
    fixture.write_config(bad)
    _, _, error = fixture.cli("probe", f"--config={fixture.config_path}", expect=3)
    assert error["error"]["code"] == "path_invalid"

    web_inside_private = fixture.private / "web_inside"
    web_inside_private.mkdir(exist_ok=True)
    bad = fixture.make_config(
        lambda c: c.update({"web_roots": [str(web_inside_private)]})
    )
    fixture.write_config(bad)
    _, _, error = fixture.cli("probe", f"--config={fixture.config_path}", expect=3)
    assert error["error"]["code"] == "path_invalid"


def test_fixture_and_production_profile_fail_closed(fixture):
    fixture.write_config()
    _, _, error = fixture.cli(
        "probe",
        f"--config={fixture.config_path}",
        env_extra={"BACKUP_SENTINEL_TEST_MODE": "0"},
        expect=3,
    )
    assert error["error"]["code"] == "fixture_mode_not_allowed"

    bad = fixture.make_config(
        lambda c: (
            c.update({"runtime_profile": "production"}),
            c["database"].update(
                {"inventory_file": "", "dump_binary": str(fixture.dump_binary)}
            ),
        )
    )
    fixture.write_config(bad)
    _, _, error = fixture.cli("probe", f"--config={fixture.config_path}", expect=3)
    assert error["error"]["code"] == "config_invalid"


def test_usage_and_error_sanitization(fixture):
    result, payload, error = fixture.cli("prepare", f"--config={fixture.config_path}", expect=2)
    assert error["error"]["code"] == "usage_invalid"
    result, payload, error = fixture.cli(
        "prepare", f"--config={fixture.config_path}", "--type=FILES", "--bogus=1", expect=2
    )
    assert error["error"]["code"] == "usage_invalid"
    result, payload, error = fixture.cli("nope", expect=2)
    assert error["error"]["code"] == "usage_invalid"
    # Errors must not reveal the database password.
    fixture.options_path.write_text(
        "[client]\nuser=fixture_user\npassword=fixture-pass-123456\nexec=/bin/sh\n",
        encoding="utf-8",
    )
    result, payload, error = fixture.cli(
        "prepare", f"--config={fixture.config_path}", "--type=DATABASE", expect=3
    )
    combined = result.stdout + result.stderr
    assert "fixture-pass-123456" not in combined
    assert "fixture_user" not in combined
