"""Deterministic 100% synthetic clean-room demo archive generator."""

from __future__ import annotations

import zipfile
from pathlib import Path

from open_ab.containers.lzf import compress_lzf
from open_ab.parsers.drive_pf525 import build_pf525_iuux_bytes

_DEMO_1_L5X = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<RSLogix5000Content SchemaRevision="1.0" SoftwareRevision="33.00" TargetName="BottlingLine_PLC" TargetType="Controller" ContainsContext="false" Owner="open-ab" ExportDate="2026-01-15T00:00:00Z">
  <Controller Use="Target" Name="BottlingLine_PLC" ProcessorType="1756-L83E" MajorRev="33" MinorRev="11">
    <Description><![CDATA[Synthetic ControlLogix + GuardLogix + Kinetix bottling line demo]]></Description>
    <Modules>
      <Module Name="Local" CatalogNumber="1756-L83E" Vendor="1" ProductType="14" ProductCode="166" Major="33" Minor="11" ParentModule="Local" ParentModPortId="1" Inhibited="false">
        <Ports>
          <Port Id="1" Address="0" Type="ICP" Upstream="false"/>
        </Ports>
      </Module>
      <Module Name="ENet_Plant" CatalogNumber="1756-EN2T" Vendor="1" ProductType="12" ProductCode="166" Major="11" Minor="3" ParentModule="Local" ParentModPortId="1" Inhibited="false">
        <Ports>
          <Port Id="1" Address="1" Type="ICP" Upstream="true"/>
          <Port Id="2" Address="192.168.10.20" Type="Ethernet" Upstream="false"/>
        </Ports>
      </Module>
      <Module Name="Kinetix_Filler" CatalogNumber="2198-H015-ERS" Vendor="1" ProductType="37" ProductCode="2" Major="12" Minor="1" ParentModule="ENet_Plant" ParentModPortId="2" Inhibited="false">
        <Ports>
          <Port Id="1" Address="192.168.10.41" Type="Ethernet" Upstream="true"/>
        </Ports>
      </Module>
      <Module Name="GuardIO_Zone1" CatalogNumber="1791DS-IB8XOBV4" Vendor="1" ProductType="102" ProductCode="4" Major="2" Minor="4" ParentModule="ENet_Plant" ParentModPortId="2" Inhibited="false" SafetyEnabled="true">
        <Description><![CDATA[CAT4 Safety I/O block for E-Stop and Light Curtain]]></Description>
        <Ports>
          <Port Id="1" Address="192.168.10.52" Type="Ethernet" Upstream="true"/>
        </Ports>
      </Module>
    </Modules>
    <AddOnInstructionDefinitions>
      <AddOnInstructionDefinition Name="AOI_ValveInterlock" Revision="1.2" Vendor="open-ab Synthetic" ExecutePrescan="false" ExecutePostscan="false" ExecuteEnableInFalse="false">
        <Description><![CDATA[Reusable valve interlock checking open request, permissive, and fault]]></Description>
        <Parameters>
          <Parameter Name="EnableIn" TagType="Base" DataType="BOOL" Usage="Input" Required="false" Visible="false"/>
          <Parameter Name="EnableOut" TagType="Base" DataType="BOOL" Usage="Output" Required="false" Visible="false"/>
          <Parameter Name="CmdOpen" TagType="Base" DataType="BOOL" Usage="Input" Required="true" Visible="true"/>
          <Parameter Name="Permissive" TagType="Base" DataType="BOOL" Usage="Input" Required="true" Visible="true"/>
          <Parameter Name="FaultIn" TagType="Base" DataType="BOOL" Usage="Input" Required="true" Visible="true"/>
          <Parameter Name="ValveOut" TagType="Base" DataType="BOOL" Usage="Output" Required="true" Visible="true"/>
        </Parameters>
        <LocalTags>
          <LocalTag Name="InterlockOK" DataType="BOOL"/>
        </LocalTags>
        <Routines>
          <Routine Name="Logic" Type="RLL">
            <RLLContent>
              <Rung Number="0" Type="N">
                <Comment><![CDATA[Evaluate valve permissive and fault state]]></Comment>
                <Text><![CDATA[XIC(Permissive)XIO(FaultIn)OTE(InterlockOK);]]></Text>
              </Rung>
              <Rung Number="1" Type="N">
                <Comment><![CDATA[Drive valve output when commanded and interlocked]]></Comment>
                <Text><![CDATA[XIC(CmdOpen)XIC(InterlockOK)OTE(ValveOut);]]></Text>
              </Rung>
            </RLLContent>
          </Routine>
        </Routines>
      </AddOnInstructionDefinition>
    </AddOnInstructionDefinitions>
    <Tags>
      <Tag Name="MG_Bottling" TagType="Base" DataType="MOTION_GROUP"/>
      <Tag Name="Axis_RotaryFiller" TagType="Base" DataType="AXIS_CIP_DRIVE">
        <Description><![CDATA[Primary rotary filler indexing servo axis]]></Description>
      </Tag>
      <Tag Name="Start_PB" TagType="Base" DataType="BOOL">
        <Description><![CDATA[Operator start pushbutton]]></Description>
      </Tag>
      <Tag Name="Stop_PB" TagType="Base" DataType="BOOL">
        <Description><![CDATA[Operator stop pushbutton]]></Description>
      </Tag>
      <Tag Name="Line_Running" TagType="Base" DataType="BOOL">
        <Description><![CDATA[Bottling line run seal-in bit]]></Description>
      </Tag>
      <Tag Name="Filler_Ready" TagType="Base" DataType="BOOL"/>
      <Tag Name="Filler_Fault" TagType="Base" DataType="BOOL"/>
      <Tag Name="Infeed_Valve_Cmd" TagType="Base" DataType="BOOL"/>
      <Tag Name="Infeed_Valve_Out" TagType="Base" DataType="BOOL"/>
      <Tag Name="Bottle_Count" TagType="Base" DataType="DINT"/>
      <Tag Name="Target_Speed_RPM" TagType="Base" DataType="REAL"/>
      <Tag Name="Actual_Speed_RPM" TagType="Base" DataType="REAL"/>
      <Tag Name="Speed_Trim" TagType="Base" DataType="REAL"/>
      <Tag Name="Filler_MSO_Ctrl" TagType="Base" DataType="MOTION_INSTRUCTION"/>
      <Tag Name="Filler_MAM_Ctrl" TagType="Base" DataType="MOTION_INSTRUCTION"/>
      <Tag Name="Filler_MAJ_Ctrl" TagType="Base" DataType="MOTION_INSTRUCTION"/>
      <Tag Name="EStop_Ch1" TagType="Base" DataType="BOOL" Class="Safety">
        <Description><![CDATA[GuardLogix dual-channel E-Stop channel 1]]></Description>
      </Tag>
      <Tag Name="EStop_Ch2" TagType="Base" DataType="BOOL" Class="Safety">
        <Description><![CDATA[GuardLogix dual-channel E-Stop channel 2]]></Description>
      </Tag>
      <Tag Name="LightCurtain_CAT4" TagType="Base" DataType="BOOL" Class="Safety">
        <Description><![CDATA[CAT4 optical light curtain OSSD OK signal]]></Description>
      </Tag>
      <Tag Name="Safety_Reset_PB" TagType="Base" DataType="BOOL" Class="Safety"/>
      <Tag Name="Safe_Zone_OK" TagType="Base" DataType="BOOL" Class="Safety"/>
      <Tag Name="Filler_Valve_AOI" TagType="Base" DataType="AOI_ValveInterlock"/>
      <Tag Name="Spare_Diagnostic_Tag" TagType="Base" DataType="DINT">
        <Description><![CDATA[Intentionally unused tag to demonstrate OA003 lint]]></Description>
      </Tag>
    </Tags>
    <Programs>
      <Program Name="MainProgram" MainRoutineName="MainRoutine" Class="Standard">
        <Description><![CDATA[Bottling line standard coordination logic]]></Description>
        <Routines>
          <Routine Name="MainRoutine" Type="RLL">
            <RLLContent>
              <Rung Number="0" Type="N">
                <Comment><![CDATA[Line start/stop seal-in circuit with GuardLogix safety permissive]]></Comment>
                <Text><![CDATA[[XIC(Start_PB),XIC(Line_Running)]XIO(Stop_PB)XIC(Safe_Zone_OK)OTE(Line_Running);]]></Text>
              </Rung>
              <Rung Number="1" Type="N">
                <Comment><![CDATA[Call AOI_ValveInterlock for the main filler infeed valve]]></Comment>
                <Text><![CDATA[XIC(Line_Running)AOI_ValveInterlock(Filler_Valve_AOI,Infeed_Valve_Cmd,Filler_Ready,Filler_Fault,Infeed_Valve_Out);]]></Text>
              </Rung>
              <Rung Number="2" Type="N">
                <Comment><![CDATA[Enable and command Kinetix rotary filler servo axis]]></Comment>
                <Text><![CDATA[XIC(Line_Running)[MSO(Axis_RotaryFiller,Filler_MSO_Ctrl),MAM(Axis_RotaryFiller,Filler_MAM_Ctrl,0,360.0,120.0,0,0,0,0,0,0,0,0,0,0,0,0,0),MAJ(Axis_RotaryFiller,Filler_MAJ_Ctrl,1,60.0,0,100.0,0,100.0,0,0,0,0,0,0,0,0)];]]></Text>
              </Rung>
            </RLLContent>
          </Routine>
          <Routine Name="SpeedCalc" Type="ST">
            <STContent>
              <Line Number="0"><![CDATA[// Compute trimmed target speed for rotary filler]]></Line>
              <Line Number="1"><![CDATA[IF Line_Running AND Safe_Zone_OK THEN]]></Line>
              <Line Number="2"><![CDATA[  Actual_Speed_RPM := Target_Speed_RPM + Speed_Trim;]]></Line>
              <Line Number="3"><![CDATA[ELSE]]></Line>
              <Line Number="4"><![CDATA[  Actual_Speed_RPM := 0.0;]]></Line>
              <Line Number="5"><![CDATA[END_IF;]]></Line>
            </STContent>
          </Routine>
          <Routine Name="FlowLoop" Type="FBD">
            <FBDContent SheetSize="B" SheetOrientation="Landscape">
              <Sheet Number="1">
                <IRef ID="0" X="100" Y="120" Operand="Target_Speed_RPM"/>
                <IRef ID="1" X="100" Y="180" Operand="Speed_Trim"/>
                <Block Type="ADD" ID="2" X="280" Y="120" Operand="ADD_01" VisiblePins="SourceA SourceB Dest"/>
                <ORef ID="3" X="460" Y="140" Operand="Actual_Speed_RPM"/>
                <Wire FromID="0" ToID="2" ToParam="SourceA"/>
                <Wire FromID="1" ToID="2" ToParam="SourceB"/>
                <Wire FromID="2" FromParam="Dest" ToID="3"/>
              </Sheet>
            </FBDContent>
          </Routine>
        </Routines>
      </Program>
      <Program Name="SafetyProgram" MainRoutineName="SafetyMain" Class="Safety">
        <Description><![CDATA[GuardLogix CAT4 E-Stop and light curtain monitoring]]></Description>
        <Routines>
          <Routine Name="SafetyMain" Type="RLL">
            <RLLContent>
              <Rung Number="0" Type="N">
                <Comment><![CDATA[Evaluate dual-channel E-Stop and CAT4 light curtain]]></Comment>
                <Text><![CDATA[XIC(EStop_Ch1)XIC(EStop_Ch2)XIC(LightCurtain_CAT4)OTE(Safe_Zone_OK);]]></Text>
              </Rung>
              <Rung Number="1" Type="N">
                <Comment><![CDATA[Require safety reset when zone drops out]]></Comment>
                <Text><![CDATA[XIC(Safety_Reset_PB)XIO(Filler_Fault)OTE(Filler_Ready);]]></Text>
              </Rung>
            </RLLContent>
          </Routine>
        </Routines>
      </Program>
    </Programs>
    <Tasks>
      <Task Name="MainTask" Type="CONTINUOUS" Priority="10" Watchdog="500" DisableUpdateOutputs="false" InhibitTask="false">
        <ScheduledPrograms>
          <ScheduledProgram Name="MainProgram"/>
        </ScheduledPrograms>
      </Task>
      <Task Name="SafetyTask" Type="PERIODIC" Rate="20" Priority="1" Watchdog="20" Class="Safety" DisableUpdateOutputs="false" InhibitTask="false">
        <ScheduledPrograms>
          <ScheduledProgram Name="SafetyProgram"/>
        </ScheduledPrograms>
      </Task>
    </Tasks>
  </Controller>
</RSLogix5000Content>
"""

_DEMO_3_SLC = """PROJECT KILN_FURNACE_SLC505
PROCESSOR 1747-L552
RUNG 0:0
COMMENT Kiln start/stop circuit with split-timebase TON preheat timer
SOR XIC I:0/0 BST XIC B3:0/0 NXB XIC B3:0/1 BND XIO I:0/1 OTE B3:0/0 EOR
RUNG 0:1
COMMENT Split-timebase 0.01s TON preheat delay
SOR XIC B3:0/0 TON T4:0 0.01 1200 0 EOR
RUNG 0:2
COMMENT Split-timebase 1.0s TOF purge fan cooldown and RTO burner runtime
SOR XIC T4:0/DN BST TOF T4:1 1.0 60 0 NXB RTO T4:2 0.01 3000 0 BND EOR
RUNG 0:3
COMMENT Scale thermocouple analog input and advance batch sequencer
SOR XIC T4:0/DN BST SCP I:1.0 0 32767 0 1200 N7:0 NXB SQO #B3:10 00FF O:2.0 R6:0 4 0 BND EOR
RUNG 0:4
COMMENT Count completed kiln firing cycles
SOR XIC T4:0/DN CTU C5:0 100 0 EOR
END
"""

_DEMO_3_SY5 = """I:0/0\tStart_PB\tKiln operator start button
I:0/1\tStop_PB\tKiln operator stop button
B3:0/0\tKiln_Running\tKiln active run latch
B3:0/1\tKiln_AutoPermissive\tAuto mode permissive bit
T4:0\tPreheat_TON\t0.01s preheat timer
T4:1\tPurge_TOF\t1.0s post-purge cooldown timer
T4:2\tBurner_RTO\t0.01s retentive burner runtime timer
N7:0\tKiln_Temp_C\tScaled kiln temperature in degrees C
C5:0\tBatch_Counter\tCompleted kiln firing batch counter
R6:0\tSeq_Control\tKiln zone sequencer control
O:2.0\tHeater_Bank_Out\tZone heater output word
"""

_DEMO_3_CD3_XML = """<?xml version="1.0" encoding="utf-8"?>
<Crimson3Project name="Kiln_HMI" model="G307K2">
  <Tags>
    <Tag name="Kiln_Temp_C" source="N7:0" type="Integer"/>
    <Tag name="Kiln_Running" source="B3:0/0" type="Flag"/>
    <Tag name="Batch_Counter" source="C5:0" type="Integer"/>
  </Tags>
  <Pages>
    <Page name="Kiln_Overview" width="800" height="480">
      <Widget name="TempGauge" type="NumericDisplay" x="120" y="90" w="180" h="48" caption="Kiln Temp (C)" tag="N7:0"/>
      <Widget name="RunIndicator" type="Indicator" x="340" y="90" w="140" h="48" caption="Kiln Running" tag="B3:0/0"/>
      <Widget name="BatchDisplay" type="NumericDisplay" x="520" y="90" w="160" h="48" caption="Batch Count" tag="C5:0"/>
    </Page>
  </Pages>
</Crimson3Project>
"""

# 22-byte synthetic Crimson 3 literal header preceding the LZF-compressed payload.
_CD3_HEADER_PREFIX = b"CD3_OPEN_AB_SYNTH_V30\x00"


def generate_demo_1(out_dir: Path) -> Path:
    """Generate 01_bottling_line_logix.L5X (ControlLogix + GuardLogix + Kinetix)."""
    target_dir = Path(out_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    out_path = target_dir / "01_bottling_line_logix.L5X"
    out_path.write_text(_DEMO_1_L5X, encoding="utf-8")
    return out_path


def generate_demo_2(out_dir: Path) -> Path:
    """Demo 2 (Studio 5000 + FactoryTalk Optix) placeholder."""
    raise NotImplementedError("Scheduled for v0.2.0/v0.3.0")


def generate_demo_3(out_dir: Path) -> Path:
    """Generate 03_kiln_furnace_slc500.zip (.SLC + .SY5 + LZF-compressed .cd3)."""
    target_dir = Path(out_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    out_path = target_dir / "03_kiln_furnace_slc500.zip"

    assert len(_CD3_HEADER_PREFIX) == 22
    cd3_blob = _CD3_HEADER_PREFIX + compress_lzf(_DEMO_3_CD3_XML.encode("utf-8"))

    with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("Kiln_Furnace.SLC", _DEMO_3_SLC.encode("utf-8"))
        zf.writestr("Kiln_Furnace.SY5", _DEMO_3_SY5.encode("utf-8"))
        zf.writestr("Kiln_HMI.cd3", cd3_blob)

    return out_path


_DEMO_4_CCWSLN = """Microsoft Visual Studio Solution File, Format Version 12.00
Project("{00000000-0000-0000-0000-000000000001}") = "GrainSilo_M850", "controller\\Controller\\Micro850\\Micro850\\GrainSilo_M850.ccwproj", "{00000000-0000-0000-0000-000000000002}"
EndProject
"""

_DEMO_4_SILO_FILL_LD = """#info= QLD
SOR XIC(Silo_Start_PB) XIO(Silo_High_Level) OTE(Auger_Run_Cmd) EOR
SOR XIC(Auger_Run_Cmd) XIC(Elevator_Ready) OTE(Elevator_Run_Cmd) EOR
"""

_DEMO_4_SCALE_WEIGHT_ISAXML = """<?xml version="1.0" encoding="utf-8"?>
<Pou Name="ScaleWeight_ST" PouType="FunctionBlock" Language="ST">
  <Description>Convert raw load cell counts into metric tons</Description>
  <Interface>
    <InputVar Name="RawCounts" DataType="REAL"/>
    <OutputVar Name="TonsOut" DataType="REAL"/>
  </Interface>
  <Body>
    <ST><![CDATA[// Scale 0..32767 counts to 0..120.0 metric tons
IF RawCounts > 0.0 THEN
  TonsOut := (RawCounts / 32767.0) * 120.0;
ELSE
  TonsOut := 0.0;
END_IF;]]></ST>
  </Body>
</Pou>
"""

_DEMO_4_LOGICAL_VALUES_CSV = """Name,DataType,InitialValue,Comment
Silo_Start_PB,BOOL,FALSE,Operator silo fill start pushbutton
Silo_High_Level,BOOL,FALSE,High-level paddle switch cutout
Auger_Run_Cmd,BOOL,FALSE,Run command to grain auger PowerFlex 525
Elevator_Ready,BOOL,TRUE,Bucket elevator healthy permissive
Elevator_Run_Cmd,BOOL,FALSE,Run command to bucket elevator PowerFlex 525
Silo_Weight_Raw,REAL,0.0,Load cell raw analog input
Silo_Weight_Tons,REAL,0.0,Scaled silo weight in metric tons
"""

_DEMO_4_PF525_PARAMS = [
    {"num": 46, "name": "Start Source 1", "group": "Basic Program", "default": 1, "min": 1, "max": 5, "scale": 1, "units": ""},
    {"num": 47, "name": "Speed Reference 1", "group": "Basic Program", "default": 1, "min": 1, "max": 15, "scale": 1, "units": ""},
    {"num": 41, "name": "Accel Time 1", "group": "Basic Program", "default": 10.0, "min": 0.0, "max": 600.0, "scale": 0.1, "units": "sec"},
    {"num": 42, "name": "Decel Time 1", "group": "Basic Program", "default": 10.0, "min": 0.0, "max": 600.0, "scale": 0.1, "units": "sec"},
    {"num": 44, "name": "Maximum Freq", "group": "Basic Program", "default": 60.0, "min": 0.0, "max": 500.0, "scale": 0.1, "units": "Hz"},
    {"num": 31, "name": "Motor NP Volts", "group": "Motor Control", "default": 460, "min": 180, "max": 480, "scale": 1, "units": "V"},
]


def generate_demo_4(out_dir: Path) -> Path:
    """Generate 04_grain_silo_micro850.ccwarc (Micro850 + PF525 x2 + PV800)."""
    target_dir = Path(out_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    out_path = target_dir / "04_grain_silo_micro850.ccwarc"

    auger_iuux = build_pf525_iuux_bytes(
        name="Auger_VFD",
        address="192.168.10.21",
        family_text="PowerFlex 525",
        config_text="1P 240V 1.0HP",
        params=_DEMO_4_PF525_PARAMS,
        overrides={46: 5, 47: 15, 41: 6.5, 42: 8.0, 44: 65.0},
        guid="00000000-0000-0000-0000-000000000021",
    )
    elevator_iuux = build_pf525_iuux_bytes(
        name="Elevator_VFD",
        address="192.168.10.22",
        family_text="PowerFlex 525",
        config_text="3P 480V 2.0HP",
        params=_DEMO_4_PF525_PARAMS,
        overrides={46: 5, 47: 15, 41: 12.0, 42: 14.5, 44: 58.0, 31: 480},
        guid="00000000-0000-0000-0000-000000000022",
    )

    # Synthetic 80-byte PanelView 800 .cha header stub (stops cleanly before encrypted body).
    cha_header = b"PV800_OPEN_AB_SYNTH_HEADER_V8".ljust(80, b"\x00")
    assert len(cha_header) == 80

    with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("Project.ccwsln", _DEMO_4_CCWSLN.encode("utf-16-le"))
        zf.writestr("controller/Controller/Micro850/Micro850/SiloFill_LD.stf", _DEMO_4_SILO_FILL_LD.encode("utf-8"))
        zf.writestr("controller/Controller/Micro850/Micro850/ScaleWeight_ST.isaxml", _DEMO_4_SCALE_WEIGHT_ISAXML.encode("utf-8"))
        zf.writestr("controller/Controller/Micro850/Micro850/LogicalValues.csv", _DEMO_4_LOGICAL_VALUES_CSV.encode("utf-8"))
        zf.writestr("PVc Project/Library.pvc", b"GrainSilo_HMI;2711R-T7T\n")
        zf.writestr("PVc Project/GrainSilo_HMI.cha", cha_header)
        zf.writestr("UDCProject/Auger_VFD.iuux", auger_iuux)
        zf.writestr("UDCProject/Elevator_VFD.iuux", elevator_iuux)

    return out_path


def generate_demo_5(out_dir: Path) -> Path:
    """Demo 5 (PanelView Plus .apa + PowerFlex 40P .csf) placeholder."""
    raise NotImplementedError("Scheduled for v0.2.0/v0.3.0")


def generate_phase1_demos(out_dir: Path) -> list[Path]:
    """Generate all v0.1.0 Phase 1 synthetic demos (Demo 1 and Demo 3)."""
    return [generate_demo_1(out_dir), generate_demo_3(out_dir)]


def generate_phase2_demos(out_dir: Path) -> list[Path]:
    """Generate all v0.2.0 Phase 2 synthetic demos (Demos 1, 3, and 4)."""
    return [generate_demo_1(out_dir), generate_demo_3(out_dir), generate_demo_4(out_dir)]
