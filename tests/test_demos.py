"""Tests for all 5 clean-room synthetic demos (01 through 05)."""

from __future__ import annotations

import zipfile
from pathlib import Path

from open_ab.demos.generator import (
    generate_all_demos,
    generate_demo_1,
    generate_demo_2,
    generate_demo_3,
    generate_demo_4,
    generate_demo_5,
    generate_phase1_demos,
    generate_phase2_demos,
)
from open_ab.parsers.detector import parse_file


def test_demo_1_bottling_line_logix(tmp_path: Path) -> None:
    path = generate_demo_1(tmp_path)
    assert path.name == "01_bottling_line_logix.L5X"
    ir = parse_file(path)
    assert ir.controller.processor_type == "1756-L83E"
    assert any(t.is_safety and t.name == "SafetyTask" for t in ir.tasks)
    assert any(a.name == "AOI_ValveInterlock" for a in ir.aois)
    assert any(ax.name == "Axis_RotaryFiller" for ax in ir.motion_axes)
    cats = {h.catalog_number for h in ir.hardware}
    assert {"1756-L83E", "1756-EN2T", "2198-H015-ERS", "1791DS-IB8XOBV4"}.issubset(cats)
    langs = {r.language for r in ir.all_routines()}
    assert {"RLL", "ST", "FBD"}.issubset(langs)


def test_demo_2_water_treatment_optix(tmp_path: Path) -> None:
    path = generate_demo_2(tmp_path)
    assert path.name == "02_water_treatment_optix.zip"
    ir = parse_file(path)
    assert ir.controller.processor_type == "1769-L33ER"
    assert ir.hmi_screens
    scr = ir.hmi_screens[0]
    assert scr.name == "Clarifier_Overview"
    assert scr.hmi_family == "FactoryTalk Optix"
    assert scr.width == 1280 and scr.height == 720
    assert "Clarifier_Inflow_GPM" in scr.tag_refs
    assert "High_Turbidity_Alarm" in scr.tag_refs
    layers = {w.layer for w in scr.widgets if w.layer}
    assert {"Layer_01_Piping", "Layer_02_Vessels", "Layer_03_Instruments", "Layer_04_Annotations"}.issubset(layers)
    # All HMI bindings in Demo 2 resolve to WaterPlant_PLC tags (0 OA006 warnings)
    assert not any(d.code == "OA006" for d in ir.diagnostics)


def test_demo_3_kiln_furnace_slc500(tmp_path: Path) -> None:
    path = generate_demo_3(tmp_path)
    assert path.name == "03_kiln_furnace_slc500.zip"
    with zipfile.ZipFile(path) as zf:
        names = set(zf.namelist())
        assert {"Kiln_Furnace.SLC", "Kiln_Furnace.SY5", "Kiln_HMI.cd3"} == names
    ir = parse_file(path)
    assert ir.programs
    rungs = ir.programs[0].routines[0].rungs
    assert len(rungs) >= 4
    joined = " ".join(r.neutral_text for r in rungs)
    for tok in ("TON", "TOF", "RTO", "SCP", "SQO", "CTU"):
        assert tok in joined
    assert ir.hmi_screens
    scr = ir.hmi_screens[0]
    assert scr.width == 800 and scr.height == 480
    assert len(scr.widgets) == 3
    hmi_tags = set(scr.tag_refs)
    assert {"N7:0", "B3:0/0", "C5:0"}.issubset(hmi_tags)


def test_demo_4_grain_silo_micro850(tmp_path: Path) -> None:
    path = generate_demo_4(tmp_path)
    assert path.name == "04_grain_silo_micro850.ccwarc"
    ir = parse_file(path)
    assert ir.controller.name == "GrainSilo_M850"
    assert len(ir.drives) == 2
    drive_names = {d.name for d in ir.drives}
    assert drive_names == {"Auger_VFD", "Elevator_VFD"}
    assert all(len(d.diffs) >= 4 for d in ir.drives)
    assert any(d.code == "OA005" for d in ir.diagnostics)
    assert any("2711R-T7T" in h.catalog_number or "2711R-T7T" in h.details for h in ir.hardware)


def test_demo_5_palletizer_hmi_cell(tmp_path: Path) -> None:
    path = generate_demo_5(tmp_path)
    assert path.name == "05_palletizer_hmi_cell.zip"
    ir = parse_file(path)
    assert len(ir.hmi_screens) == 2
    by_name = {s.name: s for s in ir.hmi_screens}
    assert {"Overview", "Faults"} == set(by_name)
    ov = by_name["Overview"]
    assert ov.display_mode == "Replace"
    assert ov.update_rate_ms == 250
    assert ov.display_number == 1
    assert any(w.caption == "Infeed Start" for w in ov.widgets)
    fl = by_name["Faults"]
    assert fl.display_mode == "On-Top"
    assert fl.update_rate_ms == 500
    assert fl.display_number == 2
    assert any(w.caption == "E-Stop Tripped" for w in fl.widgets)
    assert len(ir.drives) == 1
    assert ir.drives[0].name == "Infeed_VFD"
    assert ir.drives[0].model == "PowerFlex 40P"


def test_phase_lists_and_all_demos(tmp_path: Path) -> None:
    paths_p1 = generate_phase1_demos(tmp_path / "p1")
    assert [p.name for p in paths_p1] == [
        "01_bottling_line_logix.L5X",
        "03_kiln_furnace_slc500.zip",
    ]
    paths_p2 = generate_phase2_demos(tmp_path / "p2")
    assert [p.name for p in paths_p2] == [
        "01_bottling_line_logix.L5X",
        "03_kiln_furnace_slc500.zip",
        "04_grain_silo_micro850.ccwarc",
    ]
    paths_all = generate_all_demos(tmp_path / "all")
    assert [p.name for p in paths_all] == [
        "01_bottling_line_logix.L5X",
        "02_water_treatment_optix.zip",
        "03_kiln_furnace_slc500.zip",
        "04_grain_silo_micro850.ccwarc",
        "05_palletizer_hmi_cell.zip",
    ]
