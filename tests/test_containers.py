"""Synthetic clean-room unit tests for open_ab.containers."""

from __future__ import annotations

import lzma
import struct
import zlib

import pytest

from open_ab.containers import (
    AcdTocEntry,
    FairComRecord,
    Ole2Entry,
    Ole2File,
    build_7z_bytes,
    build_acd_bytes,
    compress_ftview_lzss,
    compress_lzf,
    decompress_crimson3_cd3,
    decompress_ftview_lzss,
    decompress_lzf,
    extract_acd_stream,
    iter_fafa_records,
    pack_fafa_record,
    read_7z_files,
    read_acd_streams,
    read_acd_toc,
    write_ole2_bytes,
)
from open_ab.containers.sevenzip import (
    CODEC_COPY,
    CODEC_LZMA2,
    SEVENZ_SIGNATURE,
    _encode_lzma2_dict_size,
    _encode_uint64,
)

# ---------------------------------------------------------------------------
# OLE2 tests
# ---------------------------------------------------------------------------


def test_ole2_roundtrip_ministream_regular_empty_nested() -> None:
    streams = {
        "empty": b"",
        "tiny": b"hello world",
        "exact_mini": b"M" * 4095,
        "exact_regular": b"R" * 4096,
        "large": bytes(range(256)) * 50,
        "FolderA/SubStream": b"nested payload 12345",
        "FolderA/Deep/Big": b"D" * 9000,
    }
    blob = write_ole2_bytes(streams)
    ole = Ole2File(blob)

    assert sorted(ole.list_streams()) == sorted(streams.keys())
    entries = ole.entries()
    assert all(isinstance(e, Ole2Entry) for e in entries)
    assert len(entries) >= len(streams) + 1

    for name, expected in streams.items():
        assert ole.has_stream(name)
        assert ole.read_stream(name) == expected

    assert not ole.has_stream("does/not/exist")
    assert ole.has_stream("foldera\\substream")
    with pytest.raises(KeyError):
        ole.read_stream("missing")


def test_ole2_difat_over_109_fat_sectors() -> None:
    # 109 FAT sectors * 128 entries/sector * 512 bytes/sector = ~7.1 MB
    # Create a ~7.4 MB stream to force > 109 FAT sectors and DIFAT chaining.
    pattern = b"0123456789ABCDEF"
    big = pattern * ((7_400_000) // len(pattern))
    small = b"small alongside difat"
    blob = write_ole2_bytes({"big.bin": big, "small.bin": small})

    num_fat = struct.unpack_from("<I", blob, 44)[0]
    num_difat = struct.unpack_from("<I", blob, 72)[0]
    assert num_fat > 109
    assert num_difat >= 1

    ole = Ole2File(blob)
    assert ole.read_stream("small.bin") == small
    assert ole.read_stream("big.bin") == big


def test_ole2_invalid_header() -> None:
    with pytest.raises(ValueError):
        Ole2File(b"not an ole2 file")


# ---------------------------------------------------------------------------
# FairCom / ACD tests
# ---------------------------------------------------------------------------


def test_acd_roundtrip_compressed_and_raw() -> None:
    streams = {
        "Comps.Dat": b"comp-data-" * 100,
        "SbRegion.Dat": b"region-bytes",
        "TagInfo.XML": b"<Tags><Tag Name='Start'/></Tags>",
    }
    for compress in (True, False):
        blob = build_acd_bytes(streams, build_ver=35, compress=compress)
        ver, entries = read_acd_toc(blob)
        assert ver == 35
        assert len(entries) == len(streams)
        assert all(isinstance(e, AcdTocEntry) for e in entries)

        for entry in entries:
            assert extract_acd_stream(blob, entry) == streams[entry.name]

        ver2, extracted = read_acd_streams(blob)
        assert ver2 == 35
        assert extracted == streams


def test_fafa_records_tot_len_includes_header() -> None:
    p1 = b"first record payload"
    p2 = b"second"
    p3 = b"third with padding"
    raw = (
        b"PREAMBLE"
        + pack_fafa_record(p1, extra_pad=0)
        + pack_fafa_record(p2, extra_pad=6)
        + b"\x00\x00"  # inter-record gap
        + pack_fafa_record(p3, extra_pad=12)
    )
    recs = list(iter_fafa_records(raw))
    assert len(recs) == 3
    assert all(isinstance(r, FairComRecord) for r in recs)

    assert recs[0].offset == len(b"PREAMBLE")
    assert recs[0].tot_len == 10 + len(p1)
    assert recs[0].used_len == len(p1)
    assert recs[0].payload == p1

    assert recs[1].tot_len == 10 + len(p2) + 6
    assert recs[1].used_len == len(p2)
    assert recs[1].payload == p2
    assert recs[1].offset == recs[0].offset + recs[0].tot_len

    assert recs[2].tot_len == 10 + len(p3) + 12
    assert recs[2].used_len == len(p3)
    assert recs[2].payload == p3


# ---------------------------------------------------------------------------
# LZF / Crimson 3 tests
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "sample",
    [
        b"",
        b"A",
        b"A" * 500,
        b"hello world! " * 100,
        bytes(range(256)) * 4,
        b"non-repeating-bytes-0123456789abcdef",
    ],
)
def test_lzf_roundtrip(sample: bytes) -> None:
    comp = compress_lzf(sample)
    assert decompress_lzf(comp) == sample


def test_crimson3_cd3_skips_22_byte_prefix() -> None:
    payload = b"<Database><Tag name='Motor_Run'/></Database>" * 10
    prefix = b"CD3-HEADER-22-BYTES!!!"
    assert len(prefix) == 22
    blob = prefix + compress_lzf(payload)
    assert decompress_crimson3_cd3(blob) == payload

    with pytest.raises(ValueError):
        decompress_crimson3_cd3(b"too short")


# ---------------------------------------------------------------------------
# FTView LZSS tests
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "sample",
    [
        b"",
        b"X",
        b"A" * 200,
        b"FactoryTalk View Graphic Screen XML " * 80,
        bytes(range(256)) * 2,
    ],
)
def test_ftview_lzss_roundtrip(sample: bytes) -> None:
    comp = compress_ftview_lzss(sample)
    assert comp[4:8] == b"\x00\x00\x42\x00"
    assert decompress_ftview_lzss(comp) == sample


def test_ftview_lzss_overlapping_copy_and_eof() -> None:
    # Literal 'A' (bit 0 = 1), match length=10 dist=1 (bit 1 = 0), EOF match (bit 2 = 0)
    flags = 0b001
    b0 = (0 << 4) | (10 - 1)  # dist high nibble = 0, len-1 = 9
    b1 = 1  # dist low byte = 1
    body = struct.pack("<H", flags) + b"A" + bytes([b0, b1]) + b"\x00\x00"
    data = struct.pack("<I", len(body)) + b"\x00\x00\x42\x00" + body
    assert decompress_ftview_lzss(data) == b"A" * 11


# ---------------------------------------------------------------------------
# 7z tests
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("codec", ["lzma2", "lzma1"])
def test_7z_roundtrip_solid_and_empty(codec: str) -> None:
    files = {
        "a.txt": b"alpha " * 50,
        "empty.txt": b"",
        "sub/b.bin": bytes(range(256)) * 3,
        "c.xml": b"<Root><Item id='1'/></Root>" * 20,
    }
    archive = build_7z_bytes(files, codec=codec)
    assert archive.startswith(SEVENZ_SIGNATURE)
    assert read_7z_files(archive) == files


def test_7z_copy_codec_and_encoded_header() -> None:
    # Build a minimal 7z archive with Copy codec for file data and kEncodedHeader (LZMA2).
    payload = b"raw-copy-stream-content"
    body = bytearray(payload)

    # Inner kHeader
    inner = bytearray([0x01])
    inner.extend([0x04, 0x06])  # kMainStreamsInfo, kPackInfo
    inner.extend(_encode_uint64(0))
    inner.extend(_encode_uint64(1))
    inner.append(0x09)  # kSize
    inner.extend(_encode_uint64(len(payload)))
    inner.append(0x00)  # end kPackInfo
    inner.extend([0x07, 0x0B])  # kUnPackInfo, kFolder
    inner.extend(_encode_uint64(1))
    inner.append(0x00)  # external=0
    inner.extend(_encode_uint64(1))  # 1 coder
    inner.append(len(CODEC_COPY))  # no attrs
    inner.extend(CODEC_COPY)
    inner.append(0x0C)  # kCodersUnPackSize
    inner.extend(_encode_uint64(len(payload)))
    inner.extend([0x00, 0x00])  # end kUnPackInfo, end kMainStreamsInfo
    inner.append(0x05)  # kFilesInfo
    inner.extend(_encode_uint64(1))
    name_buf = b"\x00" + "copied.bin\x00".encode("utf-16-le")
    inner.append(0x11)  # kName
    inner.extend(_encode_uint64(len(name_buf)))
    inner.extend(name_buf)
    inner.extend([0x00, 0x00])  # end kFilesInfo, end kHeader

    dict_size = 1 << 20
    flt = {"id": lzma.FILTER_LZMA2, "dict_size": dict_size}
    packed_hdr = lzma.compress(bytes(inner), format=lzma.FORMAT_RAW, filters=[flt])
    hdr_pos = len(body)
    body.extend(packed_hdr)

    enc_hdr = bytearray([0x17])  # kEncodedHeader
    enc_hdr.append(0x06)  # kPackInfo
    enc_hdr.extend(_encode_uint64(hdr_pos))
    enc_hdr.extend(_encode_uint64(1))
    enc_hdr.append(0x09)  # kSize
    enc_hdr.extend(_encode_uint64(len(packed_hdr)))
    enc_hdr.append(0x00)  # end kPackInfo
    enc_hdr.extend([0x07, 0x0B])  # kUnPackInfo, kFolder
    enc_hdr.extend(_encode_uint64(1))
    enc_hdr.append(0x00)
    enc_hdr.extend(_encode_uint64(1))
    enc_hdr.append(len(CODEC_LZMA2) | 0x20)
    enc_hdr.extend(CODEC_LZMA2)
    props = bytes([_encode_lzma2_dict_size(dict_size)])
    enc_hdr.extend(_encode_uint64(len(props)))
    enc_hdr.extend(props)
    enc_hdr.append(0x0C)
    enc_hdr.extend(_encode_uint64(len(inner)))
    enc_hdr.extend([0x00, 0x00])  # end kUnPackInfo, end kEncodedHeader

    enc_hdr_bytes = bytes(enc_hdr)
    start_hdr = struct.pack(
        "<QQI",
        len(body),
        len(enc_hdr_bytes),
        zlib.crc32(enc_hdr_bytes) & 0xFFFFFFFF,
    )
    start_crc = zlib.crc32(start_hdr) & 0xFFFFFFFF
    archive = SEVENZ_SIGNATURE + b"\x00\x04" + struct.pack("<I", start_crc) + start_hdr + bytes(body) + enc_hdr_bytes

    assert read_7z_files(archive) == {"copied.bin": payload}


def test_7z_invalid_codec() -> None:
    with pytest.raises(ValueError):
        build_7z_bytes({"a": b"123"}, codec="invalid")
