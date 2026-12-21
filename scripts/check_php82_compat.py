#!/usr/bin/env python3
"""Static PHP 8.2 compatibility checks for the packaged Backup Sentinel agent.

This checker does not claim runtime execution under PHP 8.2. It rejects known
newer-language constructs and functions, checks the no-direct-process rule, and
optionally lints files with the PHP binary available on the current host.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
AGENT_ROOT = REPO / "agent" / "php"
FORBIDDEN_PROCESS = re.compile(r"\b(proc_open|exec|shell_exec|system|passthru|popen)\s*\(")
PROCESS_RULE = "direct process function is forbidden in packaged runtime code"
UNSUPPORTED_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("json_validate() requires PHP 8.3", re.compile(r"\bjson_validate\s*\(")),
    ("mb_str_pad() requires PHP 8.3", re.compile(r"\bmb_str_pad\s*\(")),
    ("str_increment() requires PHP 8.3", re.compile(r"\bstr_increment\s*\(")),
    ("str_decrement() requires PHP 8.3", re.compile(r"\bstr_decrement\s*\(")),
    ("array_find/array_any/array_all require PHP 8.4", re.compile(r"\b(?:array_find|array_find_key|array_any|array_all)\s*\(")),
    ("mb_trim/mb_ucfirst family requires PHP 8.4", re.compile(r"\b(?:mb_trim|mb_ltrim|mb_rtrim|mb_ucfirst|mb_lcfirst)\s*\(")),
    ("#[Override] attribute requires PHP 8.3", re.compile(r"#\[\s*(?:\\?[A-Za-z_][A-Za-z0-9_]*\\)?\\?Override\b")),
    (
        "typed class constants require PHP 8.3",
        re.compile(r"\bconst\s+\??[A-Za-z_\\][A-Za-z0-9_\\|]*\s+[A-Za-z_][A-Za-z0-9_]*\s*="),
    ),
    ("readonly anonymous classes require PHP 8.3", re.compile(r"\bnew\s+readonly\s+class\b")),
    ("dynamic class constant fetch requires PHP 8.3", re.compile(r"::\s*\{")),
)


def scan_php_source(source: str) -> list[dict[str, object]]:
    issues: list[dict[str, object]] = []
    for line_number, line in enumerate(source.splitlines(), start=1):
        if FORBIDDEN_PROCESS.search(line):
            issues.append({"line": line_number, "rule": PROCESS_RULE})
        for rule, pattern in UNSUPPORTED_RULES:
            if pattern.search(line):
                issues.append({"line": line_number, "rule": rule})
    return issues


def runtime_php_files(agent_root: Path = AGENT_ROOT) -> list[Path]:
    files: list[Path] = []
    for directory in (agent_root / "src", agent_root / "bin"):
        if not directory.is_dir():
            raise FileNotFoundError(f"runtime directory is missing: {directory}")
        files.extend(sorted(directory.rglob("*.php")))
    return files


def php_version(php_bin: str) -> str | None:
    try:
        result = subprocess.run(
            [php_bin, "-n", "-r", "echo PHP_VERSION;"],
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    version = result.stdout.strip()
    return version if result.returncode == 0 and version else None


def check(agent_root: Path = AGENT_ROOT, php_bin: str | None = None) -> dict[str, object]:
    files = runtime_php_files(agent_root)
    issues: list[dict[str, object]] = []
    for path in files:
        source = path.read_text(encoding="utf-8")
        for issue in scan_php_source(source):
            issues.append({"file": path.relative_to(agent_root).as_posix(), **issue})

    local_php = php_bin or shutil.which("php")
    version = php_version(local_php) if local_php else None
    lint_failures: list[dict[str, str]] = []
    if local_php and version:
        for path in files:
            result = subprocess.run(
                [local_php, "-n", "-l", str(path)],
                capture_output=True,
                text=True,
                check=False,
                timeout=30,
            )
            if result.returncode != 0:
                lint_failures.append(
                    {
                        "file": path.relative_to(agent_root).as_posix(),
                        "output": (result.stdout + result.stderr).strip()[:500],
                    }
                )
    runtime_82 = bool(version and version.startswith("8.2."))
    if issues or lint_failures:
        status = "not_compatible"
    elif runtime_82:
        status = "php82_runtime_syntax_and_static_checks_passed"
    else:
        status = "static_compatible_runtime_82_pending"
    return {
        "checker_version": 1,
        "status": status,
        "runtime_82_executed": runtime_82,
        "host_php_version": version,
        "files_checked": len(files),
        "issues": issues,
        "lint_failures": lint_failures,
        "required_runtime_extensions": {
            "sodium": "hard requirement for sealing and publication",
            "zip": "required for FILES and FULL captures",
            "pdo_mysql": "required only for the db-inventory command",
        },
        "compatibility_claim": "static only unless runtime_82_executed is true",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Static PHP 8.2 compatibility check for the agent")
    parser.add_argument("--agent-root", type=Path, default=AGENT_ROOT)
    parser.add_argument("--php", default=None)
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args(argv)
    try:
        result = check(args.agent_root.resolve(), args.php)
    except (OSError, UnicodeError) as error:
        print(f"php82-check error: {error}", file=sys.stderr)
        return 2
    if args.as_json:
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    else:
        print(f"status: {result['status']}")
        print(f"files_checked: {result['files_checked']}")
        print(f"host_php_version: {result['host_php_version']}")
        print(f"runtime_82_executed: {str(result['runtime_82_executed']).lower()}")
        for issue in result["issues"]:
            print(f"issue: {issue['file']}:{issue['line']}: {issue['rule']}")
        for failure in result["lint_failures"]:
            print(f"lint_failure: {failure['file']}: {failure['output']}")
    return 0 if result["status"] != "not_compatible" else 1


if __name__ == "__main__":
    raise SystemExit(main())
