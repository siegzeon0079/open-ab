"""Tests for clean-room synthetic Phase 1 demo generation and parsing."""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

from open_ab.demos.generator import (
    generate_demo_1,
    generate_demo_2,
    generate_demo_3,
    generate_demo_4,
    generate_demo_5,
    generate_phase1_demos,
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
    hmi_tags = set(ir.hmi_screens[0].tag_refs)
    assert {"N7:0", "B3:0/0", "C5:0"}.issubset(hmi_tags)


def test_future_demo_stubs_and_phase1_list(tmp_path: Path) -> None:
    for fn in (generate_demo_2, generate_demo_4, generate_demo_5):
        with pytest.raises(NotImplementedError, match="v0.2.0/v0.3.0"):
            fn(tmp_path)
    paths = generate_phase1_demos(tmp_path)
    assert [p.name for p in paths] == [
        "01_bottling_line_logix.L5X",
        "03_kiln_furnace_slc500.zip",
    ]
