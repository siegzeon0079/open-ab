"""Bounded archive decompression helpers for DoS hardening (pure stdlib)."""

from __future__ import annotations

import gzip
import io
import re
import xml.etree.ElementTree as ET
import zipfile
import zlib

MAX_DECOMPRESSED_BYTES = 128 * 1024 * 1024
MAX_ZIP_TOTAL_BYTES = 256 * 1024 * 1024
MAX_ZIP_MEMBERS = 10_000
MAX_ZIP_DEPTH = 3

_XML_FORBIDDEN_RE = re.compile(r"<!\s*(DOCTYPE|ENTITY)\b", re.IGNORECASE)
_XML_FORBIDDEN_BYTES_RE = re.compile(rb"<!\s*(DOCTYPE|ENTITY)\b", re.IGNORECASE)
_DRIVE_LETTER_RE = re.compile(r"^[A-Za-z]:")


def validate_zip_member_path(name: str) -> None:
    """Reject ZIP member paths that attempt path traversal or use absolute paths."""
    if not name or "\x00" in name:
        raise ValueError(f"Invalid ZIP member path: {name!r}")
    if name.startswith(("/", "\\")) or _DRIVE_LETTER_RE.match(name):
        raise ValueError(f"Absolute ZIP member path is not allowed: {name!r}")
    parts = re.split(r"[\\/]", name)
    if ".." in parts:
        raise ValueError(f"ZIP member path traversal is not allowed: {name!r}")


def parse_xml_safe(data: str | bytes) -> ET.Element:
    """Parse XML after rejecting DTD/entity expansion declarations."""
    if isinstance(data, (bytes, bytearray)):
        raw = bytes(data)
        encoding = "utf-8"
        if raw.startswith((b"\x00\x00\xfe\xff", b"\xff\xfe\x00\x00")):
            encoding = "utf-32"
        elif raw.startswith((b"\xfe\xff", b"\xff\xfe")):
            encoding = "utf-16"
        elif len(raw) >= 4:
            sample = raw[:64]
            lane_zero_rates = [
                sample[index::4].count(0) / len(sample[index::4])
                for index in range(4)
                if sample[index::4]
            ]
            if all(lane_zero_rates[index] > 0.6 for index in (1, 2, 3)):
                encoding = "utf-32-le"
            elif all(lane_zero_rates[index] > 0.6 for index in (0, 1, 2)):
                encoding = "utf-32-be"
            else:
                even_nuls = sample[0::2].count(0)
                odd_nuls = sample[1::2].count(0)
                if even_nuls or odd_nuls:
                    encoding = "utf-16-be" if even_nuls > odd_nuls else "utf-16-le"
        text = raw.decode(encoding, errors="ignore")
        if _XML_FORBIDDEN_RE.search(text) or _XML_FORBIDDEN_BYTES_RE.search(raw):
            raise ValueError("XML payload contains forbidden DTD/ENTITY declaration")
    else:
        if _XML_FORBIDDEN_RE.search(data):
            raise ValueError("XML payload contains forbidden DTD/ENTITY declaration")
    return ET.fromstring(data)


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
    """Read all non-directory ZIP members with path, per-member, total-size, and count caps."""
    all_infos = zf.infolist()
    for info in all_infos:
        validate_zip_member_path(info.filename)
    infos = [i for i in all_infos if not i.is_dir()]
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
    """Validate ZIP member paths, member count, and declared cumulative uncompressed size."""
    all_infos = zf.infolist()
    for info in all_infos:
        validate_zip_member_path(info.filename)
    infos = [info for info in all_infos if not info.is_dir()]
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
