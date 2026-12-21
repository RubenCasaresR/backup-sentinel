#!/usr/bin/env python3
"""Build a deterministic, sanitized Backup Sentinel cPanel pilot package."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import re
import sys
import tarfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
AGENT_ROOT = REPO / "agent" / "php"
DEFAULT_VERSION = "0.1.0"
TOP_LEVEL = "backup-sentinel-agent"
VERSION_RE = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?$")


class PackageError(Exception):
    pass


def _regular_file(path: Path) -> bytes:
    if path.is_symlink() or not path.is_file():
        raise PackageError(f"package source is not a regular file: {path}")
    return path.read_bytes()


def collect_sources(agent_root: Path = AGENT_ROOT) -> dict[str, Path]:
    """Return archive-relative path -> source path using a strict whitelist."""
    mappings: dict[str, Path] = {}
    src = agent_root / "src"
    if src.is_symlink() or not src.is_dir():
        raise PackageError("agent/php/src directory is missing")
    for path in sorted(src.rglob("*"), key=lambda item: item.relative_to(src).as_posix()):
        if path.is_symlink():
            raise PackageError(f"symbolic link rejected in runtime source: {path}")
        if path.is_dir():
            continue
        if path.suffix != ".php":
            raise PackageError(f"unexpected non-PHP file in runtime source: {path}")
        relative = "src/" + path.relative_to(src).as_posix()
        mappings[relative] = path

    fixed = {
        "bin/backup-sentinel-agent.php": "bin/backup-sentinel-agent.php",
        "bin/run-cron.sh": "bin/run-cron.sh",
        "bin/run-pilot.sh": "bin/run-pilot.sh",
        "config/agent.pilot.example.json": "config/agent.pilot.example.json",
        "config/database.cnf.example": "config/database.cnf.example",
        "README-PILOT.md": "config/PILOT-README.md",
    }
    for target, source in fixed.items():
        mappings[target] = agent_root / source
    for target in mappings:
        if target.startswith("/") or ".." in Path(target).parts or "\\" in target:
            raise PackageError(f"invalid package path: {target}")
    return mappings


def build_archive(agent_root: Path = AGENT_ROOT) -> tuple[bytes, list[dict[str, object]]]:
    """Return deterministic tar.gz bytes and sorted file metadata."""
    mappings = collect_sources(agent_root)
    directories: set[str] = set()
    entries: list[dict[str, object]] = []
    payloads: dict[str, bytes] = {}
    for relative, source in sorted(mappings.items()):
        data = _regular_file(source)
        mode = 0o700 if relative.startswith("bin/") else 0o644
        payloads[relative] = data
        entries.append(
            {
                "path": f"{TOP_LEVEL}/{relative}",
                "mode": f"{mode:04o}",
                "size": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
            }
        )
        parts = relative.split("/")[:-1]
        for index in range(len(parts)):
            directories.add("/".join(parts[: index + 1]))

    raw = io.BytesIO()
    with (
        gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0, compresslevel=9) as gz,
        tarfile.open(fileobj=gz, mode="w", format=tarfile.GNU_FORMAT) as archive,
    ):
        all_directories = {TOP_LEVEL}
        for directory in directories:
            all_directories.add(f"{TOP_LEVEL}/{directory}")
        for directory in sorted(all_directories):
            info = tarfile.TarInfo(directory)
            info.type = tarfile.DIRTYPE
            info.mode = 0o755
            info.mtime = 0
            info.uid = 0
            info.gid = 0
            info.uname = ""
            info.gname = ""
            archive.addfile(info)
        for relative in sorted(payloads):
            data = payloads[relative]
            info = tarfile.TarInfo(f"{TOP_LEVEL}/{relative}")
            info.type = tarfile.REGTYPE
            info.mode = 0o700 if relative.startswith("bin/") else 0o644
            info.mtime = 0
            info.uid = 0
            info.gid = 0
            info.uname = ""
            info.gname = ""
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
    return raw.getvalue(), entries


def build_package(
    output_dir: Path,
    agent_version: str = DEFAULT_VERSION,
    agent_root: Path = AGENT_ROOT,
) -> dict[str, object]:
    if VERSION_RE.fullmatch(agent_version) is None:
        raise PackageError("agent version is invalid")
    archive_bytes, files = build_archive(agent_root)
    archive_name = f"backup-sentinel-agent-{agent_version}-pilot.tar.gz"
    manifest_name = f"backup-sentinel-agent-{agent_version}-pilot.manifest.json"
    checksum_name = archive_name + ".sha256"
    archive_sha = hashlib.sha256(archive_bytes).hexdigest()
    manifest: dict[str, object] = {
        "schema_version": 1,
        "package": "backup-sentinel-agent",
        "agent_version": agent_version,
        "runtime_profile": "pilot",
        "archive_name": archive_name,
        "archive_size": len(archive_bytes),
        "archive_sha256": archive_sha,
        "total_files": len(files),
        "files": files,
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / archive_name).write_bytes(archive_bytes)
    (output_dir / manifest_name).write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    (output_dir / checksum_name).write_text(f"{archive_sha}  {archive_name}\n", encoding="utf-8")
    return {
        "archive": str(output_dir / archive_name),
        "manifest": str(output_dir / manifest_name),
        "checksum": str(output_dir / checksum_name),
        "archive_sha256": archive_sha,
        "archive_size": len(archive_bytes),
        "total_files": len(files),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build deterministic cPanel pilot agent package")
    parser.add_argument("--output-dir", type=Path, default=REPO / "dist")
    parser.add_argument("--agent-version", default=DEFAULT_VERSION)
    args = parser.parse_args(argv)
    try:
        result = build_package(args.output_dir.resolve(), args.agent_version)
    except (PackageError, OSError) as error:
        print(f"package error: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
