"""Studio 5000 / RSLogix 5000 .ACD binary archive parser."""

from __future__ import annotations

import re
import struct
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from open_ab.containers.faircom import iter_fafa_records, read_acd_streams
from open_ab.containers.limits import parse_xml_safe
from open_ab.ir.model import (
    ControllerInfo,
    CrossRefEntry,
    HardwareNode,
    LintDiagnostic,
    ProgramInfo,
    ProjectIR,
    RoutineInfo,
    RungInfo,
    TagInfo,
    TaskInfo,
)

_OBJ_REF_RE = re.compile(r"@([0-9A-Fa-f]{8})@")
_AMP_OBJ_REF_RE = re.compile(r"&([0-9A-Fa-f]{8})(?:&|(?=[:.,);\]\s]|$))")
_WRAPPED_MARKER = b"\xaa\x96\xaa\x0a"
_NEUTRAL_TEXT_RE = re.compile(
    r"(?:XIC|XIO|OTE|OTL|OTU|TON|TOF|RTO|CTU|CTD|RES|MOV|COP|JSR|RET|AFI|NOP|"
    r"EQU|NEQ|LES|LEQ|GRT|GEQ|ADD|SUB|MUL|DIV|CPT|MSG|GSV|SSV|MSO|MSF|MAM|MAJ|BST)\s*\(",
)
_PORT_XML_RE = re.compile(rb"<Port\b[^>]*/>|<Port\b.*?</Port>", re.DOTALL)


@dataclass
class _CompEntry:
    obj_id: int
    parent_id: int
    name: str
    class_id: int
    mirror_class_id: int = 0


def _read_utf16_cstr(buf: bytes, offset: int, max_bytes: int = 128) -> str:
    if offset >= len(buf):
        return ""
    chunk = buf[offset : min(len(buf), offset + max_bytes)]
    if len(chunk) % 2:
        chunk = chunk[:-1]
    end = len(chunk)
    for i in range(0, len(chunk), 2):
        if chunk[i] == 0 and chunk[i + 1] == 0:
            end = i
            break
    if end == 0:
        return ""
    text = chunk[:end].decode("utf-16le", errors="ignore")
    return "".join(ch for ch in text if 32 <= ord(ch) < 127)


def _detect_comps_schema(build_ver: int, comps_data: bytes) -> str:
    """Auto-detect Comps.Dat schema: 'v12-v20', 'v21', or 'v24-v37'.

    Note: The ACD footer ``build_ver`` is an internal build number (e.g.
    3149-3905), NOT the Studio 5000 major version (15, 24, 33). Always detect
    the layout structurally from ``Comps.Dat`` records first.
    """
    v24_votes = 0
    v12_votes = 0
    for inspected, rec in enumerate(iter_fafa_records(comps_data), start=1):
        p = rec.payload
        if len(p) >= 0xCC:
            c9a = struct.unpack_from("<H", p, 0x9A)[0]
            cca = struct.unpack_from("<H", p, 0xCA)[0]
            if c9a != 0 and c9a == cca:
                v24_votes += 1
        if len(p) >= 0x68:
            name_v12 = _read_utf16_cstr(p, 0x10, 80)
            c64 = struct.unpack_from("<H", p, 0x64)[0]
            if name_v12 and c64 != 0:
                v12_votes += 1
        if v24_votes >= 5 or v12_votes >= 5 or inspected >= 100:
            break

    if v24_votes > 0 and v24_votes >= v12_votes:
        return "v24-v37"
    if v12_votes > 0:
        if build_ver == 21 or (b"<Port" in comps_data and build_ver <= 23):
            return "v21"
        return "v12-v20"
    if b"<Port" in comps_data:
        return "v21"
    return "v24-v37" if build_ver >= 24 and build_ver < 100 else "v12-v20"


def _parse_comps(comps_data: bytes, schema: str) -> dict[int, _CompEntry]:
    entries: dict[int, _CompEntry] = {}
    for rec in iter_fafa_records(comps_data):
        p = rec.payload
        if schema == "v24-v37":
            if len(p) < 0x18:
                continue
            obj_id = struct.unpack_from("<I", p, 12)[0]
            parent_id = struct.unpack_from("<I", p, 16)[0]
            name = _read_utf16_cstr(p, 0x14, 128)
            class_id = struct.unpack_from("<H", p, 0x9A)[0] if len(p) >= 0x9C else 0
            mirror_class_id = struct.unpack_from("<H", p, 0xCA)[0] if len(p) >= 0xCC else 0
        else:
            if len(p) < 0x14:
                continue
            obj_id = struct.unpack_from("<I", p, 8)[0]
            parent_id = struct.unpack_from("<I", p, 12)[0]
            name = _read_utf16_cstr(p, 0x10, 84)
            class_id = struct.unpack_from("<H", p, 0x64)[0] if len(p) >= 0x66 else 0
            mirror_class_id = class_id

        if obj_id != 0 and name:
            entries[obj_id] = _CompEntry(
                obj_id=obj_id,
                parent_id=parent_id,
                name=name,
                class_id=class_id,
                mirror_class_id=mirror_class_id,
            )
    return entries


def _resolve_obj_refs(text: str, comps: dict[int, _CompEntry]) -> str:
    def _repl(match: re.Match[str]) -> str:
        obj_id = int(match.group(1), 16)
        entry = comps.get(obj_id)
        return entry.name if entry is not None else match.group(0)

    resolved = _OBJ_REF_RE.sub(_repl, text)
    return _AMP_OBJ_REF_RE.sub(_repl, resolved)


def _extract_utf16_strings(buf: bytes) -> list[str]:
    """Extract readable UTF-16LE strings from a binary record payload."""
    results: list[str] = []
    n = len(buf) - (len(buf) % 2)
    i = 0
    while i < n:
        ch = buf[i] | (buf[i + 1] << 8)
        if 32 <= ch < 127 or ch in (9, 10, 13):
            start = i
            while i < n:
                ch2 = buf[i] | (buf[i + 1] << 8)
                if 32 <= ch2 < 127 or ch2 in (9, 10, 13):
                    i += 2
                else:
                    break
            if i - start >= 4:
                s = buf[start:i].decode("utf-16le", errors="ignore").strip()
                if s:
                    results.append(s)
        else:
            i += 2
    return results


def _has_wrapped_region(buf: bytes) -> bool:
    idx = buf.find(_WRAPPED_MARKER)
    return idx != -1


def _parse_taginfo_xml(xml_bytes: bytes) -> tuple[str, list[TagInfo]]:
    ctrl_name = ""
    tags: list[TagInfo] = []
    try:
        if xml_bytes.startswith((b"\xff\xfe", b"\xfe\xff")):
            text = xml_bytes.decode("utf-16", errors="replace")
        else:
            text = xml_bytes.decode("utf-8-sig", errors="replace")
        root = parse_xml_safe(text.strip("\x00"))
    except (ET.ParseError, UnicodeDecodeError):
        return ctrl_name, tags

    ctrl_name = root.attrib.get("Name", "") or root.attrib.get("ControllerName", "")

    def _walk(node: ET.Element, current_scope: str) -> None:
        tag_name = node.tag.split("}", 1)[-1]
        next_scope = current_scope
        if tag_name == "Program":
            prog_name = node.attrib.get("Name", "").strip()
            if prog_name:
                next_scope = prog_name
        elif tag_name == "Tag":
            name = node.attrib.get("Name", "")
            if name:
                desc = ""
                for child in node:
                    if child.tag.split("}", 1)[-1] == "Description":
                        desc = (child.text or "").strip()
                        break
                tags.append(
                    TagInfo(
                        name=name,
                        data_type=node.attrib.get("DataType", ""),
                        scope=node.attrib.get("Scope", "").strip() or current_scope,
                        description=desc,
                        alias_for=node.attrib.get("AliasFor", ""),
                    )
                )
            return
        for child in node:
            _walk(child, next_scope)

    _walk(root, "Controller")
    return ctrl_name, tags


_CIP_PRODUCT_TYPES: dict[int, str] = {
    2: "AC Drive",
    7: "General Purpose Discrete I/O",
    10: "Analog I/O",
    12: "Communications Adapter",
    14: "Programmable Logic Controller",
    37: "CIP Motion Drive",
}


def _cip_category_for_product_type(product_type: int, name: str) -> str:
    low = name.lower()
    if "safety" in low or "guard" in low:
        return "SAFETY"
    if product_type == 14:
        return "CPU"
    if product_type == 12:
        return "CP"
    if product_type in (7, 10):
        return "I/O"
    if product_type in (2, 37):
        return "DRIVE"
    return "I/O" if low == "local" else "DEVICE"


def _extract_mapdevice_hardware(
    comps_data: bytes,
    schema: str,
    existing_hardware: list[HardwareNode],
) -> None:
    """Enrich ``HardwareNode`` list with cleartext CIP Identity from ``cls=0x0069`` records.

    Verified offsets:
    - ``v12-v20`` / ``v21``: ``<HHH (VendorID, ProductType, ProductCode)`` at payload ``+0xB6``
    - ``v24-v37``: ``<HHH (VendorID, ProductType, ProductCode)`` at payload ``+0xEC``
    """
    existing_by_name = {h.name.lower(): h for h in existing_hardware}
    id_off = 0xEC if schema == "v24-v37" else 0xB6
    name_off = 0x14 if schema == "v24-v37" else 0x10
    cls_off = 0x9A if schema == "v24-v37" else 0x64
    mir_off = 0xCA if schema == "v24-v37" else 0x64

    for rec in iter_fafa_records(comps_data):
        p = rec.payload
        if len(p) < id_off + 6:
            continue
        cid = struct.unpack_from("<H", p, cls_off)[0]
        if cid != 0x0069:
            continue
        mir = struct.unpack_from("<H", p, mir_off)[0] if len(p) >= mir_off + 2 else cid
        name = _read_utf16_cstr(p, name_off, 128 if schema == "v24-v37" else 84)
        if not name or _is_internal_comp_name(name) or _is_collection_name(name):
            continue
        vendor_id, product_type, product_code = struct.unpack_from("<HHH", p, id_off)
        if vendor_id == 0 or product_code == 0:
            continue
        pt_label = _CIP_PRODUCT_TYPES.get(product_type, "")
        cip_parts = [f"VendorID={vendor_id}"]
        cip_parts.append(
            f"ProductType={product_type} ({pt_label})" if pt_label else f"ProductType={product_type}"
        )
        cip_parts.append(f"ProductCode={product_code}")
        cip_str = " ".join(cip_parts)

        existing = existing_by_name.get(name.lower())
        if existing is not None:
            if "VendorID=" not in existing.details:
                existing.details = f"{existing.details}; {cip_str}".strip("; ")
            if not existing.vendor:
                existing.vendor = str(vendor_id)
            if existing.category in ("DEVICE", "I/O"):
                existing.category = _cip_category_for_product_type(product_type, name)
        else:
            node = HardwareNode(
                name=name,
                category=_cip_category_for_product_type(product_type, name),
                vendor=str(vendor_id),
                is_safety=("safety" in name.lower() or "guard" in name.lower()),
                details=f"Comps.Dat class=0x{cid:04x}/0x{mir:04x}; {cip_str}",
            )
            existing_hardware.append(node)
            existing_by_name[name.lower()] = node


def _extract_v21_ports(comps_data: bytes) -> list[HardwareNode]:
    nodes: list[HardwareNode] = []
    for idx, match in enumerate(_PORT_XML_RE.finditer(comps_data)):
        frag = match.group(0).decode("utf-8", errors="ignore")
        try:
            el = parse_xml_safe(frag)
        except ET.ParseError:
            el = None
        if el is None:
            continue
        ptype = el.attrib.get("Type", "Port")
        addr = el.attrib.get("Address", "-")
        upstream = el.attrib.get("Upstream", "")
        nodes.append(
            HardwareNode(
                name=f"Port_{idx}_{ptype}",
                category="CP" if "ether" in ptype.lower() else "DEVICE",
                rack_slot_addr=addr,
                details=f"Type={ptype} Upstream={upstream}".strip(),
            )
        )
    return nodes


_REGNLINK_RECLEN = 22
_REGNLINK_DATA_OFFSET = 0x906
_DELETED_ROUTINE_CLASS = 0x806D
_SENTINEL_ID = 0xFFFFFFFF

_TEMP_WIRE_RE = re.compile(r"^__[lL][0-9a-fA-F]+$")
_LITERAL_IREF_RE = re.compile(
    r"^(?:[+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?|(?:2|8|16)#[0-9A-Fa-f_]+|TRUE|FALSE)$",
    re.IGNORECASE,
)
_MOV_CALL_RE = re.compile(r"\bMOVE?\(\s*([^,()]+?)\s*,\s*([^,()]+?)\s*\)")
_BOOL_WIRE_RE = re.compile(r"\bXIC\(\s*([^()]+?)\s*\)\s*OTE\(\s*([^()]+?)\s*\)(?:\s*ATI\(\))?")
_ENABLEIN_BLOCK_RE = re.compile(
    r"\bXIC\(\s*([^().]+?)\.EnableIn\s*\)\s*([A-Za-z][A-Za-z0-9_]*)\(\s*([^,()]+?)(?:\s*,[^()]*)?\)"
)
_START_BLOCK_RE = re.compile(
    r"\bstart_block\(\s*([^().]+?)\.[^()]+?\)\s*([A-Za-z][A-Za-z0-9_]*)"
    r"\(\s*([^,()]+?)(?:\s*,[^()]*)?\)\s*end_block\d*\(\s*[^()]+\s*\)"
)
_RECON_SCAFFOLD_RE = re.compile(r"^RECON\s*\(.*\)$", re.IGNORECASE | re.DOTALL)
_JMP_SCAFFOLD_RE = re.compile(r"^JMP\s*\(\s*@[A-Za-z0-9_]+@\s*\)$", re.IGNORECASE)
_LBL_NOP_SCAFFOLD_RE = re.compile(
    r"^LBL\s*\(\s*@[A-Za-z0-9_]+@\s*\)\s*NOP\s*\(\s*\)$",
    re.IGNORECASE,
)
_COND_DBL_GUARD_RE = re.compile(
    r"^NEQ\(\s*([^,()]+?)\s*,\s*0\s*\)\s+GRT\(\s*([^,()]+?)\s*,\s*0\s*\)\s+"
    r"IRD\(\s*\)\s+JMP\(\s*@([A-Za-z0-9_]+)@\s*\)$",
    re.IGNORECASE,
)
_COND_SINGLE_GUARD_RE = re.compile(
    r"^(EQU|NEQ|GRT|GEQ|LES|LEQ)\(\s*([^,()]+?)\s*,\s*([^,()]+?)\s*\)\s+"
    r"IRD\(\s*\)\s+JMP\(\s*@([A-Za-z0-9_]+)@\s*\)$",
    re.IGNORECASE,
)
_LBL_ONLY_RE = re.compile(r"^LBL\s*\(\s*@([A-Za-z0-9_]+)@\s*\)\s*NOP\s*\(\s*\)$", re.IGNORECASE)
_JMP_LABEL_RE = re.compile(r"^JMP\s*\(\s*@([A-Za-z0-9_]+)@\s*\)$", re.IGNORECASE)
_CMP_INVERT = {
    "EQU": "NEQ",
    "NEQ": "EQU",
    "GRT": "LEQ",
    "LEQ": "GRT",
    "GEQ": "LES",
    "LES": "GEQ",
}
_SW_VER_RE = re.compile(r"\bv(\d+(?:\.\d+)*)", re.IGNORECASE)
_DOTTED_VER_RE = re.compile(r"\b(\d+\.\d+(?:\.\d+)*)\b")
_COLLECTION_NAME_RE = re.compile(r"^(?:Rx.*)?Collection$", re.IGNORECASE)


def _is_collection_name(name: str) -> bool:
    return bool(name and _COLLECTION_NAME_RE.match(name))


def _resolve_program_name(
    comp: _CompEntry | None,
    comps: dict[int, _CompEntry],
    ctrl_name: str,
) -> str:
    """Walk up ``Comps.Dat`` parent links past collection containers to the owning Program."""
    if comp is None:
        return "MainProgram"
    visited: set[int] = {comp.obj_id}
    pid = comp.parent_id
    while pid and pid not in visited:
        visited.add(pid)
        parent = comps.get(pid)
        if parent is None:
            break
        if parent.name and not _is_collection_name(parent.name):
            if parent.name == ctrl_name:
                break
            return parent.name
        pid = parent.parent_id
    return "MainProgram"


def _parse_quickinfo_version(xml_bytes: bytes) -> tuple[str, str]:
    """Extract ``(software_version, major_rev)`` from ``QuickInfo.XML``.

    Prefers ``<SWVersion String="..."/>`` (e.g. ``"RSLogix 5000 v13.03"`` ->
    ``("v13.03", "13")``), falling back to ``<DeviceIdentity MajorRevision MinorRevision/>``.
    """
    if not xml_bytes:
        return "", ""
    try:
        if xml_bytes.startswith((b"\xff\xfe", b"\xfe\xff")):
            text = xml_bytes.decode("utf-16", errors="replace")
        else:
            text = xml_bytes.decode("utf-8-sig", errors="replace")
        root = parse_xml_safe(text.strip("\x00"))
    except (ET.ParseError, UnicodeDecodeError):
        return "", ""

    sw_str = ""
    maj_rev = ""
    min_rev = ""
    for el in root.iter():
        tag = el.tag.split("}", 1)[-1]
        if tag == "SWVersion" and not sw_str:
            sw_str = el.attrib.get("String", "").strip()
        elif tag == "DeviceIdentity":
            maj_rev = maj_rev or el.attrib.get("MajorRevision", "").strip()
            min_rev = min_rev or el.attrib.get("MinorRevision", "").strip()

    if sw_str:
        m = _SW_VER_RE.search(sw_str) or _DOTTED_VER_RE.search(sw_str)
        if m:
            ver_num = m.group(1)
            major = ver_num.split(".", 1)[0]
            return f"v{ver_num}", major
        return sw_str, maj_rev

    if maj_rev:
        ver_num = f"{maj_rev}.{min_rev}" if min_rev else maj_rev
        return f"v{ver_num}", maj_rev

    return "", ""


def _resolve_alias(src: str, alias_map: dict[str, str]) -> str:
    curr = src.strip()
    for _ in range(16):
        mapped = alias_map.get(curr.lower())
        if mapped is None or mapped.lower() == curr.lower():
            break
        curr = mapped.strip()
    return curr


def _parse_fbd_region_nt_records(region_texts: list[str]) -> list[dict[str, Any]]:
    """Reconstruct real FBD blocks, IRefs, ORefs, and wires from ``REGION NT`` statements.

    Runs four clean passes so forward references and feedback loops resolve:
    (a) temp-wire alias pass (``__lXXXX`` / ``__LXXXX``),
    (b) block identification + input assignment pass,
    (c) standalone ORef pass,
    (d) wire & IRef resolution pass.
    Only falls back to a ``REGION_NT`` placeholder when a text yields zero recognized items.
    """
    alias_map: dict[str, str] = {}
    consumed: set[int] = set()
    block_by_inst: dict[str, str] = {}
    block_by_inst_low: dict[str, str] = {}
    blocks: list[dict[str, Any]] = []
    block_region_idxs: set[int] = set()
    pending_wires: list[tuple[str, str, str]] = []  # (raw_src, dst_node_id, dst_param)
    cond_outputs: list[tuple[str, str]] = []  # (syn_blk_id, raw_dst)

    def _register_block(opcode: str, inst_name: str) -> str:
        inst = inst_name.strip()
        key = inst.lower()
        if key in block_by_inst_low:
            return block_by_inst_low[key]
        blk_id = f"blk_{len(blocks)}"
        block_by_inst[inst] = blk_id
        block_by_inst_low[key] = blk_id
        blocks.append(
            {
                "kind": "BLOCK",
                "id": blk_id,
                "type": opcode.strip(),
                "operand": inst,
            }
        )
        return blk_id

    # Pass (0): reconstruct 6-record Studio 5000 FBD conditional-branch blocks
    # BEFORE temp-wire alias / ORef passes steal the inner MOV(v_false/v_true, dst).
    n_regions = len(region_texts)
    i = 0
    cond_seq = 0
    while i + 5 < n_regions:
        s0 = region_texts[i].strip().rstrip(";").strip()
        s1 = region_texts[i + 1].strip().rstrip(";").strip()
        s2 = region_texts[i + 2].strip().rstrip(";").strip()
        s3 = region_texts[i + 3].strip().rstrip(";").strip()
        s4 = region_texts[i + 4].strip().rstrip(";").strip()
        s5 = region_texts[i + 5].strip().rstrip(";").strip()

        m_dbl = _COND_DBL_GUARD_RE.fullmatch(s0)
        m_sgl = None if m_dbl else _COND_SINGLE_GUARD_RE.fullmatch(s0)
        if not (m_dbl or m_sgl):
            i += 1
            continue

        m_mov1 = _MOV_CALL_RE.fullmatch(s1)
        m_jmp2 = _JMP_LABEL_RE.fullmatch(s2)
        m_lbl1 = _LBL_ONLY_RE.fullmatch(s3)
        m_mov2 = _MOV_CALL_RE.fullmatch(s4)
        m_lbl2 = _LBL_ONLY_RE.fullmatch(s5)
        if not (m_mov1 and m_jmp2 and m_lbl1 and m_mov2 and m_lbl2):
            i += 1
            continue

        l1_src = m_dbl.group(3) if m_dbl else m_sgl.group(4)  # type: ignore[union-attr]
        if (
            l1_src.lower() != m_lbl1.group(1).lower()
            or m_jmp2.group(1).lower() != m_lbl2.group(1).lower()
        ):
            i += 1
            continue

        v_false, dst1 = m_mov1.group(1).strip(), m_mov1.group(2).strip()
        v_true, dst2 = m_mov2.group(1).strip(), m_mov2.group(2).strip()
        if dst1.lower() != dst2.lower():
            i += 1
            continue

        if m_dbl:
            src_a = m_dbl.group(1).strip()
            src_b = m_dbl.group(2).strip()
            if src_a.lower() != src_b.lower():
                i += 1
                continue
            lhs, rhs = src_a, "0"
            op = "LEQ" if (v_false == "1" and v_true == "0") else "GRT"
        else:
            raw_cmp = m_sgl.group(1).upper()  # type: ignore[union-attr]
            lhs = m_sgl.group(2).strip()  # type: ignore[union-attr]
            rhs = m_sgl.group(3).strip()  # type: ignore[union-attr]
            op = _CMP_INVERT[raw_cmp] if (v_false == "1" and v_true == "0") else raw_cmp

        cond_seq += 1
        syn_inst = f"{op}_Cond{cond_seq}"
        syn_blk_id = _register_block(op, syn_inst)
        pending_wires.append((lhs, syn_blk_id, "In1"))
        pending_wires.append((rhs, syn_blk_id, "In2"))
        if _TEMP_WIRE_RE.match(dst1):
            alias_map[dst1.lower()] = f"{syn_inst}.Out"
        else:
            cond_outputs.append((syn_blk_id, dst1))
        for k in range(6):
            consumed.add(i + k)
        i += 6

    # Pass (a): temp-wire alias pass + compiler scaffolding suppression
    for idx, text in enumerate(region_texts):
        if idx in consumed:
            continue
        stripped = text.strip().rstrip(";").strip()
        if not stripped:
            consumed.add(idx)
            continue
        if (
            _RECON_SCAFFOLD_RE.fullmatch(stripped)
            or _JMP_SCAFFOLD_RE.fullmatch(stripped)
            or _LBL_NOP_SCAFFOLD_RE.fullmatch(stripped)
        ):
            consumed.add(idx)
            continue
        is_block_like = bool(_ENABLEIN_BLOCK_RE.search(stripped) or _START_BLOCK_RE.search(stripped))
        if not is_block_like:
            m_mov = _MOV_CALL_RE.fullmatch(stripped)
            if m_mov and _TEMP_WIRE_RE.match(m_mov.group(2).strip()):
                alias_map[m_mov.group(2).strip().lower()] = m_mov.group(1).strip()
                consumed.add(idx)
                continue
            m_bool = _BOOL_WIRE_RE.fullmatch(stripped)
            if m_bool and _TEMP_WIRE_RE.match(m_bool.group(2).strip()):
                alias_map[m_bool.group(2).strip().lower()] = m_bool.group(1).strip()
                consumed.add(idx)
                continue
        # Also capture inline temp assignments inside compound statements
        for pat in (_MOV_CALL_RE, _BOOL_WIRE_RE):
            for m in pat.finditer(stripped):
                dst = m.group(2).strip()
                if _TEMP_WIRE_RE.match(dst):
                    alias_map[dst.lower()] = m.group(1).strip()

    # Pass (b): block identification pass (register all blocks first for forward/feedback edges)

    for idx, text in enumerate(region_texts):
        if idx in consumed:
            continue
        found_blk = False
        for m in _ENABLEIN_BLOCK_RE.finditer(text):
            opcode = m.group(2)
            inst = m.group(3).strip() or m.group(1).strip()
            _register_block(opcode, inst)
            found_blk = True
        for m in _START_BLOCK_RE.finditer(text):
            inst = m.group(1).strip()
            opcode = m.group(2)
            _register_block(opcode, inst)
            found_blk = True
        if found_blk:
            block_region_idxs.add(idx)
            consumed.add(idx)

    # Capture input assignments targeting registered block instances
    for idx in sorted(block_region_idxs):
        text = region_texts[idx]
        for pat in (_MOV_CALL_RE, _BOOL_WIRE_RE):
            for m in pat.finditer(text):
                src = m.group(1).strip()
                dst = m.group(2).strip()
                if _TEMP_WIRE_RE.match(dst):
                    continue
                if "." in dst:
                    dst_inst, dst_param = dst.split(".", 1)
                    blk_id = block_by_inst_low.get(dst_inst.lower())
                    if blk_id is not None and dst_param:
                        pending_wires.append((src, blk_id, dst_param))

    # Pass (c): standalone ORef pass (or standalone assignment targeting a known block pin)
    orefs: list[dict[str, Any]] = []
    oref_by_operand: dict[str, str] = {}

    for syn_blk_id, dst in cond_outputs:
        syn_inst = next(b["operand"] for b in blocks if b["id"] == syn_blk_id)
        if "." in dst:
            dst_inst, dst_param = dst.split(".", 1)
            blk_id = block_by_inst_low.get(dst_inst.lower())
            if blk_id is not None and dst_param:
                pending_wires.append((f"{syn_inst}.Out", blk_id, dst_param))
                continue
        oref_id = oref_by_operand.get(dst.lower())
        if oref_id is None:
            oref_id = f"oref_{len(orefs)}"
            oref_by_operand[dst.lower()] = oref_id
            orefs.append({"kind": "OREF", "id": oref_id, "operand": dst})
        pending_wires.append((f"{syn_inst}.Out", oref_id, ""))

    for idx, text in enumerate(region_texts):
        if idx in consumed:
            continue
        stripped = text.strip().rstrip(";").strip()
        m = _MOV_CALL_RE.fullmatch(stripped) or _BOOL_WIRE_RE.fullmatch(stripped)
        if not m:
            continue
        src = m.group(1).strip()
        dst = m.group(2).strip()
        if _TEMP_WIRE_RE.match(dst):
            consumed.add(idx)
            continue
        if "." in dst:
            dst_inst, dst_param = dst.split(".", 1)
            blk_id = block_by_inst_low.get(dst_inst.lower())
            if blk_id is not None and dst_param:
                pending_wires.append((src, blk_id, dst_param))
                consumed.add(idx)
                continue
        oref_id = oref_by_operand.get(dst.lower())
        if oref_id is None:
            oref_id = f"oref_{len(orefs)}"
            oref_by_operand[dst.lower()] = oref_id
            orefs.append({"kind": "OREF", "id": oref_id, "operand": dst})
        pending_wires.append((src, oref_id, ""))
        consumed.add(idx)

    # Pass (d): wire & IRef resolution pass
    irefs: list[dict[str, Any]] = []
    iref_by_operand: dict[str, str] = {}
    wires: list[dict[str, Any]] = []
    seen_wires: set[tuple[str, str, str, str]] = set()

    for raw_src, dst_id, dst_param in pending_wires:
        src = _resolve_alias(raw_src, alias_map)
        from_id = ""
        from_param = ""
        if "." in src:
            src_inst, src_param = src.split(".", 1)
            cand_id = block_by_inst_low.get(src_inst.lower())
            if cand_id is not None and src_param:
                from_id = cand_id
                from_param = src_param
        if not from_id:
            if _LITERAL_IREF_RE.fullmatch(src):
                # Emit a dedicated IREF per literal pin so repeated constants
                # (e.g. InRawMin=0 and InEUMin=0 straddling InEUMax=300) do not
                # create crossing fan-out trunks.
                iref_id = f"iref_{len(irefs)}"
                irefs.append({"kind": "IREF", "id": iref_id, "operand": src})
            else:
                iref_id = iref_by_operand.get(src.lower())
                if iref_id is None:
                    iref_id = f"iref_{len(irefs)}"
                    iref_by_operand[src.lower()] = iref_id
                    irefs.append({"kind": "IREF", "id": iref_id, "operand": src})
            from_id = iref_id
        wkey = (from_id, from_param, dst_id, dst_param)
        if wkey not in seen_wires:
            seen_wires.add(wkey)
            wires.append(
                {
                    "kind": "WIRE",
                    "from_id": from_id,
                    "from_param": from_param,
                    "to_id": dst_id,
                    "to_param": dst_param,
                }
            )

    elements: list[dict[str, Any]] = [*irefs, *blocks, *orefs, *wires]

    # Pass (e): fallback placeholder only for unrecognized REGION NT records
    for idx, text in enumerate(region_texts):
        if idx not in consumed:
            elements.append({"kind": "REGION_NT", "text": text})

    return elements


def _decode_rung_nt_record(p: bytes) -> tuple[int, str] | None:
    """Decode an active ``0xFAFA`` ``SbRegion.Dat`` ``Rung NT`` record payload.

    In FairCom ``SbRegion.Dat`` (after the 10-byte ``0xFAFA`` header):
    - ``p[0x02:0x06]`` (record ``+0x0c``): ``<I`` ``rung_id``
    - ``p[0x06:0x0d]`` (record ``+0x10``): ASCII ``b"Rung NT"``
    - ``p[0x2f:0x33]`` (record ``+0x39``): ``<I`` ``text_byte_len``
    - ``p[0x33:]``     (record ``+0x3d``): UTF-16LE neutral-text rung
    """
    if len(p) < 0x33 or p[6:13] != b"Rung NT":
        return None
    rung_id = struct.unpack_from("<I", p, 2)[0]
    text_byte_len = struct.unpack_from("<I", p, 0x2F)[0]
    if text_byte_len == 0 or 0x33 + text_byte_len > len(p):
        # Clamp safely if record was slightly truncated while preserving valid UTF-16LE pairs
        raw = p[0x33:]
    else:
        raw = p[0x33 : 0x33 + text_byte_len]
    if len(raw) % 2:
        raw = raw[:-1]
    text = raw.decode("utf-16le", errors="ignore").rstrip("\x00").strip()
    if not text:
        return None
    return rung_id, text


def _parse_regnlink_chains(
    rl_data: bytes,
    rung_by_id: dict[int, str],
) -> list[tuple[int, list[int]]]:
    """Parse fixed-length 22-byte ``RegnLink.Dat`` records and walk routine chains.

    Returns ``[(routine_id, [rung_id, ...]), ...]`` in exact execution order.
    """
    if not rl_data or len(rl_data) < 0x2E:
        return []
    # Skip if the stream actually uses variable 0xFAFA records instead of fixed 22-byte slots.
    if any(True for _ in iter_fafa_records(rl_data[: min(len(rl_data), 0x2000)])):
        return []
    reclen = struct.unpack_from("<H", rl_data, 0x2C)[0]
    if reclen != _REGNLINK_RECLEN:
        return []

    start = _REGNLINK_DATA_OFFSET if len(rl_data) >= _REGNLINK_DATA_OFFSET + reclen else 0x2E
    links_by_routine: dict[int, dict[int, int]] = {}
    for off in range(start, len(rl_data) - reclen + 1, reclen):
        slot = rl_data[off + 10 : off + reclen]
        if slot == b"\x00" * 12:
            continue
        routine_id, curr_id, next_id = struct.unpack_from("<III", rl_data, off + 10)
        if routine_id in (0, _SENTINEL_ID) or curr_id in (0, _SENTINEL_ID):
            continue
        links_by_routine.setdefault(routine_id, {})[curr_id] = next_id

    chains: list[tuple[int, list[int]]] = []
    for routine_id, node_map in links_by_routine.items():
        if routine_id not in node_map:
            continue
        ordered: list[int] = []
        visited: set[int] = {routine_id}
        curr = node_map[routine_id]
        while curr not in (0, _SENTINEL_ID) and curr not in visited:
            visited.add(curr)
            if curr in rung_by_id:
                ordered.append(curr)
            nxt = node_map.get(curr)
            if nxt is None:
                break
            curr = nxt
        if ordered:
            chains.append((routine_id, ordered))
    return chains


def _parse_nameless_parents(nameless_data: bytes) -> dict[int, int]:
    """Extract ``obj_id -> parent_id`` links from ``Nameless.Dat`` ``0xFAFA`` records."""
    parents: dict[int, int] = {}
    for rec in iter_fafa_records(nameless_data):
        p = rec.payload
        if len(p) >= 12:
            parent_id = struct.unpack_from("<I", p, 4)[0]
            obj_id = struct.unpack_from("<I", p, 8)[0]
            if obj_id and parent_id:
                parents[obj_id] = parent_id
    return parents


def _resolve_fbd_routine_id(
    sheet_id: int,
    nl_parent: dict[int, int],
    comps: dict[int, _CompEntry],
) -> int | None:
    """Walk ``Nameless.Dat`` parent links from an FBD sheet ID to its owning ``Comps.Dat`` routine."""
    cur = sheet_id
    seen: set[int] = set()
    for _ in range(16):
        if not cur or cur in seen:
            return None
        seen.add(cur)
        entry = comps.get(cur)
        if entry is not None and entry.class_id == 0x0068 and entry.mirror_class_id == 0x006D:
            return cur
        nxt = nl_parent.get(cur)
        if nxt is None:
            return None
        cur = nxt
    return None


def _extract_sbregion_rll_and_fbd(
    sb_data: bytes, comps: dict[int, _CompEntry]
) -> tuple[dict[int, str], list[RungInfo], list[dict[str, Any]]]:
    """Compatibility wrapper returning ``(rung_by_id, rungs, fbd_elements)``."""
    rung_by_id, rungs, region_by_id, region_nt_texts, struct_fbd = _extract_sbregion_records(
        sb_data, comps
    )
    fbd_elements = list(struct_fbd)
    all_regions = list(region_by_id.values()) + region_nt_texts
    if all_regions:
        fbd_elements.extend(_parse_fbd_region_nt_records(all_regions))
    return rung_by_id, rungs, fbd_elements


def _extract_sbregion_records(
    sb_data: bytes, comps: dict[int, _CompEntry]
) -> tuple[dict[int, str], list[RungInfo], dict[int, str], list[str], list[dict[str, Any]]]:
    rung_by_id: dict[int, str] = {}
    rungs: list[RungInfo] = []
    region_by_id: dict[int, str] = {}
    region_nt_texts: list[str] = []
    struct_fbd: list[dict[str, Any]] = []
    seen_rungs: set[str] = set()

    rung_nt_u16 = "Rung NT".encode("utf-16le")
    region_nt_u16 = "REGION NT".encode("utf-16le")

    for rec in iter_fafa_records(sb_data):
        p = rec.payload
        # Path A: binary ASCII "Rung NT" marker at record +0x10 (payload +0x06)
        # with u32 rung_id at +0x0c (payload +0x02), u32 text_byte_len at +0x39
        # (payload +0x2f), and UTF-16LE neutral-text at +0x3d (payload +0x33).
        nt = _decode_rung_nt_record(p)
        if nt is not None:
            rid, raw_text = nt
            resolved = _resolve_obj_refs(raw_text, comps)
            rung_by_id[rid] = resolved
            if resolved not in seen_rungs:
                seen_rungs.add(resolved)
                rungs.append(
                    RungInfo(
                        number=len(rungs),
                        neutral_text=resolved,
                        source="SbRegion.Dat",
                        dialect="logix",
                    )
                )
            continue

        # Path A2: binary ASCII "REGION NT" marker (FBD region text)
        if len(p) >= 0x33 and p[6:15] == b"REGION NT":
            reg_id = struct.unpack_from("<I", p, 2)[0]
            text_byte_len = struct.unpack_from("<I", p, 0x2F)[0]
            raw = p[0x33 : 0x33 + text_byte_len] if 0 < text_byte_len <= len(p) - 0x33 else p[0x33:]
            if len(raw) % 2:
                raw = raw[:-1]
            decoded = raw.decode("utf-16le", errors="ignore").rstrip("\x00").strip()
            if decoded:
                resolved = _resolve_obj_refs(decoded, comps)
                if reg_id:
                    region_by_id[reg_id] = resolved
                else:
                    region_nt_texts.append(resolved)
            continue

        # Check for structured FBD record types in SbRegion.Dat
        if len(p) >= 2:
            rec_type = struct.unpack_from("<H", p, 0)[0]
            if rec_type in (0x0011, 0x0007, 0x007F):
                kind = {0x0011: "WIRE", 0x0007: "IREF", 0x007F: "SHEET_BLOCK"}[rec_type]
                strings = _extract_utf16_strings(p[2:])
                struct_fbd.append(
                    {
                        "kind": kind,
                        "record_type": f"0x{rec_type:04x}",
                        "offset": rec.offset,
                        "text": " ".join(strings),
                    }
                )
                continue

        # Check for UTF-16LE "REGION NT" (synthetic / legacy region text)
        if region_nt_u16 in p:
            for s in _extract_utf16_strings(p):
                if "REGION NT" in s:
                    continue
                region_nt_texts.append(_resolve_obj_refs(s, comps))
            continue

        # Path B: UTF-16LE "Rung NT" marker (synthetic / legacy format)
        if rung_nt_u16 in p:
            for s in _extract_utf16_strings(p):
                if "Rung NT" in s:
                    continue
                if ";" in s or _NEUTRAL_TEXT_RE.search(s):
                    resolved = _resolve_obj_refs(s, comps)
                    if resolved not in seen_rungs:
                        seen_rungs.add(resolved)
                        rungs.append(
                            RungInfo(
                                number=len(rungs),
                                neutral_text=resolved,
                                source="SbRegion.Dat",
                                dialect="logix",
                            )
                        )
            continue

        # Path C: v18.00 fallback — scan 0xFAFA records for ;-terminated UTF-16LE rungs
        for s in _extract_utf16_strings(p):
            if s.endswith(";") and _NEUTRAL_TEXT_RE.search(s):
                resolved = _resolve_obj_refs(s, comps)
                if resolved not in seen_rungs:
                    seen_rungs.add(resolved)
                    rungs.append(
                        RungInfo(
                            number=len(rungs),
                            neutral_text=resolved,
                            source="SbRegion.Dat(fallback)",
                            dialect="logix",
                        )
                    )

    return rung_by_id, rungs, region_by_id, region_nt_texts, struct_fbd


def _extract_nameless_st_and_fbd(
    nameless_data: bytes, comps: dict[int, _CompEntry]
) -> tuple[list[tuple[str, list[str]]], list[dict[str, Any]]]:
    st_blocks: list[tuple[str, list[str]]] = []
    fbd_elements: list[dict[str, Any]] = []

    for rec in iter_fafa_records(nameless_data):
        p = rec.payload
        if len(p) < 2:
            continue
        rec_type = struct.unpack_from("<H", p, 0)[0]

        if rec_type == 0x07D1:
            # Binary ST record: optional parent_id at [2:6] or [4:8]
            owner_name = ""
            if len(p) >= 6:
                pid = struct.unpack_from("<I", p, 2)[0]
                if pid in comps:
                    owner_name = comps[pid].name
            if not owner_name and len(p) >= 8:
                pid = struct.unpack_from("<I", p, 4)[0]
                if pid in comps:
                    owner_name = comps[pid].name
            lines: list[str] = []
            for s in _extract_utf16_strings(p[2:]):
                for line in s.splitlines():
                    ln = _resolve_obj_refs(line.strip(), comps)
                    if ln:
                        lines.append(ln)
            if lines:
                st_blocks.append((owner_name or "ST_Routine", lines))
        elif rec_type in (0x0011, 0x0007, 0x007F):
            kind = {0x0011: "WIRE", 0x0007: "IREF", 0x007F: "SHEET_BLOCK"}[rec_type]
            strings = [_resolve_obj_refs(s, comps) for s in _extract_utf16_strings(p[2:])]
            fbd_elements.append(
                {
                    "kind": kind,
                    "record_type": f"0x{rec_type:04x}",
                    "offset": rec.offset,
                    "text": " ".join(strings),
                }
            )

    return st_blocks, fbd_elements


_XREF_RECLEN = 46
_XREF_DATA_OFFSET = 0x906
_BUILTIN_TYPE_NAMES = frozenset(
    {
        "BOOL",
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
        "STRING",
        "TIMER",
        "COUNTER",
        "CONTROL",
        "SFC_STEP",
        "SFC_ACTION",
        "SFC_STOP",
        "PID",
        "ALARM",
        "MESSAGE",
        "MOTION_INSTRUCTION",
        "BIT",
    }
)
_SFC_STEP_MIRROR = 0x0318
_SFC_TRANS_MIRROR = 0x0316
_SFC_ACTION_MIRROR = 0x0319


def _parse_xrefs_dat(
    xrefs_data: bytes,
    comps: dict[int, _CompEntry],
    empty_routines: set[tuple[str, str]],
) -> list[CrossRefEntry]:
    """Parse fixed 46-byte FairCom ``XRefs.Dat`` records for cleartext references.

    Even on ``aa 96 aa 0a``-wrapped Studio 5000 v24+ archives, ``XRefs.Dat``
    remains cleartext. Each record stores a ``(program_id, routine_id)`` pair
    at consecutive ``u32`` offsets and referenced object IDs at ``+10:14`` and
    ``+14:18`` relative to ``routine_id``.
    """
    if not xrefs_data or len(xrefs_data) < 0x2E or not comps:
        return []
    reclen = struct.unpack_from("<H", xrefs_data, 0x2C)[0]
    if reclen != _XREF_RECLEN:
        return []

    prog_ids = {
        oid
        for oid, c in comps.items()
        if c.class_id == 0x0068 and c.mirror_class_id == 0x0068 and not _is_internal_comp_name(c.name)
    }
    rtn_ids = {
        oid
        for oid, c in comps.items()
        if c.class_id == 0x0068
        and c.mirror_class_id == 0x006D
        and c.class_id != _DELETED_ROUTINE_CLASS
        and not _is_internal_comp_name(c.name)
    }
    if not prog_ids or not rtn_ids:
        return []

    start = _XREF_DATA_OFFSET if len(xrefs_data) >= _XREF_DATA_OFFSET + reclen else 0x2E
    entries: list[CrossRefEntry] = []
    seen: set[tuple[str, str, str]] = set()

    for off in range(start, len(xrefs_data) - reclen + 1, reclen):
        rec = xrefs_data[off : off + reclen]
        for j in range(0, reclen - 8, 2):
            pid, rid = struct.unpack_from("<II", rec, j)
            if pid not in prog_ids or rid not in rtn_ids:
                continue
            prog_comp = comps[pid]
            rtn_comp = comps[rid]
            rkey = (prog_comp.name.lower(), rtn_comp.name.lower())
            if empty_routines and rkey not in empty_routines:
                break
            location = f"{prog_comp.name}.{rtn_comp.name}"
            for rel in (10, 14):
                r_off = j + 4 + rel
                if r_off + 4 > reclen:
                    continue
                target_id = struct.unpack_from("<I", rec, r_off)[0]
                target = comps.get(target_id)
                if target is None or not target.name or _is_internal_comp_name(target.name):
                    continue
                if target.name.upper() in _BUILTIN_TYPE_NAMES:
                    continue
                is_call = target.class_id == 0x0068 and target.mirror_class_id == 0x006D
                access = "CALL" if is_call else "READ"
                key = (target.name.lower(), location.lower(), access)
                if key in seen:
                    continue
                seen.add(key)
                entries.append(
                    CrossRefEntry(
                        tag=target.name,
                        location=location,
                        access=access,
                        instruction="JSR" if is_call else "XREF",
                        source="XRefs.Dat",
                    )
                )
            break

    return entries


def _is_internal_comp_name(name: str) -> bool:
    return name.startswith("$") and name.endswith("$")


def _attach_v24_comps_skeleton(
    *,
    comps: dict[int, _CompEntry],
    ctrl_name: str,
    tasks: list[TaskInfo],
    programs_by_name: dict[str, ProgramInfo],
    tags: list[TagInfo],
    hardware: list[HardwareNode],
) -> None:
    """Populate Task / Program / Routine / Tag / Hardware metadata from v24+ ``Comps.Dat``.

    In Studio 5000 v24+ archives whose trailing payloads use the ``aa 96 aa 0a``
    envelope, fixed ``Comps.Dat`` headers (``+0x00..+0xe8``) remain in cleartext:
    - Tasks: ``class_id == 0x0070``
    - Programs: ``class_id == 0x0068, mirror_class_id == 0x0068``
    - Routines: ``class_id == 0x0068, mirror_class_id == 0x006d``
    - Program-scoped tags: ``class_id == 0x0068, mirror_class_id == 0x006b``
    - Hardware modules: ``class_id == 0x0069``
    """
    existing_tasks = {t.name.lower() for t in tasks}
    existing_hw = {h.name.lower() for h in hardware}
    existing_tags = {(t.scope.lower(), t.name.lower()) for t in tags}
    existing_routines: set[tuple[str, str]] = {
        (prog_name.lower(), rtn.name.lower())
        for prog_name, prog in programs_by_name.items()
        for rtn in prog.routines
    }

    # Pass 1: Tasks, Programs, Hardware modules
    for comp in comps.values():
        name = comp.name
        if not name or _is_internal_comp_name(name):
            continue
        if comp.class_id == 0x0070:
            if name.lower() not in existing_tasks:
                existing_tasks.add(name.lower())
                is_safety = "safety" in name.lower()
                tasks.append(
                    TaskInfo(
                        name=name,
                        task_type="SAFETY" if is_safety else "CONTINUOUS",
                        is_safety=is_safety,
                    )
                )
        elif comp.class_id == 0x0068 and comp.mirror_class_id == 0x0068:
            if not _is_collection_name(name):
                is_safety = "safety" in name.lower()
                programs_by_name.setdefault(
                    name,
                    ProgramInfo(name=name, is_safety=is_safety, routines=[]),
                )
        elif comp.class_id == 0x0069 and name.lower() not in existing_hw:
            existing_hw.add(name.lower())
            low = name.lower()
            is_safety = "safety" in low or "guard" in low
            category = "SAFETY" if is_safety else ("I/O" if low == "local" else "DEVICE")
            hardware.append(
                HardwareNode(
                    name=name,
                    category=category,
                    is_safety=is_safety,
                    details=f"Comps.Dat class=0x{comp.class_id:04x}/0x{comp.mirror_class_id:04x}",
                )
            )

    # Pass 2: Routines and program-scoped tags
    for comp in comps.values():
        name = comp.name
        if not name or _is_internal_comp_name(name) or _is_collection_name(name):
            continue
        if comp.class_id == _DELETED_ROUTINE_CLASS:
            continue
        if comp.class_id == 0x0068 and comp.mirror_class_id == 0x006D:
            prog_name = _resolve_program_name(comp, comps, ctrl_name)
            rkey = (prog_name.lower(), name.lower())
            if rkey in existing_routines:
                continue
            existing_routines.add(rkey)
            prog = programs_by_name.setdefault(prog_name, ProgramInfo(name=prog_name, routines=[]))
            prog.routines.append(
                RoutineInfo(
                    name=name,
                    language="RLL",
                    program=prog_name,
                )
            )
            if not prog.main_routine:
                prog.main_routine = name
        elif comp.class_id == 0x0068 and comp.mirror_class_id == 0x006B:
            prog_name = _resolve_program_name(comp, comps, ctrl_name)
            tkey = (prog_name.lower(), name.lower())
            if tkey not in existing_tags:
                existing_tags.add(tkey)
                tags.append(
                    TagInfo(
                        name=name,
                        scope=prog_name,
                        is_safety="safety" in name.lower(),
                    )
                )


    def _resolve_owning_program(comp: _CompEntry) -> str:
        visited: set[int] = {comp.obj_id}
        pid = comp.parent_id
        fallback = ""
        while pid and pid not in visited:
            visited.add(pid)
            parent = comps.get(pid)
            if parent is None:
                break
            if parent.class_id == 0x0068 and parent.mirror_class_id == 0x0068:
                prog = programs_by_name.get(parent.name)
                if prog is not None and prog.routines:
                    return parent.name
                if not fallback:
                    fallback = parent.name
            pid = parent.parent_id
        return fallback or _resolve_program_name(comp, comps, ctrl_name)

    # Pass 3: Detect cleartext SFC step/transition/action counts per program.
    # Note: Studio 5000 names individual SFC steps/transitions/actions with
    # internal "$<hex>$" IDs, so only skip collection header records here.
    sfc_counts: dict[str, list[int]] = {}  # prog_name -> [steps, transitions, actions]
    for comp in comps.values():
        name = comp.name
        if not name or _is_collection_name(name):
            continue
        if comp.mirror_class_id == _SFC_STEP_MIRROR:
            prog_name = _resolve_owning_program(comp)
            sfc_counts.setdefault(prog_name, [0, 0, 0])[0] += 1
        elif comp.mirror_class_id == _SFC_TRANS_MIRROR:
            prog_name = _resolve_owning_program(comp)
            sfc_counts.setdefault(prog_name, [0, 0, 0])[1] += 1
        elif comp.mirror_class_id == _SFC_ACTION_MIRROR:
            prog_name = _resolve_owning_program(comp)
            sfc_counts.setdefault(prog_name, [0, 0, 0])[2] += 1

    sfc_tag_progs = {
        t.scope for t in tags if t.scope and t.data_type.upper() in {"SFC_STEP", "SFC_ACTION"}
    }
    for prog_name, prog in programs_by_name.items():
        if not prog.routines:
            continue
        counts = sfc_counts.get(prog_name)
        has_sfc = bool(counts and any(counts)) or prog_name in sfc_tag_progs
        if not has_sfc:
            continue
        target_rtn: RoutineInfo | None = None
        if len(prog.routines) == 1:
            target_rtn = prog.routines[0]
        else:
            for rtn in prog.routines:
                low = rtn.name.lower()
                if any(tok in low for tok in ("sfc", "seq", "chart")):
                    target_rtn = rtn
                    break
            if target_rtn is None:
                target_rtn = prog.routines[0]
        target_rtn.language = "SFC"
        if counts and any(counts):
            steps, trans, actions = counts
            summary = f"SFC chart: {steps} step(s), {trans} transition(s), {actions} action(s)"
            target_rtn.description = (
                f"{target_rtn.description} — {summary}" if target_rtn.description else summary
            )


def parse_acd(data: bytes, source_name: str = "") -> ProjectIR:
    """Parse a Studio 5000 / RSLogix 5000 .ACD archive into ProjectIR."""
    diagnostics: list[LintDiagnostic] = []
    build_ver, streams = read_acd_streams(data)

    comps_data = streams.get("Comps.Dat", b"")
    sb_data = streams.get("SbRegion.Dat", b"")
    rl_data = streams.get("RegnLink.Dat", b"")
    nameless_data = streams.get("Nameless.Dat", b"")
    xrefs_data = streams.get("XRefs.Dat", b"")
    taginfo_data = streams.get("TagInfo.XML", b"")
    quickinfo_data = streams.get("QuickInfo.XML", b"")

    schema = _detect_comps_schema(build_ver, comps_data)
    comps = _parse_comps(comps_data, schema) if comps_data else {}

    wrapped_streams: list[str] = []
    for sname, sbytes in streams.items():
        if _has_wrapped_region(sbytes):
            wrapped_streams.append(sname)
            diagnostics.append(
                LintDiagnostic(
                    code="OA004",
                    severity="WARNING",
                    message=(
                        f"Protected payload envelope (aa 96 aa 0a ... UiU) detected in "
                        f"{sname}; logic bodies use the Studio 5000 v24+ protected format. "
                        "Export as .L5X for full routine logic."
                    ),
                    location=sname,
                )
            )

    ctrl_name_xml, tags = _parse_taginfo_xml(taginfo_data) if taginfo_data else ("", [])
    ctrl_name = ctrl_name_xml or (Path(source_name).stem if source_name else "ACD_Controller")

    tasks: list[TaskInfo] = []
    hardware = _extract_v21_ports(comps_data) if schema == "v21" else []

    rung_by_id: dict[int, str] = {}
    rungs: list[RungInfo] = []
    region_by_id: dict[int, str] = {}
    unkeyed_region_texts: list[str] = []
    fbd_elements: list[dict[str, Any]] = []
    if sb_data and "SbRegion.Dat" not in wrapped_streams:
        rung_by_id, rungs, region_by_id, unkeyed_region_texts, struct_fbd = _extract_sbregion_records(
            sb_data, comps
        )
        fbd_elements.extend(struct_fbd)

    nl_parent: dict[int, int] = {}
    st_blocks: list[tuple[str, list[str]]] = []
    if nameless_data and "Nameless.Dat" not in wrapped_streams:
        nl_parent = _parse_nameless_parents(nameless_data)
        st_blocks, nl_fbd = _extract_nameless_st_and_fbd(nameless_data, comps)
        fbd_elements.extend(nl_fbd)

    programs_by_name: dict[str, ProgramInfo] = {}
    linked_rung_ids: set[int] = set()
    regnlink_chains = (
        _parse_regnlink_chains(rl_data, rung_by_id)
        if (rl_data and rung_by_id and "RegnLink.Dat" not in wrapped_streams)
        else []
    )

    for routine_id, ordered_ids in regnlink_chains:
        comp = comps.get(routine_id)
        # Filter out deleted routines flagged with 0x806d
        if comp is not None and comp.class_id == _DELETED_ROUTINE_CLASS:
            continue
        rtn_name = comp.name if comp is not None else f"Routine_{routine_id:08x}"
        prog_name = _resolve_program_name(comp, comps, ctrl_name)

        rtn_rungs = [
            RungInfo(
                number=idx,
                neutral_text=rung_by_id[rid],
                source="SbRegion.Dat+RegnLink.Dat",
                dialect="logix",
            )
            for idx, rid in enumerate(ordered_ids)
        ]
        linked_rung_ids.update(ordered_ids)
        prog = programs_by_name.setdefault(prog_name, ProgramInfo(name=prog_name, routines=[]))
        prog.routines.append(
            RoutineInfo(
                name=rtn_name,
                language="RLL",
                program=prog_name,
                rungs=rtn_rungs,
            )
        )
        if not prog.main_routine:
            prog.main_routine = rtn_name

    # Attach any unlinked/fallback rungs (e.g., v18 fallback or missing RegnLink.Dat)
    unlinked_rungs: list[RungInfo] = []
    if regnlink_chains:
        unlinked_texts = {
            text for rid, text in rung_by_id.items() if rid not in linked_rung_ids
        }
        if unlinked_texts:
            unlinked_rungs = [
                RungInfo(
                    number=idx,
                    neutral_text=text,
                    source="SbRegion.Dat",
                    dialect="logix",
                )
                for idx, text in enumerate(sorted(unlinked_texts))
            ]
    elif rungs:
        unlinked_rungs = rungs

    if unlinked_rungs:
        prog = programs_by_name.setdefault("MainProgram", ProgramInfo(name="MainProgram", routines=[]))
        prog.routines.append(
            RoutineInfo(
                name="MainRoutine" if not prog.routines else "UnlinkedRungs",
                language="RLL",
                program="MainProgram",
                rungs=unlinked_rungs,
            )
        )
        if not prog.main_routine:
            prog.main_routine = prog.routines[0].name

    for owner_name, lines in st_blocks:
        prog = programs_by_name.setdefault("MainProgram", ProgramInfo(name="MainProgram", routines=[]))
        prog.routines.append(
            RoutineInfo(
                name=owner_name,
                language="ST",
                program="MainProgram",
                st_lines=lines,
            )
        )
        if not prog.main_routine:
            prog.main_routine = owner_name

    # Attribute REGION NT chains to their real owning Comps.Dat FBD routine via
    # RegnLink.Dat (sheet_id) + Nameless.Dat (obj_id -> parent_id) 3-hop links.
    attributed_reg_ids: set[int] = set()
    fbd_regions_by_routine: dict[int, list[str]] = {}
    if rl_data and region_by_id and nl_parent and "RegnLink.Dat" not in wrapped_streams:
        for sheet_id, ordered_reg_ids in _parse_regnlink_chains(rl_data, region_by_id):
            rtn_obj_id = _resolve_fbd_routine_id(sheet_id, nl_parent, comps)
            if rtn_obj_id is None:
                continue
            comp = comps.get(rtn_obj_id)
            if comp is None or comp.class_id == _DELETED_ROUTINE_CLASS:
                continue
            fbd_regions_by_routine.setdefault(rtn_obj_id, []).extend(
                region_by_id[rid] for rid in ordered_reg_ids
            )
            attributed_reg_ids.update(ordered_reg_ids)

    for rtn_obj_id, texts in fbd_regions_by_routine.items():
        comp = comps[rtn_obj_id]
        prog_name = _resolve_program_name(comp, comps, ctrl_name)
        prog = programs_by_name.setdefault(prog_name, ProgramInfo(name=prog_name, routines=[]))
        parsed_els = _parse_fbd_region_nt_records(texts)
        if (
            parsed_els
            and all(el.get("kind") == "REGION_NT" for el in parsed_els)
            and any("IRD()" in t for t in texts)
        ):
            prog.routines.append(
                RoutineInfo(
                    name=comp.name,
                    language="ST",
                    program=prog_name,
                    st_lines=[
                        "// Compiled Studio 5000 REGION NT (export .L5X for original ST/SFC source)",
                        *texts,
                    ],
                )
            )
        else:
            prog.routines.append(
                RoutineInfo(
                    name=comp.name,
                    language="FBD",
                    program=prog_name,
                    fbd_elements=parsed_els,
                )
            )
        if not prog.main_routine:
            prog.main_routine = comp.name

    fallback_region_texts = [
        text for rid, text in region_by_id.items() if rid not in attributed_reg_ids
    ] + unkeyed_region_texts
    if fallback_region_texts:
        fbd_elements.extend(_parse_fbd_region_nt_records(fallback_region_texts))

    if fbd_elements:
        prog = programs_by_name.setdefault("MainProgram", ProgramInfo(name="MainProgram", routines=[]))
        prog.routines.append(
            RoutineInfo(
                name="FBD_Routine",
                language="FBD",
                program="MainProgram",
                fbd_elements=fbd_elements,
            )
        )
        if not prog.main_routine:
            prog.main_routine = "FBD_Routine"

    # Studio 5000 v24+ Comps.Dat records keep fixed headers in cleartext before
    # the aa 96 aa 0a payload boundary at +0xe8. Extract the structural skeleton
    # (Tasks, Programs, Routines, Program tags, Hardware modules) without
    # duplicating anything already decoded from TagInfo.XML or RegnLink.Dat.
    if schema == "v24-v37" and comps and wrapped_streams:
        _attach_v24_comps_skeleton(
            comps=comps,
            ctrl_name=ctrl_name,
            tasks=tasks,
            programs_by_name=programs_by_name,
            tags=tags,
            hardware=hardware,
        )

    # Enrich hardware modules with cleartext CIP Identity from MapDevice (cls=0x0069) records
    if comps_data:
        _extract_mapdevice_hardware(comps_data, schema, hardware)

    programs = list(programs_by_name.values())

    xref_entries: list[CrossRefEntry] = []
    if xrefs_data and comps and wrapped_streams:
        empty_rtns = {
            (prog.name.lower(), rtn.name.lower())
            for prog in programs
            for rtn in prog.routines
            if not rtn.rungs and not rtn.st_lines and not rtn.fbd_elements
        }
        if empty_rtns:
            xref_entries = _parse_xrefs_dat(xrefs_data, comps, empty_rtns)

    qi_sw_ver, qi_major_rev = _parse_quickinfo_version(quickinfo_data)
    sw_ver = qi_sw_ver or (f"v{build_ver}" if build_ver else "")
    major_rev = qi_major_rev or (str(build_ver) if build_ver else "")

    controller = ControllerInfo(
        name=ctrl_name,
        family="Logix 5000",
        software_version=sw_ver,
        major_rev=major_rev,
    )

    metadata: dict[str, Any] = {
        "schema_version": schema,
        "build_ver": build_ver,
        "stream_count": len(streams),
        "comps_count": len(comps),
        "wrapped_streams": wrapped_streams,
    }

    return ProjectIR(
        source_name=source_name,
        format_id="acd",
        controller=controller,
        tasks=tasks,
        programs=programs,
        tags=tags,
        hardware=hardware,
        xref=xref_entries,
        diagnostics=diagnostics,
        metadata=metadata,
    )
