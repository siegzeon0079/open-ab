"""Tests for xref, lint (OA001-OA006), hardware inventory, and exporters."""

from __future__ import annotations

import json
from pathlib import Path

from open_ab.analysis.hardware import build_hardware_inventory
from open_ab.analysis.lint import run_lint
from open_ab.analysis.xref import build_xref
from open_ab.exporters.csv_export import export_csv_bundle
from open_ab.exporters.html_dossier import export_html_dossier
from open_ab.exporters.json_export import export_json
from open_ab.ir.model import (
    ControllerInfo,
    DriveParamDiff,
    DriveUnitInfo,
    HardwareNode,
    HmiScreenInfo,
    HmiWidgetInfo,
    LintDiagnostic,
    MotionAxisInfo,
    ProgramInfo,
    ProjectIR,
    RoutineInfo,
    RungInfo,
    TagInfo,
    TaskInfo,
)


def _sample_ir() -> ProjectIR:
    return ProjectIR(
        source_name="sample.L5X",
        format_id="logix_l5x",
        controller=ControllerInfo(
            name="TestCtrl",
            processor_type="1756-L83E",
            software_version="33.00",
        ),
        tasks=[
            TaskInfo(name="MainTask", task_type="CONTINUOUS", scheduled_programs=["MainProg"]),
            TaskInfo(name="SafetyTask", task_type="PERIODIC", is_safety=True, scheduled_programs=["SafeProg"]),
        ],
        programs=[
            ProgramInfo(
                name="MainProg",
                task="MainTask",
                main_routine="Main",
                routines=[
                    RoutineInfo(
                        name="Main",
                        language="RLL",
                        program="MainProg",
                        rungs=[
                            RungInfo(number=0, neutral_text="XIC(Start_PB)OTE(Motor_Run);", comment="First coil"),
                            RungInfo(number=1, neutral_text="XIC(Auto_PB)OTE(Motor_Run);", comment="Duplicate coil"),
                            RungInfo(number=2, neutral_text="XIC(Fault_In)OTL(Latch_Only);", comment="Missing OTU"),
                        ],
                    ),
                    RoutineInfo(
                        name="CalcST",
                        language="ST",
                        program="MainProg",
                        st_lines=["Speed_Out := Speed_Cmd + 10.0;"],
                    ),
                    RoutineInfo(
                        name="LoopFBD",
                        language="FBD",
                        program="MainProg",
                        fbd_elements=[
                            {"type": "IREF", "operand": "Speed_Cmd"},
                            {"type": "OREF", "operand": "Speed_Out"},
                        ],
                    ),
                ],
            ),
            ProgramInfo(
                name="SafeProg",
                task="SafetyTask",
                is_safety=True,
                routines=[
                    RoutineInfo(
                        name="SafetyMain",
                        language="RLL",
                        program="SafeProg",
                        rungs=[RungInfo(number=0, neutral_text="XIC(EStop_OK)OTE(Safe_Out);")],
                    )
                ],
            ),
        ],
        tags=[
            TagInfo(name="Start_PB", data_type="BOOL"),
            TagInfo(name="Auto_PB", data_type="BOOL"),
            TagInfo(name="Motor_Run", data_type="BOOL"),
            TagInfo(name="Fault_In", data_type="BOOL"),
            TagInfo(name="Latch_Only", data_type="BOOL"),
            TagInfo(name="Speed_Cmd", data_type="REAL"),
            TagInfo(name="Speed_Out", data_type="REAL"),
            TagInfo(name="EStop_OK", data_type="BOOL", is_safety=True),
            TagInfo(name="Safe_Out", data_type="BOOL", is_safety=True),
            TagInfo(name="Unused_Tag", data_type="DINT"),
        ],
        hardware=[
            HardwareNode(name="Local", catalog_number="1756-L83E", category="CPU", rack_slot_addr="0"),
            HardwareNode(
                name="GuardIO",
                catalog_number="1791DS-IB8XOBV4",
                category="SAFETY",
                rack_slot_addr="192.168.1.50",
                is_safety=True,
            ),
        ],
        motion_axes=[
            MotionAxisInfo(name="Axis_1", axis_type="AXIS_CIP_DRIVE", instructions=["MSO", "MAM"]),
        ],
        drives=[
            DriveUnitInfo(
                name="VFD_Conveyor",
                model="PowerFlex 525",
                address="192.168.1.60",
                diffs=[
                    DriveParamDiff(
                        param_number="P046",
                        name="Start Source 1",
                        default_value="Keypad",
                        actual_value="EtherNet/IP",
                        category="comm",
                    ),
                    DriveParamDiff(
                        param_number="t105",
                        name="Safety Torque Off",
                        default_value="Enabled",
                        actual_value="Bypass",
                        category="safety",
                    ),
                ],
            )
        ],
        hmi_screens=[
            HmiScreenInfo(
                name="Overview",
                hmi_family="PanelView Plus",
                width=800,
                height=480,
                widgets=[
                    HmiWidgetInfo(name="IndRun", widget_type="Indicator", tag_refs=["Motor_Run"]),
                    HmiWidgetInfo(name="GhostBtn", widget_type="Button", tag_refs=["Missing_HMI_Tag"]),
                ],
                tag_refs=["Motor_Run", "Missing_HMI_Tag"],
            )
        ],
        diagnostics=[
            LintDiagnostic(
                code="OA004",
                severity="WARNING",
                message="Wrapped/protected ACD region detected",
                location="SbRegion.Dat",
            )
        ],
    )


def test_xref_covers_rll_st_fbd_hmi() -> None:
    ir = _sample_ir()
    xref = build_xref(ir)
    sources = {e.source for e in xref}
    assert {"RLL", "ST", "FBD", "HMI"}.issubset(sources)
    assert any(e.tag == "Motor_Run" and e.access == "WRITE" and e.instruction == "OTE" for e in xref)
    assert any(e.tag == "Speed_Out" and e.source == "ST" and e.access == "WRITE" for e in xref)
    assert any(e.tag == "Missing_HMI_Tag" and e.source == "HMI" for e in xref)


def test_lint_triggers_all_oa001_to_oa006() -> None:
    ir = _sample_ir()
    diags = run_lint(ir)
    codes = {d.code for d in diags}
    assert {"OA001", "OA002", "OA003", "OA004", "OA005", "OA006"} == codes
    assert any(d.code == "OA001" and d.severity == "ERROR" and d.tag == "Motor_Run" for d in diags)
    assert any(d.code == "OA002" and d.tag == "Latch_Only" for d in diags)
    assert any(d.code == "OA003" and d.tag == "Unused_Tag" for d in diags)
    assert any(d.code == "OA004" and d.location == "SbRegion.Dat" for d in diags)
    assert any(d.code == "OA005" and d.tag == "Safety Torque Off" for d in diags)
    assert any(d.code == "OA006" and d.tag == "Missing_HMI_Tag" for d in diags)


def test_hardware_inventory_and_exporters(tmp_path: Path) -> None:
    ir = _sample_ir()
    inv = build_hardware_inventory(ir)
    assert inv["summary"]["device_count"] == 2
    assert inv["summary"]["safety_count"] == 1
    assert inv["summary"]["safety_task_count"] == 1
    assert inv["summary"]["motion_axis_count"] == 1
    assert inv["summary"]["drive_count"] == 1
    assert inv["summary"]["drive_diff_count"] == 2
    assert inv["summary"]["hmi_screen_count"] == 1
    assert len(inv["drive_diffs"]) == 2

    json_path = tmp_path / "out.json"
    json_text = export_json(ir, json_path)
    assert json_path.exists()
    assert json.loads(json_text)["controller"]["name"] == "TestCtrl"

    csv_files = export_csv_bundle(ir, tmp_path / "csv")
    csv_names = {p.name for p in csv_files}
    assert {"tags.csv", "hardware.csv", "xref.csv", "lint.csv", "drives_diff.csv"} == csv_names
    diff_header = (tmp_path / "csv" / "drives_diff.csv").read_text(encoding="utf-8").splitlines()[0]
    assert diff_header == "drive,model,rating,address,param_number,name,group,default_value,actual_value,units,category"

    html_path = tmp_path / "dossier.html"
    doc = export_html_dossier(ir, html_path)
    assert html_path.exists()
    assert 'data-theme="light"' in doc
    assert "--bg-canvas: #ECEEF2;" in doc
    assert "--bg-elevated: #2D3540;" in doc
    assert "badge-safety" in doc
    assert "Devices &amp; Modules" in doc
    assert "VFD Changed-From-Default Parameter Diffs" in doc
    assert "fbd-svg" in doc
    assert "hmi-svg" in doc
    assert "tab-plcopen" in doc
    assert "Copy PNG" in doc
    assert "compact-shell" in doc
