"""Tests for the open-ab CLI (--version, inspect, export, lint, demos)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from open_ab.cli import main


def test_cli_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert capsys.readouterr().out.strip() == "open-ab 0.3.3"


def test_cli_demos_inspect_export_lint(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    demo_dir = tmp_path / "demos"
    assert main(["demos", "--out", str(demo_dir)]) == 0
    capsys.readouterr()

    demo1 = demo_dir / "01_bottling_line_logix.L5X"
    demo2 = demo_dir / "02_water_treatment_optix.zip"
    demo4 = demo_dir / "04_grain_silo_micro850.ccwarc"
    demo5 = demo_dir / "05_palletizer_hmi_cell.zip"
    assert demo1.exists()
    assert demo2.exists()
    assert demo4.exists()
    assert demo5.exists()

    assert main(["inspect", str(demo1)]) == 0
    inspect_out = capsys.readouterr().out
    assert "BottlingLine_PLC" in inspect_out
    assert "1756-L83E" in inspect_out

    html_out = tmp_path / "dossier.html"
    assert main(["export", str(demo1), "-o", str(html_out), "--format", "html"]) == 0
    assert html_out.exists()
    html_text = html_out.read_text(encoding="utf-8")
    assert "<svg" in html_text
    assert "Safety" in html_text

    json_out = tmp_path / "project.json"
    assert main(["export", str(demo1), "-o", str(json_out), "--format", "json"]) == 0
    assert json.loads(json_out.read_text(encoding="utf-8"))["controller"]["name"] == "BottlingLine_PLC"

    csv_dir = tmp_path / "csv"
    assert main(["export", str(demo1), "-o", str(csv_dir), "--format", "csv"]) == 0
    assert (csv_dir / "tags.csv").exists()
    assert (csv_dir / "hardware.csv").exists()
    assert (csv_dir / "xref.csv").exists()

    plcopen_out = tmp_path / "project.plcopen.xml"
    assert main(["export", str(demo1), "-o", str(plcopen_out), "--format", "plcopen"]) == 0
    assert "http://www.plcopen.org/xml/tc6_0201" in plcopen_out.read_text(encoding="utf-8")

    bundle_out = tmp_path / "export.zip"
    assert main(["export", str(demo2), "-o", str(bundle_out), "--format", "zip"]) == 0
    import zipfile

    with zipfile.ZipFile(bundle_out) as zf:
        names = set(zf.namelist())
        assert {"dossier.html", "project.json", "plcopen.xml", "csv/tags.csv", "csv/hardware.csv", "csv/xref.csv"}.issubset(names)
        assert any(n.startswith("svg/lad/") for n in names)
        assert any(n.startswith("svg/fbd/") for n in names)
        assert any(n.startswith("svg/hmi/") for n in names)

    capsys.readouterr()
    assert main(["lint", str(demo1), "--format", "json"]) == 0
    diags = json.loads(capsys.readouterr().out)
    assert isinstance(diags, list)
    assert any(d["code"] == "OA003" for d in diags)
