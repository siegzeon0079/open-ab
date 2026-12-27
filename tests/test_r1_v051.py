"""Clean-room unit tests for R1 (v0.5.1) fixes."""

from __future__ import annotations

import gzip
import io
import struct
import xml.etree.ElementTree as ET
import zipfile

import pytest

from open_ab.containers.faircom import build_acd_bytes, pack_fafa_record
from open_ab.containers.limits import read_gzip_bounded, read_zip_member_bounded
from open_ab.exporters.l5x_export import export_l5x
from open_ab.ir.model import (
    ControllerInfo,
    ProjectIR,
    RoutineInfo,
    SfcActionInfo,
    SfcBranchInfo,
    SfcChartInfo,
    SfcLinkInfo,
    SfcStepInfo,
    SfcTransitionInfo,
)
from open_ab.ladder.lang_convert import sfc_routine_to_st
from open_ab.ladder.svg_sfc import layout_sfc
from open_ab.parsers.logix_acd import parse_acd
from open_ab.parsers.logix_l5x import parse_l5x


def test_sfc_branch_leg_resolution_qualifiers_and_multiline_actions() -> None:
    action_body = (
        "Cmd_A := 1;\n"
        "Cmd_B := 2;\n"
        "Cmd_C := 3;\n"
        "Cmd_D := 4;\n"
        "Cmd_E := 5;\n"
        "Cmd_F := 6;\n"
        "Cmd_G := 7;\n"
        "Cmd_H := 8;"
    )
    sfc = SfcChartInfo(
        steps=[
            SfcStepInfo(
                id="0",
                operand="Step_Init",
                initial=True,
                actions=[
                    SfcActionInfo(
                        id="a1",
                        operand="Act_Init",
                        qualifier="NonStored",
                        body=action_body,
                    )
                ],
            ),
            SfcStepInfo(id="2", operand="Step_Left"),
            SfcStepInfo(id="3", operand="Step_Right"),
        ],
        transitions=[
            SfcTransitionInfo(id="1", operand="Trans_Start", condition="Start_Cond;"),
            SfcTransitionInfo(id="4", operand="Trans_Done", condition="Done_Cond;"),
        ],
        branches=[
            SfcBranchInfo(
                id="10",
                branch_type="Selection",
                branch_flow="Diverge",
                legs=["11", "12"],
            ),
            SfcBranchInfo(
                id="20",
                branch_type="Selection",
                branch_flow="Converge",
                legs=["21", "22"],
            ),
        ],
        links=[
            SfcLinkInfo(from_id="0", to_id="1"),
            SfcLinkInfo(from_id="1", to_id="11"),
            SfcLinkInfo(from_id="11", to_id="2"),
            SfcLinkInfo(from_id="12", to_id="3"),
            SfcLinkInfo(from_id="2", to_id="21"),
            SfcLinkInfo(from_id="3", to_id="22"),
            SfcLinkInfo(from_id="21", to_id="4"),
            # Feedback loop back to initial step
            SfcLinkInfo(from_id="4", to_id="0"),
            # Self-loop after leg resolution (11 -> 12 both map to branch 10) must be skipped
            SfcLinkInfo(from_id="11", to_id="12"),
        ],
    )
    rtn = RoutineInfo(name="Seq_SFC", language="SFC", sfc=sfc)
    lay = layout_sfc(rtn)
    ET.fromstring(lay.svg)

    # Qualifier normalized NonStored -> N
    assert ">N<" in lay.svg
    assert "NonStored" not in lay.svg
    # 6 lines rendered + "+2 more" truncation marker
    assert "Cmd_F := 6;" in lay.svg
    assert "+2 more" in lay.svg
    assert "Cmd_G := 7;" not in lay.svg
    # Diverging/converging branch connected with feedback loop in SVG
    assert "Step_Left" in lay.svg
    assert "Step_Right" in lay.svg
    assert 'class="sfc-fb-wire"' in lay.svg

    # Trailing semicolon stripped in sfc_routine_to_st()
    st_text = sfc_routine_to_st(rtn)
    assert "IF Start_Cond THEN" in st_text
    assert "IF Start_Cond; THEN" not in st_text
    assert "IF Done_Cond THEN" in st_text


def test_l5x_st_content_strips_crlf_newlines() -> None:
    xml = (
        b'<?xml version="1.0" encoding="UTF-8"?>'
        b'<RSLogix5000Content SchemaRevision="1.0" SoftwareRevision="33.00" '
        b'TargetName="SynthCtrl" TargetType="Controller">'
        b'<Controller Name="SynthCtrl">'
        b"<Programs>"
        b'<Program Name="MainProgram">'
        b"<Routines>"
        b'<Routine Name="MainST" Type="ST">'
        b"<STContent>"
        b'<Line Number="0"><![CDATA[\r\nA := 1;\r\n]]></Line>'
        b'<Line Number="1"><![CDATA[\nB := 2;\n]]></Line>'
        b"</STContent>"
        b"</Routine>"
        b'<Routine Name="SeqSFC" Type="SFC">'
        b"<SFCContent>"
        b'<Step ID="0" Operand="S0" InitialStep="true">'
        b'<Action ID="1" Operand="A0" Qualifier="Stored">'
        b"<Body><STContent>"
        b'<Line Number="0"><![CDATA[\r\nX := 1;\r\n]]></Line>'
        b'<Line Number="1"><![CDATA[\r\nY := 2;\r\n]]></Line>'
        b"</STContent></Body>"
        b"</Action>"
        b"</Step>"
        b"</SFCContent>"
        b"</Routine>"
        b"</Routines>"
        b"</Program>"
        b"</Programs>"
        b"</Controller>"
        b"</RSLogix5000Content>"
    )
    ir = parse_l5x(xml, "synth_st_crlf.L5X")
    st_rtn = next(r for r in ir.all_routines() if r.name == "MainST")
    assert st_rtn.st_lines == ["A := 1;", "B := 2;"]
    sfc_rtn = next(r for r in ir.all_routines() if r.name == "SeqSFC")
    assert sfc_rtn.sfc is not None
    assert sfc_rtn.sfc.steps[0].actions[0].body == "X := 1;\nY := 2;"


def test_acd_compiled_ird_region_nt_emitted_as_st_not_fbd() -> None:
    def _v24_comp(obj_id: int, parent_id: int, name: str, cid: int, mcid: int) -> bytes:
        buf = bytearray(0xD0)
        struct.pack_into("<II", buf, 12, obj_id, parent_id)
        enc = name.encode("utf-16le")
        buf[0x14 : 0x14 + len(enc)] = enc
        struct.pack_into("<H", buf, 0x9A, cid)
        struct.pack_into("<H", buf, 0xCA, mcid)
        return pack_fafa_record(bytes(buf))

    def _nl_link(obj_id: int, parent_id: int) -> bytes:
        return pack_fafa_record(struct.pack("<III", 0x0002, parent_id, obj_id))

    def _region_nt(reg_id: int, text: str) -> bytes:
        raw = text.encode("utf-16le")
        hdr = bytearray(0x33)
        struct.pack_into("<I", hdr, 2, reg_id)
        hdr[6:15] = b"REGION NT"
        struct.pack_into("<I", hdr, 0x2F, len(raw))
        return pack_fafa_record(bytes(hdr) + raw)

    def _regnlink(entries: list[tuple[int, int, int]]) -> bytes:
        buf = bytearray(0x906)
        struct.pack_into("<H", buf, 0x2C, 22)
        for rid, cur_id, nxt_id in entries:
            slot = bytearray(22)
            struct.pack_into("<III", slot, 10, rid, cur_id, nxt_id)
            buf.extend(slot)
        return bytes(buf)

    prog_id, coll_id = 0x1000, 0x1001
    rtn_ird, rtn_fbd = 0x2001, 0x2002
    sheet_ird, sheet_fbd = 0x3001, 0x3002
    reg_ird, reg_fbd = 0x4001, 0x4002

    comps = (
        _v24_comp(prog_id, 0, "CellProgram", 0x0068, 0x0068)
        + _v24_comp(coll_id, prog_id, "RxRoutineCollection", 0x0068, 0x006D)
        + _v24_comp(rtn_ird, coll_id, "Compiled_ST", 0x0068, 0x006D)
        + _v24_comp(rtn_fbd, coll_id, "Scale_FBD", 0x0068, 0x006D)
    )
    nameless = _nl_link(sheet_ird, rtn_ird) + _nl_link(sheet_fbd, rtn_fbd)
    sb_region = _region_nt(reg_ird, "XIC(Cond_Tag) IRD() CALL(Sub_ST);") + _region_nt(
        reg_fbd, "OTL(SCL_01.EnableIn)MOV(Raw_In,SCL_01.In)XIC(SCL_01.EnableIn)SCL(SCL_01);"
    )
    regnlink = _regnlink(
        [
            (sheet_ird, sheet_ird, reg_ird),
            (sheet_ird, reg_ird, 0xFFFFFFFF),
            (sheet_fbd, sheet_fbd, reg_fbd),
            (sheet_fbd, reg_fbd, 0xFFFFFFFF),
        ]
    )
    acd = build_acd_bytes(
        {
            "Comps.Dat": comps,
            "Nameless.Dat": nameless,
            "SbRegion.Dat": sb_region,
            "RegnLink.Dat": regnlink,
        },
        build_ver=3805,
        compress=True,
    )
    ir = parse_acd(acd, "synth_ird.ACD")
    by_name = {r.name: r for r in ir.all_routines()}
    assert by_name["Compiled_ST"].language == "ST"
    assert "Compiled Studio 5000 REGION NT" in by_name["Compiled_ST"].st_lines[0]
    assert by_name["Scale_FBD"].language == "FBD"
    assert any(el.get("type") == "SCL" for el in by_name["Scale_FBD"].fbd_elements)


def test_bounded_decompression_caps_reject_oversized_payloads() -> None:
    gz_payload = gzip.compress(b"A" * 2048)
    with pytest.raises(ValueError, match="exceeds maximum decompressed size"):
        read_gzip_bounded(gz_payload, max_bytes=1024)
    assert len(read_gzip_bounded(gz_payload, max_bytes=4096)) == 2048

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("big.txt", b"B" * 2048)
    buf.seek(0)
    with zipfile.ZipFile(buf, "r") as zf:
        with pytest.raises(ValueError, match="exceeds maximum decompressed size"):
            read_zip_member_bounded(zf, "big.txt", max_bytes=1024)
        assert len(read_zip_member_bounded(zf, "big.txt", max_bytes=4096)) == 2048


def test_export_l5x_accepts_integer_revision_values() -> None:
    ir = ProjectIR(
        source_name="int_rev.L5X",
        format_id="l5x",
        controller=ControllerInfo(
            name="IntRevCtrl",
            software_version=33,  # type: ignore[arg-type]
            major_rev=33,  # type: ignore[arg-type]
            minor_rev=11,  # type: ignore[arg-type]
        ),
    )
    xml_out = export_l5x(ir)
    root = ET.fromstring(xml_out)
    assert root.attrib["SoftwareRevision"] == "33.11"
