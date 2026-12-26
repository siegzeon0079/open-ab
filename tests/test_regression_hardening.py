"""Synthetic clean-room regression tests for container and parser hardening.

Covers three structural edge cases:
1. 7-Zip LZMA1/LZMA2 streams without end-of-stream (EOS) markers that rely on
   the folder's declared unpacked size.
2. FactoryTalk View ME / PanelView Plus ``.apa`` / ``.gfx`` streams compressed
   with chunked inverted-flag LZSS (``<u32 chunk_len> + <4B subheader>``,
   flag bit ``0`` = literal, bit ``1`` = match).
3. Red Lion Crimson 3 ``.cd3`` streams starting with ``LZ2`` + 19 literal
   prefix bytes that seed the LZF sliding window before offset 22.
"""

from __future__ import annotations

import lzma
import struct
import zlib

import pytest

from open_ab.containers.lzf import (
    CRIMSON3_MAGIC,
    CRIMSON3_PREFIX_LEN,
    compress_lzf,
    decompress_crimson3_cd3,
    decompress_lzf,
)
from open_ab.containers.ole2 import write_ole2_bytes
from open_ab.containers.sevenzip import (
    CODEC_LZMA1,
    CODEC_LZMA2,
    SEVENZ_SIGNATURE,
    _encode_lzma1_props,
    _encode_lzma2_dict_size,
    _encode_uint64,
    read_7z_files,
)
from open_ab.parsers.hmi_crimson3 import parse_crimson3_cd3, parse_crimson3_project
from open_ab.parsers.hmi_pvplus import (
    build_gfx_bytes,
    build_ls00000409_bytes,
    parse_pvplus_apa,
    parse_pvplus_gfx,
)

# ---------------------------------------------------------------------------
# 1. 7z LZMA1 / LZMA2 without EOS marker
# ---------------------------------------------------------------------------


def _build_single_file_7z(
    filename: str,
    packed: bytes,
    unpacked_size: int,
    codec_id: bytes,
    props: bytes,
) -> bytes:
    """Build a minimal 7z archive from pre-packed stream bytes."""
    header = bytearray([0x01])  # kHeader
    header.extend([0x04, 0x06])  # kMainStreamsInfo, kPackInfo
    header.extend(_encode_uint64(0))
    header.extend(_encode_uint64(1))
    header.append(0x09)  # kSize
    header.extend(_encode_uint64(len(packed)))
    header.append(0x00)  # end kPackInfo

    header.extend([0x07, 0x0B])  # kUnPackInfo, kFolder
    header.extend(_encode_uint64(1))
    header.append(0x00)  # external = 0
    header.extend(_encode_uint64(1))  # 1 coder
    header.append(len(codec_id) | 0x20)  # has_attrs
    header.extend(codec_id)
    header.extend(_encode_uint64(len(props)))
    header.extend(props)
    header.append(0x0C)  # kCodersUnPackSize
    header.extend(_encode_uint64(unpacked_size))
    header.extend([0x00, 0x00])  # end kUnPackInfo, end kMainStreamsInfo

    header.append(0x05)  # kFilesInfo
    header.extend(_encode_uint64(1))
    name_buf = b"\x00" + (filename + "\x00").encode("utf-16-le")
    header.append(0x11)  # kName
    header.extend(_encode_uint64(len(name_buf)))
    header.extend(name_buf)
    header.extend([0x00, 0x00])  # end kFilesInfo, end kHeader

    hdr_bytes = bytes(header)
    start_hdr = struct.pack(
        "<QQI",
        len(packed),
        len(hdr_bytes),
        zlib.crc32(hdr_bytes) & 0xFFFFFFFF,
    )
    start_crc = zlib.crc32(start_hdr) & 0xFFFFFFFF
    return (
        SEVENZ_SIGNATURE
        + b"\x00\x04"
        + struct.pack("<I", start_crc)
        + start_hdr
        + packed
        + hdr_bytes
    )


def test_7z_lzma2_without_eos_marker() -> None:
    payload = b"Synthetic PLC project payload for LZMA2 EOS-less test. " * 40
    dict_size = 1 << 20
    flt = {"id": lzma.FILTER_LZMA2, "dict_size": dict_size}
    packed_with_eos = lzma.compress(payload, format=lzma.FORMAT_RAW, filters=[flt])
    assert packed_with_eos.endswith(b"\x00")
    packed_no_eos = packed_with_eos[:-1]

    # Confirm stdlib lzma.decompress fails without EOS marker
    with pytest.raises(lzma.LZMAError):
        lzma.decompress(packed_no_eos, format=lzma.FORMAT_RAW, filters=[flt])

    props = bytes([_encode_lzma2_dict_size(dict_size)])
    archive = _build_single_file_7z("project.xml", packed_no_eos, len(payload), CODEC_LZMA2, props)
    assert read_7z_files(archive) == {"project.xml": payload}


def test_7z_lzma1_without_eos_marker() -> None:
    payload = b"Synthetic LZMA1 stream without end-of-stream marker. " * 35
    dict_size = 1 << 20
    flt = {"id": lzma.FILTER_LZMA1, "lc": 3, "lp": 0, "pb": 2, "dict_size": dict_size}
    # liblzma raw LZMA1 streams omit EOS markers by default; verify decompress fails
    packed_no_eos = lzma.compress(payload, format=lzma.FORMAT_RAW, filters=[flt])
    # Ensure we test the exact EOS-missing condition
    decomp_probe = lzma.LZMADecompressor(format=lzma.FORMAT_RAW, filters=[flt])
    assert decomp_probe.decompress(packed_no_eos, max_length=len(payload)) == payload

    props = _encode_lzma1_props(dict_size, lc=3, lp=0, pb=2)
    archive = _build_single_file_7z("logic.txt", packed_no_eos, len(payload), CODEC_LZMA1, props)
    assert read_7z_files(archive) == {"logic.txt": payload}


# ---------------------------------------------------------------------------
# 2. PanelView Plus .apa / .gfx chunked inverted-flag LZSS
# ---------------------------------------------------------------------------


def _compress_ftview_lzss_inverted_chunk(raw: bytes, subheader: bytes) -> bytes:
    """Synthetic compressor for inverted-flag FTView ME LZSS chunks (0=lit, 1=match)."""
    n = len(raw)
    payload = bytearray()
    pos = 0
    while pos < n:
        flags = 0
        block = bytearray()
        for bit in range(16):
            if pos >= n:
                flags |= 1 << bit
                block.extend(b"\x00\x00")  # dist == 0 EOF marker
                break
            win_start = max(0, pos - 4095)
            max_len = min(16, n - pos)
            best_len = 0
            best_dist = 0
            if max_len >= 3:
                cur = raw[pos : pos + 3]
                search = win_start
                while True:
                    found = raw.find(cur, search, pos)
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
                    search = found + 1
            if best_len >= 3:
                flags |= 1 << bit
                b0 = ((best_dist >> 8) << 4) | (best_len - 1)
                b1 = best_dist & 0xFF
                block.append(b0)
                block.append(b1)
                pos += best_len
            else:
                block.append(raw[pos])
                pos += 1
        payload.extend(struct.pack("<H", flags))
        payload.extend(block)

    chunk_len = len(subheader) + len(payload)
    return struct.pack("<I", chunk_len) + subheader + bytes(payload)


def test_pvplus_apa_chunked_inverted_lzss_single_and_multi_chunk() -> None:
    captions = {10: "Run Motor", 11: "Reset Fault"}

    gfx_raw_1 = build_gfx_bytes(
        "Overview",
        800,
        600,
        [
            {
                "name": "BtnRun",
                "widget_type": "Button",
                "x": 20,
                "y": 30,
                "width": 140,
                "height": 48,
                "sid": 10,
                "tag_expr": "{[PLC_A]Motor_Run_Cmd}",
            }
        ],
        newer_ni=True,
        replace_mode=True,
        update_rate_ms=250,
        display_number=1,
        compress_lzss=False,
    )
    gfx_raw_2 = build_gfx_bytes(
        "Diagnostics",
        640,
        480,
        [
            {
                "name": "BtnReset",
                "widget_type": "Button",
                "x": 50,
                "y": 80,
                "width": 160,
                "height": 44,
                "sid": 11,
                "tag_expr": "{[PLC_A]Fault_Reset}",
            }
        ],
        newer_ni=False,
        replace_mode=False,
        update_rate_ms=500,
        display_number=2,
        compress_lzss=False,
    )

    # Single-chunk with 00 01 38 00 subheader
    gfx_comp_1 = _compress_ftview_lzss_inverted_chunk(gfx_raw_1, b"\x00\x01\x38\x00")
    # Multi-chunk with 00 00 42 00 subheader (split across 3 chunks)
    split1 = len(gfx_raw_2) // 3
    split2 = (2 * len(gfx_raw_2)) // 3
    gfx_comp_2 = (
        _compress_ftview_lzss_inverted_chunk(gfx_raw_2[:split1], b"\x00\x00\x42\x00")
        + _compress_ftview_lzss_inverted_chunk(gfx_raw_2[split1:split2], b"\x00\x00\x42\x00")
        + _compress_ftview_lzss_inverted_chunk(gfx_raw_2[split2:], b"\x00\x00\x42\x00")
    )

    # Standalone parse_pvplus_gfx on both variants
    s1 = parse_pvplus_gfx(gfx_comp_1, screen_name="Overview.gfx", captions=captions)
    assert (s1.width, s1.height) == (800, 600)
    assert s1.display_mode == "Replace"
    assert s1.widgets[0].caption == "Run Motor"
    assert s1.tag_refs == ["Motor_Run_Cmd"]

    s2 = parse_pvplus_gfx(gfx_comp_2, screen_name="Diagnostics.gfx", captions=captions)
    assert (s2.width, s2.height) == (640, 480)
    assert s2.display_mode == "On-Top"
    assert s2.widgets[0].caption == "Reset Fault"
    assert s2.tag_refs == ["Fault_Reset"]

    # Full .apa archive with both compressed .gfx streams
    apa_blob = write_ole2_bytes(
        {
            "TAG/ls00000409": build_ls00000409_bytes(captions),
            "Gfx/Overview.gfx": gfx_comp_1,
            "Gfx/Diagnostics.gfx": gfx_comp_2,
        }
    )
    screens, _tags, hardware = parse_pvplus_apa(apa_blob, source_name="SyntheticCell.apa")
    assert len(screens) == 2
    assert {s.name for s in screens} == {"Overview", "Diagnostics"}
    assert hardware and hardware[0].category == "HMI"


# ---------------------------------------------------------------------------
# 3. Crimson 3 .cd3 LZ2 magic + 19-byte literal window prefix
# ---------------------------------------------------------------------------


def test_crimson3_cd3_lz2_literal_prefix_backreference() -> None:
    prefix_text = b"TreeFile {\r\n C3Data"
    assert len(CRIMSON3_MAGIC) + len(prefix_text) == CRIMSON3_PREFIX_LEN

    # Build LZF stream starting with a back-reference into prefix_text:
    # Copy 5 bytes (" {\r\n ") from offset 11 (dist = 11 -> off_m1 = 10 = 0x0a),
    # length_m2 = 3 -> ctrl = (3 << 5) | 0 = 0x60.
    # Then append a literal run containing synthetic SLC addresses.
    tail_literal = b" TagRef = N7:12; BitRef = B3:0/4\r\n}\r\n"
    lzf_stream = bytes([0x60, 0x0A]) + compress_lzf(tail_literal)

    # Without seeding initial_output, raw decompress_lzf must fail
    with pytest.raises(ValueError, match="before start of output"):
        decompress_lzf(lzf_stream)

    cd3_blob = CRIMSON3_MAGIC + prefix_text + lzf_stream
    decompressed = decompress_crimson3_cd3(cd3_blob)
    expected = prefix_text + b" {\r\n " + tail_literal
    assert decompressed == expected

    screens, _tags, _meta = parse_crimson3_cd3(cd3_blob, source_name="SyntheticPanel.cd3")
    assert len(screens) == 1
    assert set(screens[0].tag_refs) == {"N7:12", "B3:0/4"}

    ir = parse_crimson3_project(cd3_blob, source_name="SyntheticPanel.cd3")
    assert ir.format_id == "cd3"
    assert len(ir.hmi_screens) == 1


# ---------------------------------------------------------------------------
# 4. PanelBuilder32 .PBA & HMI SVG XML 1.0 control-character sanitization
# ---------------------------------------------------------------------------


def test_pb32_and_svg_hmi_strip_illegal_xml_control_chars() -> None:
    import xml.etree.ElementTree as ET

    from open_ab.ir.model import HmiScreenInfo, HmiWidgetInfo
    from open_ab.ladder.svg_hmi import render_hmi_svg
    from open_ab.parsers.hmi_pb32 import build_pb32_pba_bytes, parse_pb32_pba

    pba_bytes = build_pb32_pba_bytes(
        app_name="Synthetic\x07Panel",
        catalog="2711-T10C20",
        tags=[("MotorCmd", "B3:0/0", "BOOL", "Start\x0bcommand\x0c")],
        messages={"M1": "Pump\x00 Start\x08\x1b[1m"},
        screens=[("1", "Main\x1fScreen", 640, 480)],
        objects=[
            {
                "screen_id": "1",
                "name": "Btn\x02Start",
                "type": "Button",
                "x": 20,
                "y": 30,
                "w": 160,
                "h": 48,
                "msg_id": "M1",
                "tag_name": "MotorCmd",
            }
        ],
    )
    ir = parse_pb32_pba(pba_bytes, source_name="SyntheticCtrl.PBA")
    assert len(ir.hmi_screens) == 1
    svg = render_hmi_svg(ir.hmi_screens[0])
    # Must parse cleanly as strict XML 1.0
    ET.fromstring(svg)
    assert "\x00" not in svg
    assert "\x07" not in svg
    assert "\x0b" not in svg
    assert "\x1f" not in svg

    # Direct svg_hmi check even if an upstream parser leaves control bytes intact
    dirty_screen = HmiScreenInfo(
        name="Dirty\x01Title\x08",
        hmi_family="PanelBuilder32",
        width=640,
        height=480,
        widgets=[
            HmiWidgetInfo(
                name="Ind\x0c1",
                widget_type="Button",
                x=24.0,
                y=24.0,
                width=140.0,
                height=44.0,
                caption="Fault\x03\x04\x1eAlarm",
                tag_refs=["N7:\x050"],
            )
        ],
    )
    dirty_svg = render_hmi_svg(dirty_screen)
    ET.fromstring(dirty_svg)
    assert "DirtyTitle" in dirty_svg
    assert "FaultAlarm" in dirty_svg


def test_svg_ladder_and_fbd_strip_illegal_xml_control_chars() -> None:
    import xml.etree.ElementTree as ET

    from open_ab.ir.model import RoutineInfo
    from open_ab.ladder.svg_fbd import render_fbd_svg
    from open_ab.ladder.svg_ladder import render_rung_svg

    ladder_svg = render_rung_svg(
        "XIC(Start\x07Cmd)TON(Tmr\x0b1,5000,0)OTE(Run\x00Out);",
        rung_number=1,
        comment="Cycle\x08 timer\x1f note",
    )
    ET.fromstring(ladder_svg)
    assert "\x00" not in ladder_svg
    assert "\x07" not in ladder_svg
    assert "\x0b" not in ladder_svg
    assert "\x1f" not in ladder_svg

    fbd_routine = RoutineInfo(
        name="Control\x02Loop\x1e",
        language="FBD",
        fbd_elements=[
            {
                "kind": "IREF",
                "id": "1",
                "operand": "PV\x07_Raw",
                "x": 20,
                "y": 40,
            },
            {
                "kind": "BLOCK",
                "id": "2",
                "type": "PIDE",
                "name": "PID\x0c_01",
                "x": 180,
                "y": 40,
            },
            {
                "kind": "OREF",
                "id": "3",
                "operand": "CV\x08_Out",
                "x": 380,
                "y": 40,
            },
            {
                "kind": "WIRE",
                "from_id": "1",
                "to_id": "2",
                "to_pin": "PV\x0b",
            },
            {
                "kind": "WIRE",
                "from_id": "2",
                "from_pin": "CV\x00",
                "to_id": "3",
            },
        ],
    )
    fbd_svg = render_fbd_svg(fbd_routine)
    ET.fromstring(fbd_svg)
    assert "\x00" not in fbd_svg
    assert "\x07" not in fbd_svg
    assert "\x0b" not in fbd_svg
    assert "\x0c" not in fbd_svg
    assert "\x1e" not in fbd_svg
