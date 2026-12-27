"""Clean-room tests for v0.6.1: .vpd metadata/OA004, PVPlus caption tags, scoped OA001."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

from open_ab.analysis.lint import run_lint
from open_ab.exporters.html_dossier import export_html_dossier
from open_ab.ir.model import (
    AoiInfo,
    ControllerInfo,
    ProgramInfo,
    ProjectIR,
    RoutineInfo,
    RungInfo,
    TagInfo,
)
from open_ab.parsers.detector import detect_format, parse_file
from open_ab.parsers.hmi_pvplus import (
    build_gfx_bytes,
    build_pvplus_apa_bytes,
    parse_pvplus_project,
)


def _build_synthetic_vpd_bytes(
    *,
    release_version: str = "9.00.00",
    encryption: str = "GCM",
    schema_version: str = "4",
) -> bytes:
    manifest_lines = [
        "Manifest-Version: 1.0",
        f"Release-Version: {release_version}",
        f"Schema-Version: {schema_version}",
    ]
    if encryption:
        manifest_lines.append(f"Encryption: {encryption}")
    manifest_lines.extend(
        [
            "",
            "Name: ViewProject.h2.db",
            "FileType: Database",
            "",
            "Name: Documents/Guide.pdf",
            "FileType: Document",
            "",
            "Name: Images/res/icon.vg",
            "FileType: VectorGraphic",
            "",
        ]
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("META-INF/MANIFEST.MF", "\r\n".join(manifest_lines).encode("utf-8"))
        zf.writestr("META-INF/DIGEST.DF", b"SHA-256: synthetic-digest\r\n")
        zf.writestr("ViewProject.h2.db", b"\x00\x01\x02\x03ENCRYPTED_PLACEHOLDER")
        zf.writestr("Documents/Guide.pdf", b"%PDF-1.4\n%synthetic\n")
        zf.writestr("Images/res/icon.vg", b"VG_PLACEHOLDER")
    return buf.getvalue()


def test_vpd_metadata_oa004_and_dossier(tmp_path: Path) -> None:
    vpd_path = tmp_path / "PanelCell.vpd"
    vpd_bytes = _build_synthetic_vpd_bytes(release_version="9.00.00", encryption="GCM")
    vpd_path.write_bytes(vpd_bytes)

    assert detect_format(vpd_path) == "vpd"
    assert detect_format(tmp_path / "PanelCell.zip", vpd_bytes) == "vpd"

    ir = parse_file(vpd_path)
    assert ir.format_id == "vpd"
    assert ir.controller.name == "PanelCell"
    assert ir.controller.processor_type == "PanelView 5000"
    assert ir.controller.software_version == "9.00.00"
    assert ir.hardware
    assert ir.hardware[0].catalog_number == "PanelView 5000"
    assert ir.metadata["vpd_manifest"]["encryption"] == "GCM"
    assert ir.metadata["vpd_manifest"]["schema_version"] == "4"
    assert ir.metadata["vpd_assets"]["documents"] == ["Documents/Guide.pdf"]
    assert ir.metadata["vpd_assets"]["vector_graphics"] == ["Images/res/icon.vg"]
    assert "vpd_digest" in ir.metadata

    oa004 = [d for d in ir.diagnostics if d.code == "OA004"]
    assert len(oa004) == 1
    assert oa004[0].severity == "WARNING"
    assert "AES-GCM" in oa004[0].message
    assert "ViewProject.h2.db" in oa004[0].message

    html = export_html_dossier(ir)
    assert "PanelView 5000" in html
    assert "OA004" in html
    assert "Guide.pdf" in html


def test_pvplus_caption_embedded_tag_extraction() -> None:
    captions = {
        1: "/*S:0 {[PLC]Recipe.Name}*/",
        2: "/*N:9 {::[PLC]Program:Station1.Val} NOFILL DP:3*/",
    }
    gfx = build_gfx_bytes(
        "Overview.gfx",
        800,
        600,
        [
            {"name": "RecipeTxt", "widget_type": "Text", "x": 20, "y": 20, "width": 180, "height": 32, "sid": 1},
            {"name": "StationNum", "widget_type": "NumericDisplay", "x": 20, "y": 70, "width": 120, "height": 32, "sid": 2},
        ],
        compress_lzss=False,
    )
    apa = build_pvplus_apa_bytes({"Overview.gfx": gfx}, captions, compress_members=True)

    proj = parse_pvplus_project(apa, source_name="LineHMI.apa")
    assert len(proj.hmi_screens) == 1
    scr = proj.hmi_screens[0]
    assert scr.widgets[0].tag_refs == ["Recipe.Name"]
    assert scr.widgets[1].tag_refs == ["Val"]
    assert scr.tag_refs == ["Recipe.Name", "Val"]

    xref_tags = {e.tag for e in proj.xref}
    assert {"Recipe.Name", "Val"} == xref_tags
    assert all(e.instruction == "HMI" and e.access == "READ" for e in proj.xref)
    assert all(e.location == "HMI:Overview" for e in proj.xref)


def test_oa001_sibling_program_local_tags_no_false_positive() -> None:
    ir = ProjectIR(
        source_name="sibling_progs.L5X",
        format_id="l5x",
        controller=ControllerInfo(name="TestPLC"),
        tags=[
            TagInfo(name="LocalReady", data_type="BOOL", scope="ProgramA"),
            TagInfo(name="LocalReady", data_type="BOOL", scope="ProgramB"),
        ],
        programs=[
            ProgramInfo(
                name="ProgramA",
                routines=[RoutineInfo(name="Main", rungs=[RungInfo(0, "OTE(LocalReady);")])],
            ),
            ProgramInfo(
                name="ProgramB",
                routines=[RoutineInfo(name="Main", rungs=[RungInfo(0, "OTE(LocalReady);")])],
            ),
        ],
    )
    oa001 = [d for d in run_lint(ir) if d.code == "OA001"]
    assert oa001 == []


def test_oa001_sibling_aoi_local_tags_no_false_positive() -> None:
    ir = ProjectIR(
        source_name="sibling_aois.L5X",
        format_id="l5x",
        controller=ControllerInfo(name="TestPLC"),
        aois=[
            AoiInfo(
                name="ValveCtrl",
                local_tags=[TagInfo(name="CmdOut", data_type="BOOL", scope="ValveCtrl")],
                routines=[RoutineInfo(name="Logic", rungs=[RungInfo(0, "OTE(CmdOut);")])],
            ),
            AoiInfo(
                name="PumpCtrl",
                local_tags=[TagInfo(name="CmdOut", data_type="BOOL", scope="PumpCtrl")],
                routines=[RoutineInfo(name="Logic", rungs=[RungInfo(0, "OTE(CmdOut);")])],
            ),
        ],
    )
    oa001 = [d for d in run_lint(ir) if d.code == "OA001"]
    assert oa001 == []


def test_oa001_controller_tag_across_programs_still_caught() -> None:
    ir = ProjectIR(
        source_name="dup_ctrl.L5X",
        format_id="l5x",
        controller=ControllerInfo(name="TestPLC"),
        tags=[TagInfo(name="GlobalCoil", data_type="BOOL", scope="Controller")],
        programs=[
            ProgramInfo(
                name="ProgramA",
                routines=[RoutineInfo(name="Main", rungs=[RungInfo(0, "OTE(GlobalCoil);")])],
            ),
            ProgramInfo(
                name="ProgramB",
                routines=[RoutineInfo(name="Main", rungs=[RungInfo(0, "OTE(GlobalCoil);")])],
            ),
        ],
    )
    oa001 = [d for d in run_lint(ir) if d.code == "OA001"]
    assert len(oa001) == 1
    assert oa001[0].tag == "GlobalCoil"


def test_oa001_same_program_duplicate_local_tag_still_caught() -> None:
    ir = ProjectIR(
        source_name="dup_local.L5X",
        format_id="l5x",
        controller=ControllerInfo(name="TestPLC"),
        tags=[TagInfo(name="LocalCoil", data_type="BOOL", scope="ProgramA")],
        programs=[
            ProgramInfo(
                name="ProgramA",
                routines=[
                    RoutineInfo(name="Main", rungs=[RungInfo(0, "OTE(LocalCoil);")]),
                    RoutineInfo(name="Auto", rungs=[RungInfo(0, "OTE(LocalCoil);")]),
                ],
            ),
        ],
    )
    oa001 = [d for d in run_lint(ir) if d.code == "OA001"]
    assert len(oa001) == 1
    assert oa001[0].tag == "LocalCoil"
