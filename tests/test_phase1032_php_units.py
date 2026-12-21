import base64
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from php_native import PHP_EXE, inspect_php_identity, native_php_command, native_php_env

REPO = Path(__file__).resolve().parents[1]
RUN_PHP = REPO / "agent" / "php" / "tests" / "run.php"
CANONICAL_STREAM = REPO / "agent" / "php" / "tests" / "canonical_stream.php"


def test_native_php_runner_identity_is_linux():
    assert PHP_EXE == Path("/usr/bin/php")
    identity = json.loads(inspect_php_identity())
    assert identity["os_family"] == "Linux"
    assert identity["sapi"] == "cli"
    assert identity["binary"].startswith("/usr/bin/php")
    assert not identity["binary"].lower().endswith(".exe")
    assert identity["version"].startswith("8.3.")
    assert identity["sodium_library_version"]
    assert "WSLENV" not in native_php_env()


def test_php_unit_runner_passes():
    result = subprocess.run(
        native_php_command(RUN_PHP),
        check=False,
        capture_output=True,
        text=True,
        env=native_php_env(),
        cwd=str(REPO),
    )
    assert result.returncode == 0, result.stdout + "\n" + result.stderr
    assert "not ok -" not in result.stdout + result.stderr
    assert "15 tests, 0 failures" in result.stdout


def test_canonical_json_matches_python_protocol_canonicalizer():
    if str(REPO) not in sys.path:
        sys.path.insert(0, str(REPO))
    from sentinel_remote.common import canonical

    vectors = [
        {"b": 1, "a": 2},
        {"z": "ñ", "emoji": "😀", "slash": "a/b", "quote": "\"\\", "ctrl": "\x00\x01\b\t\n\f\r\u007f"},
        {"": "", "0": "zero", "2": "two", "10": "ten"},
        {"nested": [True, False, None, -9007199254740991, 9007199254740991, [], {}], "list": ["é", "\u2028"]},
        [],
        "plain",
    ]
    lines = []
    expected = []
    for value in vectors:
        encoded = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        lines.append(base64.b64encode(encoded).decode("ascii"))
        expected.append(canonical(value))
    result = subprocess.run(
        native_php_command(CANONICAL_STREAM),
        input="\n".join(lines) + "\n",
        check=False,
        capture_output=True,
        text=True,
        env=native_php_env(),
        cwd=str(REPO),
    )
    assert result.returncode == 0, result.stderr
    actual = [base64.b64decode(line) for line in result.stdout.splitlines() if line.strip()]
    assert actual == expected
