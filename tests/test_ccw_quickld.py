"""Clean-room tests for CCW QuickLD (#info= QLD) parsing, OTS/OTR, BST flattening, and LAD->FBD."""

from __future__ import annotations

import io
import xml.etree.ElementTree as ET
import zipfile

from open_ab.ladder.lang_convert import rung_to_fbd_routine, rung_to_st
from open_ab.ladder.neutral_ladder import BranchNode, parse_neutral_ladder
from open_ab.ladder.svg_fbd import render_fbd_svg
from open_ab.ladder.svg_ladder import render_rung_svg
from open_ab.parsers.ccw_micro800 import parse_ccw_ccwarc

_SYNTH_QLD_STF = """PROGRAM SynthQld
BOF
#info= QLD
#end_info
(* Latch motor run on start *)
SOR [0,0] (**) (**)
  XIC [1,0] (*Start_PB*) (**)
  XIO [2,0] (*Stop_PB*) (**)
  BST
    OTS [3,0] (*Motor_Run*) (**)
  NXB
    BST
      OTR [3,1] (*Idle_Flag*) (**)
    NXB
      OTE [3,2] (*Run_Lamp*) (**)
    BND
  BND
EOR [0,0]
(* Copy setpoint and call scaling UDFB *)
SOR [0,1] (**) (**)
  BST
    FB [1,0] (*1 gain*) (*MovInst*) (EN:EN, i1:Src_SP (**); ENO:ENO, o1:Dst_SP (**))
  NXB
    FB [1,1] (*ScaleFB*) (*Scale_1*) (EN:EN, InVal:Raw_In (**), Unused:(**); ENO:ENO, OutVal:Eng_Out (**))
  BND
EOR [0,1]
EOF
END_PROGRAM
"""


def test_ccw_quickld_rung_splitting_normalization_and_svgs() -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("Project.ccwsln", 'Project("{0000}") = "SynthMicro850", "Proj.acfproj", "{1111}"\n')
        zf.writestr("controller/Controller/Micro850/Micro850/MainQld.stf", _SYNTH_QLD_STF.encode("utf-8"))

    ir = parse_ccw_ccwarc(buf.getvalue(), "synth_qld.ccwarc")
    rtn = ir.programs[0].routines[0]
    assert rtn.language == "RLL"
    assert len(rtn.rungs) == 2

    r0, r1 = rtn.rungs[0], rtn.rungs[1]
    assert r0.comment == "Latch motor run on start"
    assert r1.comment == "Copy setpoint and call scaling UDFB"

    for r in (r0, r1):
        for leaked in ("SOR", "EOR", "[1,0]", "[0,0]", "(*", "*)"):
            assert leaked not in r.neutral_text, f"Leaked {leaked!r} in {r.neutral_text!r}"
        # Both LAD and FBD SVGs must parse cleanly
        lad_svg = render_rung_svg(r.neutral_text, rung_number=r.number, comment=r.comment)
        ET.fromstring(lad_svg)
        fbd_rtn = rung_to_fbd_routine(r.neutral_text, rung_number=r.number, comment=r.comment)
        fbd_svg = render_fbd_svg(fbd_rtn)
        ET.fromstring(fbd_svg)

        # Every block must be connected by at least one wire (zero orphan blocks)
        wired_ids: set[str] = set()
        block_ids: set[str] = set()
        for el in fbd_rtn.fbd_elements:
            kind = str(el.get("kind", "")).upper()
            if kind == "WIRE":
                wired_ids.add(str(el.get("from_id", "")))
                wired_ids.add(str(el.get("to_id", "")))
            elif kind == "BLOCK":
                block_ids.add(str(el.get("id", "")))
        assert block_ids <= wired_ids, f"Orphan blocks found: {block_ids - wired_ids}"

    assert "OTS(Motor_Run)" in r0.neutral_text
    assert "OTR(Idle_Flag)" in r0.neutral_text
    assert "OTE(Run_Lamp)" in r0.neutral_text
    assert "MOV(Src_SP,Dst_SP)" in r1.neutral_text
    assert "ScaleFB(Scale_1,InVal=Raw_In,OutVal=Eng_Out)" in r1.neutral_text
    assert "EN:EN" not in r1.neutral_text
    assert "ENO:ENO" not in r1.neutral_text

    # Nested BST/NXB/BND must be flattened to 3 direct parallel legs
    ast0 = parse_neutral_ladder(r0.neutral_text)
    branch_nodes = [e for e in ast0.root.elements if isinstance(e, BranchNode)]
    assert len(branch_nodes) == 1
    assert len(branch_nodes[0].branches) == 3

    # OTS/OTR ST conversion
    st0 = rung_to_st(r0.neutral_text, rung_number=0)
    assert "Motor_Run := TRUE;" in st0
    assert "Idle_Flag := FALSE;" in st0


def test_rung_to_fbd_unconditional_parallel_mov_no_orphans() -> None:
    nt = "BST MOV(A,B) NXB MOV(C,D) BND"
    fbd_rtn = rung_to_fbd_routine(nt, rung_number=0)
    svg = render_fbd_svg(fbd_rtn)
    ET.fromstring(svg)

    block_ids = {str(e["id"]) for e in fbd_rtn.fbd_elements if e.get("kind") == "BLOCK"}
    wired_ids: set[str] = set()
    for e in fbd_rtn.fbd_elements:
        if e.get("kind") == "WIRE":
            wired_ids.add(str(e["from_id"]))
            wired_ids.add(str(e["to_id"]))
    assert len(block_ids) == 2
    assert block_ids <= wired_ids


def test_crlf_qld_wrapping_end_info_and_no_false_oa004_callout() -> None:
    from open_ab.exporters.html_dossier import export_html_dossier
    from open_ab.ir.model import (
        ControllerInfo,
        LintDiagnostic,
        ProgramInfo,
        ProjectIR,
        RoutineInfo,
    )

    crlf_qld = (
        "PROGRAM SynthMain\r\n"
        "BOF\r\n"
        "#info= QLD\r\n"
        "SOR  [0,1] (**) (**)\r\n"
        "  XIC [1,1] (*Btn_In*) (**)\r\n"
        "  OTE [2,1] (*Lamp_Out*) (**)\r\n"
        "EOR [5,0]\r\n"
        "#end_info\r\n"
        "EOF\r\n"
        "END_PROGRAM\r\n"
    )
    fb_st = (
        "FUNCTION_BLOCK SynthFB\r\n"
        "IF Enable THEN\r\n"
        "  OutVal := InVal + 1;\r\n"
        "END_IF;\r\n"
        "END_FUNCTION_BLOCK\r\n"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("Project.ccwsln", 'Project("{0000}") = "SynthCrlf", "Proj.acfproj", "{1111}"\n')
        zf.writestr("controller/Controller/Micro850/Micro850/SynthMain.stf", crlf_qld.encode("utf-8"))
        zf.writestr("controller/Controller/Micro850/Micro850/SynthFB.stf", fb_st.encode("utf-8"))
        zf.writestr("PVc Project/Screen1.cha", b"\x00" * 80)

    ir = parse_ccw_ccwarc(buf.getvalue(), "synth_crlf.ccwarc")
    routs = ir.all_routines()
    assert len(routs) == 2
    rll = next(r for r in routs if r.language == "RLL")
    st = next(r for r in routs if r.language == "ST")
    assert len(rll.rungs) == 1
    assert "XIC(Btn_In)" in rll.rungs[0].neutral_text
    assert "OTE(Lamp_Out)" in rll.rungs[0].neutral_text
    assert len(st.st_lines) >= 3

    doc = export_html_dossier(ir)
    assert 'class="oa004-callout"' not in doc

    # Even with an OA004 diagnostic on a non-ACD project, an empty routine must show neutral notice
    non_acd_empty = ProjectIR(
        source_name="empty.ccwarc",
        format_id="ccwarc",
        controller=ControllerInfo(name="EmptyCCW", family="Micro800"),
        programs=[ProgramInfo(name="P", main_routine="R", routines=[RoutineInfo(name="R", language="RLL")])],
        diagnostics=[LintDiagnostic(code="OA004", severity="WARNING", message="Header-only .cha")],
    )
    empty_doc = export_html_dossier(non_acd_empty)
    assert 'class="oa004-callout"' not in empty_doc
    assert "No logic statements or rungs in this routine." in empty_doc
    assert "Esta rutina no contiene peldaños ni sentencias de lógica." in empty_doc


def test_qld_symbolic_operators_edge_contacts_and_l5x_bom() -> None:
    from open_ab.parsers.logix_l5x import parse_l5x

    qld = """PROGRAM OpTest
BOF
#info= QLD
SOR [0,0] (**) (**)
  XIP [1,0] (*Rise_Btn*) (**)
  XIN [2,0] (*Fall_Btn*) (**)
  FB [3,0] (*=*) (*101*) (EN:EN, i1:Seq (**), i2:1 (**); ENO:ENO, o1:(**))
  FB [4,0] (*R_TRIG*) (*RT_1*) (CLK:CLK; Q:Q)
  OTE [5,0] (*Pulse_Out*) (**)
EOR [0,0]
SOR [0,1] (**) (**)
  FB [1,0] (*>*) (*102*) (EN:EN, i1:Temp (**), i2:100 (**); ENO:ENO, o1:(**))
  FB [2,0] (*+*) (*103*) (EN:EN, i1:Count (**), i2:1 (**); ENO:ENO, o1:Count (**))
EOR [0,1]
#end_info
EOF
END_PROGRAM
"""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("Project.ccwsln", 'Project("{0000}") = "SynthOps", "Proj.acfproj", "{1111}"\n')
        zf.writestr("controller/Controller/Micro850/Micro850/OpTest.stf", qld.encode("utf-8"))

    ir = parse_ccw_ccwarc(buf.getvalue(), "synth_ops.ccwarc")
    rungs = ir.programs[0].routines[0].rungs
    assert len(rungs) == 2

    r0, r1 = rungs[0], rungs[1]
    assert "XIP(Rise_Btn)" in r0.neutral_text
    assert "XIN(Fall_Btn)" in r0.neutral_text
    assert "EQU(Seq,1)" in r0.neutral_text
    assert "R_TRIG(RT_1)" in r0.neutral_text
    assert "GRT(Temp,100)" in r1.neutral_text
    assert "ADD(Count,1,Count)" in r1.neutral_text

    # Zero opaque RLL fallback boxes in either LAD or LAD->FBD SVGs
    for r in rungs:
        lad_svg = render_rung_svg(r.neutral_text, rung_number=r.number)
        ET.fromstring(lad_svg)
        fbd_rtn = rung_to_fbd_routine(r.neutral_text, rung_number=r.number)
        assert not any(e.get("type") == "RLL" for e in fbd_rtn.fbd_elements)
        fbd_svg = render_fbd_svg(fbd_rtn)
        ET.fromstring(fbd_svg)

    # XIP/XIN render P and N edge modifiers
    lad0 = render_rung_svg(r0.neutral_text, rung_number=0)
    assert ">P</text>" in lad0
    assert ">N</text>" in lad0

    # UTF-8 BOM + leading whitespace before L5X XML
    bom_l5x = (
        b"\xef\xbb\xbf  \n"
        b'<?xml version="1.0" encoding="UTF-8"?>\n'
        b'<RSLogix5000Content TargetName="BomCtrl" TargetType="Controller">'
        b'<Controller Name="BomCtrl" ProcessorType="1756-L83E" MajorRev="33" MinorRev="11"/>'
        b"</RSLogix5000Content>\n"
    )
    ir_bom = parse_l5x(bom_l5x, "bom.L5X")
    assert ir_bom.controller.name == "BomCtrl"


def test_ccw_udfb_7z_and_zip_poubody_extraction_no_empty_stubs() -> None:
    from open_ab.containers.sevenzip import build_7z_bytes
    from open_ab.parsers.ccw_micro800 import parse_ccw_udfb_7z, parse_ccw_udfb_zip

    summary_xml = (
        b'<?xml version="1.0" encoding="utf-8"?>'
        b'<Summary Version="1.0" ProjectFile="SynthUdfb.isaxml">'
        b'<RootElement FullName="SynthUdfb" OnlyVariables="false"/>'
        b"</Summary>"
    )
    project_isaxml = (
        b'<?xml version="1.0" encoding="utf-8"?>'
        b'<Project Name="SynthUdfbProj">'
        b'<Variable Name="Global_Flag" DataType="BOOL" Comment="Global flag" InitialValue="FALSE"/>'
        b"</Project>"
    )
    config_isaxml = b'<?xml version="1.0" encoding="utf-8"?><Configuration Name="Cfg1"/>'
    resource_isaxml = b'<?xml version="1.0" encoding="utf-8"?><Resource Name="Res1"/>'
    st_pou_isaxml = (
        b'<?xml version="1.0" encoding="utf-8"?>'
        b'<Pou Name="ScaleCalc" Language="ST">'
        b"<LocalVars>"
        b'<Variable Name="RawVal" DataType="REAL" Comment="Raw input"/>'
        b'<Variable Name="OutVal" DataType="REAL" InitialValue="0.0"/>'
        b"</LocalVars>"
        b"<PouBody>FUNCTION_BLOCK ScaleCalc\n"
        b"IF RawVal &gt; 0.0 THEN\n"
        b"  OutVal := RawVal * 2.0;\n"
        b"END_IF;\n"
        b"END_FUNCTION_BLOCK</PouBody>"
        b"</Pou>"
    )

    archive_7z = build_7z_bytes(
        {
            "Summary.xml": summary_xml,
            "Project.isaxml": project_isaxml,
            "Configuration.isaxml": config_isaxml,
            "Resource.isaxml": resource_isaxml,
            "ScaleCalc.isaxml": st_pou_isaxml,
        },
        codec="lzma2",
    )
    ir_7z = parse_ccw_udfb_7z(archive_7z, "synth_udfb.7z")
    assert ir_7z.format_id == "udfb_7z"
    assert ir_7z.controller.name == "SynthUdfbProj"
    assert len(ir_7z.aois) == 1
    routs_7z = ir_7z.programs[0].routines
    assert len(routs_7z) == 1
    assert routs_7z[0].language == "ST"
    assert len(routs_7z[0].st_lines) == 5
    assert any("OutVal := RawVal * 2.0;" in ln for ln in routs_7z[0].st_lines)
    assert any(t.name == "Global_Flag" and t.description == "Global flag" for t in ir_7z.tags)
    assert any(t.name == "OutVal" and t.value == "0.0" for t in ir_7z.tags)

    ld_pou_isaxml = (
        b'<?xml version="1.0" encoding="utf-8"?>'
        b'<Pou Name="LatchGate" Language="LD">'
        b"<LocalVars>"
        b'<Variable Name="StartBtn" DataType="BOOL"/>'
        b'<Variable Name="RunCoil" DataType="BOOL"/>'
        b"</LocalVars>"
        b"<PouBody>FUNCTION_BLOCK LatchGate\n"
        b"#info= QLD\n"
        b"BOF\n"
        b"(* Enable coil *)\n"
        b"SOR [0,0] (**) (**)\n"
        b"  XIC [1,0] (*StartBtn*) (**)\n"
        b"  OTE [2,0] (*RunCoil*) (**)\n"
        b"EOR [3,0]\n"
        b"EOF\n"
        b"#end_info\n"
        b"END_FUNCTION_BLOCK</PouBody>"
        b"</Pou>"
    )

    stf_helper = b"OutAux := InAux + 1;\n"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("Summary.xml", summary_xml)
        zf.writestr("Project.isaxml", project_isaxml)
        zf.writestr("Configuration.isaxml", config_isaxml)
        zf.writestr("Resource.isaxml", resource_isaxml)
        zf.writestr("LatchGate.isaxml", ld_pou_isaxml)
        zf.writestr("Helper.stf", stf_helper)

    ir_zip = parse_ccw_udfb_zip(buf.getvalue(), "synth_udfb.zip")
    assert ir_zip.format_id == "udfb_zip"
    assert len(ir_zip.aois) == 2
    routs_zip = ir_zip.programs[0].routines
    assert len(routs_zip) == 2
    assert all(r.rungs or r.st_lines for r in routs_zip)

    rll_rtn = next(r for r in routs_zip if r.language == "RLL")
    assert len(rll_rtn.rungs) == 1
    nt = rll_rtn.rungs[0].neutral_text
    assert "XIC(StartBtn)" in nt
    assert "OTE(RunCoil)" in nt
    for leaked in ("FUNCTION_BLOCK", "END_FUNCTION_BLOCK", "SOR", "EOR", "BOF", "EOF"):
        assert leaked not in nt
    ET.fromstring(render_rung_svg(nt, rung_number=0, comment=rll_rtn.rungs[0].comment))
    fbd_rtn = rung_to_fbd_routine(nt, rung_number=0, comment=rll_rtn.rungs[0].comment)
    ET.fromstring(render_fbd_svg(fbd_rtn))

    st_rtn = next(r for r in routs_zip if r.language == "ST")
    assert st_rtn.st_lines == ["OutAux := InAux + 1;"]
