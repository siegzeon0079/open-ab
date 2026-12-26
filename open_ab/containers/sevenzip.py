"""Pure-stdlib 7-Zip archive reader and writer (Copy, LZMA1, LZMA2)."""

from __future__ import annotations

try:
    import lzma
except ImportError:  # pragma: no cover - e.g. minimal Pyodide environments
    lzma = None  # type: ignore[assignment]
import struct
import zlib
from dataclasses import dataclass

_MISSING_LZMA_MSG = "7z LZMA decompression requires the 'lzma' module"


def _require_lzma():
    if lzma is None:
        raise ValueError(_MISSING_LZMA_MSG)
    return lzma

SEVENZ_SIGNATURE = b"7z\xbc\xaf\x27\x1c"
SEVENZ_HEADER_SIZE = 32
DEFAULT_MAX_OUTPUT_BYTES = 64 * 1024 * 1024

# 7z header property IDs
_K_END = 0x00
_K_HEADER = 0x01
_K_ARCHIVE_PROPERTIES = 0x02
_K_ADDITIONAL_STREAMS_INFO = 0x03
_K_MAIN_STREAMS_INFO = 0x04
_K_FILES_INFO = 0x05
_K_PACK_INFO = 0x06
_K_UNPACK_INFO = 0x07
_K_SUBSTREAMS_INFO = 0x08
_K_SIZE = 0x09
_K_CRC = 0x0A
_K_FOLDER = 0x0B
_K_CODERS_UNPACK_SIZE = 0x0C
_K_NUM_UNPACK_STREAM = 0x0D
_K_EMPTY_STREAM = 0x0E
_K_EMPTY_FILE = 0x0F
_K_ANTI = 0x10
_K_NAME = 0x11
_K_ENCODED_HEADER = 0x17

CODEC_COPY = b"\x00"
CODEC_LZMA1 = b"\x03\x01\x01"
CODEC_LZMA2 = b"\x21"


class _Reader:
    def __init__(self, data: bytes, pos: int = 0) -> None:
        self.data = data
        self.pos = pos

    def read_byte(self) -> int:
        if self.pos >= len(self.data):
            raise ValueError("Unexpected end of 7z header")
        b = self.data[self.pos]
        self.pos += 1
        return b

    def read_bytes(self, count: int) -> bytes:
        end = self.pos + count
        if end > len(self.data):
            raise ValueError("Unexpected end of 7z header")
        chunk = self.data[self.pos : end]
        self.pos = end
        return chunk

    def read_uint64(self) -> int:
        first = self.read_byte()
        mask = 0x80
        value = 0
        for i in range(8):
            if (first & mask) == 0:
                high = first & (mask - 1)
                return value | (high << (8 * i))
            value |= self.read_byte() << (8 * i)
            mask >>= 1
        return value

    def read_bit_vector(self, count: int) -> list[bool]:
        raw = self.read_bytes((count + 7) // 8)
        out: list[bool] = []
        for i in range(count):
            byte_val = raw[i >> 3]
            bit = 0x80 >> (i & 7)
            out.append(bool(byte_val & bit))
        return out

    def read_all_or_defined(self, count: int) -> list[bool]:
        all_def = self.read_byte()
        if all_def:
            return [True] * count
        return self.read_bit_vector(count)


def _encode_uint64(value: int) -> bytes:
    if value < 0:
        raise ValueError("7z uint64 must be non-negative")
    first_byte = 0
    mask = 0x80
    out = bytearray()
    for i in range(8):
        if value < (1 << (7 * (i + 1))):
            first_byte |= value >> (8 * i)
            break
        first_byte |= mask
        mask >>= 1
    out.append(first_byte)
    for j in range(i):
        out.append((value >> (8 * j)) & 0xFF)
    return bytes(out)


def _decode_lzma2_dict_size(prop_byte: int) -> int:
    prop = prop_byte & 0x3F
    if prop > 40:
        raise ValueError(f"Invalid LZMA2 property byte: {prop_byte}")
    if prop == 40:
        return 0xFFFFFFFF
    return (2 | (prop & 1)) << (prop // 2 + 11)


def _encode_lzma2_dict_size(dict_size: int) -> int:
    if dict_size >= 0xFFFFFFFF:
        return 40
    for prop in range(40):
        if _decode_lzma2_dict_size(prop) >= dict_size:
            return prop
    return 40


def _decode_lzma1_props(props: bytes) -> dict[str, int]:
    mod = _require_lzma()
    if len(props) != 5:
        raise ValueError(f"LZMA1 properties must be 5 bytes, got {len(props)}")
    first = props[0]
    lc = first % 9
    rem = first // 9
    lp = rem % 5
    pb = rem // 5
    dict_size = struct.unpack_from("<I", props, 1)[0]
    return {"id": mod.FILTER_LZMA1, "lc": lc, "lp": lp, "pb": pb, "dict_size": dict_size}


def _encode_lzma1_props(dict_size: int, lc: int = 3, lp: int = 0, pb: int = 2) -> bytes:
    first = (pb * 5 + lp) * 9 + lc
    return struct.pack("<BI", first, dict_size)


@dataclass
class _Coder:
    codec_id: bytes
    properties: bytes = b""
    num_in_streams: int = 1
    num_out_streams: int = 1


@dataclass
class _Folder:
    coders: list[_Coder]
    unpack_sizes: list[int]
    num_packed_streams: int


@dataclass
class _StreamsInfo:
    pack_pos: int = 0
    pack_sizes: list[int] | None = None
    folders: list[_Folder] | None = None
    substream_counts: list[int] | None = None
    substream_sizes: list[int] | None = None


def _parse_pack_info(r: _Reader) -> tuple[int, list[int]]:
    pack_pos = r.read_uint64()
    num_pack_streams = r.read_uint64()
    pack_sizes: list[int] = []
    while True:
        nid = r.read_byte()
        if nid == _K_END:
            break
        if nid == _K_SIZE:
            pack_sizes = [r.read_uint64() for _ in range(num_pack_streams)]
        elif nid == _K_CRC:
            defined = r.read_all_or_defined(num_pack_streams)
            for d in defined:
                if d:
                    r.read_bytes(4)
        else:
            raise ValueError(f"Unsupported 7z PackInfo property: {nid:#x}")
    return pack_pos, pack_sizes


def _parse_folder(r: _Reader) -> _Folder:
    num_coders = r.read_uint64()
    coders: list[_Coder] = []
    total_in = 0
    total_out = 0
    for _ in range(num_coders):
        flags = r.read_byte()
        id_size = flags & 0x0F
        is_complex = bool(flags & 0x10)
        has_attrs = bool(flags & 0x20)
        codec_id = r.read_bytes(id_size)
        num_in = 1
        num_out = 1
        if is_complex:
            num_in = r.read_uint64()
            num_out = r.read_uint64()
        props = b""
        if has_attrs:
            prop_size = r.read_uint64()
            props = r.read_bytes(prop_size)
        total_in += num_in
        total_out += num_out
        coders.append(_Coder(codec_id=codec_id, properties=props, num_in_streams=num_in, num_out_streams=num_out))

    num_bind_pairs = total_out - 1
    bound_in: set[int] = set()
    for _ in range(num_bind_pairs):
        in_idx = r.read_uint64()
        _out_idx = r.read_uint64()
        bound_in.add(in_idx)

    num_packed = total_in - num_bind_pairs
    if num_packed > 1:
        for _ in range(num_packed):
            r.read_uint64()

    return _Folder(coders=coders, unpack_sizes=[], num_packed_streams=num_packed)


def _parse_unpack_info(r: _Reader) -> list[_Folder]:
    folders: list[_Folder] = []
    while True:
        nid = r.read_byte()
        if nid == _K_END:
            break
        if nid == _K_FOLDER:
            num_folders = r.read_uint64()
            external = r.read_byte()
            if external != 0:
                raise ValueError("External 7z folders are not supported")
            folders = [_parse_folder(r) for _ in range(num_folders)]
        elif nid == _K_CODERS_UNPACK_SIZE:
            for folder in folders:
                total_out = sum(c.num_out_streams for c in folder.coders)
                folder.unpack_sizes = [r.read_uint64() for _ in range(total_out)]
        elif nid == _K_CRC:
            defined = r.read_all_or_defined(len(folders))
            for d in defined:
                if d:
                    r.read_bytes(4)
        else:
            raise ValueError(f"Unsupported 7z UnPackInfo property: {nid:#x}")
    return folders


def _parse_substreams_info(r: _Reader, folders: list[_Folder]) -> tuple[list[int], list[int]]:
    counts = [1] * len(folders)
    sizes: list[int] = []
    has_sizes = False
    while True:
        nid = r.read_byte()
        if nid == _K_END:
            break
        if nid == _K_NUM_UNPACK_STREAM:
            counts = [r.read_uint64() for _ in range(len(folders))]
        elif nid == _K_SIZE:
            has_sizes = True
            sizes = []
            for folder, cnt in zip(folders, counts):
                if cnt == 0:
                    continue
                total = 0
                for _ in range(cnt - 1):
                    sz = r.read_uint64()
                    sizes.append(sz)
                    total += sz
                folder_unpack = folder.unpack_sizes[-1] if folder.unpack_sizes else 0
                sizes.append(folder_unpack - total)
        elif nid == _K_CRC:
            total_streams = sum(counts)
            defined = r.read_all_or_defined(total_streams)
            for d in defined:
                if d:
                    r.read_bytes(4)
        else:
            raise ValueError(f"Unsupported 7z SubStreamsInfo property: {nid:#x}")

    if not has_sizes:
        for folder, cnt in zip(folders, counts):
            if cnt == 1:
                sizes.append(folder.unpack_sizes[-1] if folder.unpack_sizes else 0)
    return counts, sizes


def _parse_streams_info(r: _Reader) -> _StreamsInfo:
    info = _StreamsInfo()
    while True:
        nid = r.read_byte()
        if nid == _K_END:
            break
        if nid == _K_PACK_INFO:
            info.pack_pos, info.pack_sizes = _parse_pack_info(r)
        elif nid == _K_UNPACK_INFO:
            info.folders = _parse_unpack_info(r)
        elif nid == _K_SUBSTREAMS_INFO:
            info.substream_counts, info.substream_sizes = _parse_substreams_info(
                r, info.folders or []
            )
        else:
            raise ValueError(f"Unsupported 7z StreamsInfo property: {nid:#x}")
    return info


def _parse_files_info(r: _Reader) -> tuple[list[str], list[bool]]:
    num_files = r.read_uint64()
    names: list[str] = [f"file_{i}" for i in range(num_files)]
    empty_streams = [False] * num_files
    while True:
        nid = r.read_byte()
        if nid == _K_END:
            break
        prop_size = r.read_uint64()
        start = r.pos
        if nid == _K_EMPTY_STREAM:
            empty_streams = r.read_bit_vector(num_files)
        elif nid == _K_NAME:
            external = r.read_byte()
            if external != 0:
                raise ValueError("External 7z file names are not supported")
            raw_names = r.read_bytes(prop_size - 1)
            decoded = raw_names.decode("utf-16-le", errors="replace").split("\x00")
            names = [decoded[i] if i < len(decoded) else f"file_{i}" for i in range(num_files)]
        elif nid in (_K_EMPTY_FILE, _K_ANTI):
            r.read_bytes(prop_size)
        else:
            # Skip metadata blocks such as MTime / CTime / ATime / WinAttributes
            r.read_bytes(prop_size)
        r.pos = start + prop_size
    return names, empty_streams


def _decompress_lzma(
    packed_data: bytes,
    flt: dict[str, int],
    expected: int | None,
    *,
    max_bytes: int | None = DEFAULT_MAX_OUTPUT_BYTES,
) -> bytes:
    mod = _require_lzma()
    if expected is not None:
        if max_bytes is not None and expected > max_bytes:
            raise ValueError(f"7z decompressed output exceeds max_bytes limit ({max_bytes})")
        if expected == 0:
            return b""
        decomp = mod.LZMADecompressor(format=mod.FORMAT_RAW, filters=[flt])
        return decomp.decompress(packed_data, max_length=expected)
    if max_bytes is not None:
        decomp = mod.LZMADecompressor(format=mod.FORMAT_RAW, filters=[flt])
        out = decomp.decompress(packed_data, max_length=max_bytes + 1)
        if len(out) > max_bytes:
            raise ValueError(f"7z decompressed output exceeds max_bytes limit ({max_bytes})")
        return out
    return mod.decompress(packed_data, format=mod.FORMAT_RAW, filters=[flt])


def _decompress_folder(
    packed_data: bytes,
    folder: _Folder,
    *,
    max_bytes: int | None = DEFAULT_MAX_OUTPUT_BYTES,
) -> bytes:
    if len(folder.coders) != 1:
        raise ValueError(f"Unsupported multi-coder 7z folder ({len(folder.coders)} coders)")
    coder = folder.coders[0]
    expected = folder.unpack_sizes[-1] if folder.unpack_sizes else None

    if expected is not None and max_bytes is not None and expected > max_bytes:
        raise ValueError(f"7z decompressed output exceeds max_bytes limit ({max_bytes})")
    if coder.codec_id == CODEC_COPY:
        out = packed_data[:expected] if expected is not None else packed_data
        if max_bytes is not None and len(out) > max_bytes:
            raise ValueError(f"7z decompressed output exceeds max_bytes limit ({max_bytes})")
        return out
    if coder.codec_id == CODEC_LZMA1:
        flt = _decode_lzma1_props(coder.properties)
        return _decompress_lzma(packed_data, flt, expected, max_bytes=max_bytes)
    if coder.codec_id == CODEC_LZMA2:
        mod = _require_lzma()
        dict_size = _decode_lzma2_dict_size(coder.properties[0]) if coder.properties else (1 << 20)
        flt = {"id": mod.FILTER_LZMA2, "dict_size": dict_size}
        return _decompress_lzma(packed_data, flt, expected, max_bytes=max_bytes)
    raise ValueError(f"Unsupported 7z codec ID: {coder.codec_id.hex()}")


def _extract_streams(
    archive_body: bytes,
    info: _StreamsInfo,
    *,
    max_bytes: int | None = DEFAULT_MAX_OUTPUT_BYTES,
) -> list[bytes]:
    folders = info.folders or []
    pack_sizes = info.pack_sizes or []
    counts = info.substream_counts or [1] * len(folders)
    sizes = info.substream_sizes or []

    pack_cursor = info.pack_pos
    size_cursor = 0
    total_out = 0
    results: list[bytes] = []

    for folder, count in zip(folders, counts):
        total_pack = sum(pack_sizes[: folder.num_packed_streams])
        pack_sizes = pack_sizes[folder.num_packed_streams :]
        packed = archive_body[pack_cursor : pack_cursor + total_pack]
        pack_cursor += total_pack

        remaining = None if max_bytes is None else max_bytes - total_out
        if remaining is not None and remaining < 0:
            raise ValueError(f"7z decompressed output exceeds max_bytes limit ({max_bytes})")
        unpacked = _decompress_folder(packed, folder, max_bytes=remaining)
        total_out += len(unpacked)
        if max_bytes is not None and total_out > max_bytes:
            raise ValueError(f"7z decompressed output exceeds max_bytes limit ({max_bytes})")
        if count == 1 and not sizes:
            results.append(unpacked)
            continue

        offset = 0
        for _ in range(count):
            sz = sizes[size_cursor]
            size_cursor += 1
            results.append(unpacked[offset : offset + sz])
            offset += sz

    return results


def read_7z_files(
    data: bytes,
    *,
    max_bytes: int | None = DEFAULT_MAX_OUTPUT_BYTES,
) -> dict[str, bytes]:
    """Read all files from a 7-Zip archive using pure stdlib ``lzma``.

    Supports Copy (``00``), LZMA1 (``03 01 01``), LZMA2 (``21``),
    ``kHeader`` (``0x01``), ``kEncodedHeader`` (``0x17``), and solid blocks.
    """
    if len(data) < SEVENZ_HEADER_SIZE or data[:6] != SEVENZ_SIGNATURE:
        raise ValueError("Invalid 7z signature or truncated header")

    next_header_off, next_header_size, next_header_crc = struct.unpack_from("<QQI", data, 12)
    header_start = SEVENZ_HEADER_SIZE + next_header_off
    header_end = header_start + next_header_size
    if header_end > len(data):
        raise ValueError("7z next header out of bounds")

    raw_header = data[header_start:header_end]
    if (zlib.crc32(raw_header) & 0xFFFFFFFF) != next_header_crc:
        raise ValueError("7z next header CRC mismatch")

    archive_body = data[SEVENZ_HEADER_SIZE:]
    r = _Reader(raw_header)
    nid = r.read_byte()

    if nid == _K_ENCODED_HEADER:
        enc_info = _parse_streams_info(r)
        decoded_list = _extract_streams(archive_body, enc_info, max_bytes=max_bytes)
        if not decoded_list:
            raise ValueError("Empty encoded 7z header")
        r = _Reader(decoded_list[0])
        nid = r.read_byte()

    if nid != _K_HEADER:
        raise ValueError(f"Expected kHeader (0x01), got {nid:#x}")

    streams_info: _StreamsInfo | None = None
    names: list[str] = []
    empty_streams: list[bool] = []

    while True:
        sec_id = r.read_byte()
        if sec_id == _K_END:
            break
        if sec_id == _K_ARCHIVE_PROPERTIES:
            while True:
                prop_id = r.read_byte()
                if prop_id == _K_END:
                    break
                sz = r.read_uint64()
                r.read_bytes(sz)
        elif sec_id == _K_ADDITIONAL_STREAMS_INFO:
            _parse_streams_info(r)
        elif sec_id == _K_MAIN_STREAMS_INFO:
            streams_info = _parse_streams_info(r)
        elif sec_id == _K_FILES_INFO:
            names, empty_streams = _parse_files_info(r)
        else:
            raise ValueError(f"Unsupported 7z Header property: {sec_id:#x}")

    extracted = _extract_streams(archive_body, streams_info, max_bytes=max_bytes) if streams_info else []
    files: dict[str, bytes] = {}
    stream_idx = 0
    for i, name in enumerate(names):
        is_empty = empty_streams[i] if i < len(empty_streams) else False
        if is_empty:
            files[name] = b""
        else:
            files[name] = extracted[stream_idx] if stream_idx < len(extracted) else b""
            stream_idx += 1
    return files


def _build_bit_vector(bits: list[bool]) -> bytes:
    out = bytearray((len(bits) + 7) // 8)
    for i, val in enumerate(bits):
        if val:
            out[i >> 3] |= 0x80 >> (i & 7)
    return bytes(out)


def build_7z_bytes(files: dict[str, bytes], codec: str = "lzma2") -> bytes:
    """Build a valid 7-Zip archive from a mapping of file names to bytes.

    Supported codecs: ``"lzma2"`` (default) and ``"lzma1"``.
    """
    codec_norm = codec.lower()
    if codec_norm not in ("lzma1", "lzma2"):
        raise ValueError(f"Unsupported 7z codec: {codec!r}")

    names = list(files.keys())
    empty_flags = [len(files[name]) == 0 for name in names]
    non_empty = [(name, files[name]) for name in names if len(files[name]) > 0]

    body = bytearray()
    header = bytearray()
    header.append(_K_HEADER)

    if non_empty:
        mod = _require_lzma()
        combined = b"".join(payload for _, payload in non_empty)
        dict_size = 1 << 20
        if codec_norm == "lzma2":
            flt = {"id": mod.FILTER_LZMA2, "dict_size": dict_size}
            packed = mod.compress(combined, format=mod.FORMAT_RAW, filters=[flt])
            codec_id = CODEC_LZMA2
            props = bytes([_encode_lzma2_dict_size(dict_size)])
        else:
            flt = {"id": mod.FILTER_LZMA1, "lc": 3, "lp": 0, "pb": 2, "dict_size": dict_size}
            packed = mod.compress(combined, format=mod.FORMAT_RAW, filters=[flt])
            codec_id = CODEC_LZMA1
            props = _encode_lzma1_props(dict_size, lc=3, lp=0, pb=2)

        body.extend(packed)

        # kMainStreamsInfo
        header.append(_K_MAIN_STREAMS_INFO)

        # kPackInfo
        header.append(_K_PACK_INFO)
        header.extend(_encode_uint64(0))  # pack_pos
        header.extend(_encode_uint64(1))  # num_pack_streams
        header.append(_K_SIZE)
        header.extend(_encode_uint64(len(packed)))
        header.append(_K_END)

        # kUnPackInfo
        header.append(_K_UNPACK_INFO)
        header.append(_K_FOLDER)
        header.extend(_encode_uint64(1))  # num_folders
        header.append(0)  # external = 0
        header.extend(_encode_uint64(1))  # num_coders
        flags = len(codec_id) | 0x20  # has_attrs
        header.append(flags)
        header.extend(codec_id)
        header.extend(_encode_uint64(len(props)))
        header.extend(props)
        header.append(_K_CODERS_UNPACK_SIZE)
        header.extend(_encode_uint64(len(combined)))
        header.append(_K_END)

        # kSubStreamsInfo (for solid block with >1 file)
        if len(non_empty) > 1:
            header.append(_K_SUBSTREAMS_INFO)
            header.append(_K_NUM_UNPACK_STREAM)
            header.extend(_encode_uint64(len(non_empty)))
            header.append(_K_SIZE)
            for _, payload in non_empty[:-1]:
                header.extend(_encode_uint64(len(payload)))
            header.append(_K_END)

        header.append(_K_END)  # end kMainStreamsInfo

    # kFilesInfo
    header.append(_K_FILES_INFO)
    header.extend(_encode_uint64(len(names)))

    if any(empty_flags):
        ev = _build_bit_vector(empty_flags)
        header.append(_K_EMPTY_STREAM)
        header.extend(_encode_uint64(len(ev)))
        header.extend(ev)

    name_buf = bytearray([0])  # external = 0
    for name in names:
        name_buf.extend((name + "\x00").encode("utf-16-le"))
    header.append(_K_NAME)
    header.extend(_encode_uint64(len(name_buf)))
    header.extend(name_buf)

    header.append(_K_END)  # end kFilesInfo
    header.append(_K_END)  # end kHeader

    header_bytes = bytes(header)
    next_header_off = len(body)
    next_header_size = len(header_bytes)
    next_header_crc = zlib.crc32(header_bytes) & 0xFFFFFFFF

    start_hdr = struct.pack("<QQI", next_header_off, next_header_size, next_header_crc)
    start_hdr_crc = zlib.crc32(start_hdr) & 0xFFFFFFFF

    sig_hdr = SEVENZ_SIGNATURE + b"\x00\x04" + struct.pack("<I", start_hdr_crc) + start_hdr
    return sig_hdr + bytes(body) + header_bytes
