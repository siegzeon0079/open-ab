"""PanelBuilder32 (.PBA OLE2 / .PVA runtime) and PanelView 800 (.cha guard) parser."""

from __future__ import annotations

import re
import struct
from pathlib import Path
from typing import Any

from open_ab.containers.limits import MAX_DECOMPRESSED_BYTES
from open_ab.containers.ole2 import Ole2File, write_ole2_bytes
from open_ab.ir.model import (
    ControllerInfo,
    HardwareNode,
    HmiScreenInfo,
    HmiWidgetInfo,
    LintDiagnostic,
    ProjectIR,
    TagInfo,
)

_SLC_ADDR_RE = re.compile(r"\b(?:[NBFTRCISO]\d*:\d+(?:/\d+)?(?:\.\w+)?|S:\d+(?:/\d+)?)\b")
_XML_ILLEGAL_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_ALARM_POOL_RE = re.compile(r"\b(?:alarmword\w*|alarm|fault|error|trip|overload|overtemp|e-?stop)\b", re.IGNORECASE)
_PV800_HEADER_LEN = 80
_PVA_MAX_POOL_WIDGETS = 200


def _strip_ctrl(text: str) -> str:
    """Remove XML 1.0 illegal control characters from legacy PB32 text."""
    return _XML_ILLEGAL_CTRL_RE.sub("", text)


def _decode_kv_lines(data: bytes, encoding: str = "utf-8-sig") -> dict[str, str]:
    out: dict[str, str] = {}
    for line in data.decode(encoding, errors="replace").splitlines():
        clean = line.strip()
        if not clean or clean.startswith(("#", ";")) or "=" not in clean:
            continue
        k, v = clean.split("=", 1)
        out[_strip_ctrl(k).strip()] = _strip_ctrl(v).strip()
    return out


def parse_pb32_pba(data: bytes, source_name: str = "") -> ProjectIR:
    """Parse an uncompressed PanelBuilder32 ``.PBA`` OLE2 archive into :class:`ProjectIR`."""
    ole = Ole2File(data)
    app_name = Path(source_name).stem if source_name else "PB32_Panel"
    catalog = "2711-T10C20"
    protocol = "DH+"

    if ole.has_stream("SUMMARY"):
        summary = _decode_kv_lines(ole.read_stream("SUMMARY"))
        app_name = summary.get("AppName", app_name) or app_name
        catalog = summary.get("Catalog", catalog) or catalog
        protocol = summary.get("Protocol", protocol) or protocol

    # Tag table: "TagName,Address,DataType,Description"
    tags: list[TagInfo] = []
    tag_addr_map: dict[str, str] = {}
    if ole.has_stream("TAGS_AND_DEVICES"):
        text = ole.read_stream("TAGS_AND_DEVICES").decode("cp850", errors="replace")
        for line in text.splitlines():
            clean = line.strip()
            if not clean or clean.startswith("#"):
                continue
            parts = [p.strip() for p in clean.split(",")]
            if len(parts) < 2 or parts[0].lower() == "tag":
                continue
            tname, addr = _strip_ctrl(parts[0]), _strip_ctrl(parts[1])
            dtype = _strip_ctrl(parts[2]) if len(parts) >= 3 else ""
            desc = _strip_ctrl(parts[3]) if len(parts) >= 4 else ""
            tag_addr_map[tname] = addr
            tags.append(
                TagInfo(
                    name=tname,
                    data_type=dtype,
                    scope="HMI_TagDB",
                    address=addr,
                    description=desc,
                )
            )

    # Message table: "msg_id|caption" or "msg_id=caption"
    msg_map: dict[str, str] = {}
    if ole.has_stream("MSGTXT"):
        text = ole.read_stream("MSGTXT").decode("cp850", errors="replace")
        for line in text.splitlines():
            clean = line.strip()
            if not clean:
                continue
            sep = "|" if "|" in clean else ("=" if "=" in clean else "")
            if sep:
                mid, caption = clean.split(sep, 1)
                msg_map[_strip_ctrl(mid).strip()] = _strip_ctrl(caption).strip()

    # Screen definitions: "screen_id,name,width,height"
    screens_by_id: dict[str, HmiScreenInfo] = {}
    if ole.has_stream("SCREENVIEWS"):
        text = ole.read_stream("SCREENVIEWS").decode("cp850", errors="replace")
        for line in text.splitlines():
            clean = line.strip()
            if not clean or clean.startswith("#"):
                continue
            parts = [p.strip() for p in clean.split(",")]
            if len(parts) < 2 or parts[0].lower() == "id":
                continue
            sid, sname = _strip_ctrl(parts[0]), _strip_ctrl(parts[1])
            sw = int(parts[2]) if len(parts) >= 3 and parts[2].isdigit() else 640
            sh = int(parts[3]) if len(parts) >= 4 and parts[3].isdigit() else 480
            screens_by_id[sid] = HmiScreenInfo(
                name=sname,
                hmi_family="PanelBuilder32",
                width=sw,
                height=sh,
                details=f"PB32 {catalog} ({protocol})",
            )

    # Object definitions: "screen_id,name,type,x,y,w,h,msg_id,tag_name"
    if ole.has_stream("OBJECTS"):
        text = ole.read_stream("OBJECTS").decode("cp850", errors="replace")
        for line in text.splitlines():
            clean = line.strip()
            if not clean or clean.startswith("#"):
                continue
            parts = [p.strip() for p in clean.split(",")]
            if len(parts) < 7 or parts[0].lower() == "screen_id":
                continue
            sid, wname, wtype = _strip_ctrl(parts[0]), _strip_ctrl(parts[1]), _strip_ctrl(parts[2])
            try:
                x, y, w, h = float(parts[3]), float(parts[4]), float(parts[5]), float(parts[6])
            except ValueError:
                x, y, w, h = 0.0, 0.0, 120.0, 36.0
            msg_id = parts[7] if len(parts) >= 8 else ""
            raw_tag = parts[8] if len(parts) >= 9 else ""
            caption = msg_map.get(msg_id, msg_id)
            resolved_refs: list[str] = []
            if raw_tag:
                addr = tag_addr_map.get(raw_tag, raw_tag)
                resolved_refs.append(addr)

            screen = screens_by_id.setdefault(
                sid,
                HmiScreenInfo(
                    name=f"Screen_{sid}",
                    hmi_family="PanelBuilder32",
                    width=640,
                    height=480,
                ),
            )
            screen.widgets.append(
                HmiWidgetInfo(
                    name=wname,
                    widget_type=wtype,
                    x=x,
                    y=y,
                    width=w,
                    height=h,
                    caption=caption,
                    tag_refs=resolved_refs,
                )
            )
            for ref in resolved_refs:
                if ref not in screen.tag_refs:
                    screen.tag_refs.append(ref)

    screens = list(screens_by_id.values())
    hardware = [
        HardwareNode(
            name=app_name,
            catalog_number=catalog,
            category="HMI",
            vendor="Rockwell Automation",
            details=f"PanelBuilder32 .PBA ({protocol}, {len(screens)} screen(s))",
        )
    ]
    return ProjectIR(
        source_name=source_name,
        format_id="pba",
        controller=ControllerInfo(
            name=app_name,
            processor_type=catalog,
            family="PanelBuilder32",
            target_type="HMI",
        ),
        tags=tags,
        hardware=hardware,
        hmi_screens=screens,
    )


def parse_pb32_pba_project(data: bytes, source_name: str = "") -> ProjectIR:
    """Alias for :func:`parse_pb32_pba`."""
    return parse_pb32_pba(data, source_name=source_name)


def _extract_pva_string_pool(
    data: bytes,
    *,
    min_run: int = 5,
    max_entries: int = 2000,
) -> list[tuple[int, str]]:
    """Scan a binary ``.PVA`` runtime for contiguous ``type=0x01`` CP850 string-pool runs.

    Record layout: ``<uint16 LE record_len><uint16 LE string_id><uint8 0x01><uint8 str_len><CP850 bytes>``
    with invariant ``record_len == str_len + 6``.
    """
    if max_entries <= 0 or min_run <= 0:
        return []
    scan_len = min(len(data), MAX_DECOMPRESSED_BYTES)
    results: list[tuple[int, str]] = []
    pos = 0

    def _read_record(offset: int) -> tuple[int, int, str] | None:
        if offset + 6 > scan_len:
            return None
        record_len, string_id, rec_type, str_len = struct.unpack_from("<HHBB", data, offset)
        if rec_type != 0x01 or str_len == 0 or record_len != str_len + 6:
            return None
        end = offset + record_len
        if end > scan_len:
            return None
        raw = data[offset + 6 : end]
        # Reject records containing C0 control bytes (except tab)
        if any(b < 0x20 and b != 0x09 for b in raw):
            return None
        text = _strip_ctrl(raw.decode("cp850", errors="replace")).strip()
        if not text:
            return None
        return (end, string_id, text)

    while pos + 6 <= scan_len and len(results) < max_entries:
        rec = _read_record(pos)
        if rec is None:
            pos += 1
            continue
        run: list[tuple[int, str]] = []
        cursor = pos
        while cursor + 6 <= scan_len and len(results) + len(run) < max_entries:
            nxt = _read_record(cursor)
            if nxt is None:
                break
            cursor, sid, text = nxt
            run.append((sid, text))
        if len(run) >= min_run:
            results.extend(run)
            pos = cursor
        else:
            pos += 1

    return results[:max_entries]


def parse_pb32_pva(data: bytes, source_name: str = "") -> ProjectIR:
    """Parse a PanelBuilder32 ``.PVA`` runtime file (``HWCFG`` + CP850 strings/I/O)."""
    app_name = Path(source_name).stem if source_name else "PB32_Runtime"
    catalog = "2711-B6C2"
    width, height = 320, 240
    widgets: list[HmiWidgetInfo] = []
    tags: list[TagInfo] = []
    tag_refs: list[str] = []
    diagnostics: list[LintDiagnostic] = []
    metadata: dict[str, Any] = {}
    hwcfg_str = ""

    text = data.decode("cp850", errors="replace")
    hw_idx = data.find(b"HWCFG")
    if hw_idx >= 0:
        hw_raw = data[hw_idx : hw_idx + 256]
        # Capture null-terminated (or newline-terminated) ASCII HWCFG config record
        end_idx = len(hw_raw)
        for sep in (b"\x00", b"\r", b"\n"):
            sep_pos = hw_raw.find(sep)
            if sep_pos >= 0 and sep_pos < end_idx:
                end_idx = sep_pos
        hwcfg_str = _strip_ctrl(hw_raw[:end_idx].decode("ascii", errors="ignore")).strip()
        if hwcfg_str:
            metadata["hwcfg"] = hwcfg_str
        hw_chunk = hw_raw.decode("cp850", errors="replace")
        m_cat = re.search(r"(2711-[A-Z0-9]+)", hw_chunk)
        if m_cat:
            catalog = m_cat.group(1)
        m_dim = re.search(r"(\d{3,4})\s*[xX]\s*(\d{3,4})", hw_chunk)
        if m_dim:
            width = int(m_dim.group(1))
            height = int(m_dim.group(2))

    # Extract SLC/PLC-5 addresses referenced inside CP850 runtime tables
    seen_addrs: set[str] = set()
    for match in _SLC_ADDR_RE.finditer(text):
        addr = match.group(0)
        if addr not in seen_addrs:
            seen_addrs.add(addr)
            tag_refs.append(addr)
            tags.append(
                TagInfo(
                    name=addr,
                    scope="HMI_TagDB",
                    address=addr,
                    description="Referenced in .PVA runtime",
                )
            )

    # Extract structured CP850 alarm / text entries if present (text-prefixed fallback)
    for idx, line in enumerate(text.splitlines()):
        clean = "".join(ch for ch in line if 32 <= ord(ch) <= 126 or ord(ch) >= 160).strip()
        if clean.startswith(("ALM:", "MSG:", "TXT:")):
            caption = clean.split(":", 1)[1].strip()
            wrefs = list(dict.fromkeys(_SLC_ADDR_RE.findall(caption)))
            widgets.append(
                HmiWidgetInfo(
                    name=f"RuntimeText_{idx}",
                    widget_type="AlarmText" if clean.startswith("ALM:") else "Text",
                    x=24.0,
                    y=24.0 + len(widgets) * 32.0,
                    width=260.0,
                    height=24.0,
                    caption=caption,
                    tag_refs=wrefs,
                )
            )

    # Deterministic CP850 interned string pool (type=0x01 records)
    pool_entries = _extract_pva_string_pool(data)
    if pool_entries:
        metadata["string_pool_count"] = len(pool_entries)
        for sid, caption in pool_entries:
            wrefs = list(dict.fromkeys(_SLC_ADDR_RE.findall(caption)))
            for addr in wrefs:
                if addr not in seen_addrs:
                    seen_addrs.add(addr)
                    tag_refs.append(addr)
                    tags.append(
                        TagInfo(
                            name=addr,
                            scope="HMI_TagDB",
                            address=addr,
                            description="Referenced in .PVA string pool",
                        )
                    )
            if len(widgets) < _PVA_MAX_POOL_WIDGETS:
                is_alarm = bool(_ALARM_POOL_RE.search(caption))
                widgets.append(
                    HmiWidgetInfo(
                        name=f"PoolStr_{sid}",
                        widget_type="AlarmText" if is_alarm else "Text",
                        x=24.0,
                        y=24.0 + len(widgets) * 32.0,
                        width=260.0,
                        height=24.0,
                        caption=caption,
                        tag_refs=wrefs,
                    )
                )
        diagnostics.append(
            LintDiagnostic(
                code="OA004",
                severity="INFO",
                message=(
                    f"PanelBuilder32 .PVA runtime '{source_name or app_name}' decoded best-effort "
                    f"({len(pool_entries)} CP850 string-pool record(s)); screen/widget geometry "
                    "requires the .PBA source archive."
                ),
                location=source_name or app_name,
            )
        )

    detail_parts = [catalog, f"{len(tag_refs)} I/O ref(s)"]
    if pool_entries:
        detail_parts.append(f"{len(pool_entries)} string-pool record(s)")
    if hwcfg_str:
        detail_parts.append(hwcfg_str)

    screen = HmiScreenInfo(
        name=app_name,
        hmi_family="PanelBuilder32",
        width=width,
        height=height,
        widgets=widgets,
        tag_refs=tag_refs,
        details=f"PB32 .PVA runtime ({', '.join(detail_parts)})",
    )
    hw_details = f"PanelBuilder32 .PVA runtime ({hwcfg_str})" if hwcfg_str else "PanelBuilder32 .PVA runtime"
    return ProjectIR(
        source_name=source_name,
        format_id="pva",
        controller=ControllerInfo(
            name=app_name,
            processor_type=catalog,
            family="PanelBuilder32",
            target_type="HMI",
        ),
        tags=tags,
        hardware=[
            HardwareNode(
                name=app_name,
                catalog_number=catalog,
                category="HMI",
                vendor="Rockwell Automation",
                details=hw_details,
            )
        ],
        hmi_screens=[screen],
        diagnostics=diagnostics,
        metadata=metadata,
    )


def parse_pb32_pva_project(data: bytes, source_name: str = "") -> ProjectIR:
    """Alias for :func:`parse_pb32_pva`."""
    return parse_pb32_pva(data, source_name=source_name)


def parse_pv800_cha(data: bytes, source_name: str = "") -> tuple[HmiScreenInfo, LintDiagnostic]:
    """Read ONLY the 80-byte plaintext header of a PanelView 800 ``.cha`` file.

    Never reads or decrypts bytes past offset 80; emits ``OA004`` cleanly.
    """
    hdr = data[:_PV800_HEADER_LEN]
    hdr_text = hdr.decode("latin-1", errors="ignore")
    clean_hdr = "".join(ch if 32 <= ord(ch) < 127 else " " for ch in hdr_text).strip()
    m_model = re.search(r"(2711R-[A-Z0-9]+)", clean_hdr, re.IGNORECASE)
    model = m_model.group(1).upper() if m_model else "PanelView 800"
    name = Path(source_name).stem if source_name else "PV800_App"

    screen = HmiScreenInfo(
        name=name,
        hmi_family="PanelView 800",
        details=f"80-byte plaintext header read ({model}); encrypted payload skipped",
    )
    diag = LintDiagnostic(
        code="OA004",
        severity="INFO",
        message=(
            f"PanelView 800 .cha file '{source_name or name}' stopped at 80-byte plaintext "
            f"header ({len(hdr)} B read; encrypted payload skipped)."
        ),
        location=source_name or name,
    )
    return screen, diag


def parse_pv800_cha_project(data: bytes, source_name: str = "") -> ProjectIR:
    """Parse a standalone ``.cha`` file using the 80-byte header-only guard."""
    screen, diag = parse_pv800_cha(data, source_name=source_name)
    return ProjectIR(
        source_name=source_name,
        format_id="cha",
        controller=ControllerInfo(
            name=screen.name,
            processor_type="PanelView 800",
            family="PanelView 800",
            target_type="HMI",
        ),
        hardware=[
            HardwareNode(
                name=screen.name,
                catalog_number="PanelView 800",
                category="HMI",
                vendor="Rockwell Automation",
                details=screen.details,
            )
        ],
        hmi_screens=[screen],
        diagnostics=[diag],
    )


def build_pb32_pba_bytes(
    app_name: str,
    catalog: str,
    tags: list[tuple[str, str, str, str]],
    messages: dict[str, str],
    screens: list[tuple[str, str, int, int]],
    objects: list[dict[str, Any]],
    *,
    protocol: str = "DF1",
) -> bytes:
    """Build a synthetic PanelBuilder32 ``.PBA`` OLE2 file for unit tests."""
    summary_lines = [
        f"AppName={app_name}",
        f"Catalog={catalog}",
        f"Protocol={protocol}",
    ]
    tag_lines = ["tag,address,data_type,description"]
    for tname, addr, dtype, desc in tags:
        tag_lines.append(f"{tname},{addr},{dtype},{desc}")

    msg_lines = [f"{mid}|{txt}" for mid, txt in messages.items()]
    scr_lines = ["id,name,width,height"]
    for sid, sname, sw, sh in screens:
        scr_lines.append(f"{sid},{sname},{sw},{sh}")

    obj_lines = ["screen_id,name,type,x,y,w,h,msg_id,tag_name"]
    for obj in objects:
        obj_lines.append(
            ",".join(
                str(obj.get(k, ""))
                for k in ("screen_id", "name", "type", "x", "y", "w", "h", "msg_id", "tag_name")
            )
        )

    return write_ole2_bytes(
        {
            "SUMMARY": ("\n".join(summary_lines) + "\n").encode("utf-8"),
            "TAGS_AND_DEVICES": ("\n".join(tag_lines) + "\n").encode("cp850"),
            "MSGTXT": ("\n".join(msg_lines) + "\n").encode("cp850"),
            "SCREENVIEWS": ("\n".join(scr_lines) + "\n").encode("cp850"),
            "OBJECTS": ("\n".join(obj_lines) + "\n").encode("cp850"),
        }
    )


def build_pb32_pva_bytes(
    catalog: str,
    width: int,
    height: int,
    alarm_texts: list[str],
) -> bytes:
    """Build a synthetic PanelBuilder32 ``.PVA`` runtime binary for unit tests."""
    header = struct.pack("<II", 0x50564131, len(alarm_texts))
    hwcfg = f"HWCFG {catalog} {width}x{height}\n".encode("cp850")
    body = "".join(f"ALM:{txt}\n" for txt in alarm_texts).encode("cp850")
    return header + hwcfg + body
