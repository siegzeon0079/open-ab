"""Studio 5000 / RSLogix 5000 .ACD binary archive parser."""

from __future__ import annotations

import re
import struct
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from open_ab.containers.faircom import iter_fafa_records, read_acd_streams
from open_ab.ir.model import (
    ControllerInfo,
    HardwareNode,
    LintDiagnostic,
    ProgramInfo,
    ProjectIR,
    RoutineInfo,
    RungInfo,
    TagInfo,
)

_OBJ_REF_RE = re.compile(r"@([0-9A-Fa-f]{8})@")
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
        else:
            if len(p) < 0x14:
                continue
            obj_id = struct.unpack_from("<I", p, 8)[0]
            parent_id = struct.unpack_from("<I", p, 12)[0]
            name = _read_utf16_cstr(p, 0x10, 84)
            class_id = struct.unpack_from("<H", p, 0x64)[0] if len(p) >= 0x66 else 0

        if obj_id != 0 and name:
            entries[obj_id] = _CompEntry(
                obj_id=obj_id,
                parent_id=parent_id,
                name=name,
                class_id=class_id,
            )
    return entries


def _resolve_obj_refs(text: str, comps: dict[int, _CompEntry]) -> str:
    def _repl(match: re.Match[str]) -> str:
        obj_id = int(match.group(1), 16)
        entry = comps.get(obj_id)
        return entry.name if entry is not None else match.group(0)

    return _OBJ_REF_RE.sub(_repl, text)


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
        root = ET.fromstring(text.strip("\x00"))
    except (ET.ParseError, UnicodeDecodeError):
        return ctrl_name, tags

    ctrl_name = root.attrib.get("Name", "") or root.attrib.get("ControllerName", "")
    for node in root.iter():
        tag_name = node.tag.split("}", 1)[-1]
        if tag_name == "Tag":
            name = node.attrib.get("Name", "")
            if not name:
                continue
            desc = ""
            for child in node:
                if child.tag.split("}", 1)[-1] == "Description":
                    desc = (child.text or "").strip()
                    break
            tags.append(
                TagInfo(
                    name=name,
                    data_type=node.attrib.get("DataType", ""),
                    scope=node.attrib.get("Scope", "Controller"),
                    description=desc,
                    alias_for=node.attrib.get("AliasFor", ""),
                )
            )
    return ctrl_name, tags


def _extract_v21_ports(comps_data: bytes) -> list[HardwareNode]:
    nodes: list[HardwareNode] = []
    for idx, match in enumerate(_PORT_XML_RE.finditer(comps_data)):
        frag = match.group(0).decode("utf-8", errors="ignore")
        try:
            el = ET.fromstring(frag)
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


def _extract_sbregion_rll_and_fbd(
    sb_data: bytes, comps: dict[int, _CompEntry]
) -> tuple[dict[int, str], list[RungInfo], list[dict[str, Any]]]:
    rung_by_id: dict[int, str] = {}
    rungs: list[RungInfo] = []
    fbd_elements: list[dict[str, Any]] = []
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
            text_byte_len = struct.unpack_from("<I", p, 0x2F)[0]
            raw = p[0x33 : 0x33 + text_byte_len] if 0 < text_byte_len <= len(p) - 0x33 else p[0x33:]
            if len(raw) % 2:
                raw = raw[:-1]
            decoded = raw.decode("utf-16le", errors="ignore").rstrip("\x00").strip()
            if decoded:
                fbd_elements.append({"kind": "REGION_NT", "text": _resolve_obj_refs(decoded, comps)})
            continue

        # Check for structured FBD record types in SbRegion.Dat
        if len(p) >= 2:
            rec_type = struct.unpack_from("<H", p, 0)[0]
            if rec_type in (0x0011, 0x0007, 0x007F):
                kind = {0x0011: "WIRE", 0x0007: "IREF", 0x007F: "SHEET_BLOCK"}[rec_type]
                strings = _extract_utf16_strings(p[2:])
                fbd_elements.append(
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
                fbd_elements.append({"kind": "REGION_NT", "text": _resolve_obj_refs(s, comps)})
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

    return rung_by_id, rungs, fbd_elements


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


def parse_acd(data: bytes, source_name: str = "") -> ProjectIR:
    """Parse a Studio 5000 / RSLogix 5000 .ACD archive into ProjectIR."""
    diagnostics: list[LintDiagnostic] = []
    build_ver, streams = read_acd_streams(data)

    comps_data = streams.get("Comps.Dat", b"")
    sb_data = streams.get("SbRegion.Dat", b"")
    rl_data = streams.get("RegnLink.Dat", b"")
    nameless_data = streams.get("Nameless.Dat", b"")
    taginfo_data = streams.get("TagInfo.XML", b"")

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
                        f"Wrapped/protected region (aa 96 aa 0a ... UiU) detected in "
                        f"{sname}; falling back to Comps.Dat + TagInfo.XML metadata."
                    ),
                    location=sname,
                )
            )

    ctrl_name_xml, tags = _parse_taginfo_xml(taginfo_data) if taginfo_data else ("", [])
    ctrl_name = ctrl_name_xml or (Path(source_name).stem if source_name else "ACD_Controller")

    hardware = _extract_v21_ports(comps_data) if schema == "v21" else []

    rung_by_id: dict[int, str] = {}
    rungs: list[RungInfo] = []
    fbd_elements: list[dict[str, Any]] = []
    if sb_data and "SbRegion.Dat" not in wrapped_streams:
        rung_by_id, rungs, sb_fbd = _extract_sbregion_rll_and_fbd(sb_data, comps)
        fbd_elements.extend(sb_fbd)

    st_blocks: list[tuple[str, list[str]]] = []
    if nameless_data and "Nameless.Dat" not in wrapped_streams:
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
        prog_name = "MainProgram"
        if comp is not None and comp.parent_id in comps:
            parent_comp = comps[comp.parent_id]
            if parent_comp.name and parent_comp.name != ctrl_name:
                prog_name = parent_comp.name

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

    programs = list(programs_by_name.values())

    controller = ControllerInfo(
        name=ctrl_name,
        family="Logix 5000",
        software_version=f"v{build_ver}" if build_ver else "",
        major_rev=str(build_ver) if build_ver else "",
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
        programs=programs,
        tags=tags,
        hardware=hardware,
        diagnostics=diagnostics,
        metadata=metadata,
    )
