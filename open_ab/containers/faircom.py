"""FairCom / ACD archive TOC, gzip stream extraction, and 0xFAFA record parser."""

from __future__ import annotations

import gzip
import struct
from collections.abc import Iterator
from dataclasses import dataclass

from open_ab.containers.limits import read_gzip_bounded

ACD_TOC_ENTRY_SIZE = 528
ACD_FOOTER_SIZE = 8
ACD_NAME_FIELD_SIZE = 512
ACD_META_OFFSET = 520
FAFA_MAGIC = b"\xfa\xfa"
FAFA_HEADER_SIZE = 10


@dataclass(frozen=True)
class AcdTocEntry:
    """Single table-of-contents entry inside an ACD archive."""

    name: str
    disk_len: int
    file_off: int


@dataclass(frozen=True)
class FairComRecord:
    """Single 0xFAFA-framed FairCom variable-length record."""

    offset: int
    tot_len: int
    used_len: int
    payload: bytes


def read_acd_toc(data: bytes) -> tuple[int, list[AcdTocEntry]]:
    """Read the trailing ACD table of contents.

    Returns ``(build_ver, entries)``. The 8-byte footer at ``len(data) - 8``
    stores ``<II (n_entries, build_ver)``. Walking backward
    ``n_entries * 528`` bytes yields entries consisting of a 512-byte UTF-16LE
    name followed by ``<II (disk_len, file_off)`` at offset ``+520``.
    """
    if len(data) < ACD_FOOTER_SIZE:
        raise ValueError("Data too short for ACD footer")
    n_entries, build_ver = struct.unpack_from("<II", data, len(data) - ACD_FOOTER_SIZE)
    toc_size = n_entries * ACD_TOC_ENTRY_SIZE
    toc_start = len(data) - ACD_FOOTER_SIZE - toc_size
    if toc_start < 0:
        raise ValueError(f"ACD TOC claims {n_entries} entries, exceeding file size")

    entries: list[AcdTocEntry] = []
    for i in range(n_entries):
        base = toc_start + i * ACD_TOC_ENTRY_SIZE
        raw_name = data[base : base + ACD_NAME_FIELD_SIZE]
        name = raw_name.decode("utf-16-le", errors="replace").split("\x00", 1)[0]
        disk_len, file_off = struct.unpack_from("<II", data, base + ACD_META_OFFSET)
        entries.append(AcdTocEntry(name=name, disk_len=disk_len, file_off=file_off))
    return build_ver, entries


def extract_acd_stream(data: bytes, entry: AcdTocEntry) -> bytes:
    """Extract and optionally gzip-decompress a single ACD stream."""
    end = entry.file_off + entry.disk_len
    if entry.file_off < 0 or end > len(data):
        raise ValueError(f"ACD stream {entry.name!r} out of bounds")
    raw = data[entry.file_off : end]
    if raw[:2] == b"\x1f\x8b":
        return read_gzip_bounded(raw)
    return raw


def read_acd_streams(data: bytes) -> tuple[int, dict[str, bytes]]:
    """Read all streams from an ACD archive, returning ``(build_ver, streams)``."""
    build_ver, entries = read_acd_toc(data)
    streams: dict[str, bytes] = {}
    for entry in entries:
        streams[entry.name] = extract_acd_stream(data, entry)
    return build_ver, streams


def iter_fafa_records(data: bytes) -> Iterator[FairComRecord]:
    """Yield FairCom records framed by ``0xFAFA`` headers.

    Header layout (10 bytes): ``b"\\xfa\\xfa"`` + ``<I tot_len`` + ``<I used_len``.
    CRITICAL: ``tot_len`` includes the 10-byte header itself, so the next record
    starts at ``pos + tot_len``.
    """
    n = len(data)
    pos = 0
    while pos + FAFA_HEADER_SIZE <= n:
        idx = data.find(FAFA_MAGIC, pos)
        if idx < 0 or idx + FAFA_HEADER_SIZE > n:
            break
        tot_len, used_len = struct.unpack_from("<II", data, idx + 2)
        if tot_len < FAFA_HEADER_SIZE or idx + tot_len > n:
            pos = idx + 1
            continue
        max_payload = tot_len - FAFA_HEADER_SIZE
        payload_len = min(used_len, max_payload)
        payload = data[idx + FAFA_HEADER_SIZE : idx + FAFA_HEADER_SIZE + payload_len]
        yield FairComRecord(
            offset=idx,
            tot_len=tot_len,
            used_len=used_len,
            payload=payload,
        )
        pos = idx + tot_len


def pack_fafa_record(payload: bytes, extra_pad: int = 0) -> bytes:
    """Pack a payload into a 0xFAFA-framed FairCom record."""
    if extra_pad < 0:
        raise ValueError("extra_pad must be non-negative")
    used_len = len(payload)
    tot_len = FAFA_HEADER_SIZE + used_len + extra_pad
    header = FAFA_MAGIC + struct.pack("<II", tot_len, used_len)
    if extra_pad:
        return header + payload + (b"\x00" * extra_pad)
    return header + payload


def build_acd_bytes(
    streams: dict[str, bytes],
    build_ver: int = 33,
    compress: bool = True,
) -> bytes:
    """Build a synthetic ACD archive byte buffer from a mapping of stream names."""
    body = bytearray()
    toc = bytearray()
    for name, payload in streams.items():
        disk = gzip.compress(payload, mtime=0) if compress else payload
        file_off = len(body)
        disk_len = len(disk)
        body.extend(disk)

        encoded = (name + "\x00").encode("utf-16-le")
        if len(encoded) > ACD_NAME_FIELD_SIZE:
            encoded = encoded[: ACD_NAME_FIELD_SIZE - 2] + b"\x00\x00"
        entry = bytearray(ACD_TOC_ENTRY_SIZE)
        entry[: len(encoded)] = encoded
        struct.pack_into("<II", entry, ACD_META_OFFSET, disk_len, file_off)
        toc.extend(entry)

    footer = struct.pack("<II", len(streams), build_ver)
    return bytes(body + toc + footer)
