"""Tests for open_ab.ladder neutral ladder parser and ISA-101 SVG renderer."""

from __future__ import annotations

import xml.etree.ElementTree as ET

import pytest

from open_ab.ladder import (
    MIN_LAD_WIDTH,
    BoxRect,
    BranchNode,
    InstructionNode,
    LadderLayout,
    LadderSyntaxError,
    RungAST,
    SeriesNode,
    assert_no_overlaps,
    check_layout_geometry,
    layout_rung,
    parse_neutral_ladder,
    render_rung_svg,
)


def _strip_ns(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


class TestNeutralLadderParser:
    def test_logix_simple_series(self) -> None:
        ast = parse_neutral_ladder("XIC(Start_PB)XIO(Stop_PB)OTE(Motor_Run);")
        assert isinstance(ast, RungAST)
        assert ast.dialect == "logix"
        assert len(ast.root.elements) == 3
        first, second, third = ast.root.elements
        assert first == InstructionNode("XIC", ("Start_PB",), "contact")
        assert second == InstructionNode("XIO", ("Stop_PB",), "contact")
        assert third == InstructionNode("OTE", ("Motor_Run",), "coil")

    def test_logix_nested_branches_and_operands(self) -> None:
        rung = (
            "XIC(Enable)[XIC(Auto_Mode)[XIC(Sensor_A),XIC(Sensor_B)],XIC(Manual_PB)]"
            "TON(Cycle_Timer,?,?)OTL(Cycle_Done);"
        )
        ast = parse_neutral_ladder(rung)
        assert ast.dialect == "logix"
        assert len(ast.root.elements) == 4
        assert isinstance(ast.root.elements[1], BranchNode)
        outer = ast.root.elements[1]
        assert len(outer.branches) == 2
        assert isinstance(outer.branches[0].elements[1], BranchNode)
        inner = outer.branches[0].elements[1]
        assert len(inner.branches) == 2
        assert ast.root.elements[2] == InstructionNode("TON", ("Cycle_Timer", "?", "?"), "box")
        assert ast.root.elements[3] == InstructionNode("OTL", ("Cycle_Done",), "coil")

    def test_logix_array_subscripts_and_nested_parens(self) -> None:
        rung = 'MOV(Source[0,1],Dest[2])CPT(Total,(A + B) * (C - 1))MOV("Hi, [World]",Msg);'
        ast = parse_neutral_ladder(rung)
        assert len(ast.root.elements) == 3
        mov1, cpt, mov2 = ast.root.elements
        assert mov1 == InstructionNode("MOV", ("Source[0,1]", "Dest[2]"), "box")
        assert cpt == InstructionNode("CPT", ("Total", "(A + B) * (C - 1)"), "box")
        assert mov2 == InstructionNode("MOV", ('"Hi, [World]"', "Msg"), "box")

    def test_slc_rss_branches_and_space_operands(self) -> None:
        rung = "SOR XIC I:0/0 BST XIC I:0/1 NXB XIO B3:0/2 BND TON T4:0 0.01 500 0 EOR"
        ast = parse_neutral_ladder(rung)
        assert ast.dialect == "slc"
        assert len(ast.root.elements) == 3
        assert ast.root.elements[0] == InstructionNode("XIC", ("I:0/0",), "contact")
        branch = ast.root.elements[1]
        assert isinstance(branch, BranchNode)
        assert len(branch.branches) == 2
        assert branch.branches[0].elements[0] == InstructionNode("XIC", ("I:0/1",), "contact")
        assert branch.branches[1].elements[0] == InstructionNode("XIO", ("B3:0/2",), "contact")
        assert ast.root.elements[2] == InstructionNode("TON", ("T4:0", "0.01", "500", "0"), "box")

    def test_slc_nested_bst_nxb_bnd(self) -> None:
        rung = "SOR BST XIC I:0/0 BST XIC I:0/1 NXB XIC I:0/2 BND NXB XIC I:0/3 BND OTE O:0/0 EOR"
        ast = parse_neutral_ladder(rung)
        assert ast.dialect == "slc"
        assert len(ast.root.elements) == 2
        outer = ast.root.elements[0]
        assert isinstance(outer, BranchNode)
        assert len(outer.branches) == 2
        assert isinstance(outer.branches[0].elements[1], BranchNode)
        assert ast.root.elements[1] == InstructionNode("OTE", ("O:0/0",), "coil")

    def test_ccw_quickld_header(self) -> None:
        rung = "#info= QLD\nXIC(StartBtn)[XIC(RunSeal),XIC(JogBtn)]OTE(MotorRun);"
        ast = parse_neutral_ladder(rung)
        assert ast.dialect == "qld"
        assert len(ast.root.elements) == 3
        assert isinstance(ast.root.elements[1], BranchNode)
        assert ast.root.elements[2] == InstructionNode("OTE", ("MotorRun",), "coil")

    def test_empty_rung(self) -> None:
        ast = parse_neutral_ladder("   \n  ")
        assert ast.root == SeriesNode(elements=[])

    @pytest.mark.parametrize(
        "bad_rung",
        [
            "XIC(A)[XIC(B),XIC(C)OTE(Out);",  # unmatched [
            "XIC(A)XIC(B)]OTE(Out);",  # unmatched ]
            "XIC(A),XIC(B)OTE(Out);",  # comma outside branch
            "XIC(A OTE(Out);",  # unclosed (
            "SOR BST XIC I:0/0 NXB XIC I:0/1 EOR",  # unmatched BST
            "SOR XIC I:0/0 NXB XIC I:0/1 BND EOR",  # unmatched NXB
            "SOR XIC I:0/0 BND EOR",  # unmatched BND
            "SOR XIC I:0/0 NXB XIC I:0/1 EOR",  # stray NXB
        ],
    )
    def test_unbalanced_branches_raise(self, bad_rung: str) -> None:
        with pytest.raises(LadderSyntaxError):
            parse_neutral_ladder(bad_rung)


class TestSvgLadderRenderer:
    def test_min_width_constant(self) -> None:
        assert MIN_LAD_WIDTH == 960

    def test_basic_rung_svg_contract(self) -> None:
        layout = layout_rung("XIC(Start)XIO(Stop)OTE(Motor);", rung_number=3, comment="Motor Seal")
        assert layout.width >= MIN_LAD_WIDTH
        assert layout.height > 44
        assert_no_overlaps(layout)

        root = ET.fromstring(layout.svg)
        assert _strip_ns(root.tag) == "svg"
        assert root.attrib["width"].isdigit()
        assert root.attrib["height"].isdigit()
        assert "viewBox" in root.attrib
        assert root.attrib["class"] == "logic-svg lad-svg"

        # Header banner <g class="svg-hdr"> with Rung 3 and solid #2563EB LAD pill
        hdr_groups = [el for el in root.iter() if el.attrib.get("class") == "svg-hdr"]
        assert len(hdr_groups) == 1
        assert "Rung 3 — Motor Seal" in layout.svg
        assert 'fill="#2563EB"' in layout.svg
        assert ">LAD<" in layout.svg

        # Canonical --svg-* CSS variables with Light hex fallbacks
        for token in (
            "--svg-bg",
            "--svg-box",
            "--svg-box-hdr",
            "--svg-box-stroke",
            "--svg-rail",
            "--svg-wire",
            "--svg-sym",
            "--svg-sym-accent",
            "--svg-var-lbl",
            "--svg-pin-lbl",
            "--svg-inst-lbl",
        ):
            assert token in layout.svg

        # Curved <path> arc coils, never literal text parentheses
        paths = [el for el in root.iter() if _strip_ns(el.tag) == "path"]
        assert len(paths) >= 2
        assert ">(<" not in layout.svg
        assert ">)<" not in layout.svg

    def test_coil_modifiers_and_boxes(self) -> None:
        rung = (
            "XIC(Enable)TON(T4:0,0.01,500,0)MOV(Src,Dst)"
            "[OTL(Latch_Out),OTU(Unlatch_Out),RES(T4:0)];"
        )
        svg = render_rung_svg(rung, rung_number=7)
        root = ET.fromstring(svg)
        assert _strip_ns(root.tag) == "svg"
        # Sharp rx="0" boxes and uppercase EN/ENO pins
        assert 'rx="0"' in svg
        assert ">EN<" in svg
        assert ">ENO<" in svg
        # Modifiers rendered in accent style
        assert ">L<" in svg
        assert ">U<" in svg
        assert ">RES<" in svg

        layout = layout_rung(rung, rung_number=7)
        assert_no_overlaps(layout)

    def test_wide_rung_sets_wide_svg_class(self) -> None:
        contacts = "".join(f"XIC(Long_Conveyor_Interlock_Bit_{i})" for i in range(12))
        layout = layout_rung(f"{contacts}OTE(Main_Drive_Enable);", rung_number=12)
        assert layout.width > 1600
        root = ET.fromstring(layout.svg)
        assert "wide-svg" in root.attrib["class"].split()
        assert_no_overlaps(layout)

    def test_slc_and_qld_render_cleanly(self) -> None:
        slc_layout = layout_rung(
            "SOR XIC I:0/0 BST XIC I:0/1 NXB XIC I:0/2 BND TON T4:0 0.01 500 0 EOR",
            rung_number=0,
        )
        ET.fromstring(slc_layout.svg)
        assert_no_overlaps(slc_layout)

        qld_layout = layout_rung(
            "#info= QLD\nXIC(Btn)[XIC(Seal),XIC(Jog)]OTE(Lamp);",
            rung_number=1,
        )
        ET.fromstring(qld_layout.svg)
        assert_no_overlaps(qld_layout)

    def test_check_layout_geometry_detects_overlaps_and_bounds(self) -> None:
        bad = LadderLayout(
            width=960,
            height=120,
            boxes=[
                BoxRect(100, 60, 40, 24, "XIC", "contact"),
                BoxRect(120, 60, 40, 24, "XIO", "contact"),
                BoxRect(950, 60, 40, 24, "OTE", "coil"),
            ],
            text_boxes=[
                BoxRect(100, 50, 60, 12, "TagA", "label"),
                BoxRect(130, 50, 60, 12, "TagB", "label"),
            ],
            svg="<svg/>",
        )
        issues = check_layout_geometry(bad)
        assert any("Overlapping boxes" in msg for msg in issues)
        assert any("Box out of bounds" in msg for msg in issues)
        assert any("Overlapping text boxes" in msg for msg in issues)
        with pytest.raises(AssertionError):
            assert_no_overlaps(bad)
