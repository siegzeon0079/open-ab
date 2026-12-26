"""Synthetic clean-room unit tests for Phase 2 parsers (PF525, PF40P, CCW)."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

from open_ab.containers.sevenzip import build_7z_bytes
from open_ab.parsers import (
    build_pf525_iuux_bytes,
    detect_format,
    parse_ccw_ccwarc,
    parse_ccw_udfb_7z,
    parse_ccw_udfb_zip,
    parse_file,
    parse_pf40p_csf,
    parse_pf525_iuux,
)


def test_pf525_iuux_hex_scaling_and_dlf() -> None:
    iuux = build_pf525_iuux_bytes(
        name="Auger_VFD",
        address="192.168.10.21",
        family_text="PowerFlex 525",
        config_text="1P 240V 1.0HP",
        params=[
            {"num": 46, "name": "Start Source 1", "group": "Basic Program", "default": 1, "actual": 5},
            {"num": 47, "name": "Speed Reference1", "group": "Basic Program", "default": 1, "actual": 15},
            {"num": 41, "name": "Accel Time 1", "group": "Basic Program", "default": 10.0, "actual": 4.5, "scale": 0.1, "units": "s"},
            {"num": 44, "name": "Maximum Freq", "group": "Motor Control", "default": 60.0, "actual": 60.0, "scale": 0.1, "units": "Hz"},
        ],
    )
    drive = parse_pf525_iuux(iuux, source_name="Auger_VFD.iuux")
    assert drive.name == "Auger_VFD"
    assert drive.model == "PowerFlex 525"
    assert drive.rating == "1P 240V 1.0HP"
    assert drive.address == "192.168.10.21"
    # Param 44 is unchanged so it should not appear in diffs.
    assert len(drive.diffs) == 3
    by_num = {d.param_number: d for d in drive.diffs}
    assert by_num["P046"].name == "Start Source 1"
    assert by_num["P046"].category == "comm"
    assert by_num["P046"].group == "Basic Program"
    assert by_num["P041"].default_value == "10"
    assert by_num["P041"].actual_value == "4.5"
    assert by_num["P041"].units == "s"


def test_pf40p_csf_text_and_xml() -> None:
    csf_text = """
# Synthetic PowerFlex 40P parameter file
Name = Infeed_VFD
Model = PowerFlex 40P
Rating = 3P 480V 2.0HP
Address = 192.168.10.30
Firmware = 4.001
P036 | Start Source | 0 | 5 | | Basic Program
P038 | Speed Reference | 0 | 5 | | Basic Program
P039 | Accel Time 1 | 10.0 | 10.0 | s | Basic Program
"""
    d_txt = parse_pf40p_csf(csf_text, source_name="infeed.csf")
    assert d_txt.name == "Infeed_VFD"
    assert d_txt.address == "192.168.10.30"
    assert len(d_txt.diffs) == 2
    assert d_txt.diffs[0].param_number == "P036"
    assert d_txt.diffs[0].category == "comm"

    csf_xml = """<Drive Name="Outfeed_VFD" Model="PowerFlex 40P" Address="192.168.10.31">
      <Parameter Num="P040" Name="Decel Time 1" Default="10.0" Value="5.0" Units="s" Group="Basic Program"/>
    </Drive>"""
    d_xml = parse_pf40p_csf(csf_xml, source_name="outfeed.csf")
    assert d_xml.name == "Outfeed_VFD"
    assert len(d_xml.diffs) == 1
    assert d_xml.diffs[0].actual_value == "5.0"


def test_ccwarc_quickld_pvc_cha_guard_and_embedded_iuux(tmp_path: Path) -> None:
    iuux = build_pf525_iuux_bytes(
        name="Auger_VFD",
        address="192.168.10.21",
        params=[{"num": 46, "name": "Start Source 1", "group": "Basic Program", "default": 1, "actual": 5}],
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "Project.ccwsln",
            'Project("{00000000-0000-0000-0000-000000000001}") = "GrainSilo_M850", "GrainSilo.ccwproj"\n'.encode(
                "utf-16le"
            ),
        )
        zf.writestr(
            "controller/Controller/Micro850/Micro850/SiloFill_LD.stf",
            "#info= QLD\nXIC(StartPB)OTE(AugerRun);\n",
        )
        zf.writestr(
            "controller/Controller/Micro850/Micro850/Scale_ST.stf",
            "ScaledWeight := RawWeight * 0.1;\n",
        )
        zf.writestr(
            "controller/Controller/Micro850/Micro850/LogicalValues.csv",
            "Name,DataType,Value,Description\nStartPB,BOOL,0,Start button\nAugerRun,BOOL,0,Auger coil\n",
        )
        zf.writestr("PVc Project/Library.pvc", "GrainSilo_HMI;2711R-T7T")
        zf.writestr("PVc Project/Runtime.cha", b"HEADER80" + b"X" * 200)
        zf.writestr("UDCProject/Auger_VFD.iuux", iuux)

    ccw_bytes = buf.getvalue()
    ir = parse_ccw_ccwarc(ccw_bytes, source_name="04_grain_silo_micro850.ccwarc")
    assert ir.format_id == "ccwarc"
    assert ir.controller.name == "GrainSilo_M850"
    assert ir.controller.processor_type == "Micro850"
    assert len(ir.tags) == 2
    assert len(ir.drives) == 1
    assert ir.drives[0].name == "Auger_VFD"
    assert len(ir.hmi_screens) == 1
    assert "2711R-T7T" in ir.hmi_screens[0].details
    assert ir.metadata["cha_guarded"] == ["PVc Project/Runtime.cha"]
    assert any(d.code == "OA004" for d in ir.diagnostics)
    langs = {r.language for r in ir.all_routines()}
    assert langs == {"RLL", "ST"}

    arc_path = tmp_path / "grain.ccwarc"
    arc_path.write_bytes(ccw_bytes)
    assert detect_format(arc_path) == "ccwarc"
    via_file = parse_file(arc_path)
    assert via_file.controller.name == "GrainSilo_M850"


def test_ccw_udfb_zip_and_7z(tmp_path: Path) -> None:
    summary = b'<Summary Name="ScaleWeight_UDFB" Description="Linear weight scaler"/>'
    isaxml = (
        b'<Pou Name="ScaleWeight" Language="ST">'
        b'<Variable Name="RawIn" DataType="REAL"/>'
        b'<Body>ScaleWeight := RawIn * 0.5;</Body>'
        b"</Pou>"
    )
    annex = b"ANNEX_META=1"

    zbuf = io.BytesIO()
    with zipfile.ZipFile(zbuf, "w") as zf:
        zf.writestr("Summary.xml", summary)
        zf.writestr("ScaleWeight.isaxml", isaxml)
        zf.writestr("ScaleWeight.annex", annex)
    ir_zip = parse_ccw_udfb_zip(zbuf.getvalue(), source_name="ScaleWeight.zip")
    assert ir_zip.format_id == "udfb_zip"
    assert len(ir_zip.aois) == 1
    assert ir_zip.aois[0].name == "ScaleWeight"
    assert ir_zip.aois[0].routines[0].language == "ST"

    sz_bytes = build_7z_bytes(
        {
            "Summary.xml": summary,
            "Controller.isaxml": b'<Pou Name="Ctrl" Language="ST"><Body>x := 1;</Body></Pou>',
            "ScaleWeight.isaxml": isaxml,
            "ScaleWeight.annex": annex,
        },
        codec="lzma2",
    )
    ir_7z = parse_ccw_udfb_7z(sz_bytes, source_name="ScaleWeight.UDFB.7z")
    assert ir_7z.format_id == "udfb_7z"
    assert len(ir_7z.aois) == 2

    sz_path = tmp_path / "ScaleWeight.UDFB.7z"
    sz_path.write_bytes(sz_bytes)
    assert detect_format(sz_path) == "udfb_7z"
    via_file = parse_file(sz_path)
    assert via_file.format_id == "udfb_7z"
