"""Pure-Python LZF compressor/decompressor and Crimson 3 CD3 helper."""

from __future__ import annotations

CRIMSON3_MAGIC = b"LZ2"
CRIMSON3_PREFIX_LEN = 22
DEFAULT_MAX_OUTPUT_BYTES = 64 * 1024 * 1024
_HASH_LOG = 14
_HASH_SIZE = 1 << _HASH_LOG
_MAX_OFF = 1 << 13  # 8192
_MAX_LIT = 32
_MAX_REF = 264  # 7 + 255 + 2


def decompress_lzf(
    data: bytes,
    *,
    initial_output: bytes = b"",
    max_bytes: int | None = DEFAULT_MAX_OUTPUT_BYTES,
) -> bytes:
    """Decompress a standard LZF-compressed byte stream."""
    if max_bytes is not None and len(initial_output) > max_bytes:
        raise ValueError(f"LZF decompressed output exceeds max_bytes limit ({max_bytes})")
    out = bytearray(initial_output)
    ip = 0
    n = len(data)
    while ip < n:
        ctrl = data[ip]
        ip += 1
        if ctrl < 32:
            length = ctrl + 1
            if ip + length > n:
                raise ValueError("Truncated LZF literal run")
            if max_bytes is not None and len(out) + length > max_bytes:
                raise ValueError(f"LZF decompressed output exceeds max_bytes limit ({max_bytes})")
            out.extend(data[ip : ip + length])
            ip += length
        else:
            length = ctrl >> 5
            ref = len(out) - ((ctrl & 0x1F) << 8) - 1
            if length == 7:
                if ip >= n:
                    raise ValueError("Truncated LZF match length byte")
                length += data[ip]
                ip += 1
            if ip >= n:
                raise ValueError("Truncated LZF match offset byte")
            ref -= data[ip]
            ip += 1
            length += 2
            if ref < 0:
                raise ValueError("Invalid LZF back-reference before start of output")
            if max_bytes is not None and len(out) + length > max_bytes:
                raise ValueError(f"LZF decompressed output exceeds max_bytes limit ({max_bytes})")
            if ref + length <= len(out):
                out.extend(out[ref : ref + length])
            else:
                for _ in range(length):
                    out.append(out[ref])
                    ref += 1
    return bytes(out)


def decompress_crimson3_cd3(
    data: bytes,
    *,
    max_bytes: int | None = DEFAULT_MAX_OUTPUT_BYTES,
) -> bytes:
    """Decompress a Crimson 3 CD3 payload.

    Real Crimson 3 ``.cd3`` files begin with the 3-byte ``LZ2`` magic followed
    by 19 uncompressed literal prefix bytes (total 22 bytes) that seed the LZF
    sliding window before the compressed stream at offset 22. Synthetic payloads
    without the ``LZ2`` magic skip the 22-byte header directly.
    """
    if len(data) < CRIMSON3_PREFIX_LEN:
        raise ValueError(
            f"Crimson 3 CD3 data too short ({len(data)} < {CRIMSON3_PREFIX_LEN})"
        )
    if data.startswith(CRIMSON3_MAGIC):
        return decompress_lzf(
            data[CRIMSON3_PREFIX_LEN:],
            initial_output=data[len(CRIMSON3_MAGIC) : CRIMSON3_PREFIX_LEN],
            max_bytes=max_bytes,
        )
    return decompress_lzf(data[CRIMSON3_PREFIX_LEN:], max_bytes=max_bytes)


def _lzf_hash(raw: bytes, pos: int) -> int:
    v = (raw[pos] << 16) | (raw[pos + 1] << 8) | raw[pos + 2]
    return ((v >> (24 - _HASH_LOG)) - v) & (_HASH_SIZE - 1)


def compress_lzf(raw: bytes) -> bytes:
    """Compress raw bytes using the standard LZF algorithm."""
    n = len(raw)
    if n == 0:
        return b""

    out = bytearray()
    htab = [-1] * _HASH_SIZE
    lit = bytearray()

    def flush_lit() -> None:
        if not lit:
            return
        out.append(len(lit) - 1)
        out.extend(lit)
        lit.clear()

    ip = 0
    while ip < n:
        best_len = 0
        best_off = 0
        if ip + 3 <= n:
            h = _lzf_hash(raw, ip)
            ref = htab[h]
            htab[h] = ip
            if ref >= 0:
                off = ip - ref
                if 1 <= off <= _MAX_OFF and raw[ref : ref + 3] == raw[ip : ip + 3]:
                    max_len = min(_MAX_REF, n - ip)
                    length = 3
                    while length < max_len and raw[ref + length] == raw[ip + length]:
                        length += 1
                    best_len = length
                    best_off = off

        if best_len >= 3:
            flush_lit()
            off_m1 = best_off - 1
            length_m2 = best_len - 2
            if length_m2 < 7:
                out.append((length_m2 << 5) | (off_m1 >> 8))
            else:
                out.append((7 << 5) | (off_m1 >> 8))
                out.append(length_m2 - 7)
            out.append(off_m1 & 0xFF)
            end = ip + best_len
            for j in range(ip + 1, min(end, n - 2)):
                htab[_lzf_hash(raw, j)] = j
            ip = end
        else:
            lit.append(raw[ip])
            if len(lit) == _MAX_LIT:
                flush_lit()
            ip += 1

    flush_lit()
    return bytes(out)
