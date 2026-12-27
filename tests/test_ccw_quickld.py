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
