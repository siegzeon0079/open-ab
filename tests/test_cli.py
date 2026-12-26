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
    assert capsys.readouterr().out.strip() == "open-ab 0.2.0"


def test_cli_demos_inspect_export_lint(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    demo_dir = tmp_path / "demos"
    assert main(["demos", "--out", str(demo_dir)]) == 0
    capsys.readouterr()

    demo1 = demo_dir / "01_bottling_line_logix.L5X"
    demo4 = demo_dir / "04_grain_silo_micro850.ccwarc"
    assert demo1.exists()
    assert demo4.exists()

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

    capsys.readouterr()
    assert main(["lint", str(demo1), "--format", "json"]) == 0
    diags = json.loads(capsys.readouterr().out)
    assert isinstance(diags, list)
    assert any(d["code"] == "OA003" for d in diags)
