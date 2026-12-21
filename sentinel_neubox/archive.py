"""Bounded, pre-validated extraction of NEUBOX files.zip archives."""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import stat
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from .protocol import NeuboxError

_ALLOWED_COMPRESSION = {zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED}
_DRIVE_RE = re.compile(r"^[A-Za-z]:")
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")


class ArchiveError(NeuboxError):
    """Unsafe, corrupt, or oversized files.zip archive."""

    code = "archive_rejected"


@dataclass(frozen=True)
class ArchiveLimits:
    max_members: int = 1000
    max_files: int = 1000
    max_total_bytes: int = 64 * 1024 * 1024
    max_member_bytes: int = 32 * 1024 * 1024
    max_depth: int = 32
    max_ratio: int = 100


@dataclass(frozen=True)
class _Member:
    name: str
    directory: bool
    size_bytes: int
    compress_size: int
    info: zipfile.ZipInfo


def _normalize_name(raw: str) -> tuple[str, bool]:
    if not isinstance(raw, str) or not raw:
        raise ArchiveError("archive entry name is empty")
    if _CONTROL_RE.search(raw):
        raise ArchiveError("archive entry name contains control characters")
    if "\\" in raw or raw.startswith("/") or _DRIVE_RE.match(raw):
        raise ArchiveError("archive entry name is absolute or contains a backslash")
    directory = raw.endswith("/")
    value = raw[:-1] if directory else raw
    if not value:
        raise ArchiveError("archive entry name is invalid")
    if value.endswith("/"):
        raise ArchiveError("archive entry name contains an empty component")
    try:
        path = PurePosixPath(value)
    except ValueError as exc:
        raise ArchiveError("archive entry name is invalid") from exc
    if str(path) != value:
        raise ArchiveError("archive entry name is not canonical")
    parts = path.parts
    if path.is_absolute() or any(part in ("", ".", "..") for part in parts):
        raise ArchiveError("archive entry name contains traversal")
    for part in parts:
        try:
            encoded = part.encode("utf-8")
        except UnicodeEncodeError as exc:
            raise ArchiveError("archive entry name is not valid UTF-8") from exc
        if len(encoded) > 255:
            raise ArchiveError("archive entry component exceeds 255 bytes")
    if len(value.encode("utf-8")) > 1024:
        raise ArchiveError("archive entry path exceeds 1024 bytes")
    return value, directory


def _zip_mode(info: zipfile.ZipInfo) -> int:
    unix_mode = info.external_attr >> 16
    return stat.S_IFMT(unix_mode)


def _inspect_members(archive: zipfile.ZipFile, limits: ArchiveLimits) -> list[_Member]:
    raw_infos = archive.infolist()
    if len(raw_infos) > limits.max_members:
        raise ArchiveError("archive member count exceeds the configured limit")
    members: list[_Member] = []
    kinds: dict[str, bool] = {}
    implicit_directories: set[str] = set()
    file_count = 0
    total_size = 0
    for info in raw_infos:
        name, is_directory = _normalize_name(info.filename)
        if info.flag_bits & 0x1:
            raise ArchiveError("encrypted archive members are not supported")
        if info.compress_type not in _ALLOWED_COMPRESSION:
            raise ArchiveError("archive member uses an unsupported compression method")
        file_type = _zip_mode(info)
        if stat.S_ISLNK(file_type):
            raise ArchiveError("symbolic links are not allowed in files.zip")
        if file_type not in (0, stat.S_IFREG, stat.S_IFDIR):
            raise ArchiveError("archive member has a special file type")
        if file_type == stat.S_IFDIR and not is_directory:
            raise ArchiveError("archive member directory type does not match its name")
        if file_type == stat.S_IFREG and is_directory:
            raise ArchiveError("archive member file type does not match its name")
        if name in kinds:
            raise ArchiveError(f"archive contains a duplicate entry: {name}")
        depth = len(PurePosixPath(name).parts)
        if depth > limits.max_depth:
            raise ArchiveError("archive entry depth exceeds the configured limit")
        if is_directory:
            if info.file_size != 0:
                raise ArchiveError("archive directory entry declares content")
            kinds[name] = True
            members.append(_Member(name=name, directory=True, size_bytes=0, compress_size=info.compress_size, info=info))
            continue
        size = info.file_size
        compressed = info.compress_size
        if not isinstance(size, int) or isinstance(size, bool) or size < 0:
            raise ArchiveError("archive member declares an invalid size")
        if size > limits.max_member_bytes:
            raise ArchiveError("archive member exceeds the configured uncompressed limit")
        if not isinstance(compressed, int) or isinstance(compressed, bool) or compressed < 0:
            raise ArchiveError("archive member declares an invalid compressed size")
        if info.compress_type == zipfile.ZIP_STORED:
            if compressed != size:
                raise ArchiveError("stored archive member sizes are inconsistent")
        else:
            if size > 0 and compressed == 0:
                raise ArchiveError("archive member compression ratio is invalid")
            if compressed > 0 and size * 100 > compressed * limits.max_ratio:
                raise ArchiveError("archive member exceeds the configured compression-ratio limit")
        total_size += size
        if total_size > limits.max_total_bytes:
            raise ArchiveError("archive exceeds the configured total uncompressed limit")
        file_count += 1
        if file_count > limits.max_files:
            raise ArchiveError("archive file count exceeds the configured limit")
        kinds[name] = False
        members.append(_Member(name=name, directory=False, size_bytes=size, compress_size=compressed, info=info))
        parent = PurePosixPath(name).parent
        while str(parent) not in ("", "."):
            implicit_directories.add(str(parent))
            parent = parent.parent
    for name, is_directory in kinds.items():
        if is_directory and name in implicit_directories:
            raise ArchiveError(f"archive directory conflicts with a file path: {name}")
    for prefix in implicit_directories:
        if kinds.get(prefix) is False:
            raise ArchiveError(f"archive file conflicts with a directory path: {prefix}")
    return members


def _consume_verified(
    archive: zipfile.ZipFile,
    member: _Member,
    *,
    limits: ArchiveLimits,
    output_fd: int | None = None,
) -> tuple[int, str]:
    actual = 0
    digest = hashlib.sha256()
    try:
        with archive.open(member.info, "r") as stream:
            while True:
                chunk = stream.read(65536)
                if not chunk:
                    break
                actual += len(chunk)
                if actual > member.size_bytes or actual > limits.max_member_bytes:
                    raise ArchiveError("archive member expands beyond its declared size")
                digest.update(chunk)
                if output_fd is not None:
                    view = memoryview(chunk)
                    while view:
                        written = os.write(output_fd, view)
                        if written <= 0:
                            raise ArchiveError("unable to write extracted output")
                        view = view[written:]
    except ArchiveError:
        raise
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError, OSError, EOFError, ValueError) as exc:
        raise ArchiveError("archive member is corrupt or has an invalid CRC") from exc
    if actual != member.size_bytes:
        raise ArchiveError("archive member size does not match its declaration")
    return actual, digest.hexdigest()


def _prevalidate(archive: zipfile.ZipFile, members: list[_Member], limits: ArchiveLimits) -> None:
    total = 0
    for member in members:
        if member.directory:
            continue
        size, _ = _consume_verified(archive, member, limits=limits)
        total += size
        if total > limits.max_total_bytes:
            raise ArchiveError("archive exceeds the configured total uncompressed limit")


def extract_zip_safely(archive_path: Path | str, destination: Path | str, *, limits: ArchiveLimits | None = None) -> dict:
    """Validate every member first, then extract into an absent private directory."""
    limits = limits or ArchiveLimits()
    archive_path = Path(archive_path)
    destination = Path(destination)
    if destination.exists() or destination.is_symlink():
        raise ArchiveError("extraction destination must not exist")
    try:
        archive_info = os.lstat(archive_path)
    except OSError as exc:
        raise ArchiveError("files.zip is missing") from exc
    if stat.S_ISLNK(archive_info.st_mode) or not stat.S_ISREG(archive_info.st_mode):
        raise ArchiveError("files.zip must be a regular file")
    created = False
    try:
        with zipfile.ZipFile(archive_path, "r") as archive:
            members = _inspect_members(archive, limits)
            _prevalidate(archive, members, limits)
            if destination.parent.is_symlink():
                raise ArchiveError("extraction destination parent must not be a symbolic link")
            destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            os.mkdir(destination, 0o700)
            created = True
            os.chmod(destination, 0o700)
            directories = {PurePosixPath(".")}
            for member in members:
                if member.directory:
                    directories.add(PurePosixPath(member.name))
                else:
                    directories.add(PurePosixPath(member.name).parent)
            for relative in sorted(directories, key=lambda item: (len(item.parts), str(item))):
                if str(relative) == ".":
                    continue
                target = destination.joinpath(*relative.parts)
                current = destination
                for part in relative.parts:
                    current = current / part
                    if current.is_symlink():
                        raise ArchiveError("symbolic link appeared during extraction")
                if not target.exists():
                    os.mkdir(target, 0o700)
                info = os.lstat(target)
                if not stat.S_ISDIR(info.st_mode):
                    raise ArchiveError("archive path conflict during extraction")
                os.chmod(target, 0o700)
            inventory = []
            total = 0
            seen = set()
            for member in members:
                if member.directory:
                    continue
                if member.name in seen:
                    raise ArchiveError("archive member appeared twice during extraction")
                seen.add(member.name)
                target = destination.joinpath(*PurePosixPath(member.name).parts)
                parent_info = os.lstat(target.parent)
                if not stat.S_ISDIR(parent_info.st_mode) or target.parent.is_symlink():
                    raise ArchiveError("unsafe extraction parent")
                descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
                try:
                    size, sha256 = _consume_verified(archive, member, limits=limits, output_fd=descriptor)
                    os.fsync(descriptor)
                finally:
                    os.close(descriptor)
                os.chmod(target, 0o600)
                total += size
                inventory.append(
                    {
                        "path": member.name,
                        "size_bytes": size,
                        "sha256": sha256,
                    }
                )
            if total > limits.max_total_bytes:
                raise ArchiveError("archive exceeds the configured total uncompressed limit")
            return {
                "archive": archive_path.name,
                "files": sorted(inventory, key=lambda item: item["path"]),
                "directories": sorted(str(item) for item in directories if str(item) != "."),
                "file_count": len(inventory),
                "directory_count": max(len(directories) - 1, 0),
                "bytes": total,
            }
    except ArchiveError:
        if created:
            shutil.rmtree(destination, ignore_errors=True)
        raise
    except (zipfile.BadZipFile, OSError, RuntimeError, NotImplementedError, ValueError) as exc:
        if created:
            shutil.rmtree(destination, ignore_errors=True)
        raise ArchiveError("files.zip is invalid or unsafe") from exc
