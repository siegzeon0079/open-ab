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
from pathlib import Path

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


# ---------------------------------------------------------------------------
# 5. RSLogix 500 OLE2 .RSS MFC ObjectData decoding & OA004 fallback
# ---------------------------------------------------------------------------


def _wrap_rss_object_data(payload: bytes, *, compressed: bool = True) -> bytes:
    if compressed:
        comp = zlib.compress(payload)
        return struct.pack("<4I", 2, 16, len(comp), len(payload)) + comp
    return struct.pack("<4I", 0, 16, len(payload), len(payload)) + payload


def _mfc_cins_record(pid: bytes, operands: list[str], opcode: int) -> bytes:
    buf = bytearray(pid)
    buf.extend(struct.pack("<H", len(operands)))
    for op in operands:
        enc = op.encode("ascii")
        buf.append(len(enc))
        buf.extend(enc)
    buf.extend(struct.pack("<HHI", 1, opcode, 0))
    return bytes(buf)


def test_rss_mfc_objectdata_program_files_decoded() -> None:
    import xml.etree.ElementTree as ET

    from open_ab.ladder.neutral_ladder import parse_neutral_ladder
    from open_ab.ladder.svg_ladder import render_rung_svg
    from open_ab.parsers.slc_rss import parse_rss

    # Synthetic MFC CArchive stream: CProgHolder -> CLadFile -> CRung -> CBranchLeg -> CIns
    cins_pid = b"\x0b\x80"
    prog_raw = bytearray()
    prog_raw.extend(b"\xff\xff\x80\x00\x0b\x00CProgHolder\x01\x00")
    prog_raw.extend(b"\xff\xff\x80\x00\x08\x00CLadFile")
    prog_raw.extend(b"\x03\x80\x04\x00\x01\x00MAIN_CTRL\x00\x02\x00\x00\x02\x00")
    prog_raw.extend(b"\xff\xff\x80\x00\x05\x00CRung")
    prog_raw.extend(b"\xff\xff\x80\x00\x0a\x00CBranchLeg\x03\x00")
    prog_raw.extend(b"\xff\xff\x80\x00\x04\x00CIns\x00\x00\x01\x00\x00\x00\x00\x00\x00\x00")
    prog_raw.extend(_mfc_cins_record(cins_pid, ["I:0/0"], 0x39))  # XIC
    prog_raw.extend(_mfc_cins_record(cins_pid, ["T4:0", "0.01", "500", "0"], 0x0F))  # TON
    prog_raw.extend(b"\x07\x80\x09\x80\x02\x00")
    prog_raw.extend(_mfc_cins_record(cins_pid, ["T4:0/DN"], 0x39))  # XIC
    prog_raw.extend(_mfc_cins_record(cins_pid, ["O:0/0"], 0x2F))  # OTE

    rss_bytes = write_ole2_bytes(
        {
            "Contents": b"\x80\x00\x00\x00\x00\x00\x00\x00",
            "PROCESSOR/ObjectData": _wrap_rss_object_data(
                b"\xff\xff\x80\x00\x05\x00CProc 1747-L552", compressed=False
            ),
            "PROGRAM FILES/ObjectData": _wrap_rss_object_data(bytes(prog_raw), compressed=True),
        }
    )

    ir = parse_rss(rss_bytes, source_name="SyntheticLine.RSS")
    assert ir.controller.processor_type == "1747-L552"
    assert len(ir.programs) == 1
    assert ir.programs[0].name == "MAIN_CTRL"
    rungs = ir.programs[0].routines[0].rungs
    assert len(rungs) == 2
    assert "XIC I:0/0" in rungs[0].neutral_text
    assert "TON T4:0 0.01 500 0" in rungs[0].neutral_text
    assert "OTE O:0/0" in rungs[1].neutral_text
    assert set(ir.metadata["opcodes_seen"]) >= {"XIC", "TON", "OTE"}
    assert {t.address for t in ir.tags} >= {"I:0/0", "T4:0", "T4:0/DN", "O:0/0"}
    assert not any(d.code == "OA004" for d in ir.diagnostics)

    for rung in rungs:
        parse_neutral_ladder(rung.neutral_text)
        svg = render_rung_svg(rung.neutral_text, rung_number=rung.number)
        ET.fromstring(svg)


def test_rss_minimal_ole2_emits_oa004() -> None:
    from open_ab.parsers.slc_rss import parse_rss

    minimal_rss = write_ole2_bytes(
        {
            "Contents": b"\x80\x00\x00\x00\x00\x00\x00\x00",
            "PROCESSOR/ObjectData": _wrap_rss_object_data(b"CProc empty", compressed=False),
            "CHANNEL CONFIGURATION/ObjectData": _wrap_rss_object_data(b"\x00\x00", compressed=False),
        }
    )
    ir = parse_rss(minimal_rss, source_name="EmptyCtrl.RSS")
    assert ir.format_id == "rss"
    assert ir.programs == []
    assert any(d.code == "OA004" for d in ir.diagnostics)


def test_rss_nested_and_case_variant_objectdata_streams_decoded() -> None:
    from open_ab.parsers.slc_rss import parse_rss

    cins_pid = b"\x0b\x80"
    prog_raw = bytearray()
    prog_raw.extend(b"\xff\xff\x80\x00\x0b\x00CProgHolder\x01\x00")
    prog_raw.extend(b"\xff\xff\x80\x00\x08\x00CLadFile")
    prog_raw.extend(b"\x03\x80\x04\x00\x01\x00ALT_PROG\x00\x01\x00\x00\x01\x00")
    prog_raw.extend(b"\xff\xff\x80\x00\x05\x00CRung")
    prog_raw.extend(b"\xff\xff\x80\x00\x0a\x00CBranchLeg\x03\x00")
    prog_raw.extend(b"\xff\xff\x80\x00\x04\x00CIns\x00\x00\x01\x00\x00\x00\x00\x00\x00\x00")
    prog_raw.extend(_mfc_cins_record(cins_pid, ["I:1/0"], 0x39))  # XIC
    prog_raw.extend(_mfc_cins_record(cins_pid, ["O:1/0"], 0x2F))  # OTE

    nested_rss = write_ole2_bytes(
        {
            "Contents": b"\x80\x00\x00\x00\x00\x00\x00\x00",
            "PROCESSOR/ObjectData": _wrap_rss_object_data(b"CProc 1766-L32BXB", compressed=False),
            "Backup/Program Files/ObjectData": _wrap_rss_object_data(
                bytes(prog_raw), compressed=True
            ),
        }
    )
    ir_nested = parse_rss(nested_rss, source_name="NestedBackup.RSS")
    assert len(ir_nested.programs) == 1
    assert ir_nested.programs[0].name == "ALT_PROG"
    assert not any(d.code == "OA004" for d in ir_nested.diagnostics)
    assert "BACKUP/PROGRAM FILES/OBJECTDATA" in ir_nested.metadata["objectdata_streams"]
    assert {t.address for t in ir_nested.tags} >= {"I:1/0", "O:1/0"}

    lowercase_rss = write_ole2_bytes(
        {
            "Contents": b"\x80\x00\x00\x00\x00\x00\x00\x00",
            "processor/objectdata": _wrap_rss_object_data(b"CProc 1747-L551", compressed=False),
            "archive/alt_object/objectdata": _wrap_rss_object_data(
                bytes(prog_raw), compressed=True
            ),
        }
    )
    ir_lower = parse_rss(lowercase_rss, source_name="LowerCase.RSS")
    assert len(ir_lower.programs) == 1
    assert ir_lower.programs[0].name == "ALT_PROG"
    assert not any(d.code == "OA004" for d in ir_lower.diagnostics)
    assert "ARCHIVE/ALT_OBJECT/OBJECTDATA" in ir_lower.metadata["objectdata_streams"]
    assert ir_lower.to_dict()["metadata"]["objectdata_streams"] == ir_lower.metadata[
        "objectdata_streams"
    ]


# ---------------------------------------------------------------------------
# 6. Nested .ccwarc & unpacked CCW project .zip bundles
# ---------------------------------------------------------------------------


def test_zip_bundle_nested_ccwarc_with_docs(tmp_path) -> None:
    import io
    import zipfile

    from open_ab.parsers.detector import parse_file

    ccwarc_buf = io.BytesIO()
    with zipfile.ZipFile(ccwarc_buf, "w") as zf:
        zf.writestr("Project.ccwsln", 'Project("{00000000-0000-0000-0000-000000000001}") = "SynthCCW"')
        zf.writestr("controller/Controller/Micro850/Micro850/MainProg.stf", "OutBit := InBit;\n")
        zf.writestr("LogicalValues.csv", "InBit,BOOL,FALSE,Input\nOutBit,BOOL,FALSE,Output\n")

    outer_path = tmp_path / "SynthBundle.zip"
    with zipfile.ZipFile(outer_path, "w") as zf:
        zf.writestr("Manual.docx", b"PK-stub-doc")
        zf.writestr("IO_List.pdf", b"%PDF-1.4 stub")
        zf.writestr("Archive/SynthApp.ccwarc", ccwarc_buf.getvalue())

    ir = parse_file(outer_path)
    assert ir.format_id == "ccwarc"
    assert ir.controller.name == "SynthCCW"
    assert len(ir.all_routines()) == 1
    assert len(ir.tags) == 2


def test_zip_bundle_unpacked_ccw_project_with_acfproj_and_stf(tmp_path) -> None:
    import zipfile

    from open_ab.parsers.detector import parse_file

    outer_path = tmp_path / "UnpackedCCW.zip"
    with zipfile.ZipFile(outer_path, "w") as zf:
        zf.writestr("Controller/Controller.acfproj", "<Project/>")
        zf.writestr("Controller/Micro850/App_Main.stf", "RunOut := StartIn;\n")
        zf.writestr("Controller/Micro850/App_Seq.stf", "#info= QLD\nXIC(StartIn)OTE(RunOut);\n")
        zf.writestr("Notes.txt", "Synthetic unpacked CCW project")

    ir = parse_file(outer_path)
    assert ir.format_id == "ccwarc"
    assert len(ir.all_routines()) == 2
    assert {r.language for r in ir.all_routines()} == {"ST", "RLL"}


# ---------------------------------------------------------------------------
# 7. Decompression size caps (lzf, lzss_ftview, sevenzip)
# ---------------------------------------------------------------------------


def test_decompression_max_bytes_caps() -> None:
    from open_ab.containers.lzss_ftview import (
        compress_ftview_lzss,
        decompress_ftview_lzss,
        decompress_ftview_lzss_chunked,
    )
    from open_ab.containers.sevenzip import build_7z_bytes

    payload = b"SYNTH_CAP_TEST_DATA_" * 50  # 1000 bytes

    lzf_comp = compress_lzf(payload)
    assert decompress_lzf(lzf_comp, max_bytes=2000) == payload
    with pytest.raises(ValueError, match="max_bytes"):
        decompress_lzf(lzf_comp, max_bytes=128)

    cd3_blob = CRIMSON3_MAGIC + b"19_BYTE_PREFIX_TEST" + lzf_comp
    with pytest.raises(ValueError, match="max_bytes"):
        decompress_crimson3_cd3(cd3_blob, max_bytes=128)

    lzss_comp = compress_ftview_lzss(payload)
    assert decompress_ftview_lzss(lzss_comp, max_bytes=2000) == payload
    with pytest.raises(ValueError, match="max_bytes"):
        decompress_ftview_lzss(lzss_comp, max_bytes=128)
    with pytest.raises(ValueError, match="max_bytes"):
        decompress_ftview_lzss_chunked(lzss_comp + lzss_comp, max_bytes=1500)

    sz_blob = build_7z_bytes({"a.txt": payload, "b.txt": payload}, codec="lzma2")
    assert len(read_7z_files(sz_blob, max_bytes=3000)) == 2
    with pytest.raises(ValueError, match="max_bytes"):
        read_7z_files(sz_blob, max_bytes=500)


# ---------------------------------------------------------------------------
# 8. Spanish (ES) i18n coverage for static headers in HTML dossiers
# ---------------------------------------------------------------------------


def test_html_dossier_es_i18n_covers_static_headers(tmp_path) -> None:
    import re

    from open_ab.demos.generator import generate_all_demos
    from open_ab.exporters.html_dossier import export_html_dossier
    from open_ab.parsers.detector import parse_file

    demo_dir = tmp_path / "demos"
    demo_paths = generate_all_demos(demo_dir)
    for demo in demo_paths:
        ir = parse_file(demo)
        doc = export_html_dossier(ir)

        # Ensure every <th>, .sub-band, and .compact-section-head carries data-i18n
        for tag_html in re.findall(r"<th\b[^>]*>", doc):
            assert "data-i18n=" in tag_html, f"Missing data-i18n in {demo.name}: {tag_html}"
        for tag_html in re.findall(r'<div class="sub-band[^"]*"[^>]*>', doc):
            assert "data-i18n=" in tag_html, f"Missing data-i18n in {demo.name}: {tag_html}"
        for tag_html in re.findall(r'<div class="compact-section-head"[^>]*>', doc):
            assert "data-i18n=" in tag_html, f"Missing data-i18n in {demo.name}: {tag_html}"

        # Extract ES dictionary keys and verify every referenced data-i18n / data-i18n-tpl key exists
        es_block = doc.split("es: {", 1)[1].split("\n    }\n  };", 1)[0]
        es_keys = set(re.findall(r"\b([a-zA-Z0-9_]+)\s*:", es_block))
        used_keys = set(re.findall(r'data-i18n(?:-tpl)?="([^"]+)"', doc))
        missing = sorted(used_keys - es_keys)
        assert not missing, f"Missing ES keys in {demo.name}: {missing}"


# ---------------------------------------------------------------------------
# 9. v0.3.5 visual/UX fixes: oval labels, 0-widget empty state, P&ID dedup
# ---------------------------------------------------------------------------


def test_hmi_oval_labels_empty_state_and_pid_dedup(tmp_path) -> None:
    import xml.etree.ElementTree as ET

    from open_ab.demos.generator import generate_all_demos
    from open_ab.exporters.html_dossier import export_html_dossier
    from open_ab.ladder.svg_hmi import render_hmi_svg
    from open_ab.parsers.detector import parse_file

    demo_dir = tmp_path / "demos_v035"
    demos = {p.name: p for p in generate_all_demos(demo_dir)}

    # Demo 3: "Kiln Running" must not be truncated
    ir3 = parse_file(demos["03_kiln_furnace_slc500.zip"])
    svg3 = render_hmi_svg(ir3.hmi_screens[0])
    ET.fromstring(svg3)
    assert "Kiln Ru…" not in svg3
    assert "Kiln Running" in svg3

    # Demo 5: oval indicators must not clip to 7 chars + ellipsis
    ir5 = parse_file(demos["05_palletizer_hmi_cell.zip"])
    overview5 = next(s for s in ir5.hmi_screens if s.name == "Overview")
    svg5 = render_hmi_svg(overview5)
    ET.fromstring(svg5)
    for expected in ("Cycle", "Active", "Auto Mode", "Palletizer", "Ready", "Safety OK"):
        assert expected in svg5
    for truncated in ("Cycle A…", "Auto Mo…", "Palleti…", "Safety …"):
        assert truncated not in svg5

    # Demo 4: 0-widget PV800 HMI renders OA004 metadata-only card
    ir4 = parse_file(demos["04_grain_silo_micro850.ccwarc"])
    svg4 = render_hmi_svg(ir4.hmi_screens[0])
    ET.fromstring(svg4)
    assert "hmi-empty-state" in svg4
    assert "OA004" in svg4
    assert "Metadata-Only HMI Screen" in svg4

    # Demo 2: P-201 and AT-301 rendered only once as SVG text nodes, and explorer links to HMI tab
    ir2 = parse_file(demos["02_water_treatment_optix.zip"])
    svg2 = render_hmi_svg(ir2.hmi_screens[0])
    root2 = ET.fromstring(svg2)
    text_vals = [
        "".join(t.itertext()).strip()
        for t in root2.iter()
        if t.tag.split("}", 1)[-1] == "text"
    ]
    assert text_vals.count("P-201") == 1
    assert text_vals.count("AT-301") == 1

    doc2 = export_html_dossier(ir2)
    assert 'data-hmi-target="hmi-screen-0"' in doc2
    assert 'id="hmi-screen-0"' in doc2
    assert "repeat(6, minmax(0, 1fr))" in doc2
    assert "kpi-card-info" in doc2
    assert "--accent-info: #0369A1;" in doc2

    # Demo 1: singular "1 Axis" grammar
    ir1 = parse_file(demos["01_bottling_line_logix.L5X"])
    doc1 = export_html_dossier(ir1)
    assert "1 Axis</span>" in doc1
    assert "1 Axes" not in doc1


# ---------------------------------------------------------------------------
# 10. Optional lzma import guard for Pyodide / minimal Python runtimes
# ---------------------------------------------------------------------------


def test_import_and_parse_l5x_without_lzma(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import importlib
    import sys

    from open_ab.containers import sevenzip
    from open_ab.demos.generator import generate_demo_1

    demo1_path = generate_demo_1(tmp_path)
    raw_7z = sevenzip.build_7z_bytes({"sample.txt": b"hello"}, codec="lzma2")

    monkeypatch.setitem(sys.modules, "lzma", None)
    monkeypatch.setattr(sevenzip, "lzma", None)

    import open_ab.cli as cli_mod

    importlib.reload(cli_mod)
    importlib.reload(sevenzip)

    try:
        from open_ab.parsers.detector import parse_file

        ir = parse_file(demo1_path)
        assert ir.controller.name == "BottlingLine_PLC"

        with pytest.raises(ValueError, match="requires the 'lzma' module"):
            sevenzip.read_7z_files(raw_7z)
    finally:
        monkeypatch.undo()
        importlib.reload(sevenzip)
        importlib.reload(cli_mod)


# ---------------------------------------------------------------------------
# 11. FBD shared-trunk fan-out routing with ISA-101 junction dots
# ---------------------------------------------------------------------------


def test_fbd_fanout_single_shared_trunk_and_junction_dots() -> None:
    import re
    import xml.etree.ElementTree as ET

    from open_ab.ir.model import RoutineInfo
    from open_ab.ladder.svg_fbd import assert_no_fbd_overlaps, layout_fbd

    elements: list[dict[str, object]] = [
        {"kind": "IREF", "id": "src_ref", "operand": "Master_Enable", "x": 0, "y": 100},
    ]
    for i in range(7):
        elements.append(
            {
                "kind": "ADD_BLOCK",
                "id": f"blk_{i}",
                "operand": f"Add_{i}",
                "x": 200,
                "y": i * 60,
            }
        )
        elements.append(
            {
                "kind": "WIRE",
                "from_id": "src_ref",
                "from_param": "",
                "to_id": f"blk_{i}",
                "to_param": "EnableIn",
            }
        )

    routine = RoutineInfo(name="FanOut_FBD", language="FBD", fbd_elements=elements)
    layout = layout_fbd(routine)
    assert_no_fbd_overlaps(layout)
    root = ET.fromstring(layout.svg)

    # All vertical wire segments in the 1-to-7 fan-out must share exactly ONE trunk_x
    vert_xs: set[str] = set()
    for path_el in root.iter():
        if path_el.tag.split("}", 1)[-1] != "path":
            continue
        m = re.fullmatch(
            r"M ([0-9.]+) ([0-9.]+) L ([0-9.]+) ([0-9.]+)",
            path_el.attrib.get("d", "").strip(),
        )
        if m and m.group(1) == m.group(3) and m.group(2) != m.group(4):
            vert_xs.add(m.group(1))
    assert len(vert_xs) == 1, f"Expected 1 shared trunk_x, got {vert_xs}"

    # ISA-101 junction dots must be present at intermediate tees along the shared trunk
    dots = [
        el
        for el in root.iter()
        if el.tag.split("}", 1)[-1] == "circle" and el.attrib.get("class") == "wire-dot"
    ]
    assert len(dots) >= 5
    trunk_x = next(iter(vert_xs))
    assert {d.attrib.get("cx") for d in dots} == {trunk_x}


# ---------------------------------------------------------------------------
# 12. RSLogix 5000 v15 .ACD (SbRegion Rung NT + fixed 22B RegnLink + zip)
# ---------------------------------------------------------------------------


def _pack_v15_comp(obj_id: int, parent_id: int, name: str, class_id: int = 0x0010) -> bytes:
    from open_ab.containers.faircom import pack_fafa_record

    payload = bytearray(0x70)
    struct.pack_into("<II", payload, 8, obj_id, parent_id)
    encoded = (name + "\x00").encode("utf-16-le")
    payload[0x10 : 0x10 + len(encoded)] = encoded
    struct.pack_into("<H", payload, 0x64, class_id)
    return pack_fafa_record(bytes(payload))


def _pack_v15_rung_nt(rung_id: int, neutral_text: str, *, magic: bytes = b"\xfa\xfa") -> bytes:
    text_bytes = neutral_text.encode("utf-16-le")
    payload = bytearray(0x33 + len(text_bytes))
    struct.pack_into("<I", payload, 2, rung_id)
    payload[6:13] = b"Rung NT"
    struct.pack_into("<I", payload, 0x2F, len(text_bytes))
    payload[0x33:] = text_bytes
    tot_len = 10 + len(payload)
    return magic + struct.pack("<II", tot_len, len(payload)) + bytes(payload)


def _build_fixed_regnlink(links: list[tuple[int, int, int]]) -> bytes:
    buf = bytearray(0x906 + len(links) * 22 + 44)
    struct.pack_into("<H", buf, 0x2C, 22)  # fixed FairCom reclen = 0x16
    for idx, (rtn_id, curr_id, next_id) in enumerate(links):
        off = 0x906 + idx * 22
        struct.pack_into("<III", buf, off + 10, rtn_id, curr_id, next_id)
    # Append one deleted 0xFFFFFFFF sentinel slot and one zero slot
    off_end = 0x906 + len(links) * 22
    struct.pack_into("<III", buf, off_end + 10, 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF)
    return bytes(buf)


def _build_synthetic_v15_acd() -> bytes:
    from open_ab.containers.faircom import build_acd_bytes

    prog_id = 0x00001000
    rtn_a = 0x00002001
    rtn_b = 0x00002002
    rtn_del = 0x00002099
    tag_start = 0x00003001
    tag_stop = 0x00003002
    tag_run = 0x00003003
    tag_alarm = 0x00003004

    comps = (
        _pack_v15_comp(prog_id, 0, "SyntheticProg", 0x0002)
        + _pack_v15_comp(rtn_a, prog_id, "RoutineA", 0x0003)
        + _pack_v15_comp(rtn_b, prog_id, "RoutineB", 0x0003)
        + _pack_v15_comp(rtn_del, prog_id, "DeletedRoutine", 0x806D)
        + _pack_v15_comp(tag_start, prog_id, "Start_PB", 0x0004)
        + _pack_v15_comp(tag_stop, prog_id, "Stop_PB", 0x0004)
        + _pack_v15_comp(tag_run, prog_id, "Motor_Run", 0x0004)
        + _pack_v15_comp(tag_alarm, prog_id, "Alarm_Latch", 0x0004)
    )

    # Deliberately store rungs out of execution order in SbRegion.Dat + add 0xFDFD deleted rung
    r_a1 = 0x10000011
    r_a2 = 0x10000012
    r_b1 = 0x10000021
    r_del = 0x10000099
    sb_region = (
        _pack_v15_rung_nt(r_a2, "XIC(@00003002@)OTE(@00003004@);")
        + _pack_v15_rung_nt(r_del, "XIC(Old_Tag)OTE(Old_Out);", magic=b"\xfd\xfd")
        + _pack_v15_rung_nt(r_b1, "XIC(@00003003@)OTE(@00003004@);")
        + _pack_v15_rung_nt(r_a1, "XIC(@00003001@)OTE(@00003003@);")
    )

    regnlink = _build_fixed_regnlink(
        [
            # RoutineA chain: rtn_a -> r_a1 -> r_a2 -> END (reversed vs SbRegion order)
            (rtn_a, rtn_a, r_a1),
            (rtn_a, r_a1, r_a2),
            (rtn_a, r_a2, 0xFFFFFFFF),
            # RoutineB chain: rtn_b -> r_b1 -> END
            (rtn_b, rtn_b, r_b1),
            (rtn_b, r_b1, 0xFFFFFFFF),
            # Deleted routine chain: must be ignored
            (rtn_del, rtn_del, r_del),
            (rtn_del, r_del, 0xFFFFFFFF),
        ]
    )

    # Use internal build number 3416 (must NOT force v24-v37 schema!)
    return build_acd_bytes(
        {
            "Comps.Dat": comps,
            "SbRegion.Dat": sb_region,
            "RegnLink.Dat": regnlink,
        },
        build_ver=3416,
        compress=True,
    )


def test_v15_acd_sbregion_regnlink_and_deleted_records() -> None:
    import xml.etree.ElementTree as ET

    from open_ab.ladder.svg_ladder import render_rung_svg
    from open_ab.parsers.logix_acd import parse_acd

    ir = parse_acd(_build_synthetic_v15_acd(), source_name="SyntheticV15.acd")
    assert ir.metadata["schema_version"] == "v12-v20"

    routines = {r.name: r for p in ir.programs for r in p.routines}
    assert set(routines.keys()) == {"RoutineA", "RoutineB"}
    assert "DeletedRoutine" not in routines

    # RoutineA must follow RegnLink chain order (r_a1 then r_a2) with resolved tags
    ra_texts = [rng.neutral_text for rng in routines["RoutineA"].rungs]
    assert ra_texts == [
        "XIC(Start_PB)OTE(Motor_Run);",
        "XIC(Stop_PB)OTE(Alarm_Latch);",
    ]
    assert [rng.number for rng in routines["RoutineA"].rungs] == [0, 1]

    rb_texts = [rng.neutral_text for rng in routines["RoutineB"].rungs]
    assert rb_texts == ["XIC(Motor_Run)OTE(Alarm_Latch);"]

    # Ensure every extracted rung renders valid XML LAD SVG
    for rtn in routines.values():
        for rng in rtn.rungs:
            ET.fromstring(render_rung_svg(rng.neutral_text, rung_number=rng.number))


def test_zip_wrapped_v15_acd_parses_via_detector_and_cli(tmp_path: Path) -> None:
    import zipfile

    from open_ab.cli import main
    from open_ab.parsers.detector import parse_file

    zip_path = tmp_path / "wrapped_v15.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("nested/SyntheticV15.ACD", _build_synthetic_v15_acd())

    ir = parse_file(zip_path)
    total_rungs = sum(len(r.rungs) for p in ir.programs for r in p.routines)
    assert total_rungs == 3
    assert main(["inspect", str(zip_path)]) == 0


# ---------------------------------------------------------------------------
# 13. ACD REGION NT FBD graph, RxRoutineCollection parenting, QuickInfo.XML
# ---------------------------------------------------------------------------


def test_acd_region_nt_fbd_graph_reconstruction() -> None:
    import xml.etree.ElementTree as ET

    from open_ab.ir.model import RoutineInfo
    from open_ab.ladder.svg_fbd import assert_no_fbd_overlaps, layout_fbd
    from open_ab.parsers.logix_acd import _parse_fbd_region_nt_records

    region_texts = [
        # Temp-wire IRef alias
        "MOV(FlowIn,__l00001234);",
        # PIDE block with temp alias on SP and feedback wire from HLL_01.Out
        "OTL(PIDE_01.EnableIn)MOV(__l00001234,PIDE_01.SP)MOV(HLL_01.Out,PIDE_01.PV)XIC(PIDE_01.EnableIn)PIDE(PIDE_01,0);",
        # start_block SUB reading from PIDE_01.CVEU and literal 20
        "OTL(SUB_01.EnableIn)MOV(PIDE_01.CVEU,SUB_01.SourceA)MOV(20,SUB_01.SourceB)start_block(SUB_01.ulBoolInput1)SUB(SUB_01.SourceA,SUB_01.SourceB,SUB_01.Dest)end_block1(SUB_01.ulBoolInput1);",
        # HLL_01 feeding back to PIDE_01.PV
        "OTL(HLL_01.EnableIn)MOV(SUB_01.Dest,HLL_01.In)XIC(HLL_01.EnableIn)HLL(HLL_01);",
        # start_block GRT comparing HLL_01.Out with literal 20
        "OTL(GRT_01.EnableIn)MOV(HLL_01.Out,GRT_01.SourceA)MOV(20,GRT_01.SourceB)start_block(GRT_01.ulBoolInput1)GRT(GRT_01.SourceA,GRT_01.SourceB,GRT_01.Dest)end_block1(GRT_01.ulBoolInput1);",
        # Boolean wire into D2SD actuator block
        "OTL(Actuator.EnableIn)XIC(GRT_01.Dest)OTE(Actuator.ProgCommand)ATI()XIC(Actuator.EnableIn)D2SD(Actuator);",
        # Standalone ORef output
        "MOV(SUB_01.Dest,OutputCV);",
    ]

    elements = _parse_fbd_region_nt_records(region_texts)
    kinds = [e["kind"] for e in elements]
    assert "REGION_NT" not in kinds

    blocks = [e for e in elements if e["kind"] == "BLOCK"]
    irefs = [e for e in elements if e["kind"] == "IREF"]
    orefs = [e for e in elements if e["kind"] == "OREF"]
    wires = [e for e in elements if e["kind"] == "WIRE"]

    assert {(b["type"], b["operand"]) for b in blocks} == {
        ("PIDE", "PIDE_01"),
        ("SUB", "SUB_01"),
        ("HLL", "HLL_01"),
        ("GRT", "GRT_01"),
        ("D2SD", "Actuator"),
    }
    # FlowIn (resolved through __l00001234) and literal 20 (reused across SUB & GRT)
    assert {r["operand"] for r in irefs} == {"FlowIn", "20"}
    assert {r["operand"] for r in orefs} == {"OutputCV"}
    assert len(wires) == 9

    # Verify feedback wire HLL_01.Out -> PIDE_01.PV exists
    id_to_op = {e["id"]: e["operand"] for e in [*blocks, *irefs, *orefs]}
    wire_edges = {
        (id_to_op[w["from_id"]], w["from_param"], id_to_op[w["to_id"]], w["to_param"])
        for w in wires
    }
    assert ("HLL_01", "Out", "PIDE_01", "PV") in wire_edges
    assert ("FlowIn", "", "PIDE_01", "SP") in wire_edges
    assert ("GRT_01", "Dest", "Actuator", "ProgCommand") in wire_edges
    assert ("SUB_01", "Dest", "OutputCV", "") in wire_edges

    # Verify valid, non-overlapping FBD SVG rendering
    rtn = RoutineInfo(name="ControlLoop_FBD", language="FBD", fbd_elements=elements)
    layout = layout_fbd(rtn)
    assert_no_fbd_overlaps(layout)
    ET.fromstring(layout.svg)


def test_acd_rx_routine_collection_parenting_and_quickinfo_version() -> None:
    from open_ab.containers.faircom import build_acd_bytes
    from open_ab.parsers.logix_acd import parse_acd

    prog_id = 0x00001001
    coll_id = 0x00001002
    rtn_id = 0x00002001
    rung_id = 0x10000001

    comps = (
        _pack_v15_comp(prog_id, 0, "MainProgram", 0x0002)
        + _pack_v15_comp(coll_id, prog_id, "RxRoutineCollection", 0x0009)
        + _pack_v15_comp(rtn_id, coll_id, "LoopControl", 0x0003)
    )
    sb_region = _pack_v15_rung_nt(rung_id, "XIC(Start)OTE(Run);")
    regnlink = _build_fixed_regnlink(
        [
            (rtn_id, rtn_id, rung_id),
            (rtn_id, rung_id, 0xFFFFFFFF),
        ]
    )
    quickinfo = (
        b'<?xml version="1.0" encoding="utf-8"?>'
        b"<LogixQuickInfo>"
        b'<SWVersion String="RSLogix 5000 v13.03"/>'
        b'<DeviceIdentity MajorRevision="13" MinorRevision="15"/>'
        b"</LogixQuickInfo>"
    )

    acd_bytes = build_acd_bytes(
        {
            "Comps.Dat": comps,
            "SbRegion.Dat": sb_region,
            "RegnLink.Dat": regnlink,
            "QuickInfo.XML": quickinfo,
        },
        build_ver=3213,
        compress=True,
    )
    ir = parse_acd(acd_bytes, source_name="SyntheticV13.acd")
    assert ir.controller.software_version == "v13.03"
    assert ir.controller.major_rev == "13"
    assert [p.name for p in ir.programs] == ["MainProgram"]
    assert ir.programs[0].routines[0].name == "LoopControl"
    assert ir.programs[0].routines[0].program == "MainProgram"


# ---------------------------------------------------------------------------
# 14. FBD cyclic PID loop DFS cycle breaking & zero wire-box intersections
# ---------------------------------------------------------------------------


def test_fbd_cyclic_pid_loop_zero_wire_box_intersections() -> None:
    import itertools
    import re
    import xml.etree.ElementTree as ET

    from open_ab.ir.model import RoutineInfo
    from open_ab.ladder.svg_fbd import HEADER_HEIGHT, assert_no_fbd_overlaps, layout_fbd

    elements: list[dict[str, object]] = [
        {"kind": "IREF", "id": "sp_ref", "operand": "Setpoint"},
        {"kind": "BLOCK", "id": "pide", "type": "PIDE", "operand": "PIDE_01"},
        {"kind": "BLOCK", "id": "dedt", "type": "DEDT", "operand": "DEDT_01"},
        {"kind": "BLOCK", "id": "ldlg", "type": "LDLG", "operand": "LDLG_01"},
        {"kind": "BLOCK", "id": "sub", "type": "SUB", "operand": "SUB_01"},
        {"kind": "BLOCK", "id": "mul", "type": "MUL", "operand": "MUL_01"},
        {"kind": "BLOCK", "id": "add", "type": "ADD", "operand": "ADD_01"},
        {"kind": "BLOCK", "id": "hll", "type": "HLL", "operand": "HLL_01"},
        {"kind": "BLOCK", "id": "grt", "type": "GRT", "operand": "GRT_01"},
        {"kind": "BLOCK", "id": "d2sd", "type": "D2SD", "operand": "Valve_01"},
        # Forward chain
        {"kind": "WIRE", "from_id": "sp_ref", "from_param": "", "to_id": "pide", "to_param": "SP"},
        {"kind": "WIRE", "from_id": "pide", "from_param": "CVEU", "to_id": "dedt", "to_param": "In"},
        {"kind": "WIRE", "from_id": "dedt", "from_param": "Out", "to_id": "ldlg", "to_param": "In"},
        {"kind": "WIRE", "from_id": "ldlg", "from_param": "Out", "to_id": "sub", "to_param": "SourceA"},
        {"kind": "WIRE", "from_id": "sub", "from_param": "Dest", "to_id": "mul", "to_param": "SourceA"},
        {"kind": "WIRE", "from_id": "mul", "from_param": "Dest", "to_id": "add", "to_param": "SourceA"},
        {"kind": "WIRE", "from_id": "add", "from_param": "Dest", "to_id": "hll", "to_param": "In"},
        # Fan-out from HLL: forward alarm branch + 2 feedback edges
        {"kind": "WIRE", "from_id": "hll", "from_param": "Out", "to_id": "grt", "to_param": "SourceA"},
        {"kind": "WIRE", "from_id": "hll", "from_param": "Out", "to_id": "add", "to_param": "SourceB"},
        {"kind": "WIRE", "from_id": "hll", "from_param": "Out", "to_id": "pide", "to_param": "PV"},
        {"kind": "WIRE", "from_id": "grt", "from_param": "Dest", "to_id": "d2sd", "to_param": "ProgCommand"},
        # Multi-column skip wire
        {"kind": "WIRE", "from_id": "sp_ref", "from_param": "", "to_id": "sub", "to_param": "SourceB"},
    ]

    rtn = RoutineInfo(name="PID_Loop_FBD", language="FBD", fbd_elements=elements)
    layout = layout_fbd(rtn)
    assert_no_fbd_overlaps(layout)
    root = ET.fromstring(layout.svg)

    crossings = 0
    out_of_bounds = 0
    for path_el in root.iter():
        if path_el.tag.split("}", 1)[-1] != "path":
            continue
        if "wire" not in path_el.attrib.get("class", ""):
            continue
        coords = re.findall(r"[ML]\s*(-?[0-9.]+)\s+(-?[0-9.]+)", path_el.attrib.get("d", ""))
        pts = [(float(x), float(y)) for x, y in coords]
        for x, y in pts:
            if not (0.0 <= x <= layout.width + 0.5 and HEADER_HEIGHT <= y <= layout.height + 0.5):
                out_of_bounds += 1
        for (x1, y1), (x2, y2) in itertools.pairwise(pts):
            for b in layout.boxes:
                bx0, by0 = b.x + 0.5, b.y + 0.5
                bx1, by1 = b.x + b.width - 0.5, b.y + b.height - 0.5
                if abs(y1 - y2) < 0.01:
                    if by0 < y1 < by1 and max(x1, x2) > bx0 and min(x1, x2) < bx1:
                        crossings += 1
                elif (
                    abs(x1 - x2) < 0.01
                    and bx0 < x1 < bx1
                    and max(y1, y2) > by0
                    and min(y1, y2) < by1
                ):
                    crossings += 1

    assert crossings == 0, f"Expected 0 wire-box crossings, got {crossings}"
    assert out_of_bounds == 0, f"Expected 0 out-of-bounds wire points, got {out_of_bounds}"
    # Shared fan-out stem from HLL.Out should emit ISA-101 junction dots
    dots = [
        el
        for el in root.iter()
        if el.tag.split("}", 1)[-1] == "circle" and el.attrib.get("class") == "wire-dot"
    ]
    assert len(dots) >= 1


# ---------------------------------------------------------------------------
# 15. Studio 5000 v24+ aa 96 aa 0a wrapped ACD cleartext Comps.Dat skeleton
# ---------------------------------------------------------------------------


def _pack_v24_comp(
    obj_id: int,
    parent_id: int,
    name: str,
    class_id: int,
    mirror_class_id: int,
    *,
    wrapped_tail: bool = True,
) -> bytes:
    """Build a synthetic v24+ Comps.Dat 0xFAFA record with optional aa 96 aa 0a tail."""
    payload = bytearray(0xF8 if wrapped_tail else 0xD8)
    struct.pack_into("<I", payload, 12, obj_id)
    struct.pack_into("<I", payload, 16, parent_id)
    enc = name.encode("utf-16le")[:120]
    payload[0x14 : 0x14 + len(enc)] = enc
    struct.pack_into("<H", payload, 0x9A, class_id)
    struct.pack_into("<H", payload, 0xCA, mirror_class_id)
    if wrapped_tail:
        payload[0xE8:0xEC] = b"\xaa\x96\xaa\x0a"
        payload[0xEC:0xF4] = b"\x12\x34\x56\x78UiU\x00"
    tot_len = 10 + len(payload)
    return b"\xfa\xfa" + struct.pack("<II", tot_len, tot_len) + bytes(payload)


def test_v24_wrapped_acd_extracts_cleartext_comps_skeleton() -> None:
    from open_ab.containers.faircom import build_acd_bytes
    from open_ab.exporters.html_dossier import export_html_dossier
    from open_ab.parsers.logix_acd import parse_acd

    ctrl_id = 0x100
    task_id = 0x200
    prog_id = 0x300
    coll_id = 0x310
    tag_coll_id = 0x320
    rtn_main_id = 0x401
    rtn_st_id = 0x402
    rtn_internal_id = 0x403
    rtn_deleted_id = 0x404
    prog_tag_id = 0x501
    dup_tag_id = 0x502
    hw_id = 0x601

    comps = (
        _pack_v24_comp(ctrl_id, 0, "SynthV24Ctrl", 0x0068, 0x0067)
        + _pack_v24_comp(task_id, ctrl_id, "MainTask", 0x0070, 0x0070)
        + _pack_v24_comp(prog_id, task_id, "SeqProgram", 0x0068, 0x0068)
        + _pack_v24_comp(coll_id, prog_id, "RxRoutineCollection", 0x0068, 0x0338)
        + _pack_v24_comp(tag_coll_id, prog_id, "RxTagCollection", 0x0068, 0x0338)
        + _pack_v24_comp(rtn_main_id, coll_id, "SeqMain", 0x0068, 0x006D)
        + _pack_v24_comp(rtn_st_id, coll_id, "HelperST", 0x0068, 0x006D)
        + _pack_v24_comp(rtn_internal_id, coll_id, "$Internal$", 0x0068, 0x006D)
        + _pack_v24_comp(rtn_deleted_id, coll_id, "DeletedRtn", 0x806D, 0x006D)
        + _pack_v24_comp(prog_tag_id, tag_coll_id, "StepIndex", 0x0068, 0x006B)
        + _pack_v24_comp(dup_tag_id, tag_coll_id, "ExistingTag", 0x0068, 0x006B)
        + _pack_v24_comp(hw_id, ctrl_id, "Local", 0x0069, 0x0069)
    )
    sb_wrapped = b"\xfa\xfa" + struct.pack("<II", 26, 26) + b"\x00\x00\xaa\x96\xaa\x0a" + b"UiU" * 3
    quickinfo = (
        b'<?xml version="1.0" encoding="utf-8"?>'
        b'<LogixQuickInfo><SWVersion String="Studio 5000 v24.01"/></LogixQuickInfo>'
    )
    taginfo = (
        b'<?xml version="1.0" encoding="utf-8"?>'
        b'<Controller Name="SynthV24Ctrl">'
        b'<Tag Name="ExistingTag" DataType="DINT" Scope="SeqProgram"/>'
        b"</Controller>"
    )

    acd_bytes = build_acd_bytes(
        {
            "Comps.Dat": comps,
            "SbRegion.Dat": sb_wrapped,
            "QuickInfo.XML": quickinfo,
            "TagInfo.XML": taginfo,
        },
        build_ver=3500,
        compress=True,
    )
    ir = parse_acd(acd_bytes, source_name="SyntheticV24Wrapped.acd")

    assert ir.controller.name == "SynthV24Ctrl"
    assert ir.controller.software_version == "v24.01"
    assert [t.name for t in ir.tasks] == ["MainTask"]
    assert [p.name for p in ir.programs] == ["SeqProgram"]
    rtn_names = [r.name for r in ir.programs[0].routines]
    assert rtn_names == ["SeqMain", "HelperST"]
    assert all(r.program == "SeqProgram" for r in ir.programs[0].routines)
    tag_pairs = {(t.scope, t.name) for t in ir.tags}
    assert ("SeqProgram", "StepIndex") in tag_pairs
    assert sum(1 for t in ir.tags if t.name == "ExistingTag") == 1
    assert [h.name for h in ir.hardware] == ["Local"]

    oa004 = [d for d in ir.diagnostics if d.code == "OA004"]
    assert len(oa004) >= 2
    assert any(".L5X" in d.message and "aa 96 aa 0a" in d.message for d in oa004)

    html = export_html_dossier(ir)
    assert "SeqMain" in html
    assert "HelperST" in html
    assert "MainTask" in html
    assert "Local" in html
    assert "OA004" in html


# ---------------------------------------------------------------------------
# 16. v24+ wrapped ACD: XRefs.Dat, TagInfo.XML scoping, SFC counts, OA004 card
# ---------------------------------------------------------------------------


def _build_fixed_xrefs_dat(records: list[bytes]) -> bytes:
    """Build a synthetic fixed 46-byte FairCom XRefs.Dat stream."""
    header = bytearray(0x906)
    struct.pack_into("<H", header, 0x2C, 46)
    body = bytearray()
    for rec in records:
        assert len(rec) == 46
        body.extend(rec)
    return bytes(header) + bytes(body)


def test_v24_wrapped_acd_xrefs_program_tag_scope_sfc_and_oa004_callout() -> None:
    from open_ab.analysis.xref import build_xref
    from open_ab.containers.faircom import build_acd_bytes
    from open_ab.exporters.html_dossier import export_html_dossier
    from open_ab.parsers.logix_acd import parse_acd

    ctrl_id = 0x100
    task_id = 0x200
    prog_id = 0x300
    coll_id = 0x310
    rtn_main_id = 0x401
    rtn_sub_id = 0x402
    tag_start_id = 0x501
    tag_builtin_id = 0x502
    step_coll_id = 0x600
    trans_coll_id = 0x601
    act_coll_id = 0x602
    step1_id = 0x610
    step2_id = 0x611
    trans1_id = 0x620
    act1_id = 0x630

    comps = (
        _pack_v24_comp(ctrl_id, 0, "SynthV24SfcCtrl", 0x0068, 0x0067)
        + _pack_v24_comp(task_id, ctrl_id, "MainTask", 0x0070, 0x0070)
        + _pack_v24_comp(prog_id, task_id, "SeqProgram", 0x0068, 0x0068)
        + _pack_v24_comp(coll_id, prog_id, "RxRoutineCollection", 0x0068, 0x0338)
        + _pack_v24_comp(rtn_main_id, coll_id, "SeqMain", 0x0068, 0x006D)
        + _pack_v24_comp(rtn_sub_id, coll_id, "HelperSub", 0x0068, 0x006D)
        + _pack_v24_comp(tag_start_id, prog_id, "StartCmd", 0x0068, 0x006B)
        + _pack_v24_comp(tag_builtin_id, 0, "SFC_STEP", 0x006C, 0x006C)
        + _pack_v24_comp(step_coll_id, prog_id, "RxStepCollection", 0x0068, 0x0318)
        + _pack_v24_comp(trans_coll_id, prog_id, "RxTransitionCollection", 0x0068, 0x0316)
        + _pack_v24_comp(act_coll_id, prog_id, "RxActionCollection", 0x0068, 0x0319)
        + _pack_v24_comp(step1_id, step_coll_id, "Step_000", 0x0068, 0x0318)
        + _pack_v24_comp(step2_id, step_coll_id, "Step_001", 0x0068, 0x0318)
        + _pack_v24_comp(trans1_id, trans_coll_id, "Tran_000", 0x0068, 0x0316)
        + _pack_v24_comp(act1_id, act_coll_id, "Action_000", 0x0068, 0x0319)
    )
    sb_wrapped = b"\xfa\xfa" + struct.pack("<II", 26, 26) + b"\x00\x00\xaa\x96\xaa\x0a" + b"UiU" * 3
    taginfo = (
        b'<?xml version="1.0" encoding="utf-8"?>'
        b'<Controller Name="SynthV24SfcCtrl">'
        b'<Tag Name="GlobalRun" DataType="BOOL"/>'
        b"<Programs>"
        b'<Program Name="SeqProgram">'
        b"<Tags>"
        b'<Tag Name="Step_000" DataType="SFC_STEP"/>'
        b'<Tag Name="Action_000" DataType="SFC_ACTION"/>'
        b'<Tag Name="StartCmd" DataType="BOOL"/>'
        b"</Tags>"
        b"</Program>"
        b"</Programs>"
        b"</Controller>"
    )
    # 46-byte XRefs.Dat records: (prog_id, routine_id) at +24, refs at +38 (+10 from rid) & +42 (+14 from rid)
    xr1 = bytearray(46)
    struct.pack_into("<II", xr1, 24, prog_id, rtn_main_id)
    struct.pack_into("<II", xr1, 24 + 4 + 10, tag_start_id, tag_builtin_id)
    xr2 = bytearray(46)
    struct.pack_into("<II", xr2, 24, prog_id, rtn_main_id)
    struct.pack_into("<II", xr2, 24 + 4 + 10, rtn_sub_id, 0)
    xrefs_dat = _build_fixed_xrefs_dat([bytes(xr1), bytes(xr2)])

    acd_bytes = build_acd_bytes(
        {
            "Comps.Dat": comps,
            "SbRegion.Dat": sb_wrapped,
            "TagInfo.XML": taginfo,
            "XRefs.Dat": xrefs_dat,
        },
        build_ver=3500,
        compress=True,
    )
    ir = parse_acd(acd_bytes, source_name="SyntheticV24XRefs.acd")

    # Program-scoped tags preserve <Program Name="SeqProgram"> scope
    tag_scopes = {t.name: t.scope for t in ir.tags}
    assert tag_scopes["GlobalRun"] == "Controller"
    assert tag_scopes["Step_000"] == "SeqProgram"
    assert tag_scopes["Action_000"] == "SeqProgram"
    assert tag_scopes["StartCmd"] == "SeqProgram"

    # SFC routine identified with chart counts
    seq_main = next(r for r in ir.programs[0].routines if r.name == "SeqMain")
    assert seq_main.language == "SFC"
    assert "2 step(s), 1 transition(s), 1 action(s)" in seq_main.description

    # XRefs.Dat references survive build_xref() and skip built-in SFC_STEP
    xref = build_xref(ir)
    xr_tags = {(e.tag, e.location, e.access) for e in xref if e.source == "XRefs.Dat"}
    assert ("StartCmd", "SeqProgram.SeqMain", "READ") in xr_tags
    assert ("HelperSub", "SeqProgram.SeqMain", "CALL") in xr_tags
    assert all(e.tag != "SFC_STEP" for e in xref if e.source == "XRefs.Dat")

    # HTML dossier renders OA004 protected-body callout instead of generic empty-routine line
    html = export_html_dossier(ir)
    assert "oa004-callout" in html
    assert "Protected Logic Body (OA004)" in html
    assert 'data-i18n="noRoutineBody">' not in html
    assert "2 step(s), 1 transition(s), 1 action(s)" in html
    assert "Cleartext References (XRefs.Dat)" in html
    assert "StartCmd" in html
    assert "HelperSub" in html


# ---------------------------------------------------------------------------
# 17. &<hex8> I/O module prefix resolution & Logix box parameter labels
# ---------------------------------------------------------------------------


def test_acd_amp_hex8_io_module_resolution_and_missing_id_preserved() -> None:
    import xml.etree.ElementTree as ET

    from open_ab.containers.faircom import build_acd_bytes
    from open_ab.ladder.svg_fbd import render_fbd_svg
    from open_ab.ladder.svg_ladder import render_rung_svg
    from open_ab.parsers.logix_acd import parse_acd

    local_id = 0xDA16AD6B
    rtn_id = 0x401
    rung_id = 0x701
    comps = _pack_v15_comp(local_id, 0, "Local", 0x0069) + _pack_v15_comp(
        rtn_id, 0, "MainRoutine", 0x0003
    )
    region_u16 = "MOV(&da16ad6b:2:I.Ch0Data, ScaledPV);".encode("utf-16le")
    region_payload = bytearray(0x33 + len(region_u16))
    region_payload[6:15] = b"REGION NT"
    struct.pack_into("<I", region_payload, 0x2F, len(region_u16))
    region_payload[0x33:] = region_u16
    region_rec = b"\xfa\xfa" + struct.pack("<II", 10 + len(region_payload), 10 + len(region_payload)) + bytes(region_payload)

    sb_region = _pack_v15_rung_nt(
        rung_id, "XIC(&da16ad6b:2:I.Ch0Data)OTE(&da16ad6b:3:O.Data.0)OTE(&deadbeef:1:O.Data.0);"
    ) + region_rec
    regnlink = _build_fixed_regnlink([(rtn_id, rtn_id, rung_id), (rtn_id, rung_id, 0xFFFFFFFF)])

    acd_bytes = build_acd_bytes(
        {"Comps.Dat": comps, "SbRegion.Dat": sb_region, "RegnLink.Dat": regnlink},
        build_ver=3215,
        compress=True,
    )
    ir = parse_acd(acd_bytes, source_name="SyntheticAmpHex.acd")
    rungs = [r for rtn in ir.all_routines() for r in rtn.rungs]
    assert len(rungs) == 1
    assert "Local:2:I.Ch0Data" in rungs[0].neutral_text
    assert "Local:3:O.Data.0" in rungs[0].neutral_text
    assert "&da16ad6b" not in rungs[0].neutral_text
    assert "&deadbeef:1:O.Data.0" in rungs[0].neutral_text

    lad_svg = render_rung_svg(rungs[0].neutral_text, 0)
    ET.fromstring(lad_svg)
    assert "Local:2:I.Ch0Data" in lad_svg

    fbd_rtn = next(rtn for rtn in ir.all_routines() if rtn.language == "FBD")
    fbd_svg = render_fbd_svg(fbd_rtn)
    ET.fromstring(fbd_svg)
    assert "Local:2:I.Ch0Data" in fbd_svg
    assert "&da16ad6b" not in fbd_svg


def test_lad_ton_box_renders_pre_and_acc_parameter_labels_without_overflow() -> None:
    import xml.etree.ElementTree as ET

    from open_ab.ladder.svg_ladder import assert_no_overlaps, layout_rung

    layout = layout_rung("TON(Timer_1[0,0],?,?);", rung_number=0)
    assert_no_overlaps(layout)
    ET.fromstring(layout.svg)
    assert "PRE: ?" in layout.svg
    assert "ACC: ?" in layout.svg


# ---------------------------------------------------------------------------
# 18. FBD Sugiyama barycenter ordering & IRef/ORef Y-alignment (0 crossings)
# ---------------------------------------------------------------------------


def test_fbd_four_channel_barycenter_ordering_zero_wire_crossings() -> None:
    import itertools
    import re
    import xml.etree.ElementTree as ET

    from open_ab.ir.model import RoutineInfo
    from open_ab.ladder.svg_fbd import assert_no_fbd_overlaps, layout_fbd

    # Intentionally scrambled insertion order (reversed targets + mixed outputs)
    elements: list[dict[str, object]] = [
        {"kind": "IREF", "id": "in3", "operand": "Ch3"},
        {"kind": "IREF", "id": "in2", "operand": "Ch2"},
        {"kind": "IREF", "id": "in1", "operand": "Ch1"},
        {"kind": "IREF", "id": "in0", "operand": "Ch0"},
        {"kind": "BLOCK", "id": "pid3", "type": "PIDE", "operand": "Loop_04"},
        {"kind": "BLOCK", "id": "pid2", "type": "PIDE", "operand": "Loop_03"},
        {"kind": "BLOCK", "id": "pid1", "type": "PIDE", "operand": "Loop_02"},
        {"kind": "BLOCK", "id": "pid0", "type": "PIDE", "operand": "Loop_01"},
        {"kind": "BLOCK", "id": "out0", "type": "SRTP", "operand": "Out_01"},
        {"kind": "BLOCK", "id": "out1", "type": "SRTP", "operand": "Out_02"},
        {"kind": "BLOCK", "id": "out2", "type": "SRTP", "operand": "Out_03"},
        {"kind": "BLOCK", "id": "out3", "type": "SRTP", "operand": "Out_04"},
        {"kind": "OREF", "id": "do3", "operand": "DO_3"},
        {"kind": "OREF", "id": "do17", "operand": "DO_17"},
        {"kind": "OREF", "id": "do2", "operand": "DO_2"},
        {"kind": "OREF", "id": "do1", "operand": "DO_1"},
        {"kind": "OREF", "id": "do0", "operand": "DO_0"},
        {"kind": "OREF", "id": "do16", "operand": "DO_16"},
        # Parallel channels
        {"kind": "WIRE", "from_id": "in0", "from_param": "", "to_id": "pid0", "to_param": "PV"},
        {"kind": "WIRE", "from_id": "in1", "from_param": "", "to_id": "pid1", "to_param": "PV"},
        {"kind": "WIRE", "from_id": "in2", "from_param": "", "to_id": "pid2", "to_param": "PV"},
        {"kind": "WIRE", "from_id": "in3", "from_param": "", "to_id": "pid3", "to_param": "PV"},
        {"kind": "WIRE", "from_id": "pid0", "from_param": "CVEU", "to_id": "out0", "to_param": "In"},
        {"kind": "WIRE", "from_id": "pid1", "from_param": "CVEU", "to_id": "out1", "to_param": "In"},
        {"kind": "WIRE", "from_id": "pid2", "from_param": "CVEU", "to_id": "out2", "to_param": "In"},
        {"kind": "WIRE", "from_id": "pid3", "from_param": "CVEU", "to_id": "out3", "to_param": "In"},
        {"kind": "WIRE", "from_id": "out0", "from_param": "HeatOut", "to_id": "do0", "to_param": ""},
        {"kind": "WIRE", "from_id": "out1", "from_param": "HeatOut", "to_id": "do1", "to_param": ""},
        {"kind": "WIRE", "from_id": "out1", "from_param": "CoolOut", "to_id": "do16", "to_param": ""},
        {"kind": "WIRE", "from_id": "out2", "from_param": "CoolOut", "to_id": "do17", "to_param": ""},
        {"kind": "WIRE", "from_id": "out2", "from_param": "HeatOut", "to_id": "do2", "to_param": ""},
        {"kind": "WIRE", "from_id": "out3", "from_param": "HeatOut", "to_id": "do3", "to_param": ""},
    ]

    rtn = RoutineInfo(name="Channels_FBD", language="FBD", fbd_elements=elements)
    layout = layout_fbd(rtn)
    assert_no_fbd_overlaps(layout)
    root = ET.fromstring(layout.svg)

    h_segs: list[tuple[float, float, float]] = []
    v_segs: list[tuple[float, float, float]] = []
    for path_el in root.iter():
        if path_el.tag.split("}", 1)[-1] != "path" or "wire" not in path_el.attrib.get("class", ""):
            continue
        coords = re.findall(r"[ML]\s*(-?[0-9.]+)\s+(-?[0-9.]+)", path_el.attrib.get("d", ""))
        pts = [(float(x), float(y)) for x, y in coords]
        for (x1, y1), (x2, y2) in itertools.pairwise(pts):
            if abs(y1 - y2) < 0.01:
                h_segs.append((min(x1, x2), max(x1, x2), y1))
            elif abs(x1 - x2) < 0.01:
                v_segs.append((x1, min(y1, y2), max(y1, y2)))

    crossings = sum(
        1
        for hx0, hx1, hy in h_segs
        for vx, vy0, vy1 in v_segs
        if hx0 + 1.0 < vx < hx1 - 1.0 and vy0 + 1.0 < hy < vy1 - 1.0
    )
    assert crossings == 0, f"Expected 0 wire crossings after barycenter ordering, got {crossings}"


# ---------------------------------------------------------------------------
# 19. Clean-room .L5X exporter round-trip, XML sanitization & CIP MapDevice
# ---------------------------------------------------------------------------


def _pack_v15_mapdevice_comp(
    obj_id: int,
    parent_id: int,
    name: str,
    vendor_id: int,
    product_type: int,
    product_code: int,
) -> bytes:
    """Build a synthetic v15 cls=0x0069 MapDevice record with CIP Identity at +0xB6."""
    payload = bytearray(0xC8)
    struct.pack_into("<I", payload, 8, obj_id)
    struct.pack_into("<I", payload, 12, parent_id)
    enc = name.encode("utf-16le")[:64]
    payload[0x10 : 0x10 + len(enc)] = enc
    struct.pack_into("<H", payload, 0x64, 0x0069)
    struct.pack_into("<HHH", payload, 0xB6, vendor_id, product_type, product_code)
    tot_len = 10 + len(payload)
    return b"\xfa\xfa" + struct.pack("<II", tot_len, tot_len) + bytes(payload)


def test_acd_to_l5x_roundtrip_preserves_controller_tags_rungs_and_fbd() -> None:
    import xml.etree.ElementTree as ET

    from open_ab.containers.faircom import build_acd_bytes
    from open_ab.exporters.l5x_export import export_l5x
    from open_ab.parsers.logix_acd import parse_acd
    from open_ab.parsers.logix_l5x import parse_l5x

    prog_id = 0x300
    coll_id = 0x310
    rtn_id = 0x401
    rung_id = 0x701
    hw_plc_id = 0x801
    hw_io_id = 0x802

    comps = (
        _pack_v15_comp(prog_id, 0, "MainProgram", 0x0002)
        + _pack_v15_comp(coll_id, prog_id, "RxRoutineCollection", 0x0009)
        + _pack_v15_comp(rtn_id, coll_id, "MainRoutine", 0x0003)
        + _pack_v15_mapdevice_comp(hw_plc_id, 0, "Local", 1, 14, 107)
        + _pack_v15_mapdevice_comp(hw_io_id, 0, "RemoteIO_1", 1, 7, 11)
    )
    region_u16 = (
        "MOV(SensorPV, __l0000aaaa);XIC(PIDE_01.EnableIn)PIDE(PIDE_01);"
        "MOV(__l0000aaaa, PIDE_01.PV);"
    ).encode("utf-16le")
    region_payload = bytearray(0x33 + len(region_u16))
    region_payload[6:15] = b"REGION NT"
    struct.pack_into("<I", region_payload, 0x2F, len(region_u16))
    region_payload[0x33:] = region_u16
    region_rec = (
        b"\xfa\xfa"
        + struct.pack("<II", 10 + len(region_payload), 10 + len(region_payload))
        + bytes(region_payload)
    )

    sb_region = _pack_v15_rung_nt(rung_id, "XIC(StartPB)OTE(MotorRun);") + region_rec
    regnlink = _build_fixed_regnlink([(rtn_id, rtn_id, rung_id), (rtn_id, rung_id, 0xFFFFFFFF)])
    taginfo = (
        b'<?xml version="1.0" encoding="utf-8"?>'
        b'<Controller Name="SynthL5XRoundTrip">'
        b'<Tag Name="StartPB" DataType="BOOL"/>'
        b'<Tag Name="MotorRun" DataType="BOOL"/>'
        b'<Programs><Program Name="MainProgram"><Tags>'
        b'<Tag Name="LocalStep" DataType="DINT"/>'
        b"</Tags></Program></Programs>"
        b"</Controller>"
    )
    quickinfo = (
        b'<?xml version="1.0" encoding="utf-8"?>'
        b'<LogixQuickInfo><SWVersion String="RSLogix 5000 v19.01"/></LogixQuickInfo>'
    )

    acd_bytes = build_acd_bytes(
        {
            "Comps.Dat": comps,
            "SbRegion.Dat": sb_region,
            "RegnLink.Dat": regnlink,
            "TagInfo.XML": taginfo,
            "QuickInfo.XML": quickinfo,
        },
        build_ver=3219,
        compress=True,
    )
    ir = parse_acd(acd_bytes, source_name="SynthRoundTrip.acd")

    # CIP Identity enrichment on cls=0x0069 MapDevice records
    hw_map = {h.name: h for h in ir.hardware}
    assert "Programmable Logic Controller" in hw_map["Local"].details
    assert hw_map["Local"].category == "CPU"
    assert "General Purpose Discrete I/O" in hw_map["RemoteIO_1"].details
    assert hw_map["RemoteIO_1"].category == "I/O"

    # Export to L5X, verify strict XML, then re-parse with parse_l5x
    l5x_xml = export_l5x(ir)
    ET.fromstring(l5x_xml)
    ir2 = parse_l5x(l5x_xml.encode("utf-8"), source_name="roundtrip.L5X")

    assert ir2.controller.name == "SynthL5XRoundTrip"
    tag_map = {(t.scope, t.name) for t in ir2.tags}
    assert ("Controller", "StartPB") in tag_map
    assert ("Controller", "MotorRun") in tag_map
    assert ("MainProgram", "LocalStep") in tag_map

    rll_rungs = [r for rtn in ir2.all_routines() for r in rtn.rungs]
    assert len(rll_rungs) == 1
    assert rll_rungs[0].neutral_text == "XIC(StartPB)OTE(MotorRun);"

    fbd_rtn = next(rtn for rtn in ir2.all_routines() if rtn.language == "FBD")
    assert any(el.get("kind") == "BLOCK" and el.get("type") == "PIDE" for el in fbd_rtn.fbd_elements)


def test_l5x_export_strips_illegal_xml_control_chars() -> None:
    import xml.etree.ElementTree as ET

    from open_ab.exporters.l5x_export import export_l5x
    from open_ab.ir.model import (
        ControllerInfo,
        ProgramInfo,
        ProjectIR,
        RoutineInfo,
        RungInfo,
        TagInfo,
    )

    ir = ProjectIR(
        source_name="ctrl_chars.acd",
        format_id="acd",
        controller=ControllerInfo(
            name="CtrlSafe",
            description="Bad\x00\x07\x0b\x1f desc ]]> end",
        ),
        tags=[TagInfo(name="T1", data_type="BOOL", description="Tag\x01\x08note")],
        programs=[
            ProgramInfo(
                name="MainProgram",
                routines=[
                    RoutineInfo(
                        name="MainRoutine",
                        language="RLL",
                        program="MainProgram",
                        rungs=[
                            RungInfo(
                                number=0,
                                neutral_text="XIC(T1)OTE(T1);",
                                comment="Cmt\x02\x0c text ]]> here",
                            )
                        ],
                    )
                ],
            )
        ],
    )
    xml_out = export_l5x(ir)
    root = ET.fromstring(xml_out)
    assert root.tag == "RSLogix5000Content"
