"""Standards-compliant IEC 61131-3 PLCopen TC6 XML v2.01 exporter (pure stdlib)."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path

from open_ab import __version__
from open_ab.ir.model import AoiInfo, ProjectIR, RoutineInfo, TagInfo
from open_ab.ladder.neutral_ladder import (
    ASTNode,
    BranchNode,
    InstructionNode,
    LadderSyntaxError,
    SeriesNode,
    parse_neutral_ladder,
)

TC6_NS = "http://www.plcopen.org/xml/tc6_0201"
XHTML_NS = "http://www.w3.org/1999/xhtml"

ET.register_namespace("", TC6_NS)
ET.register_namespace("xhtml", XHTML_NS)

_ELEMENTARY_TYPES = {
    "BOOL",
    "BYTE",
    "WORD",
    "DWORD",
    "LWORD",
    "SINT",
    "INT",
    "DINT",
    "LINT",
    "USINT",
    "UINT",
    "UDINT",
    "ULINT",
    "REAL",
    "LREAL",
    "TIME",
    "STRING",
}

_IDENT_RE = re.compile(r"[^A-Za-z0-9_]+")


def _tc6(name: str) -> str:
    return f"{{{TC6_NS}}}{name}"


def _xhtml(name: str) -> str:
    return f"{{{XHTML_NS}}}{name}"


def _san(raw: str, fallback: str = "POU") -> str:
    cleaned = _IDENT_RE.sub("_", (raw or "").strip()).strip("_")
    if not cleaned:
        return fallback
    if cleaned[0].isdigit():
        return f"{fallback}_{cleaned}"
    return cleaned


def _append_type(parent: ET.Element, data_type: str) -> None:
    type_el = ET.SubElement(parent, _tc6("type"))
    upper = (data_type or "BOOL").strip().upper()
    if upper in _ELEMENTARY_TYPES:
        ET.SubElement(type_el, _tc6("string" if upper == "STRING" else upper))
    else:
        ET.SubElement(type_el, _tc6("derived"), {"name": data_type.strip() or "BOOL"})


def _append_var(sec_el: ET.Element, tag: TagInfo) -> None:
    attrs = {"name": _san(tag.name, "Var")}
    if tag.address and tag.address.startswith("%"):
        attrs["address"] = tag.address
    var_el = ET.SubElement(sec_el, _tc6("variable"), attrs)
    _append_type(var_el, tag.data_type)
    if tag.value:
        iv = ET.SubElement(var_el, _tc6("initialValue"))
        ET.SubElement(iv, _tc6("simpleValue"), {"value": tag.value})
    if tag.description:
        doc = ET.SubElement(var_el, _tc6("documentation"))
        p = ET.SubElement(doc, _xhtml("p"))
        p.text = tag.description


def _flatten_ast_instructions(node: ASTNode) -> list[InstructionNode]:
    if isinstance(node, InstructionNode):
        return [node]
    if isinstance(node, SeriesNode):
        out: list[InstructionNode] = []
        for ch in node.elements:
            out.extend(_flatten_ast_instructions(ch))
        return out
    if isinstance(node, BranchNode):
        out = []
        for br in node.branches:
            out.extend(_flatten_ast_instructions(br))
        return out
    return []


def _emit_ld_body(body_el: ET.Element, routine: RoutineInfo) -> None:
    ld_el = ET.SubElement(body_el, _tc6("LD"))
    local_id = 1
    rail_id = str(local_id)
    local_id += 1
    lr = ET.SubElement(ld_el, _tc6("leftPowerRail"), {"localId": rail_id})
    ET.SubElement(lr, _tc6("position"), {"x": "0", "y": "0"})
    ET.SubElement(lr, _tc6("connectionPointOut"), {"formalParameter": "none"})

    y = 40
    for rung in routine.rungs:
        prev_id = rail_id
        x = 60
        try:
            ast = parse_neutral_ladder(rung.neutral_text)
            instructions = _flatten_ast_instructions(ast.root)
        except LadderSyntaxError:
            instructions = []

        if not instructions:
            cmt = ET.SubElement(ld_el, _tc6("comment"), {"localId": str(local_id), "height": "24", "width": "320"})
            local_id += 1
            ET.SubElement(cmt, _tc6("position"), {"x": str(x), "y": str(y)})
            cnt = ET.SubElement(cmt, _tc6("content"))
            p = ET.SubElement(cnt, _xhtml("p"))
            p.text = rung.neutral_text
            y += 48
            continue

        for inst in instructions:
            cid = str(local_id)
            local_id += 1
            op = inst.mnemonic.upper()
            operand = inst.operands[0] if inst.operands else ""

            if inst.kind == "contact":
                attrs = {
                    "localId": cid,
                    "negated": "true" if op in ("XIO", "NCON", "NC") else "false",
                }
                el = ET.SubElement(ld_el, _tc6("contact"), attrs)
                ET.SubElement(el, _tc6("position"), {"x": str(x), "y": str(y)})
                cpi = ET.SubElement(el, _tc6("connectionPointIn"))
                ET.SubElement(cpi, _tc6("connection"), {"refLocalId": prev_id})
                ET.SubElement(el, _tc6("connectionPointOut"))
                var_el = ET.SubElement(el, _tc6("variable"))
                var_el.text = operand or "Tag"
            elif inst.kind == "coil":
                attrs = {"localId": cid, "negated": "false"}
                if op in ("OTL", "SET", "S"):
                    attrs["storage"] = "set"
                elif op in ("OTU", "RST", "R"):
                    attrs["storage"] = "reset"
                el = ET.SubElement(ld_el, _tc6("coil"), attrs)
                ET.SubElement(el, _tc6("position"), {"x": str(x), "y": str(y)})
                cpi = ET.SubElement(el, _tc6("connectionPointIn"))
                ET.SubElement(cpi, _tc6("connection"), {"refLocalId": prev_id})
                ET.SubElement(el, _tc6("connectionPointOut"))
                var_el = ET.SubElement(el, _tc6("variable"))
                var_el.text = operand or "Out"
            else:
                el = ET.SubElement(ld_el, _tc6("block"), {"localId": cid, "typeName": op})
                ET.SubElement(el, _tc6("position"), {"x": str(x), "y": str(y)})
                in_vars = ET.SubElement(el, _tc6("inputVariables"))
                v_en = ET.SubElement(in_vars, _tc6("variable"), {"formalParameter": "EN"})
                cpi = ET.SubElement(v_en, _tc6("connectionPointIn"))
                ET.SubElement(cpi, _tc6("connection"), {"refLocalId": prev_id})
                out_vars = ET.SubElement(el, _tc6("outputVariables"))
                v_eno = ET.SubElement(out_vars, _tc6("variable"), {"formalParameter": "ENO"})
                ET.SubElement(v_eno, _tc6("connectionPointOut"))
            prev_id = cid
            x += 120
        y += 60

    rr = ET.SubElement(ld_el, _tc6("rightPowerRail"), {"localId": str(local_id)})
    ET.SubElement(rr, _tc6("position"), {"x": "1000", "y": "0"})
    ET.SubElement(rr, _tc6("connectionPointIn"))


def _emit_fbd_body(body_el: ET.Element, routine: RoutineInfo) -> None:
    fbd_el = ET.SubElement(body_el, _tc6("FBD"))
    local_id = 1
    id_map: dict[str, str] = {}

    for elem in routine.fbd_elements:
        kind = str(elem.get("kind", "")).upper()
        if kind in ("SHEET", "WIRE"):
            continue
        raw_id = str(elem.get("id", local_id))
        lid = str(local_id)
        local_id += 1
        id_map[raw_id] = lid
        x = str(int(float(elem.get("x", 100))))
        y = str(int(float(elem.get("y", 100))))

        if kind in ("IREF", "ICON"):
            iv = ET.SubElement(fbd_el, _tc6("inVariable"), {"localId": lid})
            ET.SubElement(iv, _tc6("position"), {"x": x, "y": y})
            ET.SubElement(iv, _tc6("connectionPointOut"))
            expr = ET.SubElement(iv, _tc6("expression"))
            expr.text = str(elem.get("operand") or elem.get("name") or "In")
        elif kind in ("OREF", "OCON"):
            ov = ET.SubElement(fbd_el, _tc6("outVariable"), {"localId": lid})
            ET.SubElement(ov, _tc6("position"), {"x": x, "y": y})
            ET.SubElement(ov, _tc6("connectionPointIn"))
            expr = ET.SubElement(ov, _tc6("expression"))
            expr.text = str(elem.get("operand") or elem.get("name") or "Out")
        else:
            btype = str(elem.get("type") or kind or "BLOCK")
            blk = ET.SubElement(fbd_el, _tc6("block"), {"localId": lid, "typeName": btype})
            ET.SubElement(blk, _tc6("position"), {"x": x, "y": y})
            ET.SubElement(blk, _tc6("inputVariables"))
            ET.SubElement(blk, _tc6("outputVariables"))


def _emit_st_body(body_el: ET.Element, lines: list[str]) -> None:
    st_el = ET.SubElement(body_el, _tc6("ST"))
    p_el = ET.SubElement(st_el, _xhtml("p"))
    p_el.text = "\n".join(lines) if lines else "(* Empty ST body *)"


def _emit_routine_pou(
    pous_el: ET.Element,
    name: str,
    pou_type: str,
    routine: RoutineInfo,
    params: list[TagInfo] | None = None,
    locals_: list[TagInfo] | None = None,
) -> None:
    pou_el = ET.SubElement(pous_el, _tc6("pou"), {"name": _san(name), "pouType": pou_type})
    iface = ET.SubElement(pou_el, _tc6("interface"))
    if params:
        in_sec = ET.SubElement(iface, _tc6("inputVars"))
        for p in params:
            _append_var(in_sec, p)
    if locals_:
        loc_sec = ET.SubElement(iface, _tc6("localVars"))
        for loc in locals_:
            _append_var(loc_sec, loc)

    body = ET.SubElement(pou_el, _tc6("body"))
    lang = routine.language.upper()
    if lang == "ST" or (routine.st_lines and not routine.rungs and not routine.fbd_elements):
        _emit_st_body(body, routine.st_lines)
    elif lang == "FBD" or (routine.fbd_elements and not routine.rungs):
        _emit_fbd_body(body, routine)
    else:
        _emit_ld_body(body, routine)


def _emit_aoi_pou(pous_el: ET.Element, aoi: AoiInfo) -> None:
    if aoi.routines:
        _emit_routine_pou(
            pous_el,
            aoi.name,
            "functionBlock",
            aoi.routines[0],
            params=aoi.parameters,
            locals_=aoi.local_tags,
        )
    else:
        dummy = RoutineInfo(name=aoi.name, language="ST", st_lines=["(* AOI stub *)"])
        _emit_routine_pou(
            pous_el,
            aoi.name,
            "functionBlock",
            dummy,
            params=aoi.parameters,
            locals_=aoi.local_tags,
        )


def export_plcopen_xml(ir: ProjectIR, out_path: Path | None = None) -> str:
    """Serialize a :class:`ProjectIR` to formatted PLCopen TC6 XML v2.01."""
    proj = ET.Element(_tc6("project"))
    ET.SubElement(
        proj,
        _tc6("fileHeader"),
        {
            "companyName": "open-ab",
            "productName": "open-ab",
            "productVersion": __version__,
            "creationDateTime": "2026-01-15T00:00:00",
        },
    )
    ch = ET.SubElement(
        proj,
        _tc6("contentHeader"),
        {"name": _san(ir.controller.name or ir.source_name, "OpenAbProject")},
    )
    ci = ET.SubElement(ch, _tc6("coordinateInfo"))
    for coord in ("fbd", "ld", "sfc"):
        ce = ET.SubElement(ci, _tc6(coord))
        ET.SubElement(ce, _tc6("scaling"), {"x": "1", "y": "1"})

    types_el = ET.SubElement(proj, _tc6("types"))
    ET.SubElement(types_el, _tc6("dataTypes"))
    pous_el = ET.SubElement(types_el, _tc6("pous"))

    for aoi in ir.aois:
        _emit_aoi_pou(pous_el, aoi)

    used_names: set[str] = {_san(a.name) for a in ir.aois}
    for prog in ir.programs:
        for routine in prog.routines:
            raw_name = f"{prog.name}_{routine.name}" if prog.name else routine.name
            pname = _san(raw_name, "Routine")
            if pname in used_names:
                suffix = 2
                while f"{pname}_{suffix}" in used_names:
                    suffix += 1
                pname = f"{pname}_{suffix}"
            used_names.add(pname)
            _emit_routine_pou(pous_el, pname, "program", routine)

    inst_el = ET.SubElement(proj, _tc6("instances"))
    cfgs = ET.SubElement(inst_el, _tc6("configurations"))
    cfg = ET.SubElement(cfgs, _tc6("configuration"), {"name": "Config1"})
    res = ET.SubElement(cfg, _tc6("resource"), {"name": _san(ir.controller.name, "Controller")})

    for task in ir.tasks:
        t_attrs = {"name": _san(task.name, "MainTask"), "priority": str(task.priority or 10)}
        if task.rate_ms is not None:
            t_attrs["interval"] = f"T#{int(task.rate_ms)}ms"
        t_el = ET.SubElement(res, _tc6("task"), t_attrs)
        for sp in task.scheduled_programs:
            ET.SubElement(
                t_el,
                _tc6("pouInstance"),
                {"name": _san(sp, "Program"), "typeName": _san(sp, "Program")},
            )

    if ir.tags:
        gv = ET.SubElement(res, _tc6("globalVars"))
        for tag in ir.tags:
            _append_var(gv, tag)

    ET.indent(proj, space="  ")
    xml_bytes = ET.tostring(proj, encoding="utf-8", xml_declaration=True)
    xml_text = xml_bytes.decode("utf-8") + "\n"

    if out_path is not None:
        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(xml_text, encoding="utf-8")
    return xml_text
