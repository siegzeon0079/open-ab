"""FactoryTalk View LZSS compressor and decompressor."""

from __future__ import annotations

import struct

FTVIEW_LZSS_MAGIC = b"\x00\x00\x42\x00"
FTVIEW_LZSS_HEADER_SIZE = 8
DEFAULT_MAX_OUTPUT_BYTES = 64 * 1024 * 1024
_MAX_DIST = 4095
_MAX_LEN = 16


def decompress_ftview_lzss(
    data: bytes,
    *,
    max_bytes: int | None = DEFAULT_MAX_OUTPUT_BYTES,
) -> bytes:
    """Decompress a FactoryTalk View LZSS stream.

    Format: ``<u32 comp_sz> + 00 00 42 00`` followed by 16-bit LE flag words
    (LSB-first). Flag bit ``1`` emits a literal byte; bit ``0`` reads a 2-byte
    match ``(b0, b1)`` with ``length = (b0 & 0x0F) + 1`` and
    ``dist = ((b0 & 0xF0) << 4) | b1``. A match with ``dist == 0`` ends the stream.
    """
    if len(data) < FTVIEW_LZSS_HEADER_SIZE:
        raise ValueError("Truncated FactoryTalk View LZSS header")
    comp_sz = struct.unpack_from("<I", data, 0)[0]
    if data[4:8] != FTVIEW_LZSS_MAGIC:
        raise ValueError(f"Unexpected FactoryTalk View LZSS magic: {data[4:8].hex()}")

    end = min(len(data), FTVIEW_LZSS_HEADER_SIZE + comp_sz)
    pos = FTVIEW_LZSS_HEADER_SIZE
    out = bytearray()

    while pos < end:
        if pos + 2 > end:
            break
        flags = struct.unpack_from("<H", data, pos)[0]
        pos += 2
        for bit in range(16):
            if pos >= end:
                break
            if (flags >> bit) & 1:
                if max_bytes is not None and len(out) + 1 > max_bytes:
                    raise ValueError(
                        f"FTView LZSS decompressed output exceeds max_bytes limit ({max_bytes})"
                    )
                out.append(data[pos])
                pos += 1
            else:
                if pos + 2 > end:
                    break
                b0 = data[pos]
                b1 = data[pos + 1]
                pos += 2
                length = (b0 & 0x0F) + 1
                dist = ((b0 & 0xF0) << 4) | b1
                if dist == 0:
                    return bytes(out)
                ref = len(out) - dist
                if ref < 0:
                    raise ValueError(f"Invalid LZSS back-reference distance {dist}")
                if max_bytes is not None and len(out) + length > max_bytes:
                    raise ValueError(
                        f"FTView LZSS decompressed output exceeds max_bytes limit ({max_bytes})"
                    )
                for _ in range(length):
                    out.append(out[ref])
                    ref += 1

    return bytes(out)


def decompress_ftview_lzss_chunked(
    data: bytes,
    *,
    max_bytes: int | None = DEFAULT_MAX_OUTPUT_BYTES,
) -> bytes:
    """Decompress one or more concatenated FactoryTalk View LZSS chunks.

    Each chunk starts with ``<u32 comp_sz> + 00 00 42 00`` followed by
    ``comp_sz`` bytes of compressed data. Falls back to single-chunk
    :func:`decompress_ftview_lzss` when only one chunk is present.
    """
    if len(data) < FTVIEW_LZSS_HEADER_SIZE or data[4:8] != FTVIEW_LZSS_MAGIC:
        return decompress_ftview_lzss(data, max_bytes=max_bytes)

    out = bytearray()
    pos = 0
    total = len(data)
    chunks = 0

    while pos + FTVIEW_LZSS_HEADER_SIZE <= total:
        comp_sz = struct.unpack_from("<I", data, pos)[0]
        if data[pos + 4 : pos + 8] != FTVIEW_LZSS_MAGIC:
            break
        chunk_end = pos + FTVIEW_LZSS_HEADER_SIZE + comp_sz
        if chunk_end > total:
            if chunks == 0:
                return decompress_ftview_lzss(data[pos:], max_bytes=max_bytes)
            break
        remaining = None if max_bytes is None else max_bytes - len(out)
        if remaining is not None and remaining < 0:
            raise ValueError(
                f"FTView LZSS decompressed output exceeds max_bytes limit ({max_bytes})"
            )
        out.extend(decompress_ftview_lzss(data[pos:chunk_end], max_bytes=remaining))
        pos = chunk_end
        chunks += 1

    if chunks == 0:
        return decompress_ftview_lzss(data, max_bytes=max_bytes)
    return bytes(out)


def compress_ftview_lzss(raw: bytes, chunk_size: int = 4096) -> bytes:
    """Compress raw bytes into the FactoryTalk View LZSS format."""
    window = max(1, min(chunk_size, _MAX_DIST))
    n = len(raw)
    payload = bytearray()
    pos = 0

    while pos < n:
        flags = 0
        block = bytearray()
        for bit in range(16):
            if pos >= n:
                # Emit explicit EOF match (dist = 0, flag bit = 0)
                block.extend(b"\x00\x00")
                break
            win_start = max(0, pos - window)
            best_len = 0
            best_dist = 0
            max_len = min(_MAX_LEN, n - pos)
            if max_len >= 3:
                cur = raw[pos : pos + 3]
                search_start = win_start
                while True:
                    found = raw.find(cur, search_start, pos)
                    if found < 0:
                        break
                    length = 3
                    while length < max_len and raw[found + length] == raw[pos + length]:
                        length += 1
                    if length > best_len:
                        best_len = length
                        best_dist = pos - found
                        if best_len == max_len:
                            break
                    search_start = found + 1

            if best_len >= 3:
                b0 = ((best_dist >> 8) << 4) | (best_len - 1)
                b1 = best_dist & 0xFF
                block.append(b0)
                block.append(b1)
                pos += best_len
            else:
                flags |= 1 << bit
                block.append(raw[pos])
                pos += 1

        payload.extend(struct.pack("<H", flags))
        payload.extend(block)

    header = struct.pack("<I", len(payload)) + FTVIEW_LZSS_MAGIC
    return header + bytes(payload)
