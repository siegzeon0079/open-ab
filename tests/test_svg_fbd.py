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

    def test_target_pin_aware_upstream_ordering_zero_crossings(self) -> None:
        import re

        from open_ab.ladder.lang_convert import rung_to_fbd_routine

        # Intentionally pick labels where the direct In1 input sorts alphabetically
        # AFTER the inverted In2 input so pin-aware barycenter propagation is proven.
        fbd_rtn = rung_to_fbd_routine("XIC(Z_Start)XIO(A_High)OTE(Out_Cmd)", rung_number=0)
        layout = layout_fbd(fbd_rtn)
        ET.fromstring(layout.svg)
        assert_no_fbd_overlaps(layout)

        by_label = {b.label: b for b in layout.boxes}
        assert by_label["Z_Start"].y < by_label["A_High"].y

        segs: list[tuple[tuple[float, float], tuple[float, float]]] = []
        for d in re.findall(r'<path class="wire[^"]*" d="([^"]+)"', layout.svg):
            pts = [
                (float(x), float(y))
                for x, y in re.findall(r"[ML]\s*([-\d.]+)\s+([-\d.]+)", d)
            ]
            for i in range(len(pts) - 1):
                segs.append((pts[i], pts[i + 1]))

        eps = 0.5
        wire_crossings = 0
        for i, ((ax1, ay1), (ax2, ay2)) in enumerate(segs):
            a_h = abs(ay1 - ay2) < eps
            a_v = abs(ax1 - ax2) < eps
            for (bx1, by1), (bx2, by2) in segs[i + 1 :]:
                b_h = abs(by1 - by2) < eps
                b_v = abs(bx1 - bx2) < eps
                if a_h and b_v:
                    if (
                        min(ax1, ax2) + eps < bx1 < max(ax1, ax2) - eps
                        and min(by1, by2) + eps < ay1 < max(by1, by2) - eps
                    ):
                        wire_crossings += 1
                elif (
                    a_v
                    and b_h
                    and min(bx1, bx2) + eps < ax1 < max(bx1, bx2) - eps
                    and min(ay1, ay2) + eps < by1 < max(ay1, ay2) - eps
                ):
                    wire_crossings += 1

        assert wire_crossings == 0

        box_crossings = 0
        for (x1, y1), (x2, y2) in segs:
            if abs(y1 - y2) < eps:
                lo, hi = min(x1, x2), max(x1, x2)
                for b in layout.boxes:
                    if (
                        b.y + eps < y1 < b.y + b.height - eps
                        and lo < b.x + b.width - eps
                        and hi > b.x + eps
                        and not (abs(hi - b.x) <= eps or abs(lo - (b.x + b.width)) <= eps)
                    ):
                        box_crossings += 1
            elif abs(x1 - x2) < eps:
                lo, hi = min(y1, y2), max(y1, y2)
                for b in layout.boxes:
                    if b.x + eps < x1 < b.x + b.width - eps and lo < b.y + b.height - eps and hi > b.y + eps:
                        box_crossings += 1

        assert box_crossings == 0

    def test_acd_fbd_conditional_blocks_and_scaffolding_suppression(self) -> None:
        import re

        from open_ab.parsers.logix_acd import _parse_fbd_region_nt_records

        region_texts = [
            "RECON(519,0,2589,16#2A);",
            "OTL(SCL_01.EnableIn)MOV(Raw_PV,SCL_01.In)XIC(SCL_01.EnableIn)SCL(SCL_01);",
            # Double-guard conditional (v_false=1, v_true=0) -> LEQ(src, 0) -> Flag_LEQ
            "NEQ(SCL_01.Out,0) GRT(SCL_01.Out,0) IRD() JMP(@00000001@);",
            "MOV(1,Flag_LEQ);",
            "JMP(@00000002@);",
            "LBL(@00000001@) NOP();",
            "MOV(0,Flag_LEQ);",
            "LBL(@00000002@) NOP( );",
            # Inverted polarity double-guard (v_false=0, v_true=1) -> GRT(src, 0) -> Flag_GRT
            "NEQ(Raw_PV,0) GRT(Raw_PV,0) IRD() JMP(@00000003@);",
            "MOV(0,Flag_GRT);",
            "JMP(@00000004@);",
            "LBL(@00000003@) NOP();",
            "MOV(1,Flag_GRT);",
            "LBL(@00000004@) NOP( );",
            # Single-comparison inverted guard (LES with v_false=1, v_true=0) -> GEQ
            "LES(Temp_PV,50) IRD() JMP(@00000005@);",
            "MOV(1,Flag_GEQ);",
            "JMP(@00000006@);",
            "LBL(@00000005@) NOP();",
            "MOV(0,Flag_GEQ);",
            "LBL(@00000006@) NOP();",
            # Standalone compiler scaffolding that must be suppressed
            "JMP(@00000007@);",
            "LBL(@00000007@) NOP( );",
            "RECON(280,0,550,16#04B);",
        ]

        elements = _parse_fbd_region_nt_records(region_texts)
        assert not any(e.get("kind") == "REGION_NT" for e in elements)

        blocks = [e for e in elements if e.get("kind") == "BLOCK"]
        block_types = [b["type"] for b in blocks]
        assert "SCL" in block_types
        assert "LEQ" in block_types
        assert "GRT" in block_types
        assert "GEQ" in block_types

        # No spurious literal "1" IREF created from consumed MOV(1, ...) branches
        iref_ops = {e["operand"] for e in elements if e.get("kind") == "IREF"}
        assert "1" not in iref_ops
        assert {"Raw_PV", "0", "Temp_PV", "50"} <= iref_ops

        # Verify LEQ/GRT/GEQ output wires target the expected ORefs
        id_to_op = {
            e["id"]: e.get("operand", e.get("type", ""))
            for e in elements
            if e.get("kind") in ("BLOCK", "IREF", "OREF")
        }
        edges = {
            (id_to_op[w["from_id"]], w["from_param"], id_to_op[w["to_id"]], w["to_param"])
            for w in elements
            if w.get("kind") == "WIRE"
        }
        assert ("Raw_PV", "", "SCL_01", "In") in edges
        assert ("SCL_01", "Out", "LEQ_Cond1", "In1") in edges
        assert ("0", "", "LEQ_Cond1", "In2") in edges
        assert ("LEQ_Cond1", "Out", "Flag_LEQ", "") in edges
        assert ("GRT_Cond2", "Out", "Flag_GRT", "") in edges
        assert ("GEQ_Cond3", "Out", "Flag_GEQ", "") in edges

        rtn = RoutineInfo(name="SynthCond_FBD", language="FBD", fbd_elements=elements)
        layout = layout_fbd(rtn)
        ET.fromstring(layout.svg)
        assert_no_fbd_overlaps(layout)
        for forbidden in ("RECON", "JMP", "LBL"):
            assert forbidden not in layout.svg

        segs: list[tuple[tuple[float, float], tuple[float, float]]] = []
        for d in re.findall(r'<path class="wire[^"]*" d="([^"]+)"', layout.svg):
            pts = [
                (float(x), float(y))
                for x, y in re.findall(r"[ML]\s*([-\d.]+)\s+([-\d.]+)", d)
            ]
            for i in range(len(pts) - 1):
                segs.append((pts[i], pts[i + 1]))

        eps = 0.5
        box_crossings = 0
        for (x1, y1), (x2, y2) in segs:
            if abs(y1 - y2) < eps:
                lo, hi = min(x1, x2), max(x1, x2)
                for b in layout.boxes:
                    if (
                        b.y + eps < y1 < b.y + b.height - eps
                        and lo < b.x + b.width - eps
                        and hi > b.x + eps
                        and not (abs(hi - b.x) <= eps or abs(lo - (b.x + b.width)) <= eps)
                    ):
                        box_crossings += 1
            elif abs(x1 - x2) < eps:
                lo, hi = min(y1, y2), max(y1, y2)
                for b in layout.boxes:
                    if b.x + eps < x1 < b.x + b.width - eps and lo < b.y + b.height - eps and hi > b.y + eps:
                        box_crossings += 1

        assert box_crossings == 0

    def test_mixed_output_branch_lowers_conditions_in_fbd_and_st(self) -> None:
        from open_ab.ladder.lang_convert import rung_to_fbd_routine, rung_to_st

        nt = "XIC(A)XIO(B)[XIC(C) TON(T1,?,?) ,OTL(D)]"
        fbd_rtn = rung_to_fbd_routine(nt, rung_number=0)
        layout = layout_fbd(fbd_rtn)
        ET.fromstring(layout.svg)
        assert_no_fbd_overlaps(layout)

        blocks = [e for e in fbd_rtn.fbd_elements if e.get("kind") == "BLOCK"]
        wires = [e for e in fbd_rtn.fbd_elements if e.get("kind") == "WIRE"]
        irefs = [e for e in fbd_rtn.fbd_elements if e.get("kind") == "IREF"]

        # Zero literal XIC/XIO blocks emitted
        assert not any(b["type"] in ("XIC", "XIO") for b in blocks)

        # Zero orphan blocks
        wired_ids = {w["from_id"] for w in wires} | {w["to_id"] for w in wires}
        assert {b["id"] for b in blocks} <= wired_ids

        # Outer AND combines A and NOT B; inner AND combines outer AND with C into TON.EN
        ton = next(b for b in blocks if b["type"] == "TON")
        otl = next(b for b in blocks if b["type"] == "OTL")
        ton_en_src = next(w["from_id"] for w in wires if w["to_id"] == ton["id"] and w["to_param"] == "EN")
        otl_in_src = next(w["from_id"] for w in wires if w["to_id"] == otl["id"] and w["to_param"] == "IN")

        blocks_by_id = {b["id"]: b for b in blocks}
        irefs_by_id = {r["id"]: r for r in irefs}
        assert blocks_by_id[otl_in_src]["type"] == "AND"
        assert blocks_by_id[ton_en_src]["type"] == "AND"

        inner_and_inputs = {w["from_id"] for w in wires if w["to_id"] == ton_en_src}
        assert otl_in_src in inner_and_inputs
        c_irefs = [irefs_by_id[sid]["operand"] for sid in inner_and_inputs if sid in irefs_by_id]
        assert c_irefs == ["C"]

        # ST conversion emits nested IF C THEN for the mixed branch leg
        st = rung_to_st(nt, rung_number=0)
        assert "IF A AND NOT B THEN" in st
        assert "  IF C THEN" in st
        assert "    TON(T1, ?, ?);" in st
        assert "  END_IF;" in st
        assert "  D := TRUE;" in st

    def test_acd_fbd_routine_attribution_via_nameless_and_fallback(self) -> None:
        import struct

        from open_ab.containers.faircom import build_acd_bytes, pack_fafa_record
        from open_ab.parsers.logix_acd import parse_acd

        def _fafa(payload: bytes) -> bytes:
            return pack_fafa_record(payload)

        def _v24_comp(obj_id: int, parent_id: int, name: str, cid: int, mcid: int) -> bytes:
            buf = bytearray(0xD0)
            struct.pack_into("<II", buf, 12, obj_id, parent_id)
            enc = name.encode("utf-16le")
            buf[0x14 : 0x14 + len(enc)] = enc
            struct.pack_into("<H", buf, 0x9A, cid)
            struct.pack_into("<H", buf, 0xCA, mcid)
            return _fafa(bytes(buf))

        def _nl_link(obj_id: int, parent_id: int) -> bytes:
            payload = struct.pack("<III", 0x0002, parent_id, obj_id)
            return _fafa(payload)

        def _region_nt(reg_id: int, text: str) -> bytes:
            raw = text.encode("utf-16le")
            hdr = bytearray(0x33)
            struct.pack_into("<I", hdr, 2, reg_id)
            hdr[6:15] = b"REGION NT"
            struct.pack_into("<I", hdr, 0x2F, len(raw))
            return _fafa(bytes(hdr) + raw)

        def _regnlink(entries: list[tuple[int, int, int]]) -> bytes:
            buf = bytearray(0x906)
            struct.pack_into("<H", buf, 0x2C, 22)
            for rid, cur_id, nxt_id in entries:
                slot = bytearray(22)
                struct.pack_into("<III", slot, 10, rid, cur_id, nxt_id)
                buf.extend(slot)
            return bytes(buf)

        prog_id = 0x1000
        rtn_coll_id = 0x1001
        rtn_scl_id, rtn_lim_id = 0x2001, 0x2002
        body_scl, cont_scl, sheet_scl = 0x3001, 0x3002, 0x3003
        body_lim, cont_lim, sheet_lim = 0x4001, 0x4002, 0x4003
        r_scl_1, r_lim_1, r_lim_2 = 0x5001, 0x5002, 0x5003

        comps = (
            _v24_comp(prog_id, 0, "PlantProgram", 0x0068, 0x0068)
            + _v24_comp(rtn_coll_id, prog_id, "RxRoutineCollection", 0x0068, 0x006D)
            + _v24_comp(rtn_scl_id, rtn_coll_id, "Scale_FBD", 0x0068, 0x006D)
            + _v24_comp(rtn_lim_id, rtn_coll_id, "Limit_FBD", 0x0068, 0x006D)
        )
        nameless = (
            _nl_link(body_scl, rtn_scl_id)
            + _nl_link(cont_scl, body_scl)
            + _nl_link(sheet_scl, cont_scl)
            + _nl_link(body_lim, rtn_lim_id)
            + _nl_link(cont_lim, body_lim)
            + _nl_link(sheet_lim, cont_lim)
        )
        sb_region = (
            _region_nt(r_scl_1, "OTL(SCL_01.EnableIn)MOV(Raw_In,SCL_01.In)XIC(SCL_01.EnableIn)SCL(SCL_01);")
            + _region_nt(r_lim_1, "MOV(Raw_In,__l0001);")
            + _region_nt(r_lim_2, "OTL(LEQ_01.EnableIn)MOV(__l0001,LEQ_01.In1)MOV(50,LEQ_01.In2)XIC(LEQ_01.EnableIn)LEQ(LEQ_01);")
        )
        regnlink = _regnlink(
            [
                (sheet_scl, sheet_scl, r_scl_1),
                (sheet_scl, r_scl_1, 0xFFFFFFFF),
                (sheet_lim, sheet_lim, r_lim_1),
                (sheet_lim, r_lim_1, r_lim_2),
                (sheet_lim, r_lim_2, 0xFFFFFFFF),
            ]
        )

        # Case 1: With Nameless.Dat, both FBD routines resolve to their real names & program
        acd_named = build_acd_bytes(
            {
                "Comps.Dat": comps,
                "Nameless.Dat": nameless,
                "SbRegion.Dat": sb_region,
                "RegnLink.Dat": regnlink,
            },
            build_ver=3805,
            compress=True,
        )
        ir_named = parse_acd(acd_named, "synth_fbd_named.ACD")
        fbd_map = {(r.program, r.name): r for r in ir_named.all_routines() if r.language == "FBD"}
        assert set(fbd_map) == {
            ("PlantProgram", "Scale_FBD"),
            ("PlantProgram", "Limit_FBD"),
        }
        assert [e["type"] for e in fbd_map[("PlantProgram", "Scale_FBD")].fbd_elements if e.get("kind") == "BLOCK"] == ["SCL"]
        assert [e["type"] for e in fbd_map[("PlantProgram", "Limit_FBD")].fbd_elements if e.get("kind") == "BLOCK"] == ["LEQ"]

        # Case 2: Without Nameless.Dat, fallback MainProgram.FBD_Routine is preserved
        acd_fallback = build_acd_bytes(
            {
                "Comps.Dat": comps,
                "SbRegion.Dat": sb_region,
                "RegnLink.Dat": regnlink,
            },
            build_ver=3805,
            compress=True,
        )
        ir_fb = parse_acd(acd_fallback, "synth_fbd_fallback.ACD")
        fb_rtns = [r for r in ir_fb.all_routines() if r.language == "FBD"]
        assert len(fb_rtns) == 1
        assert (fb_rtns[0].program, fb_rtns[0].name) == ("MainProgram", "FBD_Routine")

    def test_acd_fbd_per_pin_literal_irefs_zero_crossings(self) -> None:
        import re

        from open_ab.parsers.logix_acd import _parse_fbd_region_nt_records

        region_texts = [
            "MOV(Sensor_Raw,__l0001);",
            (
                "OTL(SCL_01.EnableIn)"
                "MOV(__l0001,SCL_01.In)"
                "MOV(0,SCL_01.InRawMin)"
                "MOV(300,SCL_01.InEUMax)"
                "MOV(0,SCL_01.InEUMin)"
                "XIC(SCL_01.EnableIn)SCL(SCL_01);"
            ),
            "MOV(SCL_01.Out,Scaled_PV);",
        ]

        elements = _parse_fbd_region_nt_records(region_texts)
        zero_irefs = [e for e in elements if e.get("kind") == "IREF" and e.get("operand") == "0"]
        assert len(zero_irefs) == 2

        rtn = RoutineInfo(name="ScaleZeroCross_FBD", language="FBD", fbd_elements=elements)
        layout = layout_fbd(rtn)
        ET.fromstring(layout.svg)
        assert_no_fbd_overlaps(layout)

        segs: list[tuple[tuple[float, float], tuple[float, float]]] = []
        for d in re.findall(r'<path class="wire[^"]*" d="([^"]+)"', layout.svg):
            pts = [
                (float(x), float(y))
                for x, y in re.findall(r"[ML]\s*([-\d.]+)\s+([-\d.]+)", d)
            ]
            for i in range(len(pts) - 1):
                segs.append((pts[i], pts[i + 1]))

        eps = 0.5
        wire_crossings = 0
        for i, ((ax1, ay1), (ax2, ay2)) in enumerate(segs):
            a_h = abs(ay1 - ay2) < eps
            a_v = abs(ax1 - ax2) < eps
            for (bx1, by1), (bx2, by2) in segs[i + 1 :]:
                b_h = abs(by1 - by2) < eps
                b_v = abs(bx1 - bx2) < eps
                if a_h and b_v:
                    if (
                        min(ax1, ax2) + eps < bx1 < max(ax1, ax2) - eps
                        and min(by1, by2) + eps < ay1 < max(by1, by2) - eps
                    ):
                        wire_crossings += 1
                elif (
                    a_v
                    and b_h
                    and min(bx1, bx2) + eps < ax1 < max(bx1, bx2) - eps
                    and min(ay1, ay2) + eps < by1 < max(ay1, ay2) - eps
                ):
                    wire_crossings += 1
        assert wire_crossings == 0

        box_crossings = 0
        for (x1, y1), (x2, y2) in segs:
            if abs(y1 - y2) < eps:
                lo, hi = min(x1, x2), max(x1, x2)
                for b in layout.boxes:
                    if (
                        b.y + eps < y1 < b.y + b.height - eps
                        and lo < b.x + b.width - eps
                        and hi > b.x + eps
                        and not (abs(hi - b.x) <= eps or abs(lo - (b.x + b.width)) <= eps)
                    ):
                        box_crossings += 1
            elif abs(x1 - x2) < eps:
                lo, hi = min(y1, y2), max(y1, y2)
                for b in layout.boxes:
                    if b.x + eps < x1 < b.x + b.width - eps and lo < b.y + b.height - eps and hi > b.y + eps:
                        box_crossings += 1
        assert box_crossings == 0
