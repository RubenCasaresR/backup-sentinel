import copy
import gzip
import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from php_native import PHP_EXE, native_php_env
from test_neubox_end_to_end import NeuboxLab
from test_phase1032_php_core import REPO, Fixture, _chmod
from test_phase1032_wrapper_native import NATIVE_DUMP
from test_phase10332_crypto import DUMP_MARKER, CryptoFixture
from test_phase10333_publication import published_dir

from sentinel_neubox.verify import PackageVerifier
from sentinel_neubox.worker import run_once, verify_local

SCRIPTS = REPO / "scripts"
sys.path.insert(0, str(SCRIPTS))
import check_php82_compat as compat_checker
import phase3_package as packager

AGENT_ROOT = REPO / "agent" / "php"
PILOT_BACKEND = "cpanel_private_directory_v1"
PILOT_EXPECTED = {
    "tables": ["orders", "users"],
    "views": ["v_users"],
    "triggers": [],
    "routines": [],
    "events": [],
    "sequences": [],
}


def pilot_inventory(database="fixture_db"):
    return {
        "schema_version": 1,
        "inventory_profile": "backup-sentinel-pilot-db-inventory/1",
        "database": database,
        "capture_scope": "tables_views_only",
        "object_visibility": {
            "tables": "complete",
            "views": "complete",
            "triggers": "not_in_scope",
            "routines": "not_in_scope",
            "events": "not_in_scope",
            "sequences": "not_in_scope",
        },
        "objects": copy.deepcopy(PILOT_EXPECTED),
        "non_transactional_tables": [],
        "captured_at": "2026-12-18T12:00:00Z",
    }


def configure_pilot(fixture, crypto, database_enabled=True):
    expected = copy.deepcopy(PILOT_EXPECTED)
    fixture.expected_objects = expected
    inventory = pilot_inventory(fixture.database_name)
    fixture.inventory_path.write_text(json.dumps(inventory, indent=2) + "\n", encoding="utf-8")
    _chmod(fixture.inventory_path, 0o600)
    config = fixture.make_config()
    config["runtime_profile"] = "pilot"
    config["publication"] = {"backend": PILOT_BACKEND}
    config["crypto"] = crypto.crypto
    config["database"].update(
        {
            "options_profile": "mariadb-dump-basic-v1",
            "expected_objects": expected,
            "inventory_file": str(fixture.inventory_path),
        }
    )
    if not database_enabled:
        config["database"].update(
            {"enabled": False, "options_file": "", "dump_binary": "", "inventory_file": ""}
        )
    fixture.config = config
    fixture.write_config()
    return config


def make_pilot_fixture(database_enabled=True):
    fixture = Fixture()
    crypto = CryptoFixture(fixture)
    configure_pilot(fixture, crypto, database_enabled)
    return fixture, crypto


@pytest.fixture
def pilot():
    fixture, crypto = make_pilot_fixture()
    try:
        yield fixture, crypto
    finally:
        shutil.rmtree(fixture.root, ignore_errors=True)


def probe(fixture, expect=0, env_extra=None):
    return fixture.cli(
        "probe",
        f"--config={fixture.config_path}",
        expect=expect,
        env_extra=env_extra,
    )


def test_pilot_config_requires_publication_backend_and_basic_scope(pilot):
    fixture, _crypto = pilot
    _result, payload, error = probe(fixture)
    assert error is None, payload
    assert payload["configuration"]["runtime_profile"] == "pilot"
    assert payload["configuration"]["publication_backend"] == PILOT_BACKEND
    assert payload["database"]["options_profile"] == "mariadb-dump-basic-v1"
    assert payload["ready_for_private_database_capture"] is True

    base = copy.deepcopy(fixture.config)
    variants = []
    missing_publication = copy.deepcopy(base)
    missing_publication.pop("publication")
    variants.append(("missing publication", missing_publication, "config_invalid"))
    shared_backend = copy.deepcopy(base)
    shared_backend["publication"]["backend"] = "shared_directory_lab"
    variants.append(("fixture backend in pilot", shared_backend, "config_invalid"))
    production = copy.deepcopy(base)
    production["runtime_profile"] = "production"
    variants.append(("production with publication", production, "config_invalid"))
    full_profile = copy.deepcopy(base)
    full_profile["database"]["options_profile"] = "mariadb-dump-full-v1"
    variants.append(("full dump profile in pilot", full_profile, "config_invalid"))
    unsupported = copy.deepcopy(base)
    unsupported["database"]["expected_objects"]["triggers"] = ["audit_trigger"]
    variants.append(("expected trigger in pilot", unsupported, "config_invalid"))
    no_inventory_path = copy.deepcopy(base)
    no_inventory_path["database"]["inventory_file"] = ""
    variants.append(("missing inventory path", no_inventory_path, "config_invalid"))
    outside_inventory = fixture.root / "outside-inventory.json"
    outside_inventory.write_text(json.dumps(pilot_inventory()), encoding="utf-8")
    _chmod(outside_inventory, 0o600)
    escapes_private = copy.deepcopy(base)
    escapes_private["database"]["inventory_file"] = str(outside_inventory)
    variants.append(("inventory outside private root", escapes_private, "inventory_file_insecure"))

    try:
        for label, config, code in variants:
            fixture.write_config(config)
            _result, payload, error = probe(fixture, expect=3)
            assert payload is None, label
            assert error["error"]["code"] == code, label
    finally:
        fixture.write_config(fixture.config)


def test_pilot_allows_onboarding_before_inventory_then_requires_it(pilot):
    fixture, _crypto = pilot
    fixture.inventory_path.unlink()
    _result, payload, error = probe(fixture)
    assert error is None, payload
    assert payload["config_loaded"] is True
    assert payload["configuration"]["publication_backend"] == PILOT_BACKEND

    _result, prepared, error = fixture.prepare("FULL", expect=5)
    assert prepared is None
    assert error["error"]["code"] == "database_inventory_unverified"
    assert not fixture.lock_dir().exists()
    assert not fixture.inventory_path.exists()


def test_pilot_files_publication_works_without_test_mode():
    fixture, crypto = make_pilot_fixture(database_enabled=False)
    try:
        _result, prepared, error = fixture.prepare("FILES")
        assert error is None, prepared
        job_id = prepared["job_id"]
        token = prepared["token"]
        _result, sealed, error = fixture.cli(
            "seal",
            f"--config={fixture.config_path}",
            f"--job={job_id}",
            f"--token={token}",
            "--sequence=4",
        )
        assert error is None, sealed
        _result, published, error = fixture.cli(
            "publish",
            f"--config={fixture.config_path}",
            f"--job={job_id}",
            f"--token={token}",
            env_extra={"BACKUP_SENTINEL_TEST_MODE": None},
        )
        assert error is None, published
        assert published["publishable"] is False
        assert published["publication"]["backend"] == PILOT_BACKEND
        assert published["publication"]["verified"] is True
        assert published_dir(fixture, job_id).is_dir()

        verifier = PackageVerifier(trusted_keys=crypto.trusted_tuple)
        restored = fixture.root / "restored"
        decrypted = verifier.verify_and_decrypt(
            published_dir(fixture, job_id),
            recovery_secret_key=crypto.recipient_secret,
            recipient_public_key=crypto.recipient_public,
            output_dir=restored,
            expected_job_id=job_id,
            expected_type="FILES",
            expected_sequence=4,
            expected_identity=("site_fixture", "source_fixture", "agent_fixture"),
        )
        assert decrypted["verified"] is True
        assert (restored / "files.zip").is_file()
    finally:
        shutil.rmtree(fixture.root, ignore_errors=True)


def test_pilot_seal_auto_persists_sequence_warning_and_publishes_full(pilot):
    fixture, crypto = pilot
    _result, prepared, error = fixture.prepare("FULL")
    assert error is None, prepared
    job_id = prepared["job_id"]
    token = prepared["token"]
    fixture.write_dump_result(job_id, DUMP_MARKER)
    _result, finalized, error = fixture.cli(
        "finalize",
        f"--config={fixture.config_path}",
        f"--job={job_id}",
        f"--token={token}",
    )
    assert error is None, finalized
    assert finalized["state"] == "capture_complete_private"

    _result, sealed, error = fixture.cli(
        "seal-auto",
        f"--config={fixture.config_path}",
        f"--job={job_id}",
        f"--token={token}",
    )
    assert error is None, sealed
    assert sealed["command"] == "seal-auto"
    assert sealed["sequence_number"] == 1
    sequence_file = fixture.state / "sequence.json"
    assert stat.S_IMODE(os.stat(sequence_file).st_mode) == 0o600
    sequence = json.loads(sequence_file.read_text(encoding="utf-8"))
    assert sequence == {
        "schema_version": 1,
        "site_id": "site_fixture",
        "source_id": "source_fixture",
        "agent_id": "agent_fixture",
        "last_sequence": 1,
        "last_job_id": job_id,
    }

    manifest = json.loads(
        (fixture.staging_dir(job_id) / "sealed" / "manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["sequence_number"] == 1
    assert manifest["warnings"] == ["database_capture_scope_tables_views_only"]
    assert manifest["backup_type"] == "FULL"

    _result, published, error = fixture.cli(
        "publish",
        f"--config={fixture.config_path}",
        f"--job={job_id}",
        f"--token={token}",
    )
    assert error is None, published
    assert published["publishable"] is False
    assert published["publication"]["backend"] == PILOT_BACKEND
    target = published_dir(fixture, job_id)
    assert sorted(os.listdir(target)) == [
        "database.sql.enc",
        "files.zip.enc",
        "manifest.json",
        "manifest.sig",
    ]
    verifier = PackageVerifier(trusted_keys=crypto.trusted_tuple)
    restored = fixture.root / "restored-full"
    decrypted = verifier.verify_and_decrypt(
        target,
        recovery_secret_key=crypto.recipient_secret,
        recipient_public_key=crypto.recipient_public,
        output_dir=restored,
        expected_job_id=job_id,
        expected_type="FULL",
        expected_sequence=1,
        expected_identity=("site_fixture", "source_fixture", "agent_fixture"),
    )
    assert decrypted["verified"] is True
    assert (restored / "database.sql").read_bytes() == DUMP_MARKER

    _result, verified, error = fixture.cli(
        "verify", f"--config={fixture.config_path}", f"--job={job_id}"
    )
    assert error is None, verified
    assert verified["verification"]["verified"] is True
    assert verified["verification"]["capture_state"] == "published"
    assert verified["verification"]["publication"]["backend"] == PILOT_BACKEND
    _result, cleaned, error = fixture.cli(
        "cleanup",
        f"--config={fixture.config_path}",
        f"--job={job_id}",
        f"--token={token}",
    )
    assert error is None, cleaned
    assert cleaned["lock_released"] is True
    assert cleaned["artifacts_preserved"] is True
    assert not fixture.lock_dir().exists()


def test_run_pilot_wrapper_captures_basic_dump_seals_publishes_and_increments_sequence(tmp_path):
    fixture, crypto = make_pilot_fixture()
    try:
        dump_log = fixture.root / "pilot-dump-args.log"
        fixture.dump_binary.write_text(NATIVE_DUMP, encoding="utf-8")
        _chmod(fixture.dump_binary, 0o700)
        script = AGENT_ROOT / "bin" / "run-pilot.sh"
        assert stat.S_IMODE(os.stat(script).st_mode) == 0o700
        env = fixture.env(
            {
                "BACKUP_SENTINEL_TEST_ROOT": str(fixture.root),
                "NATIVE_DUMP_LOG": str(dump_log),
            }
        )
        seen_jobs = set()
        for sequence, job_number in ((1, 1), (2, 2)):
            result = subprocess.run(
                [
                    "/bin/sh",
                    str(script),
                    f"--config={fixture.config_path}",
                    f"--private-root={fixture.private}",
                    "--type=FULL",
                ],
                capture_output=True,
                text=True,
                env=env,
                cwd=str(fixture.root),
                check=False,
            )
            assert result.returncode == 0, result.stderr
            assert result.stdout == ""
            assert result.stderr == ""
            jobs = sorted(path for path in (fixture.state / "jobs").iterdir() if path.is_dir())
            assert len(jobs) == job_number
            new_jobs = [path for path in jobs if path.name not in seen_jobs]
            assert len(new_jobs) == 1
            job_id = new_jobs[0].name
            seen_jobs.add(job_id)
            state = json.loads(new_jobs[0].joinpath("state.json").read_text(encoding="utf-8"))
            assert state["state"] == "published"
            assert state["type"] == "FULL"
            assert state["publication"]["backend"] == PILOT_BACKEND
            assert not fixture.lock_dir().exists()
            target = published_dir(fixture, job_id)
            assert target.is_dir()
            manifest = json.loads((target / "manifest.json").read_text(encoding="utf-8"))
            assert manifest["sequence_number"] == sequence
            assert manifest["warnings"] == ["database_capture_scope_tables_views_only"]
            assert manifest["backup_type"] == "FULL"

            sequence_state = json.loads(
                (fixture.state / "sequence.json").read_text(encoding="utf-8")
            )
            assert sequence_state["last_sequence"] == sequence
            assert sequence_state["last_job_id"] == job_id

            verifier = PackageVerifier(trusted_keys=crypto.trusted_tuple)
            restored = tmp_path / f"restored-{sequence}"
            decrypted = verifier.verify_and_decrypt(
                target,
                recovery_secret_key=crypto.recipient_secret,
                recipient_public_key=crypto.recipient_public,
                output_dir=restored,
                expected_job_id=job_id,
                expected_type="FULL",
                expected_sequence=sequence,
                expected_identity=("site_fixture", "source_fixture", "agent_fixture"),
            )
            assert decrypted["verified"] is True
            assert (restored / "database.sql").read_bytes() == DUMP_MARKER
            assert stat.S_IMODE(os.stat(restored / "files.zip").st_mode) == 0o600

        args = dump_log.read_text(encoding="utf-8").splitlines()
        assert "--skip-triggers" in args
        for flag in ("--triggers", "--routines", "--events", "--force"):
            assert flag not in args
        for flag in ("--single-transaction", "--quick", "--skip-lock-tables", "--hex-blob"):
            assert flag in args
        combined_output = result.stdout + result.stderr
        assert "fixture-pass-123456" not in combined_output
        for forbidden in ("proc_open", "shell_exec", "passthru"):
            assert forbidden not in args
    finally:
        shutil.rmtree(fixture.root, ignore_errors=True)


def test_pilot_wrapper_package_is_consumed_by_ftps_worker_and_decrypts(tmp_path):
    fixture = Fixture()
    laboratory = NeuboxLab(fixture)
    laboratory.start()
    try:
        crypto = laboratory.crypto
        configure_pilot(fixture, crypto)
        dump_log = fixture.root / "pilot-ftps-dump.log"
        fixture.dump_binary.write_text(NATIVE_DUMP, encoding="utf-8")
        _chmod(fixture.dump_binary, 0o700)
        env = fixture.env(
            {
                "BACKUP_SENTINEL_TEST_ROOT": str(fixture.root),
                "NATIVE_DUMP_LOG": str(dump_log),
            }
        )
        result = subprocess.run(
            [
                "/bin/sh",
                str(AGENT_ROOT / "bin" / "run-pilot.sh"),
                f"--config={fixture.config_path}",
                f"--private-root={fixture.private}",
                "--type=FULL",
            ],
            capture_output=True,
            text=True,
            env=env,
            cwd=str(fixture.root),
            check=False,
        )
        assert result.returncode == 0, result.stderr
        assert result.stdout == ""
        assert result.stderr == ""
        jobs = [path for path in (fixture.state / "jobs").iterdir() if path.is_dir()]
        assert len(jobs) == 1
        job_id = jobs[0].name
        assert (laboratory.ready_root() / job_id / "manifest.json").is_file()

        report = run_once(laboratory.settings())
        assert report["status"] == "OK", report
        assert report["verified_count"] == 1
        assert report["failed_count"] == 0
        verified = report["accounts"][0]["verified"][0]
        assert verified["backup_id"] == job_id
        assert verified["sequence_number"] == 1
        assert verified["status"] == "VERIFIED"
        assert verified["downloaded"] is True
        assert verified["ack"] == "written"

        ack = json.loads(
            (laboratory.repository / "acks" / f"account-a-{job_id}.json").read_text(
                encoding="utf-8"
            )
        )
        assert ack["backup_id"] == job_id
        assert ack["cleanup_authorized"] is False
        assert verify_local(laboratory.settings())["status"] == "OK"

        stored = laboratory.repository / "packages" / job_id
        restored = tmp_path / "ftps-restored-full"
        decrypted = PackageVerifier(trusted_keys=crypto.trusted_tuple).verify_and_decrypt(
            stored,
            recovery_secret_key=crypto.recipient_secret,
            recipient_public_key=crypto.recipient_public,
            output_dir=restored,
            expected_job_id=job_id,
            expected_type="FULL",
            expected_sequence=1,
            expected_identity=("site_fixture", "source_fixture", "agent_fixture"),
        )
        assert decrypted["verified"] is True
        assert (restored / "database.sql").read_bytes() == DUMP_MARKER
        assert stat.S_IMODE(os.stat(restored / "files.zip").st_mode) == 0o600
    finally:
        laboratory.stop()
        shutil.rmtree(fixture.root, ignore_errors=True)


def test_pilot_php_units():
    result = subprocess.run(
        [str(PHP_EXE), str(AGENT_ROOT / "tests" / "pilot_units.php")],
        capture_output=True,
        text=True,
        env=native_php_env(),
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "3 pilot unit tests, 0 failures" in result.stdout
    assert "pilot inventory must not claim full visibility" not in result.stderr


def test_phase3_package_is_deterministic_sanitized_and_private(tmp_path):
    first_dir = tmp_path / "first"
    second_dir = tmp_path / "second"
    first = packager.build_package(first_dir, "0.1.0")
    second = packager.build_package(second_dir, "0.1.0")
    archive_first = Path(first["archive"])
    archive_second = Path(second["archive"])
    assert archive_first.read_bytes() == archive_second.read_bytes()
    assert first["archive_sha256"] == second["archive_sha256"]
    assert first["archive_size"] == second["archive_size"]
    assert first["total_files"] == second["total_files"]
    assert Path(first["manifest"]).read_text(encoding="utf-8") == Path(
        second["manifest"]
    ).read_text(encoding="utf-8")
    checksum_line = Path(first["checksum"]).read_text(encoding="utf-8")
    assert checksum_line == f"{first['archive_sha256']}  {archive_first.name}\n"
    manifest = json.loads(Path(first["manifest"]).read_text(encoding="utf-8"))
    assert manifest["schema_version"] == 1
    assert manifest["package"] == "backup-sentinel-agent"
    assert manifest["runtime_profile"] == "pilot"
    assert manifest["total_files"] == len(manifest["files"]) == first["total_files"]
    assert manifest["archive_sha256"] == hashlib.sha256(archive_first.read_bytes()).hexdigest()
    raw_archive = archive_first.read_bytes()
    assert raw_archive[:2] == b"\x1f\x8b"
    assert raw_archive[4:8] == b"\x00\x00\x00\x00"
    with gzip.open(archive_first, "rb") as handle:
        assert len(handle.read()) > 0

    paths = {}
    with tarfile.open(archive_first, "r:gz") as archive:
        members = archive.getmembers()
        assert members
        for member in members:
            assert member.mtime == 0
            assert member.uid == 0
            assert member.gid == 0
            assert member.uname == ""
            assert member.gname == ""
            assert member.name == "backup-sentinel-agent" or member.name.startswith(
                "backup-sentinel-agent/"
            )
            assert ".." not in Path(member.name).parts
            assert not member.issym() and not member.islnk()
            if member.isdir():
                assert member.mode == 0o755
            else:
                assert member.isfile()
                assert member.mode == (
                    0o700 if member.name.startswith("backup-sentinel-agent/bin/") else 0o644
                )
                paths[member.name] = archive.extractfile(member).read()

    expected_required = {
        "backup-sentinel-agent/bin/backup-sentinel-agent.php",
        "backup-sentinel-agent/bin/run-cron.sh",
        "backup-sentinel-agent/bin/run-pilot.sh",
        "backup-sentinel-agent/config/agent.pilot.example.json",
        "backup-sentinel-agent/config/database.cnf.example",
        "backup-sentinel-agent/README-PILOT.md",
        "backup-sentinel-agent/src/Cli/Application.php",
        "backup-sentinel-agent/src/Database/DatabaseInventory.php",
        "backup-sentinel-agent/src/State/SequenceCounter.php",
    }
    assert expected_required <= set(paths)
    assert len(paths) == first["total_files"]
    by_path = {entry["path"]: entry for entry in manifest["files"]}
    assert set(by_path) == set(paths)
    for member_name, data in paths.items():
        assert by_path[member_name]["sha256"] == hashlib.sha256(data).hexdigest()
        assert by_path[member_name]["size"] == len(data)
        lowered = member_name.lower()
        for forbidden in (
            "/tests/",
            "__pycache__",
            ".pyc",
            "/crypto_keys/",
            ".seed",
            ".key",
            ".pem",
            "id_rsa",
            "fixture-pass",
        ):
            assert forbidden not in lowered, member_name
        assert not lowered.endswith("/agent.json")
        assert not lowered.endswith("/database.cnf")

    example = json.loads(paths["backup-sentinel-agent/config/agent.pilot.example.json"])
    assert example["runtime_profile"] == "pilot"
    assert example["publication"] == {"backend": PILOT_BACKEND}
    assert example["database"]["options_profile"] == "mariadb-dump-basic-v1"
    for category in ("triggers", "routines", "events", "sequences"):
        assert example["database"]["expected_objects"][category] == []


def test_phase3_package_rejects_unexpected_source_file_and_symlink():
    temp_root = Path(tempfile.mkdtemp(prefix="bs_package_"))
    os.chmod(temp_root, 0o700)
    agent_copy = temp_root / "php"
    try:
        shutil.copytree(AGENT_ROOT, agent_copy, ignore=shutil.ignore_patterns("tests"))
        unexpected = agent_copy / "src" / "unexpected.txt"
        unexpected.write_text("not php\n", encoding="utf-8")
        with pytest.raises(packager.PackageError, match="unexpected non-PHP file"):
            packager.build_archive(agent_copy)
        unexpected.unlink()
        link = agent_copy / "src" / "linked.php"
        os.symlink(agent_copy / "src" / "Cli" / "Application.php", link)
        with pytest.raises(packager.PackageError, match="symbolic link rejected"):
            packager.build_archive(agent_copy)
    finally:
        shutil.rmtree(temp_root, ignore_errors=True)


def test_php82_checker_covers_runtime_and_rejects_php83_php84_features():
    result = compat_checker.check(AGENT_ROOT)
    assert result["issues"] == []
    assert result["lint_failures"] == []
    assert result["files_checked"] >= 40
    assert result["runtime_82_executed"] is (result["host_php_version"] or "").startswith("8.2.")
    assert result["status"] in (
        "static_compatible_runtime_82_pending",
        "php82_runtime_syntax_and_static_checks_passed",
    )
    assert result["compatibility_claim"].startswith("static only")

    bad = (
        "<?php\n"
        "json_validate($value);\n"
        "const string PROFILE = 'x';\n"
        "#[\\Override]\n"
        "public function run(): void {}\n"
        "$class::{ $name }();\n"
        "proc_open('cmd', [], $pipes);\n"
    )
    issues = compat_checker.scan_php_source(bad)
    rules = [issue["rule"] for issue in issues]
    assert any("json_validate" in rule for rule in rules)
    assert any("typed class constants" in rule for rule in rules)
    assert any("Override" in rule for rule in rules)
    assert any("dynamic class constant" in rule for rule in rules)
    assert any("process function" in rule for rule in rules)
    assert compat_checker.scan_php_source(
        "<?php\nfinal class X { public const PROFILE = 'x'; public function ok(): void {} }\n"
    ) == []
