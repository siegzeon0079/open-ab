"""Connected Components Workbench (CCW) Micro800 / UDFB parser."""

from __future__ import annotations

import csv
import io
import logging
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from open_ab.containers.limits import (
    MAX_ZIP_MEMBERS,
    MAX_ZIP_TOTAL_BYTES,
    parse_xml_safe,
    read_all_zip_members_bounded,
    read_zip_member_bounded,
)
from open_ab.containers.sevenzip import read_7z_files
from open_ab.ir.model import (
    AoiInfo,
    ControllerInfo,
    HardwareNode,
    HmiScreenInfo,
    LintDiagnostic,
    ProgramInfo,
    ProjectIR,
    RoutineInfo,
    RungInfo,
    TagInfo,
)
from open_ab.parsers.drive_pf525 import parse_pf525_iuux

_LOG = logging.getLogger(__name__)
_MICRO8_RE = re.compile(r"(Micro8\d{2}[A-Za-z0-9_-]*)", re.IGNORECASE)
_PV800_MODEL_RE = re.compile(r"(2711R-[A-Z0-9]+)", re.IGNORECASE)


def _decode_text(raw: bytes) -> str:
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace").lstrip("\ufeff")
    if b"\x00" in raw[:64] and len(raw) % 2 == 0:
        return raw.decode("utf-16le", errors="replace").lstrip("\ufeff")
    return raw.decode("utf-8-sig", errors="replace")


_QLD_COMMENT_RE = re.compile(r"\(\*(.*?)\*\)", re.DOTALL)
_QLD_SOR_HDR_RE = re.compile(r"\bSOR\s*\[\s*\d+\s*,\s*\d+\s*\](?:\s*\(\*(?:.*?)\*\))*", re.IGNORECASE | re.DOTALL)
_QLD_EOR_RE = re.compile(r"\bEOR(?:\s*\[\s*\d+\s*,\s*\d+\s*\])?", re.IGNORECASE)
_QLD_FB_RE = re.compile(
    r"\bFB\s*\[\s*\d+\s*,\s*\d+\s*\]\s*\(\*([^*]*)\*\)\s*\(\*([^*]*)\*\)\s*\(((?:\(\*.*?\*\)|[^)])*)\)",
    re.IGNORECASE | re.DOTALL,
)
_QLD_OP_RE = re.compile(
    r"\b([A-Za-z_][A-Za-z0-9_]*)\s*\[\s*\d+\s*,\s*\d+\s*\]\s*\(\*([^*]*)\*\)(?:\s*\(\*[^*]*\*\))*",
    re.DOTALL,
)
_QLD_PIN_BIND_RE = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)\s*:\s*([^,;()]+)")


_QLD_CMP_MAP = {
    "=": "EQU",
    "<>": "NEQ",
    "<": "LES",
    "<=": "LEQ",
    ">": "GRT",
    ">=": "GEQ",
}
_QLD_MATH_MAP = {
    "+": "ADD",
    "-": "SUB",
    "*": "MUL",
    "/": "DIV",
}
_QLD_RAIL_FBS = frozenset({"R_TRIG", "F_TRIG", "TON", "TOF", "CTU", "CTD"})


def _convert_qld_fb(match: re.Match[str]) -> str:
    fb_type = match.group(1).strip()
    fb_inst = match.group(2).strip()
    pin_blob = match.group(3)

    # Strip empty (**) placeholders before reading pin:arg bindings
    cleaned_pins = _QLD_COMMENT_RE.sub(lambda m: f" {m.group(1).strip()} " if m.group(1).strip() else " ", pin_blob)
    in_part, _, out_part = cleaned_pins.partition(";")

    def _extract_pins(segment: str) -> list[tuple[str, str]]:
        bindings: list[tuple[str, str]] = []
        for pm in _QLD_PIN_BIND_RE.finditer(segment):
            pin = pm.group(1).strip()
            arg = pm.group(2).strip()
            if not arg or arg == "**":
                continue
            if pin.upper() == "EN" and arg.upper() == "EN":
                continue
            if pin.upper() == "ENO" and arg.upper() == "ENO":
                continue
            bindings.append((pin, arg))
        return bindings

    in_pins = _extract_pins(in_part)
    out_pins = _extract_pins(out_part)

    # CCW's "1 gain" block is a Move instruction
    if fb_type.lower() == "1 gain":
        src = next((a for p, a in in_pins if p.lower() == "i1"), in_pins[0][1] if in_pins else "?")
        dst = next((a for p, a in out_pins if p.lower() == "o1"), out_pins[0][1] if out_pins else "?")
        return f"MOV({src},{dst})"

    # Symbolic comparison operators (=, <>, <, <=, >, >=)
    if fb_type in _QLD_CMP_MAP:
        i1 = next((a for p, a in in_pins if p.lower() == "i1"), in_pins[0][1] if in_pins else "?")
        i2 = next((a for p, a in in_pins if p.lower() == "i2"), in_pins[1][1] if len(in_pins) > 1 else "?")
        return f"{_QLD_CMP_MAP[fb_type]}({i1},{i2})"

    # Symbolic math operators (+, -, *, /)
    if fb_type in _QLD_MATH_MAP:
        i1 = next((a for p, a in in_pins if p.lower() == "i1"), in_pins[0][1] if in_pins else "?")
        i2 = next((a for p, a in in_pins if p.lower() == "i2"), in_pins[1][1] if len(in_pins) > 1 else "?")
        o1 = next((a for p, a in out_pins if p.lower() == "o1"), out_pins[0][1] if out_pins else "?")
        return f"{_QLD_MATH_MAP[fb_type]}({i1},{i2},{o1})"

    # Inline rail FBs (R_TRIG, F_TRIG, TON, TOF, CTU, CTD): drop self-bound rail pins
    if fb_type.upper() in _QLD_RAIL_FBS:
        filtered = [
            (p, a)
            for p, a in in_pins + out_pins
            if not (p.upper() == a.upper() and p.upper() in ("CLK", "Q", "IN", "CU", "CD"))
        ]
        args = ([fb_inst] if fb_inst else []) + [f"{p}={a}" for p, a in filtered]
        return f"{fb_type.upper()}({','.join(args)})"

    safe_type = re.sub(r"\s+", "_", fb_type) or "FB"
    args = []
    if fb_inst:
        args.append(fb_inst)
    for pin, arg in in_pins + out_pins:
        args.append(f"{pin}={arg}")
    return f"{safe_type}({','.join(args)})"


def _normalize_qld_rung(raw_body: str) -> str:
    body = _QLD_SOR_HDR_RE.sub(" ", raw_body)
    body = _QLD_EOR_RE.sub(" ", body)
    body = _QLD_FB_RE.sub(_convert_qld_fb, body)
    body = _QLD_OP_RE.sub(lambda m: f"{m.group(1).upper()}({m.group(2).strip()})", body)
    # Remove any leftover (* ... *) or [c,r] annotations
    body = _QLD_COMMENT_RE.sub(" ", body)
    body = re.sub(r"\[\s*\d+\s*,\s*\d+\s*\]", " ", body)
    tokens = body.split()
    return " ".join(tokens).strip()


def _split_and_normalize_qld_rungs(text: str, source_name: str) -> list[RungInfo]:
    """Split a CCW QuickLD (``#info= QLD``) ``.stf`` body into one ``RungInfo`` per ``SOR...EOR``."""
    # Strip BOF/EOF, #info.../#end_info directive lines, and PROGRAM/END_PROGRAM wrappers.
    # NOTE: #info= QLD wraps the entire SOR...EOR body until #end_info at EOF, so never
    # strip the span between #info= and #end_info.
    lines = []
    for ln in text.replace("\r\n", "\n").replace("\r", "\n").splitlines():
        st = ln.strip()
        up = st.upper()
        if (
            not st
            or up in ("BOF", "EOF", "END_PROGRAM", "END_FUNCTION_BLOCK")
            or up.startswith(("PROGRAM ", "FUNCTION_BLOCK ", "#"))
        ):
            continue
        lines.append(ln)
    body = "\n".join(lines)

    # Locate every SOR ... EOR rung block, capturing any immediately preceding (* comment *)
    rungs: list[RungInfo] = []
    sor_pattern = re.compile(r"\bSOR\b.*?\bEOR\b(?:\s*\[\s*\d+\s*,\s*\d+\s*\])?", re.IGNORECASE | re.DOTALL)
    prev_end = 0
    for match in sor_pattern.finditer(body):
        prefix = body[prev_end : match.start()]
        comment = ""
        # Pick the last non-empty (* ... *) comment immediately preceding this SOR
        comments = [c.strip() for c in _QLD_COMMENT_RE.findall(prefix) if c.strip() and c.strip() != "*"]
        if comments:
            comment = " ".join(comments[-1].split())
        normalized = _normalize_qld_rung(match.group(0))
        if normalized:
            rungs.append(
                RungInfo(
                    number=len(rungs),
                    neutral_text=normalized,
                    comment=comment,
                    source=source_name,
                    dialect="ccw",
                )
            )
        prev_end = match.end()

    if rungs:
        return rungs

    # Fallback: single normalized body if SOR/EOR markers were absent
    fallback = _normalize_qld_rung(body)
    if fallback:
        return [RungInfo(number=0, neutral_text=fallback, source=source_name, dialect="ccw")]
    return []


def _parse_stf_routine(name: str, text: str, program_name: str, source_name: str) -> RoutineInfo:
    if "#info=" in text and "QLD" in text.upper():
        rungs = _split_and_normalize_qld_rungs(text, source_name)
        return RoutineInfo(name=name, language="RLL", program=program_name, rungs=rungs)

    st_lines = [ln.rstrip() for ln in text.splitlines() if ln.strip()]
    return RoutineInfo(name=name, language="ST", program=program_name, st_lines=st_lines)


def _parse_logical_values_csv(text: str) -> list[TagInfo]:
    tags: list[TagInfo] = []
    reader = csv.reader(io.StringIO(text))
    for row in reader:
        if not row or len(row) < 2:
            continue
        name = row[0].strip()
        if not name or name.lower() in ("name", "tagname", "symbol", "variable"):
            continue
        dtype = row[1].strip() if len(row) >= 2 else ""
        val = row[2].strip() if len(row) >= 3 else ""
        desc = row[3].strip() if len(row) >= 4 else ""
        tags.append(TagInfo(name=name, data_type=dtype, scope="Controller", value=val, description=desc))
    return tags


_ISAXML_BODY_TAGS = frozenset({"body", "poubody", "bodytext", "st", "ld", "source", "code"})
_ISAXML_POU_TAGS = frozenset({"pou", "functionblock", "program"})


def _parse_isaxml_entry(
    raw: bytes, fallback_name: str, source_name: str
) -> tuple[bool, str, str, list[TagInfo], RoutineInfo]:
    """Parse an ISaGRAF/CCW ``.isaxml`` (or XML POU) file.

    Returns ``(is_pou, root_tag, name, params, routine)``. Non-POU metadata files
    (such as ``Project``, ``Configuration``, or ``Resource`` without a body) return
    ``is_pou=False`` so callers can harvest project names/variables without emitting
    empty routine stubs.
    """
    text = _decode_text(raw)
    name = fallback_name
    lang = "ST"
    root_tag = ""
    is_pou = False
    params: list[TagInfo] = []
    body_text = ""
    try:
        root = parse_xml_safe(text.strip("\x00"))
        root_tag = root.tag.split("}", 1)[-1]
        name = root.attrib.get("Name", name) or name
        lang = root.attrib.get("Language", lang).upper() or lang
        if root_tag.lower() in _ISAXML_POU_TAGS:
            is_pou = True
        for el in root.iter():
            tag = el.tag.split("}", 1)[-1]
            tag_low = tag.lower()
            if tag_low in _ISAXML_POU_TAGS and root_tag.lower() in _ISAXML_POU_TAGS:
                if not name or tag_low == "pou":
                    name = el.attrib.get("Name", name) or name
                if el.attrib.get("Language"):
                    lang = el.attrib.get("Language", lang).upper() or lang
            elif tag in ("Variable", "Parameter", "LocalVar"):
                vname = el.attrib.get("Name", "").strip()
                if vname:
                    desc = (
                        el.attrib.get("Description")
                        or el.attrib.get("Comment")
                        or ""
                    ).strip()
                    params.append(
                        TagInfo(
                            name=vname,
                            data_type=el.attrib.get("DataType", el.attrib.get("Type", "")).strip(),
                            scope=name,
                            value=el.attrib.get("InitialValue", "").strip(),
                            description=desc,
                        )
                    )
            elif tag_low in _ISAXML_BODY_TAGS and (el.text or "").strip():
                body_text = el.text.strip()
                is_pou = True
    except ET.ParseError:
        body_text = text.strip()
        is_pou = bool(body_text)

    if lang == "LD" or ("#info=" in body_text and "QLD" in body_text.upper()):
        routine = _parse_stf_routine(name, body_text, program_name=name, source_name=source_name)
    else:
        routine = RoutineInfo(
            name=name,
            language="ST",
            program=name,
            st_lines=[ln.rstrip() for ln in body_text.splitlines() if ln.strip()],
        )
    return is_pou, root_tag, name, params, routine


def _parse_isaxml_pou(raw: bytes, fallback_name: str, source_name: str) -> tuple[str, list[TagInfo], RoutineInfo]:
    _is_pou, _root_tag, name, params, routine = _parse_isaxml_entry(raw, fallback_name, source_name)
    return name, params, routine


def _parse_pvc_metadata(raw: bytes, member_name: str) -> tuple[str, str]:
    text = _decode_text(raw).strip()
    parts = [p.strip() for p in re.split(r"[;,\r\n]+", text) if p.strip()]
    hmi_name = parts[0] if parts else Path(member_name).stem
    model_match = _PV800_MODEL_RE.search(text)
    model = model_match.group(1).upper() if model_match else (parts[1] if len(parts) > 1 else "PanelView 800")
    return hmi_name, model


def _parse_udfb_files(files: dict[str, bytes], source_name: str, format_id: str) -> ProjectIR:
    ctrl_name = Path(source_name).stem if source_name else "CCW_UDFB"
    summary_has_name = False
    aois: list[AoiInfo] = []
    tags: list[TagInfo] = []
    desc = ""

    for fname, raw in files.items():
        low = Path(fname).name.lower()
        if low == "summary.xml":
            text = _decode_text(raw)
            try:
                root = parse_xml_safe(text.strip("\x00"))
                if root.attrib.get("Name"):
                    ctrl_name = root.attrib["Name"]
                    summary_has_name = True
                desc = root.attrib.get("Description", "")
            except ET.ParseError:
                pass
        elif low.endswith(".isaxml"):
            is_pou, root_tag, pou_name, pou_params, pou_rout = _parse_isaxml_entry(
                raw, Path(fname).stem, source_name
            )
            if root_tag.lower() == "project" and not summary_has_name and pou_name:
                ctrl_name = pou_name
            tags.extend(pou_params)
            if is_pou:
                aois.append(
                    AoiInfo(
                        name=pou_name,
                        description=desc,
                        parameters=pou_params,
                        routines=[pou_rout],
                    )
                )
        elif low.endswith(".stf"):
            rname = Path(fname).stem
            pou_rout = _parse_stf_routine(rname, _decode_text(raw), "UDFB_Package", source_name)
            if pou_rout.rungs or pou_rout.st_lines:
                aois.append(AoiInfo(name=rname, description=desc, routines=[pou_rout]))
        elif low.endswith(".xml") and low != "summary.xml":
            is_pou, _root_tag, pou_name, pou_params, pou_rout = _parse_isaxml_entry(
                raw, Path(fname).stem, source_name
            )
            if is_pou and (pou_rout.rungs or pou_rout.st_lines):
                aois.append(
                    AoiInfo(
                        name=pou_name,
                        description=desc,
                        parameters=pou_params,
                        routines=[pou_rout],
                    )
                )
                tags.extend(pou_params)

    programs: list[ProgramInfo] = []
    if aois:
        programs.append(
            ProgramInfo(
                name="UDFB_Package",
                main_routine=aois[0].routines[0].name if aois[0].routines else "",
                routines=[r for a in aois for r in a.routines],
            )
        )

    return ProjectIR(
        source_name=source_name,
        format_id=format_id,
        controller=ControllerInfo(name=ctrl_name, family="Micro800", description=desc),
        programs=programs,
        aois=aois,
        tags=tags,
        metadata={"file_count": len(files)},
    )


def parse_ccw_udfb_zip(data: bytes, source_name: str = "") -> ProjectIR:
    """Parse a CCW UDFB .zip package (Summary.xml, *.isaxml, *.annex)."""
    with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
        files = read_all_zip_members_bounded(zf)
    return _parse_udfb_files(files, source_name=source_name, format_id="udfb_zip")


def parse_ccw_udfb_7z(data: bytes, source_name: str = "") -> ProjectIR:
    """Parse a CCW .UDFB.7z package using pure-stdlib 7z unpacking."""
    files = read_7z_files(data)
    return _parse_udfb_files(files, source_name=source_name, format_id="udfb_7z")


def parse_ccw_ccwarc(data: bytes, source_name: str = "") -> ProjectIR:
    """Parse a CCW .ccwarc archive (Micro800 + PV800 + PowerFlex 525 .iuux)."""
    ctrl_name = Path(source_name).stem if source_name else "CCW_Micro800"
    processor_type = "Micro850"
    routines: list[RoutineInfo] = []
    aois: list[AoiInfo] = []
    tags: list[TagInfo] = []
    hardware: list[HardwareNode] = []
    drives = []
    hmi_screens: list[HmiScreenInfo] = []
    diagnostics: list[LintDiagnostic] = []
    cha_guarded: list[str] = []

    with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
        infos = [i for i in zf.infolist() if not i.is_dir()]
        if len(infos) > MAX_ZIP_MEMBERS:
            raise ValueError(
                f"CCW archive contains {len(infos)} members, exceeding limit ({MAX_ZIP_MEMBERS})"
            )
        total_read = 0
        for info in infos:
            member = info.filename
            low = member.lower()
            raw = read_zip_member_bounded(zf, info)
            total_read += len(raw)
            if total_read > MAX_ZIP_TOTAL_BYTES:
                raise ValueError(
                    f"CCW archive exceeds maximum total decompressed size ({MAX_ZIP_TOTAL_BYTES} bytes)"
                )

            m_proc = _MICRO8_RE.search(member)
            if m_proc:
                processor_type = m_proc.group(1)

            if low.endswith(".ccwsln"):
                text = _decode_text(raw)
                for ln in text.splitlines():
                    if "Project(" in ln and '"' in ln:
                        quoted = re.findall(r'"([^"]+)"', ln)
                        non_guid = [q for q in quoted if not (q.startswith("{") and q.endswith("}"))]
                        if non_guid:
                            ctrl_name = non_guid[0]
                            break
            elif low.endswith(".stf"):
                rname = Path(member).stem
                routines.append(_parse_stf_routine(rname, _decode_text(raw), "MainProgram", member))
            elif low.endswith(".isaxml"):
                is_pou, _root_tag, pou_name, pou_params, pou_rout = _parse_isaxml_entry(
                    raw, Path(member).stem, member
                )
                tags.extend(pou_params)
                if is_pou:
                    aois.append(AoiInfo(name=pou_name, parameters=pou_params, routines=[pou_rout]))
            elif low.endswith("logicalvalues.csv"):
                tags.extend(_parse_logical_values_csv(_decode_text(raw)))
            elif low.endswith("library.pvc"):
                hmi_name, hmi_model = _parse_pvc_metadata(raw, member)
                hmi_screens.append(
                    HmiScreenInfo(
                        name=hmi_name,
                        hmi_family="PanelView 800",
                        details=f"Model={hmi_model} (Library.pvc)",
                    )
                )
                hardware.append(
                    HardwareNode(
                        name=hmi_name,
                        catalog_number=hmi_model,
                        category="HMI",
                        vendor="Rockwell Automation",
                        details="Library.pvc metadata",
                    )
                )
            elif low.endswith(".cha"):
                # 80-byte plaintext header-only guard; stop cleanly at encrypted payload.
                hdr = raw[:80]
                cha_guarded.append(member)
                diagnostics.append(
                    LintDiagnostic(
                        code="OA004",
                        severity="INFO",
                        message=(
                            f"PanelView 800 .cha file {member} stopped at 80-byte plaintext header "
                            f"({len(hdr)} B read; encrypted payload skipped)."
                        ),
                        location=member,
                    )
                )
            elif low.endswith(".iuux"):
                try:
                    drive = parse_pf525_iuux(raw, source_name=member)
                    drives.append(drive)
                    hardware.append(
                        HardwareNode(
                            name=drive.name,
                            catalog_number=drive.model,
                            category="DRIVE",
                            vendor="Rockwell Automation",
                            rack_slot_addr=drive.address,
                            firmware=drive.firmware,
                            details=drive.rating,
                        )
                    )
                except (zipfile.BadZipFile, ValueError, ET.ParseError) as exc:
                    _LOG.debug("Skipping unreadable embedded .iuux %s: %s", member, exc)

    hardware.insert(
        0,
        HardwareNode(
            name=ctrl_name,
            catalog_number=processor_type,
            category="CPU",
            vendor="Rockwell Automation",
            rack_slot_addr="0",
        ),
    )

    programs: list[ProgramInfo] = []
    if routines:
        programs.append(
            ProgramInfo(
                name="MainProgram",
                main_routine=routines[0].name,
                routines=routines,
            )
        )

    return ProjectIR(
        source_name=source_name,
        format_id="ccwarc",
        controller=ControllerInfo(
            name=ctrl_name,
            processor_type=processor_type,
            family="Micro800",
        ),
        programs=programs,
        aois=aois,
        tags=tags,
        hardware=hardware,
        drives=drives,
        hmi_screens=hmi_screens,
        diagnostics=diagnostics,
        metadata={"cha_guarded": cha_guarded},
    )
