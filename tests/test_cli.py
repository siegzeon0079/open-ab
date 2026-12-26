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
    assert capsys.readouterr().out.strip() == "open-ab 0.3.15"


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
    assert (csv_dir / "lint.csv").exists()
    assert (csv_dir / "lint.csv").read_text(encoding="utf-8").splitlines()[0] == (
        "code,severity,location,tag,message"
    )

    for demo_with_lint in (demo4, demo5):
        sub_csv = tmp_path / f"csv_{demo_with_lint.stem}"
        assert main(["export", str(demo_with_lint), "-o", str(sub_csv), "--format", "csv"]) == 0
        assert (sub_csv / "lint.csv").exists()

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

    bundle_d1 = tmp_path / "export_d1.zip"
    assert main(["export", str(demo1), "-o", str(bundle_d1), "--format", "zip"]) == 0
    with zipfile.ZipFile(bundle_d1) as zf:
        assert "csv/lint.csv" in zf.namelist()

    capsys.readouterr()
    assert main(["lint", str(demo1), "--format", "json"]) == 0
    diags = json.loads(capsys.readouterr().out)
    assert isinstance(diags, list)
    assert any(d["code"] == "OA003" for d in diags)


def test_cli_graceful_errors_no_traceback(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    empty_l5x = tmp_path / "empty.l5x"
    empty_l5x.write_bytes(b"")
    empty_acd = tmp_path / "empty.acd"
    empty_acd.write_bytes(b"")
    corrupt_zip = tmp_path / "corrupt.zip"
    corrupt_zip.write_bytes(b"PK\x03\x04corrupt")
    corrupt_7z = tmp_path / "corrupt.7z"
    corrupt_7z.write_bytes(b"7z\xbc\xaf\x27\x1cbad")
    corrupt_rss = tmp_path / "corrupt.rss"
    corrupt_rss.write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1bad")
    corrupt_cd3 = tmp_path / "corrupt.cd3"
    corrupt_cd3.write_bytes(b"LZ2short")
    garbage_bin = tmp_path / "garbage.bin"
    garbage_bin.write_bytes(b"\x01\x02\x03\x04not_an_archive")
    missing_l5x = tmp_path / "missing.l5x"

    for target in (
        missing_l5x,
        empty_l5x,
        empty_acd,
        corrupt_zip,
        corrupt_7z,
        corrupt_rss,
        corrupt_cd3,
        garbage_bin,
    ):
        rc = main(["inspect", str(target)])
        captured = capsys.readouterr()
        assert rc == 1
        assert "Traceback" not in captured.err
        assert "Traceback" not in captured.out
        assert captured.err.startswith("open-ab: error: ")
        assert len(captured.err.strip().splitlines()) == 1
