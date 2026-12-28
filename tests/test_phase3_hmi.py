"""Phase 3 tests: PVPlus .apa/.gfx, Optix 4-hop + P&ID, PB32 .PBA/.PVA/.cha, Crimson 3, svg_hmi, PLCopen XML."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

from open_ab.containers.lzf import compress_lzf
from open_ab.containers.lzss_ftview import compress_ftview_lzss, decompress_ftview_lzss_chunked
from open_ab.exporters.plcopen_xml import export_plcopen_xml
from open_ab.ir.model import HmiScreenInfo, HmiWidgetInfo
from open_ab.ladder.svg_hmi import assert_no_hmi_overlaps, layout_hmi_screen, render_hmi_svg
from open_ab.parsers.detector import detect_format, parse_file
from open_ab.parsers.hmi_crimson3 import parse_crimson3_cd3
from open_ab.parsers.hmi_optix import parse_optix_bundle
from open_ab.parsers.hmi_pb32 import (
    build_pb32_pba_bytes,
    build_pb32_pva_bytes,
    parse_pb32_pba,
    parse_pb32_pva,
    parse_pv800_cha,
)
from open_ab.parsers.hmi_pvplus import (
    build_gfx_bytes,
    build_ls00000409_bytes,
    build_pvplus_apa_bytes,
    parse_ls00000409,
    parse_pvplus_apa,
    parse_pvplus_gfx,
)


def test_ftview_lzss_chunked_roundtrip() -> None:
    part1 = b"AlphaBetaGamma" * 20
    part2 = b"DeltaEpsilonZeta" * 20
    blob = compress_ftview_lzss(part1) + compress_ftview_lzss(part2)
    assert decompress_ftview_lzss_chunked(blob) == part1 + part2


def test_pvplus_ls00000409_and_gfx_ni_ki_roundtrip(tmp_path: Path) -> None:
    captions = {1: "Start Cycle", 2: "Stop Cycle", 3: "Line Fault"}
    ls_raw = build_ls00000409_bytes(captions)
    assert parse_ls00000409(ls_raw) == captions

    gfx_ni = build_gfx_bytes(
        "Main",
        1024,
        768,
        [
            {"name": "BtnStart", "widget_type": "Button", "x": 40, "y": 50, "width": 160, "height": 50, "sid": 1, "tag_expr": "{[PLC1]Start_PB}"},
            {"name": "BtnStop", "widget_type": "Button", "x": 240, "y": 50, "width": 160, "height": 50, "sid": 2, "tag_expr": "{::[PLC1]Program:Main.Stop_PB}"},
        ],
        newer_ni=True,
        replace_mode=True,
        update_rate_ms=250,
        display_number=5,
        compress_lzss=True,
    )
    scr_ni = parse_pvplus_gfx(gfx_ni, screen_name="Main.gfx", captions=captions)
    assert (scr_ni.width, scr_ni.height) == (1024, 768)
    assert scr_ni.display_mode == "Replace"
    assert scr_ni.update_rate_ms == 250
    assert scr_ni.display_number == 5
    assert scr_ni.widgets[0].caption == "Start Cycle"
    assert scr_ni.widgets[0].tag_refs == ["Start_PB"]
    assert scr_ni.widgets[1].tag_refs == ["Stop_PB"]

    gfx_ki = build_gfx_bytes(
        "Popup",
        640,
        480,
        [{"name": "AlmBox", "widget_type": "AlarmBanner", "x": 20, "y": 20, "width": 300, "height": 44, "sid": 3, "tag_expr": "{[PLC1]Fault_Active}"}],
        newer_ni=False,
        replace_mode=False,
        update_rate_ms=500,
        display_number=12,
        compress_lzss=False,
    )
    scr_ki = parse_pvplus_gfx(gfx_ki, screen_name="Popup.gfx", captions=captions)
    assert (scr_ki.width, scr_ki.height) == (640, 480)
    assert scr_ki.display_mode == "On-Top"
    assert scr_ki.update_rate_ms == 500
    assert scr_ki.display_number == 12
    assert scr_ki.widgets[0].caption == "Line Fault"

    apa = build_pvplus_apa_bytes(
        {"Gfx/Main.gfx": gfx_ni, "Gfx/Popup.gfx": gfx_ki},
        captions,
        hmi_tags=[("Start_PB", "BOOL", "B3:0/0", "Start button")],
    )
    screens, tags, hw = parse_pvplus_apa(apa, source_name="TestCell.apa")
    assert len(screens) == 2
    assert tags and tags[0].name == "Start_PB"
    assert hw and hw[0].category == "HMI"

    apa_path = tmp_path / "TestCell.apa"
    apa_path.write_bytes(apa)
    assert detect_format(apa_path, apa) == "apa"
    ir = parse_file(apa_path)
    assert len(ir.hmi_screens) == 2


def test_optix_4hop_and_pid_layers() -> None:
    files = {
        "Sample.optix": b"Project:\n Name: DemoOptix\n",
        "Nodes/CommDrivers/RAEtherNetIPDriver1/CellStation/Tags.yaml": (
            b"Name: Tags\nType: FolderType\nChildren:\n"
            b"- Name: RAEtherNetIPDriver1\n  Type: RAEtherNetIPDriver\n  Children:\n"
            b"  - Name: CellStation\n    Type: RAEtherNetIPStation\n    Route: 10.0.0.50\n    Children:\n"
            b"    - Name: PumpRun\n      Type: RAEtherNetIPTag\n      SymbolName: Main_Pump_Run\n"
        ),
        "Nodes/UI/Screens/Overview.yaml": (
            b"Name: Screens\nType: FolderType\nChildren:\n"
            b"- Name: Overview\n  Type: Screen\n  Width: 800\n  Height: 480\n  Children:\n"
            b"  - Name: PumpBtn\n    Type: Button\n    Left: 40\n    Top: 320\n    Width: 160\n    Height: 44\n"
            b"    Caption: Pump Run\n    DynamicLink: /CommDrivers/RAEtherNetIPDriver1/CellStation/PumpRun\n"
        ),
        "Media/Overview.svg": (
            b'<svg xmlns="http://www.w3.org/2000/svg" width="800" height="480">'
            b'<g id="Layer_01_Piping"><polyline id="P1" points="40,120 400,120"/></g>'
            b'<g id="Layer_02_Vessels"><rect id="T1" x="400" y="60" width="120" height="120" data-label="Tank 1"/></g>'
            b'<g id="Layer_03_Instruments"><polygon id="V1" points="160,104 200,136 200,104 160,136"/></g>'
            b'<g id="Layer_04_Annotations"><text id="Lbl1" x="40" y="96">FEED LINE</text></g>'
            b"</svg>"
        ),
    }
    screens, hw, meta = parse_optix_bundle(files, source_name="Sample.optix")
    assert len(screens) == 1
    assert "Main_Pump_Run" in screens[0].tag_refs
    assert meta["optix_bindings"][0]["ip"] == "10.0.0.50"
    assert meta["optix_bindings"][0]["driver"] == "RAEtherNetIPDriver1"
    assert any(node.rack_slot_addr == "10.0.0.50" for node in hw)
    layout = layout_hmi_screen(screens[0])
    ET.fromstring(layout.svg)
    assert_no_hmi_overlaps(layout)


def test_pb32_pba_pva_and_pv800_cha_guard(tmp_path: Path) -> None:
    pba = build_pb32_pba_bytes(
        app_name="PressHMI",
        catalog="2711-T10C20",
        tags=[("BatchCnt", "C5:0", "INT", "Batch count"), ("Setpoint", "N7:0", "INT", "Target")],
        messages={"1": "Batch Counter", "2": "Target Value"},
        screens=[("1", "Main", 640, 480)],
        objects=[
            {"screen_id": "1", "name": "NumBatch", "type": "NumericDisplay", "x": 40, "y": 40, "w": 180, "h": 48, "msg_id": "1", "tag_name": "BatchCnt"},
            {"screen_id": "1", "name": "NumSP", "type": "NumericInput", "x": 260, "y": 40, "w": 180, "h": 48, "msg_id": "2", "tag_name": "Setpoint"},
        ],
    )
    pba_path = tmp_path / "PressHMI.PBA"
    pba_path.write_bytes(pba)
    assert detect_format(pba_path, pba) == "pba"
    ir = parse_pb32_pba(pba, source_name="PressHMI.PBA")
    assert ir.hmi_screens and ir.hmi_screens[0].widgets[0].caption == "Batch Counter"
    assert set(ir.hmi_screens[0].tag_refs) == {"C5:0", "N7:0"}

    pva = build_pb32_pva_bytes("2711-B6C2", 320, 240, ["Motor Fault B3:0/1", "High Temp N7:5"])
    pva_ir = parse_pb32_pva(pva, source_name="PressHMI.PVA")
    assert {"B3:0/1", "N7:5"}.issubset(set(pva_ir.hmi_screens[0].tag_refs))

    cha = b"PV800_HDR_2711R-T7T".ljust(80, b"\x00") + b"\xfe\xff\x81\x99" * 64
    scr, diag = parse_pv800_cha(cha, source_name="Panel.cha")
    assert diag.code == "OA004"
    assert "2711R-T7T" in scr.details


def test_crimson3_multipage_lzf() -> None:
    xml = (
        '<Crimson3Project name="MixerHMI" model="G310C">'
        '<Tags><Tag name="TempSP" source="N7:10" type="INT"/></Tags>'
        '<Pages>'
        '<Page name="Overview" width="800" height="480">'
        '<Widget name="TempBox" type="NumericDisplay" x="40" y="60" w="180" h="48" caption="Temp SP" tag="TempSP"/>'
        '</Page>'
        '<Page name="Alarms" width="800" height="480">'
        '<Widget name="AlmLbl" type="Indicator" x="40" y="60" w="200" h="44" caption="Overtemp" tag="B3:0/2"/>'
        '</Page>'
        '</Pages></Crimson3Project>'
    )
    prefix = b"CD3_SYNTH_HEADER_V300\x00"
    assert len(prefix) == 22
    blob = prefix + compress_lzf(xml.encode("utf-8"))
    screens, tags, meta = parse_crimson3_cd3(blob, source_name="Mixer.cd3")
    assert meta["model"] == "G310C"
    assert len(screens) == 2
    assert screens[0].tag_refs == ["N7:10"]
    assert tags[0].address == "N7:10"


def test_svg_hmi_shapes_frame_suppression_and_plcopen(tmp_path: Path) -> None:
    screen = HmiScreenInfo(
        name="TestScreen",
        hmi_family="PanelView Plus",
        width=640,
        height=400,
        widgets=[
            HmiWidgetInfo(name="Rectangle0", widget_type="Rectangle", x=20, y=20, width=400, height=200),
            HmiWidgetInfo(name="Valve1", widget_type="Triangle", x=40, y=60, width=40, height=32),
            HmiWidgetInfo(name="Lamp1", widget_type="Circle", x=120, y=60, width=36, height=36, caption="OK"),
            HmiWidgetInfo(name="StartBtn", widget_type="Button", x=200, y=60, width=160, height=44, caption="Start Line"),
        ],
    )
    layout = layout_hmi_screen(screen)
    assert_no_hmi_overlaps(layout)
    svg = render_hmi_svg(screen)
    root = ET.fromstring(svg)
    assert root.attrib["width"] and root.attrib["height"] and root.attrib["viewBox"]
    assert "<polygon" in svg
    assert "<ellipse" in svg
    # Uncaptioned Rectangle0 label must be suppressed from visible text
    assert ">Rectangle0<" not in svg
    # Triangle tooltip retains name, no truncated text stamped
    assert "Valve1 (Triangle)" in svg

    # Verify PLCopen XML is valid TC6 v2.01 on Demo 1
    from open_ab.demos.generator import generate_demo_1

    demo1_path = generate_demo_1(tmp_path / "open_ab_test_plcopen")
    ir = parse_file(demo1_path)
    xml_text = export_plcopen_xml(ir)
    xml_root = ET.fromstring(xml_text)
    assert xml_root.tag.endswith("project")
    assert "http://www.plcopen.org/xml/tc6_0201" in xml_text


def test_pb32_pva_hwcfg_and_cp850_string_pool() -> None:
    import struct

    def _pool_record(string_id: int, text: str) -> bytes:
        raw = text.encode("cp850")
        rec_len = len(raw) + 6
        return struct.pack("<HHBB", rec_len, string_id, 0x01, len(raw)) + raw

    hwcfg = b"HWCFG TS SS5.5 P0.232 P1.232\x00"
    padding = b"\x00\x00\xff\x01\x02\x03"
    pool_items = [
        (10, "AlarmWord1 Motor Fault B3:0/1"),
        (11, "Overtemp Shutdown"),
        (12, "Main Screen"),
        (13, "Batch Setpoint N7:12"),
        (14, "Start Cycle"),
        (15, "Line Status"),
    ]
    pool_blob = b"".join(_pool_record(sid, txt) for sid, txt in pool_items)
    tail = b"\xaa\x96\x77\xee\x55\x12\x99\x00" * 4
    raw_pva = struct.pack("<II", 0x50564131, len(pool_items)) + hwcfg + padding + pool_blob + tail

    ir = parse_pb32_pva(raw_pva, source_name="LinePanel.PVA")
    assert ir.metadata["hwcfg"] == "HWCFG TS SS5.5 P0.232 P1.232"
    assert "HWCFG TS SS5.5 P0.232 P1.232" in ir.hardware[0].details
    assert ir.metadata["string_pool_count"] == len(pool_items)

    screen = ir.hmi_screens[0]
    assert "HWCFG TS SS5.5 P0.232 P1.232" in screen.details
    assert {"B3:0/1", "N7:12"}.issubset(set(screen.tag_refs))

    by_caption = {w.caption: w for w in screen.widgets}
    assert set(by_caption) == {txt for _, txt in pool_items}
    assert by_caption["AlarmWord1 Motor Fault B3:0/1"].widget_type == "AlarmText"
    assert by_caption["Overtemp Shutdown"].widget_type == "AlarmText"
    assert by_caption["Main Screen"].widget_type == "Text"
    assert by_caption["Start Cycle"].widget_type == "Text"

    oa004 = [d for d in ir.diagnostics if d.code == "OA004"]
    assert len(oa004) == 1
    assert oa004[0].severity == "INFO"
    assert ".PBA" in oa004[0].message
