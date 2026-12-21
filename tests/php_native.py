import os
import subprocess
from pathlib import Path


NATIVE_PHP = Path("/usr/bin/php")


def resolve_native_php() -> Path:
    candidate = Path(os.environ.get("BACKUP_SENTINEL_PHP", str(NATIVE_PHP)))
    if os.name != "posix":
        raise RuntimeError("phase 10.3.2.2 validation requires native Linux PHP")
    if candidate.suffix.lower() == ".exe" or str(candidate).startswith("/mnt/"):
        raise RuntimeError(f"Windows PHP binary is not allowed for native validation: {candidate}")
    if not candidate.is_file() or not os.access(candidate, os.X_OK):
        raise RuntimeError(f"native PHP interpreter is not executable: {candidate}")
    return candidate


PHP_EXE = resolve_native_php()


def native_php_env(extra=None):
    env = os.environ.copy()
    env.pop("WSLENV", None)
    env["BACKUP_SENTINEL_TEST_MODE"] = "1"
    if extra:
        for key, value in extra.items():
            if value is None:
                env.pop(key, None)
            else:
                env[key] = value
    return env


def native_php_command(script: Path, *args, php_options=()):
    return [str(PHP_EXE), *php_options, str(script), *args]


def inspect_php_identity():
    code = (
        "echo json_encode(["
        "'version'=>PHP_VERSION,"
        "'binary'=>PHP_BINARY,"
        "'os_family'=>PHP_OS_FAMILY,"
        "'sapi'=>PHP_SAPI,"
        "'sodium_library_version'=>defined('SODIUM_LIBRARY_VERSION')?SODIUM_LIBRARY_VERSION:null"
        "]);"
    )
    result = subprocess.run(
        [str(PHP_EXE), "-r", code],
        capture_output=True,
        text=True,
        env=native_php_env(),
        check=True,
    )
    return result.stdout
