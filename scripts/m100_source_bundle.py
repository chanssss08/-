"""Retain immutable frozen Python source bytes for cross-version M100 audits.

ZIP files are *never* executed, extracted to disk, imported, or used to override
installed modules. Hash integrity is not a signature, Git commit attestation,
remote timestamp proof, or proof a prediction was calculated by these sources.
"""
from __future__ import annotations

import hashlib
import io
import re
import zipfile
from pathlib import Path, PurePosixPath

MAX_FILES = 300
MAX_UNCOMPRESSED_BYTES = 12_000_000
MAX_SINGLE_FILE_BYTES = 2_000_000
MAX_ZIP_BYTES = 8_000_000
FORMAT = "SOURCE_BYTES_ZIP_V1"


def _name(raw):
    if not isinstance(raw, str) or not raw or "\\" in raw or raw.startswith("/") or "\x00" in raw:
        raise ValueError("invalid_source_bundle_member_name")
    parts = raw.split("/")
    if (any(part in ("", ".", "..") for part in parts)
            or PurePosixPath(raw).as_posix() != raw
            or not raw.endswith(".py")):
        raise ValueError("invalid_source_bundle_member_name")
    return raw


def _expected(expected):
    if (not isinstance(expected, dict) or not 1 <= len(expected) <= MAX_FILES):
        raise ValueError("invalid_frozen_source_digest_map")
    for name, digest in expected.items():
        _name(name)
        if not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest):
            raise ValueError("invalid_frozen_source_sha256")
    return set(expected)


def build_bundle(repo_root, expected):
    """Capture exactly the declared SHA256-bound source tree, deterministically."""
    names = _expected(expected)
    root = Path(repo_root).resolve()
    rows, total = [], 0
    for name in sorted(names):
        item = root.joinpath(*name.split("/"))
        if not item.resolve().is_relative_to(root):
            raise ValueError("source_path_escapes_repository")
        if not item.is_file() or item.is_symlink():
            raise ValueError("source_file_missing_or_symlink")
        raw = item.read_bytes()
        if len(raw) > MAX_SINGLE_FILE_BYTES:
            raise ValueError("source_file_too_large")
        total += len(raw)
        if total > MAX_UNCOMPRESSED_BYTES:
            raise ValueError("source_bundle_too_large")
        if hashlib.sha256(raw).hexdigest() != expected[name]:
            raise ValueError("source_changed_during_frozen_capture")
        rows.append((name, raw))
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_DEFLATED,
                         compresslevel=6, allowZip64=False) as bundle:
        for name, raw in rows:
            entry = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            bundle.writestr(entry, raw, compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)
    result = stream.getvalue()
    if not 0 < len(result) <= MAX_ZIP_BYTES:
        raise ValueError("compressed_source_bundle_too_large")
    return result


def verify_bundle(archive_bytes, expected):
    """Validate names, complete member set and exact file digests without extraction."""
    names = _expected(expected)
    if not isinstance(archive_bytes, bytes) or not 0 < len(archive_bytes) <= MAX_ZIP_BYTES:
        raise ValueError("source_bundle_missing_or_too_large")
    total = 0
    seen = set()
    try:
        with zipfile.ZipFile(io.BytesIO(archive_bytes), "r", allowZip64=False) as bundle:
            entries = bundle.infolist()
            if len(entries) != len(names):
                raise ValueError("source_bundle_member_count_mismatch")
            for entry in entries:
                member = _name(entry.filename)
                if member in seen:
                    raise ValueError("duplicate_source_bundle_member")
                seen.add(member)
                if (member not in names or entry.is_dir()
                        or entry.flag_bits & 1
                        or entry.file_size > MAX_SINGLE_FILE_BYTES
                        or entry.compress_size > MAX_ZIP_BYTES
                        or (entry.create_system == 3 and (entry.external_attr >> 16) & 0o170000
                            not in (0, 0o100000))):
                    raise ValueError("unsupported_or_unsafe_source_bundle_member")
                total += entry.file_size
                if total > MAX_UNCOMPRESSED_BYTES:
                    raise ValueError("source_bundle_uncompressed_limit_exceeded")
                with bundle.open(entry, "r") as stream:
                    raw = stream.read(MAX_SINGLE_FILE_BYTES + 1)
                    if len(raw) != entry.file_size:
                        raise ValueError("incomplete_source_bundle_member")
                if hashlib.sha256(raw).hexdigest() != expected[member]:
                    raise ValueError("source_bundle_member_sha256_mismatch:" + member)
    except (OSError, EOFError, zipfile.BadZipFile, zipfile.LargeZipFile, RuntimeError) as exc:
        raise ValueError("invalid_compressed_source_bundle") from exc
    if seen != names:
        raise ValueError("source_bundle_members_do_not_match_declared_tree")
    return {"format": FORMAT, "source_file_count": len(seen),
            "uncompressed_source_bytes": total,
            "source_bytes_verified": True,
            "independent_commit_or_timestamp_attestation": False}
