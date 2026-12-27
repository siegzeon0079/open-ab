"""Deterministic 100% synthetic clean-room demo archive generator."""

from __future__ import annotations

import zipfile
from pathlib import Path

from open_ab.containers.lzf import compress_lzf
from open_ab.parsers.drive_pf525 import build_pf525_iuux_bytes
from open_ab.parsers.hmi_pvplus import build_gfx_bytes, build_pvplus_apa_bytes

_FIXED_ZIP_DT = (2026, 1, 15, 0, 0, 0)


def _zip_put(zf: zipfile.ZipFile, name: str, data: bytes) -> None:
    zi = zipfile.ZipInfo(name, date_time=_FIXED_ZIP_DT)
    zi.compress_type = zipfile.ZIP_DEFLATED
    zf.writestr(zi, data)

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
          <Routine Name="BottleSeq" Type="SFC">
            <Description><![CDATA[IEC 61131-3 GRAFCET bottling cycle sequence]]></Description>
            <SFCContent>
              <Step ID="0" Operand="Step_Idle" InitialStep="true">
                <Action ID="0" Operand="Act_ResetCount" Qualifier="N">
                  <Body>
                    <STContent>
                      <Line Number="0"><![CDATA[Infeed_Valve_Out := FALSE;]]></Line>
                    </STContent>
                  </Body>
                </Action>
              </Step>
              <Transition ID="1" Operand="Tr_Start">
                <Condition>
                  <STContent>
                    <Line Number="0"><![CDATA[Line_Running AND Safe_Zone_OK]]></Line>
                  </STContent>
                </Condition>
              </Transition>
              <Step ID="2" Operand="Step_Fill">
                <Action ID="1" Operand="Act_OpenValve" Qualifier="S">
                  <Body>
                    <STContent>
                      <Line Number="0"><![CDATA[Infeed_Valve_Out := TRUE;]]></Line>
                    </STContent>
                  </Body>
                </Action>
                <Action ID="2" Operand="Act_RunIndex" Qualifier="L" Preset="T#5s"/>
              </Step>
              <Transition ID="3" Operand="Tr_Full">
                <Condition>
                  <STContent>
                    <Line Number="0"><![CDATA[Bottle_Count >= 12]]></Line>
                  </STContent>
                </Condition>
              </Transition>
              <Step ID="4" Operand="Step_Cap">
                <Action ID="3" Operand="Act_CloseValve" Qualifier="R"/>
              </Step>
              <Transition ID="5" Operand="Tr_CycleDone">
                <Condition>
                  <STContent>
                    <Line Number="0"><![CDATA[Filler_Ready AND NOT Filler_Fault]]></Line>
                  </STContent>
                </Condition>
              </Transition>
              <DirectedLink FromID="0" ToID="1"/>
              <DirectedLink FromID="1" ToID="2"/>
              <DirectedLink FromID="2" ToID="3"/>
              <DirectedLink FromID="3" ToID="4"/>
              <DirectedLink FromID="4" ToID="5"/>
              <DirectedLink FromID="5" ToID="0"/>
            </SFCContent>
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
      <Widget name="RunIndicator" type="Indicator" x="340" y="90" w="150" h="48" caption="Kiln Running" tag="B3:0/0"/>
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


_DEMO_2_L5X = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<RSLogix5000Content SchemaRevision="1.0" SoftwareRevision="34.00" TargetName="WaterPlant_PLC" TargetType="Controller" ContainsContext="false" Owner="open-ab" ExportDate="2026-01-15T00:00:00Z">
  <Controller Use="Target" Name="WaterPlant_PLC" ProcessorType="1769-L33ER" MajorRev="34" MinorRev="11">
    <Description><![CDATA[Synthetic water treatment clarifier CompactLogix + Optix demo]]></Description>
    <Modules>
      <Module Name="Local" CatalogNumber="1769-L33ER" Vendor="1" ProductType="14" ProductCode="150" Major="34" Minor="11" ParentModule="Local" ParentModPortId="1" Inhibited="false">
        <Ports>
          <Port Id="1" Address="0" Type="ICP" Upstream="false"/>
          <Port Id="2" Address="192.168.20.10" Type="Ethernet" Upstream="false"/>
        </Ports>
      </Module>
      <Module Name="AI_Clarifier" CatalogNumber="1769-IF8" Vendor="1" ProductType="10" ProductCode="8" Major="2" Minor="1" ParentModule="Local" ParentModPortId="1" Inhibited="false">
        <Ports>
          <Port Id="1" Address="1" Type="ICP" Upstream="true"/>
        </Ports>
      </Module>
      <Module Name="DO_Valves" CatalogNumber="1769-OW16" Vendor="1" ProductType="7" ProductCode="16" Major="2" Minor="1" ParentModule="Local" ParentModPortId="1" Inhibited="false">
        <Ports>
          <Port Id="1" Address="2" Type="ICP" Upstream="true"/>
        </Ports>
      </Module>
    </Modules>
    <Tags>
      <Tag Name="Plant_Auto_Mode" TagType="Base" DataType="BOOL"><Description><![CDATA[Clarifier automatic sequence enable]]></Description></Tag>
      <Tag Name="Inlet_Valve_Cmd" TagType="Base" DataType="BOOL"><Description><![CDATA[Inlet gate valve open command]]></Description></Tag>
      <Tag Name="Inlet_Valve_Open" TagType="Base" DataType="BOOL"><Description><![CDATA[Inlet gate valve open feedback]]></Description></Tag>
      <Tag Name="Dosing_Pump_Run" TagType="Base" DataType="BOOL"><Description><![CDATA[Coagulant metering pump run output]]></Description></Tag>
      <Tag Name="Sludge_Scraper_Run" TagType="Base" DataType="BOOL"><Description><![CDATA[Clarifier rake bridge drive run]]></Description></Tag>
      <Tag Name="High_Turbidity_Alarm" TagType="Base" DataType="BOOL"><Description><![CDATA[Effluent turbidity high alarm]]></Description></Tag>
      <Tag Name="Clarifier_Inflow_GPM" TagType="Base" DataType="REAL"><Description><![CDATA[Raw influent flow rate (GPM)]]></Description></Tag>
      <Tag Name="Clarifier_Level_Pct" TagType="Base" DataType="REAL"><Description><![CDATA[Clarifier basin level (%)]]></Description></Tag>
      <Tag Name="Clarifier_Turbidity_NTU" TagType="Base" DataType="REAL"><Description><![CDATA[Effluent turbidity reading (NTU)]]></Description></Tag>
      <Tag Name="Coagulant_Dose_mL" TagType="Base" DataType="REAL"><Description><![CDATA[Computed coagulant dose rate (mL/min)]]></Description></Tag>
      <Tag Name="Turbidity_Limit_NTU" TagType="Base" DataType="REAL"><Description><![CDATA[High turbidity trip threshold (NTU)]]></Description></Tag>
      <Tag Name="Dose_Factor" TagType="Base" DataType="REAL"><Description><![CDATA[Flow-proportional dosing factor]]></Description></Tag>
    </Tags>
    <Programs>
      <Program Name="ClarifierProgram" MainRoutineName="ClarifierControl" Class="Standard">
        <Description><![CDATA[Clarifier basin sequencing and chemical dosing]]></Description>
        <Routines>
          <Routine Name="ClarifierControl" Type="RLL">
            <RLLContent>
              <Rung Number="0" Type="N">
                <Comment><![CDATA[Open inlet valve and run scraper in auto mode]]></Comment>
                <Text><![CDATA[XIC(Plant_Auto_Mode)XIO(High_Turbidity_Alarm)[OTE(Inlet_Valve_Cmd),OTE(Sludge_Scraper_Run)];]]></Text>
              </Rung>
              <Rung Number="1" Type="N">
                <Comment><![CDATA[Start coagulant dosing pump when inlet valve confirms open]]></Comment>
                <Text><![CDATA[XIC(Plant_Auto_Mode)XIC(Inlet_Valve_Open)OTE(Dosing_Pump_Run);]]></Text>
              </Rung>
            </RLLContent>
          </Routine>
          <Routine Name="DoseCalc" Type="ST">
            <STContent>
              <Line Number="0"><![CDATA[// Flow-paced coagulant dosing and high turbidity alarm]]></Line>
              <Line Number="1"><![CDATA[IF Plant_Auto_Mode AND Dosing_Pump_Run THEN]]></Line>
              <Line Number="2"><![CDATA[  Coagulant_Dose_mL := Clarifier_Inflow_GPM * Dose_Factor;]]></Line>
              <Line Number="3"><![CDATA[ELSE]]></Line>
              <Line Number="4"><![CDATA[  Coagulant_Dose_mL := 0.0;]]></Line>
              <Line Number="5"><![CDATA[END_IF;]]></Line>
              <Line Number="6"><![CDATA[High_Turbidity_Alarm := Clarifier_Turbidity_NTU > Turbidity_Limit_NTU;]]></Line>
            </STContent>
          </Routine>
          <Routine Name="LevelLoop" Type="FBD">
            <FBDContent SheetSize="B" SheetOrientation="Landscape">
              <Sheet Number="1">
                <IRef ID="0" X="90" Y="110" Operand="Clarifier_Inflow_GPM"/>
                <IRef ID="1" X="90" Y="180" Operand="Dose_Factor"/>
                <Block Type="MUL" ID="2" X="270" Y="110" Operand="MUL_Dose" VisiblePins="SourceA SourceB Dest"/>
                <ORef ID="3" X="470" Y="135" Operand="Coagulant_Dose_mL"/>
                <Wire FromID="0" ToID="2" ToParam="SourceA"/>
                <Wire FromID="1" ToID="2" ToParam="SourceB"/>
                <Wire FromID="2" FromParam="Dest" ToID="3"/>
              </Sheet>
            </FBDContent>
          </Routine>
        </Routines>
      </Program>
    </Programs>
    <Tasks>
      <Task Name="MainTask" Type="CONTINUOUS" Priority="10" Watchdog="500" DisableUpdateOutputs="false" InhibitTask="false">
        <ScheduledPrograms>
          <ScheduledProgram Name="ClarifierProgram"/>
        </ScheduledPrograms>
      </Task>
    </Tasks>
  </Controller>
</RSLogix5000Content>
"""

_DEMO_2_OPTIX_ROOT = """Project:
 Name: WaterPlant_HMI
 ProjectNamespaceIndex: 7
 Description: Synthetic FactoryTalk Optix 4-hop water treatment clarifier HMI
"""

_DEMO_2_OPTIX_TAGS = """Name: Tags
Type: FolderType
Children:
- Name: RAEtherNetIPDriver1
  Type: RAEtherNetIPDriver
  Children:
  - Name: WaterPlant_Station
    Type: RAEtherNetIPStation
    Route: 192.168.20.10
    Children:
    - Name: Plant_Auto_Mode
      Type: RAEtherNetIPTag
      SymbolName: Plant_Auto_Mode
    - Name: Inlet_Valve_Cmd
      Type: RAEtherNetIPTag
      SymbolName: Inlet_Valve_Cmd
    - Name: Inlet_Valve_Open
      Type: RAEtherNetIPTag
      SymbolName: Inlet_Valve_Open
    - Name: Dosing_Pump_Run
      Type: RAEtherNetIPTag
      SymbolName: Dosing_Pump_Run
    - Name: Sludge_Scraper_Run
      Type: RAEtherNetIPTag
      SymbolName: Sludge_Scraper_Run
    - Name: High_Turbidity_Alarm
      Type: RAEtherNetIPTag
      SymbolName: High_Turbidity_Alarm
    - Name: Clarifier_Inflow_GPM
      Type: RAEtherNetIPTag
      SymbolName: Clarifier_Inflow_GPM
    - Name: Clarifier_Level_Pct
      Type: RAEtherNetIPTag
      SymbolName: Clarifier_Level_Pct
    - Name: Clarifier_Turbidity_NTU
      Type: RAEtherNetIPTag
      SymbolName: Clarifier_Turbidity_NTU
    - Name: Coagulant_Dose_mL
      Type: RAEtherNetIPTag
      SymbolName: Coagulant_Dose_mL
"""

_DEMO_2_OPTIX_SCREEN = """Name: Screens
Type: FolderType
Children:
- Name: Clarifier_Overview
  Type: Screen
  Width: 1280
  Height: 720
  Children:
  - Name: InflowReadout
    Type: NumericDisplay
    Left: 80
    Top: 520
    Width: 200
    Height: 48
    Caption: Inflow (GPM)
    DynamicLink: /CommDrivers/RAEtherNetIPDriver1/WaterPlant_Station/Clarifier_Inflow_GPM
  - Name: LevelReadout
    Type: LinearGauge
    Left: 320
    Top: 520
    Width: 200
    Height: 48
    Caption: Basin Level (%)
    DynamicLink: /CommDrivers/RAEtherNetIPDriver1/WaterPlant_Station/Clarifier_Level_Pct
  - Name: TurbidityReadout
    Type: NumericDisplay
    Left: 560
    Top: 520
    Width: 210
    Height: 48
    Caption: Turbidity (NTU)
    DynamicLink: /CommDrivers/RAEtherNetIPDriver1/WaterPlant_Station/Clarifier_Turbidity_NTU
  - Name: DoseReadout
    Type: NumericDisplay
    Left: 810
    Top: 520
    Width: 200
    Height: 48
    Caption: Coagulant (mL/m)
    DynamicLink: /CommDrivers/RAEtherNetIPDriver1/WaterPlant_Station/Coagulant_Dose_mL
  - Name: AutoModeBtn
    Type: Button
    Left: 80
    Top: 600
    Width: 160
    Height: 44
    Caption: Auto Mode
    DynamicLink: /CommDrivers/RAEtherNetIPDriver1/WaterPlant_Station/Plant_Auto_Mode
  - Name: InletValveBtn
    Type: Button
    Left: 280
    Top: 600
    Width: 170
    Height: 44
    Caption: Inlet Valve
    DynamicLink: /CommDrivers/RAEtherNetIPDriver1/WaterPlant_Station/Inlet_Valve_Cmd
  - Name: PumpStatusBtn
    Type: Button
    Left: 490
    Top: 600
    Width: 170
    Height: 44
    Caption: Dosing Pump
    DynamicLink: /CommDrivers/RAEtherNetIPDriver1/WaterPlant_Station/Dosing_Pump_Run
  - Name: HighTurbAlarm
    Type: AlarmBanner
    Left: 700
    Top: 600
    Width: 310
    Height: 44
    Caption: High Turbidity Alarm
    DynamicLink: /CommDrivers/RAEtherNetIPDriver1/WaterPlant_Station/High_Turbidity_Alarm
"""

_DEMO_2_PID_SVG = """<svg xmlns="http://www.w3.org/2000/svg" width="1280" height="720" viewBox="0 0 1280 720">
  <g id="Layer_01_Piping" data-layer="Layer_01_Piping">
    <polyline id="Pipe_Influent" points="80,260 280,260 280,260 440,260"/>
    <polyline id="Pipe_Effluent" points="760,260 1160,260"/>
    <polyline id="Pipe_Dosing" points="280,410 280,260"/>
  </g>
  <g id="Layer_02_Vessels" data-layer="Layer_02_Vessels">
    <rect id="Basin_Clarifier" x="440" y="160" width="320" height="220" data-kind="Vessel" data-label="Clarifier Basin 1"/>
    <rect id="Tank_Coagulant" x="220" y="390" width="120" height="90" data-kind="Vessel" data-label="Coagulant Tank"/>
  </g>
  <g id="Layer_03_Instruments" data-layer="Layer_03_Instruments">
    <polygon id="FV_101" points="180,242 220,278 220,242 180,278" data-kind="Valve" data-tag="Inlet_Valve_Open"/>
    <circle id="P_201" cx="280" cy="340" r="22" data-kind="Pump" data-tag="Dosing_Pump_Run"/>
    <circle id="AT_301" cx="960" cy="210" r="22" data-kind="Instrument" data-tag="Clarifier_Turbidity_NTU"/>
  </g>
  <g id="Layer_04_Annotations" data-layer="Layer_04_Annotations">
    <text id="Lbl_Influent" x="80" y="232">RAW INFLUENT</text>
    <text id="Lbl_Effluent" x="1020" y="232">CLEAN EFFLUENT</text>
    <text id="Lbl_Valve" x="180" y="226">FV-101</text>
    <text id="Lbl_Pump" x="312" y="344">P-201</text>
    <text id="Lbl_Analyzer" x="936" y="176">AT-301</text>
  </g>
</svg>
"""


def generate_demo_2(out_dir: Path) -> Path:
    """Generate 02_water_treatment_optix.zip (CompactLogix .L5X + Optix 4-hop + P&ID SVG)."""
    target_dir = Path(out_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    out_path = target_dir / "02_water_treatment_optix.zip"

    with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        _zip_put(zf, "WaterPlant_PLC.L5X", _DEMO_2_L5X.encode("utf-8"))
        _zip_put(zf, "WaterPlant_HMI.optix", _DEMO_2_OPTIX_ROOT.encode("utf-8"))
        _zip_put(
            zf,
            "Nodes/CommDrivers/RAEtherNetIPDriver1/WaterPlant_Station/Tags.yaml",
            _DEMO_2_OPTIX_TAGS.encode("utf-8"),
        )
        _zip_put(
            zf,
            "Nodes/UI/Screens/Clarifier_Overview.yaml",
            _DEMO_2_OPTIX_SCREEN.encode("utf-8"),
        )
        _zip_put(zf, "Media/Clarifier_Overview.svg", _DEMO_2_PID_SVG.encode("utf-8"))

    return out_path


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


_DEMO_5_PF40P_CSF = """# PowerFlex 40P synthetic parameter file (open-ab clean-room Demo 5)
DriveName = Infeed_VFD
Model = PowerFlex 40P
Rating = 480V 5.0HP
Address = 192.168.30.31
Firmware = 4.02
P031,Motor NP Volts,460,480,Motor Control,V
P036,Start Source,0,5,Basic Program,
P038,Speed Reference,0,5,Basic Program,
P039,Accel Time 1,10.0,4.5,Basic Program,sec
P040,Decel Time 1,10.0,6.0,Basic Program,sec
P035,Maximum Freq,60.0,65.0,Basic Program,Hz
"""


def generate_demo_5(out_dir: Path) -> Path:
    """Generate 05_palletizer_hmi_cell.zip (PanelView Plus .apa LZSS + PowerFlex 40P .csf)."""
    target_dir = Path(out_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    out_path = target_dir / "05_palletizer_hmi_cell.zip"

    captions = {
        1: "Infeed Start",
        2: "Infeed Stop",
        3: "Layer Count",
        4: "Line Speed (FPM)",
        5: "Cycle Active",
        6: "Auto Mode",
        7: "Palletizer Ready",
        8: "Safety OK",
        10: "Fault History",
        11: "Reset Faults",
        12: "E-Stop Tripped",
        13: "Infeed Jam",
        14: "Lift Overload",
        15: "Drive Fault",
    }

    overview_widgets = [
        {"name": "Btn_Start", "widget_type": "Button", "x": 60, "y": 80, "width": 160, "height": 52, "sid": 1, "tag_expr": "{[PLC]Infeed_Start_Cmd}"},
        {"name": "Btn_Stop", "widget_type": "Button", "x": 260, "y": 80, "width": 160, "height": 52, "sid": 2, "tag_expr": "{[PLC]Infeed_Stop_Cmd}"},
        {"name": "Num_Layers", "widget_type": "NumericDisplay", "x": 60, "y": 170, "width": 190, "height": 56, "sid": 3, "tag_expr": "{[PLC]Pallet_Layer_Count}"},
        {"name": "Num_Speed", "widget_type": "NumericDisplay", "x": 290, "y": 170, "width": 190, "height": 56, "sid": 4, "tag_expr": "{[PLC]Infeed_Speed_FPM}"},
        {"name": "Ind_Cycle", "widget_type": "Indicator", "x": 520, "y": 80, "width": 180, "height": 52, "sid": 5, "tag_expr": "{[PLC]Cycle_Active}"},
        {"name": "Ind_Auto", "widget_type": "Indicator", "x": 520, "y": 170, "width": 180, "height": 52, "sid": 6, "tag_expr": "{[PLC]Auto_Mode_Active}"},
        {"name": "Ind_Ready", "widget_type": "Indicator", "x": 60, "y": 270, "width": 200, "height": 52, "sid": 7, "tag_expr": "{[PLC]Palletizer_Ready}"},
        {"name": "Ind_Safety", "widget_type": "Indicator", "x": 300, "y": 270, "width": 200, "height": 52, "sid": 8, "tag_expr": "{[PLC]Safety_Chain_OK}"},
    ]
    faults_widgets = [
        {"name": "Hdr_Faults", "widget_type": "Text", "x": 60, "y": 60, "width": 260, "height": 44, "sid": 10, "tag_expr": ""},
        {"name": "Btn_Reset", "widget_type": "Button", "x": 500, "y": 60, "width": 180, "height": 48, "sid": 11, "tag_expr": "{[PLC]Fault_Reset_Cmd}"},
        {"name": "Alm_EStop", "widget_type": "AlarmBanner", "x": 60, "y": 140, "width": 620, "height": 48, "sid": 12, "tag_expr": "{[PLC]Alarm_EStop_Tripped}"},
        {"name": "Alm_Jam", "widget_type": "AlarmBanner", "x": 60, "y": 210, "width": 620, "height": 48, "sid": 13, "tag_expr": "{[PLC]Alarm_Infeed_Jam}"},
        {"name": "Alm_Overload", "widget_type": "AlarmBanner", "x": 60, "y": 280, "width": 620, "height": 48, "sid": 14, "tag_expr": "{[PLC]Alarm_Lift_Overload}"},
        {"name": "Alm_Drive", "widget_type": "AlarmBanner", "x": 60, "y": 350, "width": 620, "height": 48, "sid": 15, "tag_expr": "{[PLC]Alarm_Drive_Fault}"},
    ]

    overview_gfx = build_gfx_bytes(
        "Overview",
        800,
        600,
        overview_widgets,
        newer_ni=True,
        replace_mode=True,
        update_rate_ms=250,
        display_number=1,
        compress_lzss=True,
    )
    faults_gfx = build_gfx_bytes(
        "Faults",
        800,
        600,
        faults_widgets,
        newer_ni=False,
        replace_mode=False,
        update_rate_ms=500,
        display_number=2,
        compress_lzss=True,
    )

    hmi_tags = [
        ("Infeed_Start_Cmd", "BOOL", "B3:0/0", "Operator infeed start command"),
        ("Infeed_Stop_Cmd", "BOOL", "B3:0/1", "Operator infeed stop command"),
        ("Pallet_Layer_Count", "INT", "N7:10", "Current pallet layer count"),
        ("Infeed_Speed_FPM", "REAL", "F8:2", "Infeed conveyor line speed"),
        ("Cycle_Active", "BOOL", "B3:0/2", "Palletizer cycle active status"),
        ("Auto_Mode_Active", "BOOL", "B3:0/3", "Automatic mode selected"),
        ("Palletizer_Ready", "BOOL", "B3:0/4", "Ready to index next layer"),
        ("Safety_Chain_OK", "BOOL", "B3:0/5", "Guard safety circuit healthy"),
        ("Fault_Reset_Cmd", "BOOL", "B3:0/6", "Reset latched palletizer faults"),
        ("Alarm_EStop_Tripped", "BOOL", "B3:1/0", "E-Stop circuit open"),
        ("Alarm_Infeed_Jam", "BOOL", "B3:1/1", "Infeed photoeye jam fault"),
        ("Alarm_Lift_Overload", "BOOL", "B3:1/2", "Hoist motor thermal overload"),
        ("Alarm_Drive_Fault", "BOOL", "B3:1/3", "PowerFlex 40P drive fault"),
    ]

    apa_bytes = build_pvplus_apa_bytes(
        screens={"Gfx/Overview.gfx": overview_gfx, "Gfx/Faults.gfx": faults_gfx},
        captions=captions,
        hmi_tags=hmi_tags,
        compress_members=True,
    )

    with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        _zip_put(zf, "Palletizer_HMI.apa", apa_bytes)
        _zip_put(zf, "Infeed_VFD.csf", _DEMO_5_PF40P_CSF.encode("utf-8"))

    return out_path


def generate_phase1_demos(out_dir: Path) -> list[Path]:
    """Generate all v0.1.0 Phase 1 synthetic demos (Demo 1 and Demo 3)."""
    return [generate_demo_1(out_dir), generate_demo_3(out_dir)]


def generate_phase2_demos(out_dir: Path) -> list[Path]:
    """Generate all v0.2.0 Phase 2 synthetic demos (Demos 1, 3, and 4)."""
    return [generate_demo_1(out_dir), generate_demo_3(out_dir), generate_demo_4(out_dir)]


def generate_all_demos(out_dir: Path) -> list[Path]:
    """Generate all 5 clean-room synthetic English demos (01 through 05)."""
    return [
        generate_demo_1(out_dir),
        generate_demo_2(out_dir),
        generate_demo_3(out_dir),
        generate_demo_4(out_dir),
        generate_demo_5(out_dir),
    ]
