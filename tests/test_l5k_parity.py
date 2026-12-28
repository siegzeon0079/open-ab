"""Clean-room synthetic parity tests for RSLogix / Studio 5000 .L5K parser (AB8.2)."""

from __future__ import annotations

from pathlib import Path

from open_ab.parsers.logix_l5k import parse_l5k

_SYNTHETIC_L5K = """\
IE_VER := 2.25;

CONTROLLER DemoGuardCell (ProcessorType := "1756-L83ES",
    Major := 33,
    Minor := 11,
    SafetySignature := "16#ABCD_1234",
    SafetyLevel := "SIL3",
    SafetyLocked := true,
    Description := "Synthetic GuardLogix Motion Cell")

    DATATYPE AxisCommandUDT (Description := "Axis command struct")
        Enable : BOOL (Description := "Enable drive");
        TargetPos : REAL (Description := "Target position");
    END_DATATYPE

    MODULE Local_Drive (CatalogNumber := "2198-H008-ERS",
        Vendor := "Rockwell Automation",
        Parent := "Local",
        Slot := 1)
    END_MODULE

    MODULE Safety_IO (CatalogNumber := "1734-IB8S",
        Vendor := "Rockwell Automation",
        Parent := "Local",
        Slot := 2)
        SafetyInfo := "16#0011";
    END_MODULE

    TAG
        MG_Main : MOTION_GROUP (Description := "Primary motion group");
        Axis_X : AXIS_CIP_DRIVE (MotionGroup := MG_Main, AssociatedModule := Local_Drive, Description := "X axis");
        Axis_Virt : AXIS_VIRTUAL (Description := "Virtual master");
        EStop_OK : BOOL (Class := Safety, Description := "Safety e-stop input");
    END_TAG

    ADD_ON_INSTRUCTION_DEFINITION ScaleAxis (Revision := "1.2", Vendor := "OpenAB", Description := "Scale command")
        PARAMETERS
            InVal : REAL (Description := "Raw input");
            OutVal : REAL (Description := "Scaled output");
        END_PARAMETERS
        LOCAL_TAGS
            TempVal : REAL (Description := "Scratch");
        END_LOCAL_TAGS
        ST_ROUTINE Logic
            TempVal := InVal * 2.0;
            OutVal := TempVal;
        END_ST_ROUTINE
    END_ADD_ON_INSTRUCTION_DEFINITION

    TASK MainTask (Type := CONTINUOUS, Rate := 10, Priority := 10, Watchdog := 500)
        MainProgram;
    END_TASK

    TASK SafetyTask (Type := SAFETY, Rate := 20, Priority := 2, Watchdog := 100)
        SafetyProgram;
    END_TASK

    PROGRAM MainProgram (Main := "MainRoutine", Description := "Standard logic")
        ROUTINE MainRoutine
            N: MSO(Axis_X)MAM(Axis_X,0,100.0,50.0,50.0);
        END_ROUTINE
        ST_ROUTINE MotionST
            MAS(Axis_Virt);
        END_ST_ROUTINE
    END_PROGRAM

    PROGRAM SafetyProgram (Main := "SafeRoutine", Class := Safety)
        ROUTINE SafeRoutine
            N: XIC(EStop_OK)OTE(EStop_OK);
        END_ROUTINE
    END_PROGRAM

END_CONTROLLER
"""


def test_l5k_motion_safety_aoi_and_udt_parity(tmp_path: Path) -> None:
    l5k_file = tmp_path / "synthetic_guard_cell.L5K"
    l5k_file.write_text(_SYNTHETIC_L5K, encoding="utf-8")

    ir = parse_l5k(l5k_file.read_bytes(), source_name=l5k_file.name)

    # Controller family & software revision
    assert ir.format_id == "l5k"
    assert ir.controller.name == "DemoGuardCell"
    assert ir.controller.processor_type == "1756-L83ES"
    assert ir.controller.family == "GuardLogix"
    assert ir.controller.software_version == "33.11"

    # Safety metadata
    safety_meta = ir.metadata.get("safety", {})
    assert safety_meta["SafetySignature"] == "16#ABCD_1234"
    assert safety_meta["SafetyLevel"] == "SIL3"
    assert safety_meta["SafetyLocked"] == "true"
    assert safety_meta["safety_tasks"] == ["SafetyTask"]

    # Hardware categorization & SafetyInfo detection
    hw_by_name = {node.name: node for node in ir.hardware}
    assert hw_by_name["Local_Drive"].category == "DRIVE"
    assert hw_by_name["Safety_IO"].is_safety is True
    assert hw_by_name["Safety_IO"].category == "SAFETY"

    # Safety tag flag
    tag_by_name = {t.name: t for t in ir.tags}
    assert tag_by_name["EStop_OK"].is_safety is True
    assert tag_by_name["Axis_X"].is_safety is False

    # Motion groups & axes (parity with logix_l5x)
    assert ir.metadata["motion_groups"] == ["MG_Main"]
    axes_by_name = {ax.name: ax for ax in ir.motion_axes}
    assert set(axes_by_name) == {"Axis_X", "Axis_Virt"}
    assert axes_by_name["Axis_X"].axis_type == "AXIS_CIP_DRIVE"
    assert axes_by_name["Axis_X"].motion_group == "MG_Main"
    assert axes_by_name["Axis_X"].module == "Local_Drive"
    assert axes_by_name["Axis_X"].details == "X axis"
    assert "MSO" in axes_by_name["Axis_X"].instructions
    assert "MAM" in axes_by_name["Axis_X"].instructions
    assert axes_by_name["Axis_Virt"].axis_type == "AXIS_VIRTUAL"
    assert axes_by_name["Axis_Virt"].motion_group == "MG_Main"
    assert "MAS" in axes_by_name["Axis_Virt"].instructions

    # Safety task & program propagation
    tasks_by_name = {t.name: t for t in ir.tasks}
    assert tasks_by_name["SafetyTask"].is_safety is True
    assert tasks_by_name["SafetyTask"].task_type == "SAFETY"
    progs_by_name = {p.name: p for p in ir.programs}
    assert progs_by_name["SafetyProgram"].is_safety is True
    assert progs_by_name["SafetyProgram"].task == "SafetyTask"

    # AOI parity
    assert len(ir.aois) == 1
    aoi = ir.aois[0]
    assert aoi.name == "ScaleAxis"
    assert aoi.revision == "1.2"
    assert aoi.vendor == "OpenAB"
    assert [p.name for p in aoi.parameters] == ["InVal", "OutVal"]
    assert [t.name for t in aoi.local_tags] == ["TempVal"]
    assert len(aoi.routines) == 1
    assert aoi.routines[0].language == "ST"
    assert len(aoi.routines[0].st_lines) == 2

    # UDT (DATATYPE) parity in metadata
    datatypes = ir.metadata.get("datatypes", [])
    assert len(datatypes) == 1
    assert datatypes[0]["name"] == "AxisCommandUDT"
    assert [m["name"] for m in datatypes[0]["members"]] == ["Enable", "TargetPos"]
