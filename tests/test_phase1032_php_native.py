import json
import os
import shutil
import socket
import stat
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from php_native import PHP_EXE, inspect_php_identity, native_php_command, native_php_env
from test_phase1032_php_core import AGENT_BIN, REPO, Fixture, _chmod, fixture


def assert_mode(path: Path, expected: int) -> None:
    assert stat.S_IMODE(os.stat(path).st_mode) == expected, f"{path} mode"


def parse_error(result) -> dict:
    lines = [line for line in result.stderr.splitlines() if line.strip()]
    assert lines, "missing structured error output"
    return json.loads(lines[-1])


def test_probe_reports_native_linux_sodium_capabilities_without_publication_claim(fixture):
    result, payload, error = fixture.cli("probe", f"--config={fixture.config_path}")
    assert error is None
    identity = json.loads(inspect_php_identity())
    assert payload["scope"] == "local_runtime_only"
    assert payload["neubox_compatibility_claimed"] is False
    assert payload["php"]["version"] == identity["version"]
    assert payload["php"]["version"].startswith("8.3.")
    assert payload["php"]["os_family"] == "Linux"
    assert payload["php"]["sapi"] == "cli"
    assert payload["php"]["cli_sapi"] is True
    assert payload["php"]["test_mode"] is True
    assert payload["extensions"]["sodium"] == "available"
    assert payload["extensions"]["posix"] == "available"
    crypto = payload["crypto"]
    assert crypto["sodium_available"] is True
    assert crypto["sodium_library_version"] == identity["sodium_library_version"]
    assert crypto["sodium_library_version"]
    expected_primitives = {
        "sodium_crypto_secretstream_xchacha20poly1305_init_push",
        "sodium_crypto_secretstream_xchacha20poly1305_push",
        "sodium_crypto_secretstream_xchacha20poly1305_init_pull",
        "sodium_crypto_secretstream_xchacha20poly1305_pull",
        "sodium_crypto_box_seal",
        "sodium_crypto_box_seal_open",
        "sodium_crypto_sign_detached",
        "sodium_crypto_sign_verify_detached",
    }
    assert set(crypto["primitives"]) == expected_primitives
    assert all(value == "available" for value in crypto["primitives"].values())
    assert crypto["publication_crypto_ready"] is False
    assert "not implemented" in crypto["note"]
    assert payload["permissions"]["posix_verifiable"] is True
    assert payload["permissions"]["posix_filesystem"] is True
    assert payload["permissions"]["posix_extension_available"] is True
    assert payload["permissions"]["posix_geteuid_available"] is True
    assert payload["permissions"]["proc_self_status_available"] is True
    assert payload["permissions"]["fileowner_available"] is True
    assert payload["permissions"]["owner_verification_available"] is True
    assert payload["permissions"]["owner_verification_source"] == "posix_geteuid"
    assert payload["ready_for_private_files_capture"] is True
    assert "fixture-pass-123456" not in result.stdout
    assert "fixture_user" not in result.stdout


def test_sodium_primitives_isolated_in_memory_round_trip():
    code = r"""
$ssKey = random_bytes(SODIUM_CRYPTO_SECRETSTREAM_XCHACHA20POLY1305_KEYBYTES);
[$push, $header] = sodium_crypto_secretstream_xchacha20poly1305_init_push($ssKey);
$cipher = sodium_crypto_secretstream_xchacha20poly1305_push(
    $push,
    'synthetic-files',
    '',
    SODIUM_CRYPTO_SECRETSTREAM_XCHACHA20POLY1305_TAG_MESSAGE
);
$pull = sodium_crypto_secretstream_xchacha20poly1305_init_pull($header, $ssKey);
$opened = sodium_crypto_secretstream_xchacha20poly1305_pull($pull, $cipher, '');
if (!is_array($opened) || $opened[0] !== 'synthetic-files') {
    fwrite(STDERR, "secretstream failed\n");
    exit(1);
}
$recipient = sodium_crypto_box_keypair();
$sealed = sodium_crypto_box_seal('synthetic-sql', sodium_crypto_box_publickey($recipient));
$unsealed = sodium_crypto_box_seal_open($sealed, $recipient);
if ($unsealed !== 'synthetic-sql') {
    fwrite(STDERR, "box seal failed\n");
    exit(1);
}
$signer = sodium_crypto_sign_keypair();
$secret = sodium_crypto_sign_secretkey($signer);
$public = sodium_crypto_sign_publickey($signer);
$signature = sodium_crypto_sign_detached('synthetic-manifest', $secret);
if (!sodium_crypto_sign_verify_detached($signature, 'synthetic-manifest', $public)) {
    fwrite(STDERR, "signature verify failed\n");
    exit(1);
}
if (sodium_crypto_sign_verify_detached($signature, 'tampered-manifest', $public)) {
    fwrite(STDERR, "signature accepted tampered data\n");
    exit(1);
}
echo "sodium_primitives_ok\n";
"""
    result = subprocess.run(
        [str(PHP_EXE), "-r", code],
        capture_output=True,
        text=True,
        env=native_php_env(),
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "sodium_primitives_ok"


def test_secret_config_modes_rejected_in_linux_test_mode(fixture):
    assert "BACKUP_SENTINEL_TEST_MODE" in fixture.env()
    for mode in (0o644, 0o666):
        _chmod(fixture.config_path, mode)
        try:
            _, _, error = fixture.cli("probe", f"--config={fixture.config_path}", expect=3)
            assert error["error"]["code"] == "config_file_insecure"
        finally:
            _chmod(fixture.config_path, 0o600)


def test_private_directory_and_secret_file_modes_rejected_in_linux_test_mode(fixture):
    _chmod(fixture.private, 0o755)
    try:
        _, _, error = fixture.cli("probe", f"--config={fixture.config_path}", expect=3)
        assert error["error"]["code"] == "private_dir_insecure"
    finally:
        _chmod(fixture.private, 0o700)

    _chmod(fixture.options_path, 0o644)
    try:
        _, _, error = fixture.prepare("DATABASE", expect=3)
        assert error["error"]["code"] == "secret_file_insecure"
    finally:
        _chmod(fixture.options_path, 0o600)

    _chmod(fixture.inventory_path, 0o644)
    try:
        _, _, error = fixture.prepare("DATABASE", expect=3)
        assert error["error"]["code"] == "inventory_file_insecure"
    finally:
        _chmod(fixture.inventory_path, 0o600)

    fixture.audit_path.write_text("existing audit\n", encoding="utf-8")
    _chmod(fixture.audit_path, 0o644)
    try:
        _, _, error = fixture.cli("probe", f"--config={fixture.config_path}", expect=3)
        assert error["error"]["code"] == "secret_file_insecure"
    finally:
        fixture.audit_path.unlink()


def test_owner_mismatch_fails_closed_for_private_directory(fixture):
    if os.geteuid() == 0:
        pytest.skip("blocked: owner mismatch fixture requires non-root test user")
    root_path = Path("/root")
    try:
        root_stat = os.stat(root_path)
    except OSError:
        pytest.skip("blocked: root-owned 0700 directory is not inspectable")
    if stat.S_IMODE(root_stat.st_mode) != 0o700 or root_stat.st_uid == os.geteuid():
        pytest.skip("blocked: no root-owned 0700 directory available for negative owner check")
    bad = fixture.make_config(lambda c: c.update({"private_root": str(root_path)}))
    fixture.write_config(bad)
    _, _, error = fixture.cli("probe", f"--config={fixture.config_path}", expect=3)
    assert error["error"]["code"] == "private_dir_insecure"


def test_restrictive_umask_produces_private_artifacts(fixture):
    result, payload, error = fixture.cli(
        "prepare",
        f"--config={fixture.config_path}",
        "--type=FILES",
        preexec_fn=lambda: os.umask(0o000),
    )
    assert error is None, result.stderr
    job_id = payload["job_id"]
    for directory in (
        fixture.private,
        fixture.state,
        fixture.work,
        fixture.staging,
        fixture.logs,
        fixture.lock_dir(),
        fixture.work_dir(job_id),
        fixture.staging_dir(job_id),
        fixture.state / "jobs" / job_id,
    ):
        assert_mode(directory, 0o700)
    for file in (
        fixture.config_path,
        fixture.options_path,
        fixture.inventory_path,
        fixture.audit_path,
        fixture.lock_dir() / "job_id",
        fixture.lock_dir() / "token",
        fixture.lock_dir() / "created_at",
        fixture.lock_dir() / "type",
        fixture.state / "jobs" / job_id / "state.json",
        fixture.staging_dir(job_id) / "files.zip",
        fixture.staging_dir(job_id) / "files-index.json",
        fixture.staging_dir(job_id) / "private-metadata.json",
    ):
        assert_mode(file, 0o600)
    assert payload["metadata"]["publishable"] is False
    assert not (fixture.private / "ready").exists()


def test_unreadable_source_fails_controlled_and_releases_lock(fixture):
    target = fixture.source / "site" / "index.php"
    _chmod(target, 0o000)
    try:
        _, _, error = fixture.prepare("FILES", expect=5)
        assert error["error"]["code"] == "source_unreadable"
    finally:
        _chmod(target, 0o644)
    assert not fixture.lock_dir().exists()


def test_symlink_variants_in_source_and_config_are_rejected(fixture):
    external = fixture.source / "site" / "external-link.txt"
    os.symlink("/etc/hostname", external)
    try:
        _, _, error = fixture.prepare("FILES", expect=5)
        assert error["error"]["code"] == "symlink_rejected"
    finally:
        external.unlink()
    assert not fixture.lock_dir().exists()

    directory_link = fixture.source / "site" / "linked-dir"
    os.symlink(fixture.source / "extra", directory_link)
    try:
        _, _, error = fixture.prepare("FILES", expect=5)
        assert error["error"]["code"] == "symlink_rejected"
    finally:
        directory_link.unlink()
    assert not fixture.lock_dir().exists()

    allowed_link = fixture.source / "site-alias"
    os.symlink(fixture.source / "site", allowed_link)
    try:
        bad = fixture.make_config(
            lambda c: c.update({"allowed_directories": ["site", "site-alias"]})
        )
        fixture.write_config(bad)
        _, _, error = fixture.cli("probe", f"--config={fixture.config_path}", expect=3)
        assert error["error"]["code"] == "path_invalid"
    finally:
        allowed_link.unlink()


def test_source_root_symlink_component_is_rejected(fixture):
    alias = fixture.root / "source-alias"
    os.symlink(fixture.source, alias)
    try:
        bad = fixture.make_config(lambda c: c.update({"source_root": str(alias)}))
        fixture.write_config(bad)
        _, _, error = fixture.cli("probe", f"--config={fixture.config_path}", expect=3)
        assert error["error"]["code"] == "path_invalid"
    finally:
        alias.unlink()


def test_fifo_unix_socket_and_control_character_entries_are_rejected(fixture):
    fifo = fixture.source / "site" / "named-pipe"
    os.mkfifo(fifo, 0o600)
    try:
        _, _, error = fixture.prepare("FILES", expect=5)
        assert error["error"]["code"] == "special_file_rejected"
    finally:
        fifo.unlink()
    assert not fixture.lock_dir().exists()

    socket_path = fixture.source / "site" / "temporary.sock"
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        sock.bind(str(socket_path))
        _, _, error = fixture.prepare("FILES", expect=5)
        assert error["error"]["code"] == "special_file_rejected"
    finally:
        sock.close()
        if socket_path.exists() or socket_path.is_socket():
            socket_path.unlink()
    assert not fixture.lock_dir().exists()

    for name in ("bad\nname.txt", "bad\\name.txt"):
        path = fixture.source / "site" / name
        path.write_text("invalid\n", encoding="utf-8")
        try:
            _, _, error = fixture.prepare("FILES", expect=5)
            assert error["error"]["code"] == "path_invalid"
        finally:
            path.unlink()
        assert not fixture.lock_dir().exists()


def test_noncanonical_and_overlapping_roots_rejected(fixture):
    noncanonical_source = fixture.source.parent.as_posix() + "//" + fixture.source.name
    bad = fixture.make_config(lambda c: c.update({"source_root": noncanonical_source}))
    fixture.write_config(bad)
    _, _, error = fixture.cli("probe", f"--config={fixture.config_path}", expect=3)
    assert error["error"]["code"] == "path_invalid"

    bad = fixture.make_config(lambda c: c.update({"allowed_directories": ["site/../extra"]}))
    fixture.write_config(bad)
    _, _, error = fixture.cli("probe", f"--config={fixture.config_path}", expect=3)
    assert error["error"]["code"] == "path_invalid"

    bad = fixture.make_config(lambda c: c.update({"allowed_directories": [".", "site"]}))
    fixture.write_config(bad)
    _, _, error = fixture.cli("probe", f"--config={fixture.config_path}", expect=3)
    assert error["error"]["code"] == "path_invalid"

    transfer_inside_source = fixture.source / "transfer_inside"
    transfer_inside_source.mkdir(mode=0o700)
    bad = fixture.make_config(lambda c: c.update({"transfer_root": str(transfer_inside_source)}))
    fixture.write_config(bad)
    _, _, error = fixture.cli("probe", f"--config={fixture.config_path}", expect=3)
    assert error["error"]["code"] == "path_invalid"


def test_hardlinked_source_file_is_rejected(fixture):
    hardlink = fixture.source / "site" / "hard.php"
    os.link(fixture.source / "site" / "index.php", hardlink)
    try:
        _, payload, error = fixture.prepare("FILES", expect=5)
        assert payload is None
        assert error["error"]["code"] == "hardlink_rejected"
        assert not fixture.lock_dir().exists()
        assert not fixture.staging_dir("11111111-1111-4111-8111-111111111111").exists()
        assert not (fixture.staging / "files.zip").exists()
    finally:
        hardlink.unlink()


def test_hardlink_to_private_staging_tree_is_rejected(fixture):
    target = fixture.work / "out-of-tree-link.txt"
    fixture.work.mkdir(mode=0o700, parents=True, exist_ok=True)
    target.write_text("private data\n", encoding="utf-8")
    _chmod(target, 0o600)
    hardlink = fixture.source / "site" / "linked-private.txt"
    os.link(target, hardlink)
    try:
        _, payload, error = fixture.prepare("FILES", expect=5)
        assert payload is None
        assert error["error"]["code"] == "hardlink_rejected"
        assert not fixture.lock_dir().exists()
        assert not (fixture.staging / "files.zip").exists()
    finally:
        hardlink.unlink()
        target.unlink()


def test_concurrent_native_prepare_allows_single_lock_owner(fixture):
    command = native_php_command(
        AGENT_BIN,
        "prepare",
        f"--config={fixture.config_path}",
        "--type=FILES",
    )
    env = fixture.env()
    processes = [
        subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=env,
            cwd=str(fixture.root),
        )
        for _ in range(3)
    ]
    outcomes = []
    for process in processes:
        stdout, stderr = process.communicate(timeout=30)
        outcomes.append((process.returncode, stdout, stderr))
    winners = [item for item in outcomes if item[0] == 0]
    losers = [item for item in outcomes if item[0] == 4]
    assert len(winners) == 1
    assert len(losers) == 2
    winner = json.loads(winners[0][1].splitlines()[-1])
    for _, _, stderr in losers:
        assert json.loads(stderr.splitlines()[-1])["error"]["code"] == "lock_busy"
    lock = fixture.lock_dir()
    assert lock.is_dir()
    assert (lock / "job_id").read_text(encoding="utf-8").strip() == winner["job_id"]
    assert len(list((fixture.state / "jobs").iterdir())) == 1


def test_duplicate_finalize_rejected_while_lock_held(fixture):
    _, prepared, error = fixture.prepare("DATABASE")
    assert error is None
    job_id = prepared["job_id"]
    token = prepared["token"]
    fixture.write_dump_result(
        job_id,
        b"SELECT 1;\n-- Dump completed on 2026-12-17 12:00:00\n",
    )
    _, finalized, error = fixture.cli(
        "finalize",
        f"--config={fixture.config_path}",
        f"--job={job_id}",
        f"--token={token}",
    )
    assert error is None
    assert finalized["state"] == "capture_complete_private"
    _, _, error = fixture.cli(
        "finalize",
        f"--config={fixture.config_path}",
        f"--job={job_id}",
        f"--token={token}",
        expect=7,
    )
    assert error["error"]["code"] == "state_conflict"
    assert fixture.lock_dir().is_dir()
    _, cleaned, error = fixture.cli(
        "cleanup",
        f"--config={fixture.config_path}",
        f"--job={job_id}",
        f"--token={token}",
    )
    assert error is None
    assert cleaned["lock_released"] is True
    assert not fixture.lock_dir().exists()


def test_stale_lock_is_kept_for_manual_recovery(fixture):
    fixture.state.mkdir(mode=0o700)
    _chmod(fixture.state, 0o700)
    lock = fixture.lock_dir()
    lock.mkdir(mode=0o700)
    _chmod(lock, 0o700)
    contents = {
        "job_id": "11111111-1111-4111-8111-111111111111\n",
        "token": "a" * 64 + "\n",
        "created_at": "2020-01-01T00:00:00Z\n",
        "type": "DATABASE\n",
    }
    for name, value in contents.items():
        path = lock / name
        path.write_text(value, encoding="utf-8")
        _chmod(path, 0o600)
    _, payload, error = fixture.prepare("FILES", expect=4)
    assert payload is None
    assert error["error"]["code"] == "lock_busy"
    assert lock.is_dir()
    for name, value in contents.items():
        assert (lock / name).read_text(encoding="utf-8") == value


def test_metadata_binding_rejects_metadata_and_state_desync(fixture):
    _, prepared, error = fixture.prepare("FILES")
    assert error is None
    job_id = prepared["job_id"]
    token = prepared["token"]
    meta_path = fixture.staging_dir(job_id) / "private-metadata.json"
    state_path = fixture.state / "jobs" / job_id / "state.json"
    original_meta = meta_path.read_text(encoding="utf-8")
    original_state = state_path.read_text(encoding="utf-8")

    mutated_meta = json.loads(original_meta)
    mutated_meta["files"]["files_count"] = 999
    meta_path.write_text(
        json.dumps(mutated_meta, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n",
        encoding="utf-8",
    )
    _chmod(meta_path, 0o600)
    _, _, error = fixture.cli(
        "verify",
        f"--config={fixture.config_path}",
        f"--job={job_id}",
        expect=1,
    )
    assert error["error"]["code"] == "metadata_invalid"

    meta_path.write_text(original_meta, encoding="utf-8")
    _chmod(meta_path, 0o600)
    mutated_state = json.loads(original_state)
    mutated_state["metadata"]["metadata_sha256"] = "0" * 64
    state_path.write_text(
        json.dumps(mutated_state, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n",
        encoding="utf-8",
    )
    _chmod(state_path, 0o600)
    _, _, error = fixture.cli(
        "verify",
        f"--config={fixture.config_path}",
        f"--job={job_id}",
        expect=1,
    )
    assert error["error"]["code"] == "metadata_invalid"

    state_path.write_text(original_state, encoding="utf-8")
    _chmod(state_path, 0o600)
    desynced_state = json.loads(original_state)
    desynced_state["files"]["files_count"] = 999
    state_path.write_text(
        json.dumps(desynced_state, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n",
        encoding="utf-8",
    )
    _chmod(state_path, 0o600)
    _, _, error = fixture.cli(
        "verify",
        f"--config={fixture.config_path}",
        f"--job={job_id}",
        expect=1,
    )
    assert error["error"]["code"] == "metadata_invalid"
    assert fixture.lock_dir().is_dir()
    assert token not in meta_path.read_text(encoding="utf-8")


def test_finalize_rejects_truncated_dump_without_staging_artifacts(fixture):
    _, prepared, error = fixture.prepare("DATABASE")
    assert error is None
    job_id = prepared["job_id"]
    token = prepared["token"]
    fixture.write_dump_result(job_id, b"")
    _, _, error = fixture.cli(
        "finalize",
        f"--config={fixture.config_path}",
        f"--job={job_id}",
        f"--token={token}",
        expect=5,
    )
    assert error["error"]["code"] == "dump_size_invalid"
    assert fixture.lock_dir().is_dir()
    assert not (fixture.staging_dir(job_id) / "database.sql").exists()
    assert not (fixture.staging_dir(job_id) / "private-metadata.json").exists()


def test_cleanup_removes_own_partial_work_and_preserves_staging(fixture):
    _, prepared, error = fixture.prepare("FILES")
    assert error is None
    job_id = prepared["job_id"]
    token = prepared["token"]
    work = fixture.work_dir(job_id)
    leftover = work / "leftover.part"
    leftover.write_text("partial\n", encoding="utf-8")
    _chmod(leftover, 0o600)
    _, cleaned, error = fixture.cli(
        "cleanup",
        f"--config={fixture.config_path}",
        f"--job={job_id}",
        f"--token={token}",
    )
    assert error is None
    assert cleaned["artifacts_preserved"] is True
    assert not work.exists()
    assert (fixture.staging_dir(job_id) / "files.zip").is_file()
    assert (fixture.staging_dir(job_id) / "private-metadata.json").is_file()
    assert not fixture.lock_dir().exists()


def test_cleanup_refuses_symlink_and_keeps_lock_and_target(fixture):
    _, prepared, error = fixture.prepare("FILES")
    assert error is None
    job_id = prepared["job_id"]
    token = prepared["token"]
    work = fixture.work_dir(job_id)
    target = fixture.source / "site" / "index.php"
    link = work / "escape-link"
    os.symlink(target, link)
    _, _, error = fixture.cli(
        "cleanup",
        f"--config={fixture.config_path}",
        f"--job={job_id}",
        f"--token={token}",
        expect=1,
    )
    assert error["error"]["code"] == "cleanup_refused_symlink"
    assert link.is_symlink()
    assert target.is_file()
    assert fixture.lock_dir().is_dir()
    assert work.exists()


def test_agent_runs_with_disabled_process_functions_and_open_basedir(fixture):
    php_options = (
        "-d",
        "disable_functions=proc_open,exec,shell_exec,system,passthru",
        "-d",
        f"open_basedir={REPO}:{fixture.root}",
        "-d",
        "memory_limit=128M",
    )
    result, payload, error = fixture.cli(
        "probe",
        f"--config={fixture.config_path}",
        php_options=php_options,
    )
    assert error is None, result.stderr
    for function in ("proc_open", "exec", "shell_exec", "system", "passthru"):
        assert payload["functions"][function] == "unsupported"
    assert payload["functions"]["flock"] == "available"
    assert payload["functions"]["posix_geteuid"] == "available"
    assert payload["functions"]["fsync"] == "available"
    assert payload["ini"]["disable_functions_present"] is True
    assert payload["ini"]["open_basedir_present"] is True
    assert payload["neubox_compatibility_claimed"] is False
    assert payload["ready_for_private_files_capture"] is True

    result, run, error = fixture.cli(
        "run",
        f"--config={fixture.config_path}",
        "--type=FILES",
        php_options=php_options,
    )
    assert error is None, result.stderr
    assert run["state"] == "capture_complete_private"
    assert run["verify"]["verified"] is True
    assert not fixture.lock_dir().exists()
    assert (fixture.staging_dir(run["job_id"]) / "files.zip").is_file()


def test_agent_php_source_has_no_direct_process_function_calls():
    pattern = r"\b(proc_open|exec|shell_exec|system|passthru|popen)\s*\("
    files = sorted((REPO / "agent" / "php" / "src").rglob("*.php"))
    files.extend(sorted((REPO / "agent" / "php" / "bin").glob("*.php")))
    assert files
    for path in files:
        text = path.read_text(encoding="utf-8")
        assert __import__("re").search(pattern, text) is None, f"forbidden process call in {path}"


def test_php82_static_scan_has_no_post_82_syntax_or_api():
    import re

    patterns = {
        "json_validate": r"\bjson_validate\s*\(",
        "Override attribute": r"#\[\s*\\?Override\s*\]",
        "typed class constant": r"\bconst\s+(?:string|int|float|bool|array|iterable|object|mixed|false|true|null)\s+[A-Za-z_][A-Za-z0-9_]*\s*=",
        "mb_str_pad": r"\bmb_str_pad\s*\(",
        "str_increment": r"\bstr_increment\s*\(",
        "str_decrement": r"\bstr_decrement\s*\(",
        "array_find": r"\barray_find(?:_key)?\s*\(",
        "array_any": r"\barray_any\s*\(",
        "array_all": r"\barray_all\s*\(",
    }
    files = sorted((REPO / "agent" / "php" / "src").rglob("*.php"))
    files.extend(sorted((REPO / "agent" / "php" / "bin").glob("*.php")))
    files.extend(sorted((REPO / "agent" / "php" / "tests").glob("*.php")))
    assert files
    for path in files:
        text = path.read_text(encoding="utf-8")
        for label, pattern in patterns.items():
            assert re.search(pattern, text) is None, f"{label} found in {path}"
