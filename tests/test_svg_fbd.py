"""Tests for open_ab.ladder.svg_fbd ISA-101.01 FBD SVG renderer."""

from __future__ import annotations

import xml.etree.ElementTree as ET

import pytest

from open_ab.ir.model import RoutineInfo
from open_ab.ladder import (
    FbdBoxRect,
    FbdLayout,
    assert_no_fbd_overlaps,
    check_fbd_geometry,
    layout_fbd,
    render_fbd_svg,
)


def _strip_ns(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


class TestSvgFbdRenderer:
    def test_l5x_style_fbd_contract(self) -> None:
        routine = RoutineInfo(
            name="TempLoop_FBD",
            language="FBD",
            program="MainProgram",
            description="PID & Scaling Loop",
            fbd_elements=[
                {"kind": "SHEET", "number": "1"},
                {"kind": "IREF", "id": "1", "operand": "Tank_Temp_PV", "x": 40, "y": 40},
                {"kind": "IREF", "id": "2", "operand": "Tank_Temp_SP", "x": 40, "y": 100},
                {
                    "kind": "BLOCK",
                    "id": "3",
                    "type": "PIDE",
                    "operand": "PID_TankTemp",
                    "x": 220,
                    "y": 50,
                },
                {
                    "kind": "BLOCK",
                    "id": "4",
                    "type": "SRTP",
                    "operand": "SRTP_Heater",
                    "x": 420,
                    "y": 50,
                },
                {"kind": "OREF", "id": "5", "operand": "Heater_SSR_Cmd", "x": 620, "y": 60},
                {
                    "kind": "WIRE",
                    "from_id": "1",
                    "from_param": "",
                    "to_id": "3",
                    "to_param": "PV",
                },
                {
                    "kind": "WIRE",
                    "from_id": "2",
                    "from_param": "",
                    "to_id": "3",
                    "to_param": "SPProg",
                },
                {
                    "kind": "WIRE",
                    "from_id": "3",
                    "from_param": "CVEUM",
                    "to_id": "4",
                    "to_param": "In",
                },
                {
                    "kind": "WIRE",
                    "from_id": "4",
                    "from_param": "Out",
                    "to_id": "5",
                    "to_param": "",
                },
            ],
        )

        layout = layout_fbd(routine)
        assert_no_fbd_overlaps(layout)
        assert layout.width >= 720
        assert layout.height > 44

        root = ET.fromstring(layout.svg)
        assert _strip_ns(root.tag) == "svg"
        assert root.attrib["width"].isdigit()
        assert root.attrib["height"].isdigit()
        assert "viewBox" in root.attrib
        assert root.attrib["class"] == "logic-svg fbd-svg"

        # 44px <g class="svg-hdr"> banner with solid #2563EB FBD pill
        hdr_groups = [el for el in root.iter() if el.attrib.get("class") == "svg-hdr"]
        assert len(hdr_groups) == 1
        assert "TempLoop_FBD" in layout.svg
        assert 'fill="#2563EB"' in layout.svg
        assert ">FBD<" in layout.svg

        # Canonical --svg-* CSS custom properties with Light hex fallbacks
        for token in (
            "--svg-bg",
            "--svg-box",
            "--svg-box-hdr",
            "--svg-box-stroke",
            "--svg-wire",
            "--svg-var-lbl",
            "--svg-pin-lbl",
            "--svg-inst-lbl",
        ):
            assert token in layout.svg

        # Sharp rx="0" boxes, instance names, pin labels, orthogonal Manhattan wires
        assert 'rx="0"' in layout.svg
        assert ">PIDE<" in layout.svg
        assert ">PID_TankTemp<" in layout.svg
        assert ">SRTP<" in layout.svg
        assert ">SPProg<" in layout.svg
        assert ">CVEUM<" in layout.svg
        assert ">Tank_Temp_PV<" in layout.svg
        assert ">Heater_SSR_Cmd<" in layout.svg
        paths = [el for el in root.iter() if _strip_ns(el.tag) == "path"]
        assert len(paths) == 4

    def test_l5k_style_fbd_elements(self) -> None:
        routine = RoutineInfo(
            name="ScaleCalc_L5K",
            language="FBD",
            fbd_elements=[
                {"kind": "SHEET", "Number": "1"},
                {"kind": "IREF", "ID": "10", "Operand": "Raw_Input", "X": "20", "Y": "20"},
                {"kind": "IREF", "ID": "11", "Operand": "Offset_Val", "X": "20", "Y": "80"},
                {"kind": "ADD_BLOCK", "ID": "12", "Operand": "Add_01", "X": "180", "Y": "40"},
                {"kind": "SCL_BLOCK", "ID": "13", "Operand": "Scale_01", "X": "360", "Y": "40"},
                {"kind": "OREF", "ID": "14", "Operand": "Scaled_Out", "X": "540", "Y": "40"},
                {"kind": "WIRE", "FromID": "10", "ToID": "12", "ToParam": "SourceA"},
                {"kind": "WIRE", "FromID": "11", "ToID": "12", "ToParam": "SourceB"},
                {"kind": "WIRE", "FromID": "12", "FromParam": "Dest", "ToID": "13", "ToParam": "In"},
                {"kind": "WIRE", "FromID": "13", "FromParam": "Out", "ToID": "14"},
            ],
        )
        svg = render_fbd_svg(routine)
        ET.fromstring(svg)
        assert ">ADD<" in svg
        assert ">SCL<" in svg
        assert ">SourceA<" in svg
        assert ">Scaled_Out<" in svg
        assert_no_fbd_overlaps(layout_fbd(routine))

    def test_acd_style_fbd_elements(self) -> None:
        routine = RoutineInfo(
            name="FBD_Routine",
            language="FBD",
            fbd_elements=[
                {"kind": "IREF", "record_type": "0x0007", "offset": 10, "text": "Flow_PV"},
                {"kind": "SHEET_BLOCK", "record_type": "0x007f", "offset": 40, "text": "SCL_Flow"},
                {"kind": "REGION_NT", "record_type": "0x0000", "offset": 80, "text": "Region_1"},
            ],
        )
        layout = layout_fbd(routine)
        ET.fromstring(layout.svg)
        assert_no_fbd_overlaps(layout)
        assert ">Flow_PV<" in layout.svg
        assert ">SCL_Flow<" in layout.svg

    def test_empty_fbd_routine(self) -> None:
        routine = RoutineInfo(name="Empty_FBD", language="FBD", fbd_elements=[])
        layout = layout_fbd(routine)
        ET.fromstring(layout.svg)
        assert_no_fbd_overlaps(layout)
        assert "No FBD elements" in layout.svg

    def test_check_fbd_geometry_detects_overlaps_and_bounds(self) -> None:
        bad = FbdLayout(
            width=720,
            height=120,
            boxes=[
                FbdBoxRect(50, 60, 120, 40, "ADD", "block"),
                FbdBoxRect(100, 60, 120, 40, "SCL", "block"),
                FbdBoxRect(700, 60, 60, 30, "Out", "oref"),
            ],
            text_boxes=[
                FbdBoxRect(50, 48, 80, 12, "InstA", "instance"),
                FbdBoxRect(80, 48, 80, 12, "InstB", "instance"),
            ],
            svg="<svg/>",
        )
        issues = check_fbd_geometry(bad)
        assert any("Overlapping FBD boxes" in m for m in issues)
        assert any("FBD box out of bounds" in m for m in issues)
        assert any("Overlapping FBD text boxes" in m for m in issues)
        with pytest.raises(AssertionError):
            assert_no_fbd_overlaps(bad)
