"""Unit tests for safe NEUBOX archive extraction and negative ZIP cases."""

from __future__ import annotations

import hashlib
import os
import stat
import warnings
import zipfile
from pathlib import Path

import pytest

from sentinel_neubox.archive import ArchiveError, ArchiveLimits, extract_zip_safely


def _write_zip(path: Path, entries, *, compression=zipfile.ZIP_DEFLATED) -> Path:
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message="Duplicate name:", category=UserWarning)
        with zipfile.ZipFile(path, "w", compression=compression) as archive:
            for name, data in entries:
                archive.writestr(name, data)
    return path


def test_valid_zip_returns_exact_files_and_directories_with_private_modes(tmp_path):
    archive = _write_zip(
        tmp_path / "files.zip",
        [("empty/", b""), ("nested/a.txt", b"hello\n"), ("root.txt", b"root")],
    )
    destination = tmp_path / "extracted"
    result = extract_zip_safely(archive, destination)

    assert result["file_count"] == 2
    assert result["directory_count"] == 2
    assert result["directories"] == ["empty", "nested"]
    assert result["bytes"] == 10
    assert [(item["path"], item["size_bytes"], item["sha256"]) for item in result["files"]] == [
        ("nested/a.txt", 6, hashlib.sha256(b"hello\n").hexdigest()),
        ("root.txt", 4, hashlib.sha256(b"root").hexdigest()),
    ]
    assert (destination / "empty").is_dir()
    assert (destination / "nested" / "a.txt").read_bytes() == b"hello\n"
    assert (destination / "root.txt").read_bytes() == b"root"
    for path in (destination, destination / "empty", destination / "nested"):
        assert stat.S_IMODE(os.stat(path).st_mode) == 0o700
    for path in (destination / "nested" / "a.txt", destination / "root.txt"):
        assert stat.S_IMODE(os.stat(path).st_mode) == 0o600


@pytest.mark.parametrize(
    ("entries", "expected"),
    [
        ([("a.txt", b"one"), ("a.txt", b"two")], "duplicate"),
        ([("../escape.txt", b"data")], "traversal"),
        ([("nested//file.txt", b"data")], "canonical"),
        ([("C:/drive.txt", b"data")], "absolute"),
        ([("back\\slash.txt", b"data")], "backslash"),
        ([("control\x01.txt", b"data")], "control"),
        ([("file.txt", b"one"), ("file.txt/child.txt", b"two")], "conflicts"),
    ],
)
def test_duplicate_traversal_and_path_conflicts_are_rejected_before_extraction(
    tmp_path, entries, expected
):
    archive = _write_zip(tmp_path / "files.zip", entries)
    destination = tmp_path / "extracted"
    with pytest.raises(ArchiveError):
        extract_zip_safely(archive, destination)
    assert not destination.exists()
    assert not (tmp_path / "escape.txt").exists()
    assert not (tmp_path / "file.txt").exists()


def test_symlink_archive_entry_is_rejected_before_extraction(tmp_path):
    archive_path = tmp_path / "files.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        info = zipfile.ZipInfo("link")
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        archive.writestr(info, "target")
    destination = tmp_path / "extracted"
    with pytest.raises(ArchiveError, match="symbolic links"):
        extract_zip_safely(archive_path, destination)
    assert not destination.exists()


def test_corrupt_member_crc_is_rejected_before_extraction(tmp_path):
    archive_path = _write_zip(
        tmp_path / "files.zip",
        [("payload.txt", b"unique-payload-for-crc-check")],
        compression=zipfile.ZIP_STORED,
    )
    raw = bytearray(archive_path.read_bytes())
    marker = b"unique-payload-for-crc-check"
    offset = raw.index(marker)
    raw[offset] ^= 0x01
    archive_path.write_bytes(bytes(raw))
    destination = tmp_path / "extracted"
    with pytest.raises(ArchiveError, match="corrupt|CRC"):
        extract_zip_safely(archive_path, destination)
    assert not destination.exists()


def test_high_compression_ratio_bomb_is_rejected_without_extraction(tmp_path):
    archive_path = _write_zip(
        tmp_path / "files.zip",
        [("bomb.bin", b"\0" * 300_000)],
        compression=zipfile.ZIP_DEFLATED,
    )
    destination = tmp_path / "extracted"
    limits = ArchiveLimits(
        max_total_bytes=1_000_000,
        max_member_bytes=1_000_000,
        max_ratio=20,
    )
    with pytest.raises(ArchiveError, match="compression-ratio"):
        extract_zip_safely(archive_path, destination, limits=limits)
    assert not destination.exists()


def test_member_count_and_total_size_limits_are_enforced(tmp_path):
    archive_path = _write_zip(
        tmp_path / "files.zip",
        [("a.txt", b"12345"), ("b.txt", b"67890")],
        compression=zipfile.ZIP_STORED,
    )
    with pytest.raises(ArchiveError, match="member count"):
        extract_zip_safely(
            archive_path,
            tmp_path / "one",
            limits=ArchiveLimits(max_members=1, max_files=1),
        )
    with pytest.raises(ArchiveError, match="file count"):
        extract_zip_safely(
            archive_path,
            tmp_path / "two",
            limits=ArchiveLimits(max_members=2, max_files=1),
        )
    with pytest.raises(ArchiveError, match="uncompressed limit"):
        extract_zip_safely(
            archive_path,
            tmp_path / "three",
            limits=ArchiveLimits(max_total_bytes=9, max_member_bytes=10),
        )
    for name in ("one", "two", "three"):
        assert not (tmp_path / name).exists()
