import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from php_native import PHP_EXE, native_php_command, native_php_env
from test_phase1032_php_core import REPO, Fixture, _chmod

DISABLED_POSIX = ("-d", "disable_functions=posix_geteuid")
UID_UNIT = REPO / "agent" / "php" / "tests" / "uid_hotfix_units.php"


@pytest.fixture
def fixture():
    value = Fixture()
    try:
        yield value
    finally:
        shutil.rmtree(value.root, ignore_errors=True)


def probe(fixture, php_options=()):
    return fixture.cli(
        "probe",
        f"--config={fixture.config_path}",
        php_options=php_options,
    )


def test_native_posix_path_reports_owner_verification(fixture):
    _, payload, error = probe(fixture)
    assert error is None
    permissions = payload["permissions"]
    assert permissions["posix_filesystem"] is True
    assert permissions["posix_extension_available"] is True
    assert permissions["posix_geteuid_available"] is True
    assert permissions["proc_self_status_available"] is True
    assert permissions["fileowner_available"] is True
    assert permissions["owner_verification_available"] is True
    assert permissions["owner_verification_source"] == "posix_geteuid"
    assert permissions["posix_verifiable"] is True


def test_linux_proc_status_fallback_when_posix_geteuid_is_disabled(fixture):
    _, payload, error = probe(fixture, DISABLED_POSIX)
    assert error is None
    assert payload["functions"]["posix_geteuid"] == "unsupported"
    permissions = payload["permissions"]
    assert permissions["posix_filesystem"] is True
    assert permissions["posix_geteuid_available"] is False
    assert permissions["proc_self_status_available"] is True
    assert permissions["fileowner_available"] is True
    assert permissions["owner_verification_available"] is True
    assert permissions["owner_verification_source"] == "proc_self_status"
    assert permissions["posix_verifiable"] is True
    assert payload["ready_for_private_files_capture"] is True


def test_real_proc_status_uid_matches_process_uid():
    code = (
        "$root=getcwd();"
        "spl_autoload_register(static function(string $class) use ($root): void {"
        "$prefix='BackupSentinel\\\\Agent\\\\';"
        "if(!str_starts_with($class,$prefix)){return;}"
        "$path=$root.'/agent/php/src/'.str_replace('\\\\','/',substr($class,strlen($prefix))).'.php';"
        "if(is_file($path)){require_once $path;}"
        "});"
        "echo \\BackupSentinel\\Agent\\Support\\Platform::effectiveUid();"
    )
    result = subprocess.run(
        [str(PHP_EXE), *DISABLED_POSIX, "-r", code],
        check=False,
        capture_output=True,
        text=True,
        env=native_php_env(),
        cwd=str(REPO),
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == str(os.geteuid())


def test_inaccessible_proc_status_fails_closed(fixture):
    php_options = (*DISABLED_POSIX, "-d", f"open_basedir={REPO}:{fixture.root}")
    _, payload, error = fixture.cli(
        "probe",
        f"--config={fixture.config_path}",
        php_options=php_options,
        expect=3,
    )
    assert payload is None
    assert error["error"]["code"] == "platform_permissions_unverified"


def test_fallback_preserves_mode_and_symlink_checks(fixture):
    _chmod(fixture.private, 0o755)
    try:
        _, _, error = fixture.cli(
            "probe",
            f"--config={fixture.config_path}",
            php_options=DISABLED_POSIX,
            expect=3,
        )
        assert error["error"]["code"] == "private_dir_insecure"
    finally:
        _chmod(fixture.private, 0o700)

    _chmod(fixture.options_path, 0o644)
    try:
        _, _, error = fixture.cli(
            "prepare",
            f"--config={fixture.config_path}",
            "--type=DATABASE",
            php_options=DISABLED_POSIX,
            expect=3,
        )
        assert error["error"]["code"] == "secret_file_insecure"
    finally:
        _chmod(fixture.options_path, 0o600)

    link = fixture.private / "agent-link.json"
    os.symlink(fixture.config_path, link)
    try:
        _, _, error = fixture.cli(
            "probe",
            f"--config={link}",
            php_options=DISABLED_POSIX,
            expect=3,
        )
        assert error["error"]["code"] in {"config_file_insecure", "path_invalid"}
    finally:
        link.unlink()


def test_fallback_rejects_foreign_owner(fixture):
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
    try:
        _, _, error = fixture.cli(
            "probe",
            f"--config={fixture.config_path}",
            php_options=DISABLED_POSIX,
            expect=3,
        )
        assert error["error"]["code"] == "private_dir_insecure"
    finally:
        fixture.write_config(fixture.config)


def test_uid_hotfix_php_units_run_with_and_without_posix_geteuid():
    for php_options in ((), DISABLED_POSIX):
        result = subprocess.run(
            native_php_command(UID_UNIT, php_options=php_options),
            check=False,
            capture_output=True,
            text=True,
            env=native_php_env(),
            cwd=str(REPO),
        )
        assert result.returncode == 0, result.stdout + "\n" + result.stderr
        assert "11 uid hotfix tests, 0 failures" in result.stdout
