"""Bounded archive decompression helpers for DoS hardening (pure stdlib)."""

from __future__ import annotations

import gzip
import io
import zipfile
import zlib

MAX_DECOMPRESSED_BYTES = 128 * 1024 * 1024
MAX_ZIP_TOTAL_BYTES = 256 * 1024 * 1024
MAX_ZIP_MEMBERS = 10_000
MAX_ZIP_DEPTH = 3


def read_gzip_bounded(raw: bytes, *, max_bytes: int = MAX_DECOMPRESSED_BYTES) -> bytes:
    """Decompress a gzip payload with a strict upper bound on output bytes."""
    with gzip.GzipFile(fileobj=io.BytesIO(raw), mode="rb") as gz:
        out = gz.read(max_bytes + 1)
    if len(out) > max_bytes:
        raise ValueError(
            f"Gzip payload exceeds maximum decompressed size ({max_bytes} bytes)"
        )
    return out


def read_zip_member_bounded(
    zf: zipfile.ZipFile,
    info: zipfile.ZipInfo | str,
    *,
    max_bytes: int = MAX_DECOMPRESSED_BYTES,
) -> bytes:
    """Read a single ZIP member with a strict upper bound on output bytes."""
    with zf.open(info, "r") as fh:
        out = fh.read(max_bytes + 1)
    if len(out) > max_bytes:
        name = info.filename if isinstance(info, zipfile.ZipInfo) else info
        raise ValueError(
            f"ZIP member {name!r} exceeds maximum decompressed size ({max_bytes} bytes)"
        )
    return out


def read_all_zip_members_bounded(
    zf: zipfile.ZipFile,
    *,
    max_member_bytes: int = MAX_DECOMPRESSED_BYTES,
    max_total_bytes: int = MAX_ZIP_TOTAL_BYTES,
    max_members: int = MAX_ZIP_MEMBERS,
) -> dict[str, bytes]:
    """Read all non-directory ZIP members with per-member, total-size, and count caps."""
    infos = [i for i in zf.infolist() if not i.is_dir()]
    if len(infos) > max_members:
        raise ValueError(
            f"ZIP archive contains {len(infos)} members, exceeding limit ({max_members})"
        )
    files: dict[str, bytes] = {}
    total = 0
    for info in infos:
        remaining = max_total_bytes - total
        if remaining < 0:
            raise ValueError(
                f"ZIP archive exceeds maximum total decompressed size ({max_total_bytes} bytes)"
            )
        limit = min(max_member_bytes, remaining)
        data = read_zip_member_bounded(zf, info, max_bytes=limit)
        total += len(data)
        files[info.filename] = data
    return files


def check_zip_limits(
    zf: zipfile.ZipFile,
    *,
    max_members: int = MAX_ZIP_MEMBERS,
    max_total_bytes: int = MAX_ZIP_TOTAL_BYTES,
) -> None:
    """Validate ZIP member count and declared cumulative uncompressed size."""
    infos = [info for info in zf.infolist() if not info.is_dir()]
    if len(infos) > max_members:
        raise ValueError(
            f"ZIP archive contains {len(infos)} members, exceeding limit ({max_members})"
        )
    total_declared = sum(info.file_size for info in infos)
    if total_declared > max_total_bytes:
        raise ValueError(
            f"ZIP archive declared uncompressed size ({total_declared} bytes) "
            f"exceeds maximum ({max_total_bytes} bytes)"
        )


def decompress_zlib_bounded(
    data: bytes,
    *,
    max_bytes: int = MAX_DECOMPRESSED_BYTES,
) -> bytes:
    """Decompress a zlib stream with a strict upper bound on output bytes."""
    decomp = zlib.decompressobj()
    out = decomp.decompress(data, max_length=max_bytes + 1)
    if len(out) > max_bytes or decomp.unconsumed_tail:
        raise ValueError(
            f"zlib stream exceeds maximum decompressed size ({max_bytes} bytes)"
        )
    return out
