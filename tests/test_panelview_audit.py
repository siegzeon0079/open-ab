"""Clean-room tests for PanelView Plus/PB32 caption mapping, .mer/.ggfx detection, and HMI tables."""

from __future__ import annotations

import struct
import xml.etree.ElementTree as ET

from open_ab.containers.ole2 import write_ole2_bytes
from open_ab.exporters.html_dossier import export_html_dossier
from open_ab.ir.model import ControllerInfo, HmiScreenInfo, HmiWidgetInfo, ProjectIR
from open_ab.ladder.svg_hmi import render_hmi_svg
from open_ab.parsers.detector import detect_format
from open_ab.parsers.hmi_pvplus import build_ls00000409_bytes, parse_pvplus_gfx


def _build_gfx_without_oabw_trailer() -> bytes:
    contents = bytearray()
    for left, top, right, bottom in ((20, 30, 180, 70), (220, 30, 380, 70)):
        contents.extend(struct.pack("<6f", 1.0, 0.0, 0.0, 1.0, 0.0, 0.0))
        contents.extend(b"\x01\x00\x00\x00\x01\x00\x00\x00")
        contents.extend(struct.pack("<4H", left, top, right, bottom))
        contents.extend(b"\x00" * 16)
    # Append footer dimensions at EOF - 66 (*KI)
    contents.extend(struct.pack("<III", 640, 480, 0x00ECEEF2))
    contents.extend(b"*KI" + b"\x00" * 51)
    ls = build_ls00000409_bytes({101: "Start Cycle", 102: "Stop Cycle"})
    return write_ole2_bytes({"Contents": bytes(contents), "ls00000409": ls})


def test_pvplus_gfx_maps_unmatched_ls00000409_captions_and_renders_table() -> None:
    raw_gfx = _build_gfx_without_oabw_trailer()
    screen = parse_pvplus_gfx(raw_gfx, screen_name="Main.gfx")
    assert len(screen.widgets) == 2
    assert screen.widgets[0].caption == "Start Cycle"
    assert screen.widgets[1].caption == "Stop Cycle"

    svg = render_hmi_svg(screen)
    ET.fromstring(svg)
    assert "Start Cycle" in svg
    assert "Stop Cycle" in svg

    ir = ProjectIR(
        source_name="Main.gfx",
        format_id="gfx",
        controller=ControllerInfo(name="Main", family="PanelView Plus", target_type="HMI"),
        hmi_screens=[screen],
    )
    doc = export_html_dossier(ir)
    assert 'data-i18n="subHmiWidgets"' in doc
    assert "Widgets y Enlaces de Tags" in doc
    assert "Start Cycle" in doc
    assert 'class="oa004-callout"' not in doc


def test_mer_and_ggfx_format_detection() -> None:
    from pathlib import Path

    raw_gfx = _build_gfx_without_oabw_trailer()
    assert detect_format(Path("GlobalObj.ggfx"), raw_gfx) == "gfx"
    apa_ole = write_ole2_bytes({"Main.gfx": raw_gfx})
    assert detect_format(Path("Runtime.mer"), apa_ole) == "apa"


def test_hmi_svg_auto_grids_unpositioned_widgets() -> None:
    screen = HmiScreenInfo(
        name="UnposScreen",
        hmi_family="PanelBuilder32",
        width=0,
        height=0,
        widgets=[
            HmiWidgetInfo(name="BtnA", widget_type="Button", caption="Run", tag_refs=["B3:0/0"]),
            HmiWidgetInfo(name="BtnB", widget_type="Indicator", caption="Fault", tag_refs=["B3:0/1"]),
        ],
    )
    svg = render_hmi_svg(screen)
    root = ET.fromstring(svg)
    assert int(root.attrib["width"]) >= 800
    assert int(root.attrib["height"]) >= 480
    assert "Run" in svg
    assert "Fault" in svg
