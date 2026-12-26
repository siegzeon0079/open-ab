"""Synthetic clean-room unit tests for all open_ab.parsers modules."""

from __future__ import annotations

import io
import struct
import zipfile
from pathlib import Path

from open_ab.containers.faircom import build_acd_bytes, pack_fafa_record
from open_ab.containers.lzf import compress_lzf
from open_ab.containers.ole2 import write_ole2_bytes
from open_ab.parsers import (
    SLC_OPCODES,
    detect_format,
    parse_acd,
    parse_crimson3_stub,
    parse_file,
    parse_l5k,
    parse_l5x,
    parse_rss,
    parse_slc_text,
    parse_sy5_symbols,
)


def test_l5x_controller_safety_motion_and_languages() -> None:
    xml = """<?xml version="1.0" encoding="UTF-8"?>
<RSLogix5000Content TargetType="Controller" SoftwareRevision="33.00">
  <Controller Name="LineCtrl" ProcessorType="1756-L83E" MajorRev="33" MinorRev="11">
    <Description>Synthetic bottling line controller</Description>
    <Modules>
      <Module Name="Local" CatalogNumber="1756-L83E" Major="33" Minor="11">
        <Ports><Port Id="1" Address="0" Type="ICP"/></Ports>
      </Module>
      <Module Name="SafetyIO" CatalogNumber="1791DS-IB8XOBV4" Major="4" Minor="1">
        <Ports><Port Id="1" Address="192.168.1.50" Type="Ethernet"/></Ports>
      </Module>
      <Module Name="KinetixDrive" CatalogNumber="2198-H015-ERS" Major="12" Minor="1">
        <Ports><Port Id="1" Address="192.168.1.60" Type="Ethernet"/></Ports>
      </Module>
    </Modules>
    <Tags>
      <Tag Name="MainGroup" DataType="MOTION_GROUP"/>
      <Tag Name="Axis_Filler" DataType="AXIS_CIP_DRIVE"/>
      <Tag Name="StartPB" DataType="BOOL"/>
      <Tag Name="RunLamp" DataType="BOOL" AliasFor="Local:1:O.Data.0"/>
    </Tags>
    <AddOnInstructionDefinitions>
      <AddOnInstructionDefinition Name="AOI_Valve" Revision="1.0" Vendor="OpenAB">
        <Parameters>
          <Parameter Name="CmdOpen" DataType="BOOL"/>
        </Parameters>
        <LocalTags>
          <LocalTag Name="LatchBit" DataType="BOOL"/>
        </LocalTags>
        <Routines>
          <Routine Name="Logic" Type="RLL">
            <RLLContent>
              <Rung Number="0"><Text>XIC(CmdOpen)OTE(LatchBit);</Text></Rung>
            </RLLContent>
          </Routine>
        </Routines>
      </AddOnInstructionDefinition>
    </AddOnInstructionDefinitions>
    <Programs>
      <Program Name="MainProgram" MainRoutineName="MainRLL">
        <Routines>
          <Routine Name="MainRLL" Type="RLL">
            <RLLContent>
              <Rung Number="0">
                <Comment>Start and enable axis</Comment>
                <Text>XIC(StartPB)[MSO(Axis_Filler),MAM(Axis_Filler,0,100.0,50.0,50.0)];</Text>
              </Rung>
            </RLLContent>
          </Routine>
          <Routine Name="CalcST" Type="ST">
            <STContent>
              <Line Number="0">MAJ(Axis_Filler, 0, 25.0);</Line>
              <Line Number="1">RunLamp := StartPB;</Line>
            </STContent>
          </Routine>
          <Routine Name="LoopFBD" Type="FBD">
            <FBDContent>
              <Sheet Number="1">
                <IRef ID="1" Operand="StartPB" X="10" Y="20"/>
                <Block ID="2" Type="ADD" X="100" Y="20"/>
                <Wire FromID="1" ToID="2" ToParam="SourceA"/>
              </Sheet>
            </FBDContent>
          </Routine>
          <Routine Name="SeqSFC" Type="SFC">
            <SFCContent>
              <Step ID="0" Name="Step_Idle"/>
              <Transition ID="1" Name="Tran_Start"/>
            </SFCContent>
          </Routine>
        </Routines>
      </Program>
      <Program Name="SafetyProg" MainRoutineName="SafetyMain" Class="Safety">
        <Routines>
          <Routine Name="SafetyMain" Type="RLL">
            <RLLContent>
              <Rung Number="0"><Text>XIC(EStopOK)OTE(SafeOut);</Text></Rung>
            </RLLContent>
          </Routine>
        </Routines>
      </Program>
    </Programs>
    <Tasks>
      <Task Name="MainTask" Type="CONTINUOUS" Priority="10" Watchdog="500">
        <ScheduledPrograms><ScheduledProgram Name="MainProgram"/></ScheduledPrograms>
      </Task>
      <Task Name="SafetyTask" Type="PERIODIC" Rate="20" Priority="1" Watchdog="100" Class="Safety">
        <ScheduledPrograms><ScheduledProgram Name="SafetyProg"/></ScheduledPrograms>
      </Task>
    </Tasks>
  </Controller>
</RSLogix5000Content>"""
    ir = parse_l5x(xml, source_name="line.L5X")
    assert ir.format_id == "l5x"
    assert ir.controller.name == "LineCtrl"
    assert ir.controller.family == "GuardLogix"
    assert len(ir.tasks) == 2
    assert any(t.is_safety and t.name == "SafetyTask" for t in ir.tasks)
    assert any(h.is_safety and h.catalog_number == "1791DS-IB8XOBV4" for h in ir.hardware)
    assert len(ir.aois) == 1
    assert ir.aois[0].name == "AOI_Valve"
    assert len(ir.motion_axes) == 1
    axis = ir.motion_axes[0]
    assert axis.name == "Axis_Filler"
    assert axis.motion_group == "MainGroup"
    assert set(axis.instructions) == {"MSO", "MAM", "MAJ"}
    langs = {r.language for r in ir.programs[0].routines}
    assert langs == {"RLL", "ST", "FBD", "SFC"}


def test_l5x_optional_target_name_and_all_target_types() -> None:
    aoi_xml = """<RSLogix5000Content TargetType="AddOnInstructionDefinition">
      <Controller><AddOnInstructionDefinitions>
        <AddOnInstructionDefinition Name="AOI_NoTargetName" Revision="1.0"/>
      </AddOnInstructionDefinitions></Controller>
    </RSLogix5000Content>"""
    ir_aoi = parse_l5x(aoi_xml, source_name="fallback.L5X")
    assert ir_aoi.controller.name == "AOI_NoTargetName"
    assert ir_aoi.aois[0].name == "AOI_NoTargetName"

    rout_xml = """<RSLogix5000Content TargetType="Routine">
      <Controller><Routine Name="SoloRoutine" Type="RLL">
        <RLLContent><Rung Number="0"><Text>XIC(A)OTE(B);</Text></Rung></RLLContent>
      </Routine></Controller>
    </RSLogix5000Content>"""
    ir_rout = parse_l5x(rout_xml, source_name="solo.L5X")
    assert ir_rout.controller.name == "SoloRoutine"
    assert len(ir_rout.all_routines()) == 1

    rung_xml = """<RSLogix5000Content TargetType="Rung">
      <Controller><RLLContent><Rung Number="3"><Text>XIC(In1)OTE(Out1);</Text></Rung></RLLContent></Controller>
    </RSLogix5000Content>"""
    ir_rung = parse_l5x(rung_xml, source_name="single_rung.L5X")
    assert ir_rung.controller.name == "single_rung"
    assert ir_rung.all_routines()[0].rungs[0].number == 3
    assert ir_rung.all_routines()[0].rungs[0].neutral_text == "XIC(In1)OTE(Out1);"


def _make_comp_v12(obj_id: int, parent_id: int, name: str, class_id: int) -> bytes:
    buf = bytearray(0x70)
    struct.pack_into("<II", buf, 8, obj_id, parent_id)
    enc = name.encode("utf-16le")
    buf[0x10 : 0x10 + len(enc)] = enc
    struct.pack_into("<H", buf, 0x64, class_id)
    return pack_fafa_record(bytes(buf))


def _make_comp_v24(obj_id: int, parent_id: int, name: str, class_id: int) -> bytes:
    buf = bytearray(0xD0)
    struct.pack_into("<II", buf, 12, obj_id, parent_id)
    enc = name.encode("utf-16le")
    buf[0x14 : 0x14 + len(enc)] = enc
    struct.pack_into("<H", buf, 0x9A, class_id)
    struct.pack_into("<H", buf, 0xCA, class_id)
    return pack_fafa_record(bytes(buf))


def test_acd_v18_fallback_obj_refs_st_and_fbd() -> None:
    comps = _make_comp_v12(0x1001, 0, "MotorStart", 0x66) + _make_comp_v12(0x1002, 0, "MotorRun", 0x66) + _make_comp_v12(0x2001, 0, "CalcST", 0x70)
    # v18.00 fallback: no "Rung NT" marker, just ;-terminated UTF-16LE rung
    rung_payload = "XIC(@00001001@)OTE(@00001002@);".encode("utf-16le")
    sb_fbd = pack_fafa_record(struct.pack("<H", 0x0011) + "Wire1".encode("utf-16le"))
    sb_region = pack_fafa_record(rung_payload) + sb_fbd

    st_payload = struct.pack("<HI", 0x07D1, 0x2001) + "@00001002@ := @00001001@;".encode("utf-16le")
    nameless = pack_fafa_record(st_payload) + pack_fafa_record(struct.pack("<H", 0x0007) + "InRef".encode("utf-16le"))
    tagxml = b'<Controller Name="VatCtrl"><Tags><Tag Name="MotorStart" DataType="BOOL"/></Tags></Controller>'

    acd_bytes = build_acd_bytes(
        {"Comps.Dat": comps, "SbRegion.Dat": sb_region, "Nameless.Dat": nameless, "TagInfo.XML": tagxml},
        build_ver=18,
    )
    ir = parse_acd(acd_bytes, source_name="vat_v18.ACD")
    assert ir.metadata["schema_version"] == "v12-v20"
    assert ir.controller.name == "VatCtrl"
    rll = next(r for r in ir.all_routines() if r.language == "RLL")
    assert rll.rungs[0].neutral_text == "XIC(MotorStart)OTE(MotorRun);"
    st = next(r for r in ir.all_routines() if r.language == "ST")
    assert st.name == "CalcST"
    assert st.st_lines[0] == "MotorRun := MotorStart;"
    fbd = next(r for r in ir.all_routines() if r.language == "FBD")
    assert {e["kind"] for e in fbd.fbd_elements} == {"WIRE", "IREF"}


def test_acd_v21_ports_v24_schema_and_wrapped_oa004() -> None:
    comps_v21 = _make_comp_v12(10, 0, "ValveCmd", 0x66) + b'<Port Id="1" Type="Ethernet" Address="10.0.0.5"/>'
    acd_v21 = build_acd_bytes({"Comps.Dat": comps_v21}, build_ver=21)
    ir_v21 = parse_acd(acd_v21, source_name="cell_v21.ACD")
    assert ir_v21.metadata["schema_version"] == "v21"
    assert len(ir_v21.hardware) == 1
    assert ir_v21.hardware[0].rack_slot_addr == "10.0.0.5"

    comps_v24 = _make_comp_v24(0x55, 0, "PumpOn", 0x66)
    wrapped_sb = b"\xaa\x96\xaa\x0a" + b"protected-bytes" + b"UiU"
    tagxml = b'<Controller Name="PlantV33"><Tags><Tag Name="PumpOn" DataType="BOOL"/></Tags></Controller>'
    acd_v33 = build_acd_bytes(
        {"Comps.Dat": comps_v24, "SbRegion.Dat": wrapped_sb, "TagInfo.XML": tagxml},
        build_ver=33,
    )
    ir_v33 = parse_acd(acd_v33, source_name="plant_v33.ACD")
    assert ir_v33.metadata["schema_version"] == "v24-v37"
    assert any(d.code == "OA004" for d in ir_v33.diagnostics)
    assert len(ir_v33.tags) == 1


def test_l5k_parser_with_fbd() -> None:
    l5k = """
IE_VER := 2.24;
CONTROLLER MixCtrl (ProcessorType := "1756-L73", Major := 24, Minor := 11)
  TAG
    StartBtn : BOOL (Description := "Start button");
    TankLevel : REAL;
  END_TAG
  MODULE Local (CatalogNumber := "1756-L73", Slot := 0)
  END_MODULE
  PROGRAM MainProg (Main := "MainRoutine")
    ROUTINE MainRoutine
      N: XIC(StartBtn)OTE(MotorOut);
    END_ROUTINE
    FBD_ROUTINE ScaleFBD
      SHEET (Number := 1)
        IREF (ID := 0, Operand := TankLevel);
        ADD_BLOCK (ID := 1, Operand := AddTag);
        OREF (ID := 2, Operand := OutLevel);
        WIRE (FromID := 0, ToID := 1);
      END_SHEET
    END_FBD_ROUTINE
  END_PROGRAM
  TASK MainTask (Type := CONTINUOUS, Priority := 10)
    MainProg;
  END_TASK
END_CONTROLLER
"""
    ir = parse_l5k(l5k, source_name="mix.L5K")
    assert ir.format_id == "l5k"
    assert ir.metadata["ie_ver"] == "2.24"
    assert ir.controller.name == "MixCtrl"
    assert len(ir.tags) == 2
    assert len(ir.hardware) == 1
    assert ir.programs[0].task == "MainTask"
    fbd = next(r for r in ir.all_routines() if r.language == "FBD")
    kinds = {e["kind"] for e in fbd.fbd_elements}
    assert {"SHEET", "IREF", "ADD_BLOCK", "OREF", "WIRE"}.issubset(kinds)


def test_slc_opcodes_complete_and_parse_rss() -> None:
    assert len(SLC_OPCODES) == 57
    assert SLC_OPCODES[0x0E] == "TOF"
    assert SLC_OPCODES[0x0F] == "TON"
    assert SLC_OPCODES[0x10] == "RTO"
    assert SLC_OPCODES[0x54] == "RTO/TOF"
    assert SLC_OPCODES[0x56] == "TON"
    assert SLC_OPCODES[0xA7] == "TON"
    assert SLC_OPCODES[0x9C] == "MSG"
    assert SLC_OPCODES[0xB0] == "RCP"
    assert SLC_OPCODES[0xB2] == "LCD"
    assert SLC_OPCODES[0x09] == "RET/AFI/NOP"
    assert SLC_OPCODES[0x23] == "AND"
    assert SLC_OPCODES[0xAE] == "CPW"

    ole_bytes = write_ole2_bytes(
        {
            "PROJECT": b"1747-L552 SLC 5/05",
            "CIns": b"\x01\x0f\x03 SOR XIC I:0/0 OTE O:0/0 EOR",
            "SYMBOLS": b"I:0/0,StartPB,Main start button\nO:0/0,MotorCoil,Kiln fan\n",
        }
    )
    ir = parse_rss(ole_bytes, source_name="kiln.RSS")
    assert ir.format_id == "rss"
    assert ir.controller.processor_type == "1747-L552"
    assert len(ir.all_routines()[0].rungs) == 1
    assert len(ir.tags) == 2
    assert "TON" in ir.metadata["opcodes_seen"]


def test_slc_text_sy5_crimson3_and_detector_zip(tmp_path: Path) -> None:
    slc_text = """
PROJECT "KilnFurnace"
PROCESSOR "1747-L552"
LADDER "LAD 2"
SOR XIC I:0/0 TON T4:0 0.01 500 0 EOR
SOR BST XIC B3:0/0 NXB XIC I:0/1 BND OTE O:0/0 EOR
"""
    sy5_text = """
I:0/0,0,StartPB,"Start pushbutton"
B3:0/0,0,RunPerm,"Run permissive"
N7:0,0,TempSP,"Kiln setpoint"
C5:0,0,BatchCnt,"Batch counter"
"""
    ir = parse_slc_text(slc_text, sy5_text=sy5_text, source_name="kiln.SLC")
    assert ir.controller.name == "KilnFurnace"
    assert len(ir.tags) == 4
    assert len(ir.all_routines()[0].rungs) == 2
    assert len(parse_sy5_symbols(sy5_text)) == 4

    cd3_xml = b'<Display Name="KilnHMI" Width="800" Height="480"><NumericDisplay Name="SP" Caption="N7:0"/><Indicator Name="Run" Caption="B3:0/0"/><NumericDisplay Name="Cnt" Caption="C5:0"/></Display>'
    cd3_bytes = b"CRIMSON3_HDR_22_BYTES!" + compress_lzf(cd3_xml)
    screen = parse_crimson3_stub(cd3_bytes, source_name="kiln.cd3")
    assert screen.hmi_family == "Crimson 3.0"
    assert screen.name == "KilnHMI"
    assert set(screen.tag_refs) == {"N7:0", "B3:0/0", "C5:0"}

    zip_path = tmp_path / "03_kiln_bundle.zip"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("kiln.SLC", slc_text)
        zf.writestr("kiln.SY5", sy5_text)
        zf.writestr("kiln.cd3", cd3_bytes)
    zip_path.write_bytes(buf.getvalue())

    assert detect_format(zip_path) == "zip"
    bundle_ir = parse_file(zip_path)
    assert bundle_ir.format_id == "slc"
    assert len(bundle_ir.hmi_screens) == 1
    assert set(bundle_ir.hmi_screens[0].tag_refs) == {"N7:0", "B3:0/0", "C5:0"}
