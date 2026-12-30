"""Focused unit tests for AB8.1 security hardening guards."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pytest

from open_ab.containers.limits import (
    check_zip_limits,
    parse_xml_safe,
    read_all_zip_members_bounded,
    validate_zip_member_path,
)
from open_ab.exporters.csv_export import export_csv_bundle, sanitize_csv_cell
from open_ab.ir.model import ControllerInfo, ProjectIR, TagInfo


def _make_zip_bytes(names: list[str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name in names:
            zf.writestr(name, b"ok")
    return buf.getvalue()


@pytest.mark.parametrize(
    "bad_path",
    [
        "",
        "../evil.xml",
        "dir/../../evil.xml",
        "/etc/passwd",
        "\\windows\\system32\\cmd.exe",
        "C:\\evil.xml",
        "good\x00evil.xml",
    ],
)
def test_validate_zip_member_path_rejects_traversal_and_absolute(bad_path: str) -> None:
    with pytest.raises(ValueError):
        validate_zip_member_path(bad_path)


def test_check_zip_limits_rejects_traversal_member() -> None:
    data = _make_zip_bytes(["ok.xml", "../escape.xml"])
    with (
        zipfile.ZipFile(io.BytesIO(data), "r") as zf,
        pytest.raises(ValueError, match="traversal"),
    ):
        check_zip_limits(zf)


def test_read_all_zip_members_bounded_rejects_traversal() -> None:
    data = _make_zip_bytes(["ok.xml", "../escape.xml"])
    with (
        zipfile.ZipFile(io.BytesIO(data), "r") as zf,
        pytest.raises(ValueError, match="traversal"),
    ):
        read_all_zip_members_bounded(zf)


def test_check_zip_limits_accepts_valid_relative_members() -> None:
    data = _make_zip_bytes(["project.L5X", "dir/sub/data.xml"])
    with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
        check_zip_limits(zf)


@pytest.mark.parametrize(
    "payload",
    [
        '<!DOCTYPE foo [<!ENTITY xxe "boom">]><root/>',
        "<!doctype html><root/>",
        '<?xml version="1.0"?><!ENTITY test "x"><root/>',
        b'<!DOCTYPE foo [<!ENTITY xxe "boom">]><root/>',
    ],
)
def test_parse_xml_safe_rejects_dtd_and_entity(payload: str | bytes) -> None:
    with pytest.raises(ValueError, match="DTD/ENTITY"):
        parse_xml_safe(payload)


def test_parse_xml_safe_accepts_valid_xml() -> None:
    root = parse_xml_safe('<RSLogix5000Content SchemaRevision="1.0"><Controller Name="C1"/></RSLogix5000Content>')
    assert root.tag == "RSLogix5000Content"
    assert root.find("Controller") is not None


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("=SUM(A1:A2)", "'=SUM(A1:A2)"),
        ("+cmd|' /C calc'!A0", "'+cmd|' /C calc'!A0"),
        ("-cmd|' /C calc'!A0", "'-cmd|' /C calc'!A0"),
        ("@SUM(1+1)", "'@SUM(1+1)"),
        ("\t=1+1", "'\t=1+1"),
        ("\r=1+1", "'\r=1+1"),
        ("-42", "-42"),
        ("-3.14", "-3.14"),
        ("-1.5e-3", "-1.5e-3"),
        ("normal_tag", "normal_tag"),
        (-12, -12),
        (3.5, 3.5),
    ],
)
def test_sanitize_csv_cell(raw: object, expected: object) -> None:
    assert sanitize_csv_cell(raw) == expected


def test_export_csv_bundle_neutralizes_formula_injection(tmp_path: Path) -> None:
    ir = ProjectIR(
        source_name="test.L5X",
        format_id="logix_l5x",
        controller=ControllerInfo(name="C1"),
        tags=[
            TagInfo(
                name="=EVIL",
                data_type="DINT",
                scope="Controller",
                value="-42",
                description="@cmd",
            )
        ]
    )
    export_csv_bundle(ir, tmp_path)
    tags_csv = (tmp_path / "tags.csv").read_text(encoding="utf-8")
    assert "'=EVIL" in tags_csv
    assert "'@cmd" in tags_csv
    assert ",-42," in tags_csv
