"""Clean-room tests for IEC 61131-3 SFC (GRAFCET) parsing, xref, SVG, and L5X export."""

from __future__ import annotations

import xml.etree.ElementTree as ET

from open_ab.analysis.xref import build_xref
from open_ab.exporters.html_dossier import export_html_dossier
from open_ab.exporters.l5x_export import export_l5x
from open_ab.ladder.svg_sfc import assert_no_sfc_overlaps, layout_sfc, render_sfc_svg
from open_ab.parsers.logix_l5k import parse_l5k
from open_ab.parsers.logix_l5x import parse_l5x

_SYNTH_SFC_L5X = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<RSLogix5000Content SchemaRevision="1.0" SoftwareRevision="33.00" TargetName="SfcDemo_PLC" TargetType="Controller" ContainsContext="false">
  <Controller Name="SfcDemo_PLC" ProcessorType="1756-L83E" MajorRev="33" MinorRev="11">
    <Tags>
      <Tag Name="Start_Cmd" TagType="Base" DataType="BOOL"/>
      <Tag Name="Valve_Out" TagType="Base" DataType="BOOL"/>
      <Tag Name="Pump_Out" TagType="Base" DataType="BOOL"/>
      <Tag Name="Tank_Full" TagType="Base" DataType="BOOL"/>
      <Tag Name="Mix_Done" TagType="Base" DataType="BOOL"/>
      <Tag Name="Fault_Flag" TagType="Base" DataType="BOOL"/>
    </Tags>
    <Programs>
      <Program Name="BatchProg" MainRoutineName="MainSfc" Class="Standard">
        <Routines>
          <Routine Name="MainSfc" Type="SFC">
            <Description><![CDATA[Batch mixing sequence]]></Description>
            <SFCContent>
              <Step ID="0" Operand="Step_Idle" InitialStep="true">
                <Action ID="0" Operand="Act_Init" Qualifier="N">
                  <Body>
                    <STContent>
                      <Line Number="0"><![CDATA[Valve_Out := FALSE;]]></Line>
                    </STContent>
                  </Body>
                </Action>
              </Step>
              <Transition ID="1" Operand="Tr_Start">
                <Condition>
                  <STContent>
                    <Line Number="0"><![CDATA[Start_Cmd AND NOT Fault_Flag]]></Line>
                  </STContent>
                </Condition>
              </Transition>
              <Branch ID="2" BranchType="Simultaneous" BranchFlow="Diverge">
                <Leg ID="3"/>
                <Leg ID="4"/>
              </Branch>
              <Step ID="3" Operand="Step_Fill">
                <Action ID="1" Operand="Act_Valve" Qualifier="S"/>
                <Action ID="2" Operand="Act_Timer" Qualifier="L" Preset="T#3s"/>
              </Step>
              <Step ID="4" Operand="Step_Agitation">
                <Action ID="3" Operand="Act_Pump" Qualifier="N">
                  <Body>
                    <STContent>
                      <Line Number="0"><![CDATA[Pump_Out := TRUE;]]></Line>
                    </STContent>
                  </Body>
                </Action>
              </Step>
              <Branch ID="5" BranchType="Simultaneous" BranchFlow="Converge">
                <Leg ID="3"/>
                <Leg ID="4"/>
              </Branch>
              <Transition ID="6" Operand="Tr_Complete">
                <Condition>
                  <STContent>
                    <Line Number="0"><![CDATA[Tank_Full AND Mix_Done]]></Line>
                  </STContent>
                </Condition>
              </Transition>
              <Step ID="7" Operand="Step_Reset">
                <Action ID="4" Operand="Act_Clr" Qualifier="R"/>
              </Step>
              <Transition ID="8" Operand="Tr_Loop">
                <Condition>
                  <STContent>
                    <Line Number="0"><![CDATA[NOT Start_Cmd]]></Line>
                  </STContent>
                </Condition>
              </Transition>
              <Stop ID="9"/>
              <DirectedLink FromID="0" ToID="1"/>
              <DirectedLink FromID="1" ToID="2"/>
              <DirectedLink FromID="2" ToID="3"/>
              <DirectedLink FromID="2" ToID="4"/>
              <DirectedLink FromID="3" ToID="5"/>
              <DirectedLink FromID="4" ToID="5"/>
              <DirectedLink FromID="5" ToID="6"/>
              <DirectedLink FromID="6" ToID="7"/>
              <DirectedLink FromID="7" ToID="8"/>
              <DirectedLink FromID="8" ToID="0"/>
            </SFCContent>
          </Routine>
        </Routines>
      </Program>
    </Programs>
    <Tasks>
      <Task Name="MainTask" Type="CONTINUOUS" Priority="10" Watchdog="500">
        <ScheduledPrograms>
          <ScheduledProgram Name="BatchProg"/>
        </ScheduledPrograms>
      </Task>
    </Tasks>
  </Controller>
</RSLogix5000Content>
"""

_SYNTH_SFC_L5K = """IE_VER := 2.25;
CONTROLLER SfcL5kCtrl (ProcessorType := "1756-L83E", Major := 33, Minor := 11)
  TAG
    Start_PB : BOOL;
    Done_Bit : BOOL;
  END_TAG
  PROGRAM MainProg (Main := "SeqMain")
    SFC_ROUTINE SeqMain
      STEP (ID := "0", Operand := "S_Idle", InitialStep := "true")
      ACTION (ID := "0", Operand := "A_Reset", Qualifier := "N", Body := "Done_Bit := FALSE;")
      TRANSITION (ID := "1", Operand := "T_Go", Condition := "Start_PB")
      STEP (ID := "2", Operand := "S_Run")
      BRANCH (ID := "3", BranchType := "Selection", BranchFlow := "Diverge", Legs := "4,5")
      STOP (ID := "9")
      LINK (FromID := "0", ToID := "1")
      LINK (FromID := "1", ToID := "2")
    END_SFC_ROUTINE
  END_PROGRAM
  TASK MainTask (Type := "CONTINUOUS", Priority := 10)
    MainProg;
  END_TASK
END_CONTROLLER
"""


def test_l5x_sfc_parse_render_xref_and_roundtrip() -> None:
    ir = parse_l5x(_SYNTH_SFC_L5X, "synth_sfc.L5X")
    rtn = ir.programs[0].routines[0]
    assert rtn.language == "SFC"
    assert rtn.sfc is not None
    assert len(rtn.sfc.steps) == 4
    assert rtn.sfc.steps[0].initial is True
    assert len(rtn.sfc.steps[1].actions) == 2
    assert rtn.sfc.steps[1].actions[1].preset == "T#3s"
    assert len(rtn.sfc.transitions) == 3
    assert len(rtn.sfc.branches) == 2
    assert len(rtn.sfc.stops) == 1
    assert len(rtn.sfc.links) == 10

    # Cross-reference extraction
    xrefs = build_xref(ir)
    sfc_xrefs = [x for x in xrefs if x.source == "SFC"]
    sfc_tags = {x.tag for x in sfc_xrefs}
    assert {"Step_Idle", "Valve_Out", "Start_Cmd", "Fault_Flag", "Pump_Out", "Tank_Full", "Mix_Done"}.issubset(
        sfc_tags
    )

    # SVG renderer + geometry + valid XML
    layout = layout_sfc(rtn)
    assert_no_sfc_overlaps(layout)
    svg = render_sfc_svg(rtn)
    root = ET.fromstring(svg)
    assert root.attrib.get("class") == "logic-svg sfc-svg"
    assert "sfc-step-init-inner" in svg
    assert "sfc-branch-bar" in svg
    assert "sfc-fb-wire" in svg
    assert ">SFC</text>" in svg
    assert "Step_Idle" in svg
    assert "Tr_Start" in svg

    # L5X round-trip export
    exported = export_l5x(ir)
    ET.fromstring(exported)
    assert "<SFCContent>" in exported
    ir2 = parse_l5x(exported, "roundtrip.L5X")
    rtn2 = ir2.programs[0].routines[0]
    assert rtn2.language == "SFC"
    assert rtn2.sfc is not None
    assert len(rtn2.sfc.steps) == 4
    assert len(rtn2.sfc.transitions) == 3
    assert len(rtn2.sfc.branches) == 2
    assert len(rtn2.sfc.stops) == 1
    assert len(rtn2.sfc.links) == 10

    # HTML dossier includes SFC card
    html_out = export_html_dossier(ir)
    assert "Sequential Function Chart" in html_out
    assert "logic-svg sfc-svg" in html_out


def test_l5k_sfc_routine_parsing() -> None:
    ir = parse_l5k(_SYNTH_SFC_L5K, "synth_sfc.L5K")
    rtn = ir.programs[0].routines[0]
    assert rtn.language == "SFC"
    assert rtn.sfc is not None
    assert len(rtn.sfc.steps) == 2
    assert rtn.sfc.steps[0].initial is True
    assert len(rtn.sfc.steps[0].actions) == 1
    assert rtn.sfc.steps[0].actions[0].body == "Done_Bit := FALSE;"
    assert len(rtn.sfc.transitions) == 1
    assert rtn.sfc.transitions[0].condition == "Start_PB"
    assert len(rtn.sfc.branches) == 1
    assert rtn.sfc.branches[0].legs == ["4", "5"]
    assert len(rtn.sfc.stops) == 1
    assert len(rtn.sfc.links) == 2

    svg = render_sfc_svg(rtn)
    ET.fromstring(svg)


def test_sfc_svg_strips_xml_control_chars() -> None:
    from open_ab.ir.model import (
        RoutineInfo,
        SfcActionInfo,
        SfcChartInfo,
        SfcLinkInfo,
        SfcStepInfo,
        SfcTransitionInfo,
    )

    rtn = RoutineInfo(
        name="Ctrl\x00Test",
        language="SFC",
        sfc=SfcChartInfo(
            steps=[
                SfcStepInfo(
                    id="0",
                    operand="Step\x08_0",
                    initial=True,
                    actions=[SfcActionInfo(id="0", operand="Act\x0c_0", qualifier="N", body="X\x01 := 1;")],
                )
            ],
            transitions=[SfcTransitionInfo(id="1", operand="Tr\x02_1", condition="Start\x00 AND Run")],
            links=[SfcLinkInfo(from_id="0", to_id="1")],
        ),
    )
    svg = render_sfc_svg(rtn)
    ET.fromstring(svg)


def test_segmented_language_toggles_and_converters() -> None:
    import tempfile
    from pathlib import Path

    from open_ab.demos.generator import generate_demo_1
    from open_ab.ladder.lang_convert import (
        fbd_routine_to_st,
        rung_to_fbd_routine,
        rung_to_st,
        sfc_routine_to_st,
    )
    from open_ab.ladder.svg_fbd import render_fbd_svg

    # RLL -> FBD SVG parses cleanly with zero XML errors
    nt = "[XIC(Start_PB),XIC(Line_Running)]XIO(Stop_PB)OTE(Line_Running);"
    fbd_rtn = rung_to_fbd_routine(nt, rung_number=0, comment="Start/stop seal-in")
    fbd_svg = render_fbd_svg(fbd_rtn)
    ET.fromstring(fbd_svg)

    # RLL -> ST emits expected IEC 61131-3 ST expression
    st_code = rung_to_st(nt, rung_number=0, comment="Start/stop seal-in")
    assert "Line_Running :=" in st_code
    assert "NOT Stop_PB" in st_code
    assert "OR" in st_code

    # Demo 1 dossier includes global bar and per-card toggles for RLL, FBD, and SFC
    with tempfile.TemporaryDirectory() as td:
        demo_path = generate_demo_1(Path(td))
        ir = parse_l5x(demo_path.read_text(encoding="utf-8"), demo_path.name)
        doc = export_html_dossier(ir)

    assert 'id="bulk-view-toggle"' in doc
    assert 'id="compact-bulk-view-toggle"' in doc
    assert 'data-bulk-view="default"' in doc
    assert 'data-bulk-view="lad"' in doc
    assert 'data-bulk-view="fbd"' in doc
    assert 'data-bulk-view="st"' in doc
    assert 'data-card-view="lad"' in doc
    assert 'data-card-view="fbd"' in doc
    assert 'data-card-view="sfc"' in doc
    assert 'data-card-view="st"' in doc
    assert 'data-i18n="sfcCardTitle"' in doc
    assert 'data-i18n="sfcInitialStep"' in doc
    assert 'data-i18n="sfcStep"' in doc
    assert 'data-i18n="sfcTransition"' in doc
    assert "Paso Inicial" in doc
    assert "Transición" in doc
    assert "Gráfico Secuencial (SFC)" in doc

    # FBD -> ST and SFC -> ST produce readable ST listings
    fbd_prog_rtn = next(r for r in ir.programs[0].routines if r.language == "FBD")
    sfc_prog_rtn = next(r for r in ir.programs[0].routines if r.language == "SFC")
    assert "Actual_Speed_RPM :=" in fbd_routine_to_st(fbd_prog_rtn)
    sfc_st = sfc_routine_to_st(sfc_prog_rtn)
    assert "STEP Step_Idle INITIAL:" in sfc_st
    assert "TRANSITION Tr_Start:" in sfc_st
