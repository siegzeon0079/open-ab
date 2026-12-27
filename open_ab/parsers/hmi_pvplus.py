"""FactoryTalk View ME / PanelView Plus (.apa / .gfx) parser (pure stdlib).

Supports:
- Unpacking OLE2 (or ZIP-wrapped) ``.apa`` archives containing chunked FTView LZSS
  ``.gfx`` streams and ``ls00000409`` localized UTF-16LE caption tables.
- Parsing ``Settings`` (``0x57`` Replace/On-Top, ``0x67`` update rate ms,
  ``0x6f`` display number, plus short TLV fallback).
- Parsing ``Contents`` screen dimensions (``EOF - 90`` ``*NI`` newer ME and
  ``EOF - 66`` ``*KI`` older ME) and affine + RECT widget blocks:
  ``<6f affine> + 01000000 01000000 + <4H RECT(L,T,R,B)>``.
- Synthetic builders for Demo 5 and round-trip unit tests.
"""

from __future__ import annotations

import io
import math
import re
import struct
import zipfile
from pathlib import Path
from typing import Any

from open_ab.containers.limits import read_all_zip_members_bounded
from open_ab.containers.lzss_ftview import (
    FTVIEW_LZSS_MAGIC,
    compress_ftview_lzss,
    decompress_ftview_lzss_chunked,
)
from open_ab.containers.ole2 import OLE2_SIGNATURE, Ole2File, write_ole2_bytes
from open_ab.ir.model import (
    ControllerInfo,
    CrossRefEntry,
    HardwareNode,
    HmiScreenInfo,
    HmiWidgetInfo,
    ProjectIR,
    TagInfo,
)

_RECT_MARKER = b"\x01\x00\x00\x00\x01\x00\x00\x00"
_TAG_EXPR_RE = re.compile(r"\{(?:::)?\[[^\]]+\](?:Program:[^.}]+?\.)?([^}\s]+)\}")
_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.:/\[\]-]*$")
_TRAILER_MAGIC = b"OABW"


def _decompress_ftview_lzss_inverted_chunked(data: bytes) -> bytes:
    """Decompress chunked FactoryTalk View ME LZSS streams with inverted flag polarity.

    Each chunk is framed as ``<u32 chunk_len> + <4B subheader> + <lzss_payload>``,
    where ``chunk_len`` includes the 4-byte subheader (e.g. ``00 00 42 00`` or
    ``00 01 38 00``). Within each chunk, 16-bit LE flag words are read LSB-first:
    bit ``0`` emits a literal byte, and bit ``1`` emits a 2-byte match
    ``(b0, b1)`` with ``length = (b0 & 0x0F) + 1`` and
    ``dist = ((b0 & 0xF0) << 4) | b1`` (``dist == 0`` terminates the chunk).
    """
    total = len(data)
    if total < 10:
        raise ValueError("Truncated chunked FactoryTalk View LZSS stream")

    pos = 0
    chunks = 0
    out_all = bytearray()

    while pos + 8 <= total:
        chunk_len = struct.unpack_from("<I", data, pos)[0]
        if chunk_len < 6 or pos + 4 + chunk_len > total:
            raise ValueError("Invalid chunked FactoryTalk View LZSS chunk length")
        if data[pos + 4] != 0x00 or data[pos + 7] != 0x00:
            raise ValueError("Unexpected chunked FactoryTalk View LZSS subheader")

        c_pos = pos + 8
        c_end = pos + 4 + chunk_len
        out = bytearray()

        while c_pos < c_end:
            if c_pos + 2 > c_end:
                break
            flags = struct.unpack_from("<H", data, c_pos)[0]
            c_pos += 2
            done = False
            for bit in range(16):
                if c_pos >= c_end:
                    break
                if ((flags >> bit) & 1) == 0:
                    out.append(data[c_pos])
                    c_pos += 1
                else:
                    if c_pos + 2 > c_end:
                        break
                    b0 = data[c_pos]
                    b1 = data[c_pos + 1]
                    c_pos += 2
                    length = (b0 & 0x0F) + 1
                    dist = ((b0 & 0xF0) << 4) | b1
                    if dist == 0:
                        done = True
                        break
                    ref = len(out) - dist
                    if ref < 0:
                        raise ValueError(f"Invalid inverted LZSS back-reference distance {dist}")
                    for _ in range(length):
                        out.append(out[ref])
                        ref += 1
            if done:
                break

        out_all.extend(out)
        pos = c_end
        chunks += 1

    if chunks == 0 or pos != total:
        raise ValueError("Chunked FactoryTalk View LZSS framing mismatch")
    return bytes(out_all)


def _maybe_decompress_lzss(data: bytes) -> bytes:
    if data.startswith(OLE2_SIGNATURE):
        return data
    if len(data) >= 8 and data[4:8] == FTVIEW_LZSS_MAGIC:
        try:
            return decompress_ftview_lzss_chunked(data)
        except ValueError:
            pass
    if len(data) >= 10:
        try:
            return _decompress_ftview_lzss_inverted_chunked(data)
        except ValueError:
            pass
    return data


def normalize_rockwell_hmi_tag(expr: str) -> str:
    """Normalize ``{[Shortcut]Tag}`` or ``{::[Shortcut]Program:P.Tag}`` to a bare tag name."""
    raw = expr.strip()
    m = _TAG_EXPR_RE.search(raw)
    if m:
        return m.group(1).strip()
    if raw.startswith("{") and raw.endswith("}"):
        inner = raw[1:-1].strip()
        if "]" in inner:
            inner = inner.split("]", 1)[1].strip()
        if inner.lower().startswith("program:"):
            parts = inner.split(".", 1)
            if len(parts) == 2:
                return parts[1].strip()
        return inner
    return raw


def _extract_tag_refs(text: str) -> list[str]:
    refs: list[str] = []
    seen: set[str] = set()
    for match in _TAG_EXPR_RE.finditer(text):
        tag = match.group(1).strip()
        if tag and tag not in seen:
            seen.add(tag)
            refs.append(tag)
    return refs


def parse_ls00000409(data: bytes) -> dict[int, str]:
    """Parse a FactoryTalk View ``ls00000409`` English UTF-16LE caption table.

    Layout: ``10 B`` header ``<u16 ver=1><u16 n_entries><6B reserved>`` followed
    by ``n_entries * 12 B`` records ``<u32 sid><u32 utf16_char_off><u32 flags>``
    and a contiguous UTF-16LE NUL-terminated string pool.
    """
    raw = _maybe_decompress_lzss(data)
    if len(raw) < 10:
        return {}
    ver, n_entries, _reserved = struct.unpack_from("<HH6s", raw, 0)
    if ver != 1 or n_entries == 0:
        return {}
    table_end = 10 + n_entries * 12
    if table_end > len(raw):
        return {}

    records: list[tuple[int, int, int]] = []
    for idx in range(n_entries):
        sid, char_off, flags = struct.unpack_from("<III", raw, 10 + idx * 12)
        records.append((sid, char_off, flags))

    sorted_offs = sorted({off for _sid, off, _fl in records})
    next_off_map: dict[int, int] = {}
    for i, off in enumerate(sorted_offs):
        if i + 1 < len(sorted_offs):
            next_off_map[off] = sorted_offs[i + 1]

    pool_start = table_end
    captions: dict[int, str] = {}
    for sid, char_off, _flags in records:
        byte_start = pool_start + char_off * 2
        if byte_start >= len(raw):
            continue
        limit_off = next_off_map.get(char_off)
        byte_end = min(len(raw), pool_start + limit_off * 2) if limit_off is not None else len(raw)
        if byte_end <= byte_start:
            continue
        chunk = raw[byte_start:byte_end]
        # Scan for first UTF-16LE 0x0000 NUL terminator.
        end_idx = len(chunk) - (len(chunk) % 2)
        for pos in range(0, end_idx, 2):
            if chunk[pos] == 0 and chunk[pos + 1] == 0:
                end_idx = pos
                break
        if end_idx > 0:
            text = chunk[:end_idx].decode("utf-16-le", errors="replace").strip()
            if text:
                captions[sid] = text
    return captions


def _parse_settings_stream(data: bytes) -> tuple[str, int | None, int | None]:
    """Return ``(display_mode, update_rate_ms, display_number)`` from ``Settings``."""
    raw = _maybe_decompress_lzss(data)
    display_mode = ""
    update_rate_ms: int | None = None
    display_number: int | None = None

    if len(raw) >= 0x73:
        display_mode = "Replace" if raw[0x57] == 0 else "On-Top"
        rate = struct.unpack_from("<I", raw, 0x67)[0]
        num = struct.unpack_from("<I", raw, 0x6F)[0]
        if 0 < rate <= 600_000:
            update_rate_ms = rate
        if 0 < num <= 65535:
            display_number = num
        return display_mode, update_rate_ms, display_number

    # Short TLV fallback: repeated [tag_byte, <u32 value>]
    pos = 0
    while pos + 5 <= len(raw):
        tag = raw[pos]
        val = struct.unpack_from("<I", raw, pos + 1)[0]
        pos += 5
        if tag == 0x57:
            display_mode = "Replace" if val == 0 else "On-Top"
        elif tag == 0x67 and 0 < val <= 600_000:
            update_rate_ms = val
        elif tag == 0x6F and 0 < val <= 65535:
            display_number = val
    return display_mode, update_rate_ms, display_number


def _detect_screen_dims(contents: bytes) -> tuple[int, int, str]:
    """Auto-detect ``(width, height, background_rgb)`` at EOF-90 (``*NI``) or EOF-66 (``*KI``)."""
    candidates: list[tuple[int, int, str, int]] = []
    n = len(contents)

    def _probe(offset_from_end: int, marker: bytes) -> None:
        pos = n - offset_from_end
        if pos < 0 or pos + 12 > n:
            return
        w, h, rgb = struct.unpack_from("<III", contents, pos)
        if 120 <= w <= 4096 and 100 <= h <= 4096:
            window = contents[max(0, pos - 16) : min(n, pos + 28)]
            score = 2 if marker in window else 1
            r = rgb & 0xFF
            g = (rgb >> 8) & 0xFF
            b = (rgb >> 16) & 0xFF
            candidates.append((w, h, f"#{r:02X}{g:02X}{b:02X}", score))

    _probe(90, b"*NI")
    _probe(66, b"*KI")

    if candidates:
        candidates.sort(key=lambda item: item[3], reverse=True)
        return candidates[0][0], candidates[0][1], candidates[0][2]
    return 640, 480, "#ECEEF2"


def _parse_widget_trailer(
    trailer: bytes,
    captions: dict[int, str],
) -> tuple[str, str, str, list[str]]:
    """Decode optional widget metadata following the affine+RECT block.

    Returns ``(name, widget_type, caption, tag_refs)``.
    """
    if not trailer:
        return "", "Rectangle", "", []

    # Structured synthetic/clean trailer: "OABW" + <I sid> + len-prefixed UTF-8 strings
    if trailer.startswith(_TRAILER_MAGIC) and len(trailer) >= 12:
        pos = 4
        sid = struct.unpack_from("<I", trailer, pos)[0]
        pos += 4
        fields: list[str] = []
        for _ in range(3):
            if pos + 2 > len(trailer):
                break
            slen = struct.unpack_from("<H", trailer, pos)[0]
            pos += 2
            if pos + slen > len(trailer):
                break
            fields.append(trailer[pos : pos + slen].decode("utf-8", errors="replace"))
            pos += slen
        name = fields[0] if len(fields) >= 1 else ""
        wtype = fields[1] if len(fields) >= 2 and fields[1] else "Rectangle"
        tag_raw = fields[2] if len(fields) >= 3 else ""
        caption = captions.get(sid, "")
        refs = _extract_tag_refs(tag_raw)
        if not refs and tag_raw:
            for tok in re.split(r"[;,\s]+", tag_raw.strip()):
                if tok:
                    refs.append(normalize_rockwell_hmi_tag(tok))
        return name, wtype, caption, refs

    # Heuristic fallback for generic binary trailers: extract Rockwell tag refs & ASCII name
    ascii_text = trailer.decode("latin-1", errors="ignore")
    refs = _extract_tag_refs(ascii_text)
    caption = ""
    if len(trailer) >= 4:
        sid = struct.unpack_from("<I", trailer, 0)[0]
        if sid in captions:
            caption = captions[sid]
    return "", "Rectangle", caption, refs


def _extract_widgets(contents: bytes, captions: dict[int, str]) -> list[HmiWidgetInfo]:
    """Scan ``Contents`` for ``<6f affine> + 01000000 01000000 + <4H RECT>`` blocks."""
    marker_positions: list[int] = []
    search = 24
    while True:
        idx = contents.find(_RECT_MARKER, search)
        if idx < 0:
            break
        if idx + 16 <= len(contents):
            marker_positions.append(idx)
        search = idx + 8

    widgets: list[HmiWidgetInfo] = []
    used_captions: set[str] = set()
    for i, pos in enumerate(marker_positions):
        affine = struct.unpack_from("<6f", contents, pos - 24)
        if not all(math.isfinite(v) for v in affine):
            continue
        _m11, _m12, _m21, _m22, dx, dy = affine
        left, top, right, bottom = struct.unpack_from("<4H", contents, pos + 8)
        if not (right > left and bottom > top and right <= 4096 and bottom <= 4096):
            continue

        x = float(left) + (dx if left == 0 and dx > 0 else 0.0)
        y = float(top) + (dy if top == 0 and dy > 0 else 0.0)
        width = float(right - left)
        height = float(bottom - top)

        next_start = (
            marker_positions[i + 1] - 24 if i + 1 < len(marker_positions) else len(contents)
        )
        trailer_end = min(next_start, pos + 16 + 512)
        trailer = contents[pos + 16 : trailer_end] if trailer_end > pos + 16 else b""
        wname, wtype, caption, tag_refs = _parse_widget_trailer(trailer, captions)
        if caption:
            used_captions.add(caption)
        if not wname:
            wname = f"Widget_{len(widgets) + 1}"

        widgets.append(
            HmiWidgetInfo(
                name=wname,
                widget_type=wtype,
                x=x,
                y=y,
                width=width,
                height=height,
                caption=caption,
                tag_refs=tag_refs,
            )
        )

    # Map any unmatched ls00000409 captions sequentially onto uncaptioned widgets
    # so binary ME displays without OABW trailers still expose their localized labels.
    unmatched = [txt for _sid, txt in sorted(captions.items()) if txt and txt not in used_captions]
    u_idx = 0
    for w in widgets:
        if u_idx >= len(unmatched):
            break
        if not w.caption:
            w.caption = unmatched[u_idx]
            u_idx += 1

    # Extract embedded FactoryTalk View ME tag expression bindings from widget captions
    # (e.g. /*S:0 {[PLC]Recipe.Name}*/ or /*N:9 {::[PLC]Program:Station1.Val} NOFILL DP:3*/).
    for w in widgets:
        if w.caption:
            for ref in _extract_tag_refs(w.caption):
                if ref not in w.tag_refs:
                    w.tag_refs.append(ref)

    return widgets


def parse_pvplus_gfx(
    data: bytes,
    screen_name: str = "",
    captions: dict[int, str] | None = None,
) -> HmiScreenInfo:
    """Parse a single FactoryTalk View ME ``.gfx`` OLE2 (or LZSS-wrapped OLE2) stream."""
    raw = _maybe_decompress_lzss(data)
    ole = Ole2File(raw)
    merged_captions: dict[int, str] = dict(captions or {})

    for stream_path in ole.list_streams():
        if Path(stream_path).name.lower() == "ls00000409":
            merged_captions.update(parse_ls00000409(ole.read_stream(stream_path)))

    display_mode = ""
    update_rate_ms: int | None = None
    display_number: int | None = None
    if ole.has_stream("Settings"):
        display_mode, update_rate_ms, display_number = _parse_settings_stream(
            ole.read_stream("Settings")
        )

    width, height, bg_rgb = 640, 480, "#ECEEF2"
    widgets: list[HmiWidgetInfo] = []
    if ole.has_stream("Contents"):
        contents = _maybe_decompress_lzss(ole.read_stream("Contents"))
        width, height, bg_rgb = _detect_screen_dims(contents)
        widgets = _extract_widgets(contents, merged_captions)

    screen_tags: list[str] = []
    for w in widgets:
        for ref in w.tag_refs:
            if ref not in screen_tags:
                screen_tags.append(ref)
    for caption in merged_captions.values():
        for ref in _extract_tag_refs(caption):
            if ref not in screen_tags:
                screen_tags.append(ref)

    clean_name = Path(screen_name).stem if screen_name else "PVPlus_Screen"
    details_parts = []
    if display_number is not None:
        details_parts.append(f"Display #{display_number}")
    if display_mode:
        details_parts.append(display_mode)
    if update_rate_ms is not None:
        details_parts.append(f"{update_rate_ms} ms")

    return HmiScreenInfo(
        name=clean_name,
        hmi_family="PanelView Plus",
        width=width,
        height=height,
        widgets=widgets,
        tag_refs=screen_tags,
        details=" · ".join(details_parts) if details_parts else "PanelView Plus ME display",
        display_number=display_number,
        display_mode=display_mode,
        update_rate_ms=update_rate_ms,
        background_rgb=bg_rgb,
    )


def _parse_hmi_tags_stream(data: bytes) -> list[TagInfo]:
    raw = _maybe_decompress_lzss(data)
    text = raw.decode("utf-8-sig", errors="replace")
    tags: list[TagInfo] = []
    for line in text.splitlines():
        clean = line.strip()
        if not clean or clean.startswith("#"):
            continue
        parts = [p.strip() for p in clean.split(",")]
        if len(parts) < 1 or not parts[0] or parts[0].lower() in ("name", "tagname"):
            continue
        name = parts[0]
        dtype = parts[1] if len(parts) >= 2 else ""
        addr = parts[2] if len(parts) >= 3 else ""
        desc = parts[3] if len(parts) >= 4 else ""
        if _IDENT_RE.match(name):
            tags.append(
                TagInfo(
                    name=name,
                    data_type=dtype,
                    scope="HMI_TagDB",
                    address=addr,
                    description=desc,
                )
            )
    return tags


def _iter_apa_members(data: bytes) -> list[tuple[str, bytes]]:
    if data.startswith(OLE2_SIGNATURE):
        ole = Ole2File(data)
        return [(name, ole.read_stream(name)) for name in ole.list_streams()]
    if data.startswith(b"PK\x03\x04"):
        with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
            return list(read_all_zip_members_bounded(zf).items())
    raise ValueError("Unsupported .apa container (expected OLE2 CFB or ZIP)")


def parse_pvplus_apa(
    data: bytes,
    source_name: str = "",
) -> tuple[list[HmiScreenInfo], list[TagInfo], list[HardwareNode]]:
    """Unpack a PanelView Plus ``.apa`` archive into screens, HMI tags, and hardware."""
    members = _iter_apa_members(data)
    captions: dict[int, str] = {}
    gfx_entries: list[tuple[str, bytes]] = []
    hmi_tags: list[TagInfo] = []

    for name, raw in members:
        base = Path(name).name.lower()
        if base == "ls00000409":
            captions.update(parse_ls00000409(raw))
        elif base.endswith((".gfx", ".ggfx")):
            gfx_entries.append((name, raw))
        elif base in ("hmi_tags", "hmi_tags.csv", "tags.csv"):
            hmi_tags.extend(_parse_hmi_tags_stream(raw))

    screens: list[HmiScreenInfo] = []
    for name, raw in gfx_entries:
        try:
            screens.append(parse_pvplus_gfx(raw, screen_name=name, captions=captions))
        except (ValueError, OSError):
            continue

    app_name = Path(source_name).stem if source_name else "PVPlus_HMI"
    hardware = [
        HardwareNode(
            name=app_name,
            catalog_number="2711P-T10C4D8",
            category="HMI",
            vendor="Rockwell Automation",
            details=f"PanelView Plus ME ({len(screens)} screen(s))",
        )
    ]
    return screens, hmi_tags, hardware


def _build_hmi_xref(screens: list[HmiScreenInfo]) -> list[CrossRefEntry]:
    xref: list[CrossRefEntry] = []
    seen: set[tuple[str, str]] = set()
    for screen in screens:
        for ref in screen.tag_refs:
            key = (screen.name, ref)
            if key in seen:
                continue
            seen.add(key)
            xref.append(
                CrossRefEntry(
                    tag=ref,
                    location=f"HMI:{screen.name}",
                    access="READ",
                    instruction="HMI",
                    source="HMI",
                )
            )
    return xref


def parse_pvplus_project(data: bytes, source_name: str = "") -> ProjectIR:
    """Parse a standalone ``.apa`` or ``.gfx`` file into a :class:`ProjectIR`."""
    suffix = Path(source_name).suffix.lower()
    if suffix in (".gfx", ".ggfx"):
        screen = parse_pvplus_gfx(data, screen_name=source_name)
        return ProjectIR(
            source_name=source_name,
            format_id="gfx",
            controller=ControllerInfo(
                name=screen.name,
                processor_type="PanelView Plus ME",
                family="PanelView Plus",
                target_type="HMI",
            ),
            hardware=[
                HardwareNode(
                    name=screen.name,
                    catalog_number="2711P-T10C4D8",
                    category="HMI",
                    vendor="Rockwell Automation",
                    details=screen.details,
                )
            ],
            hmi_screens=[screen],
            xref=_build_hmi_xref([screen]),
        )

    screens, hmi_tags, hardware = parse_pvplus_apa(data, source_name=source_name)
    app_name = Path(source_name).stem if source_name else "PVPlus_HMI"
    return ProjectIR(
        source_name=source_name,
        format_id="apa",
        controller=ControllerInfo(
            name=app_name,
            processor_type="2711P-T10C4D8",
            family="PanelView Plus",
            target_type="HMI",
        ),
        tags=hmi_tags,
        hardware=hardware,
        hmi_screens=screens,
        xref=_build_hmi_xref(screens),
    )


def build_ls00000409_bytes(entries: dict[int, str]) -> bytes:
    """Build a synthetic ``ls00000409`` English UTF-16LE caption table."""
    items = sorted(entries.items(), key=lambda kv: kv[0])
    header = struct.pack("<HH6s", 1, len(items), b"\x00" * 6)
    records = bytearray()
    pool = bytearray()

    for sid, text in items:
        char_off = len(pool) // 2
        records.extend(struct.pack("<III", sid, char_off, 0))
        pool.extend((text + "\x00").encode("utf-16-le"))

    return header + bytes(records) + bytes(pool)


def build_gfx_bytes(
    screen_name: str,
    width: int,
    height: int,
    widgets: list[dict[str, Any]],
    *,
    newer_ni: bool = True,
    replace_mode: bool = True,
    update_rate_ms: int = 250,
    display_number: int = 1,
    background_rgb: tuple[int, int, int] = (236, 238, 242),
    compress_lzss: bool = False,
) -> bytes:
    """Build a synthetic PanelView Plus ``.gfx`` OLE2 stream for demos/tests."""
    del screen_name  # screen name is carried by the stream/file name
    settings = bytearray(0x80)
    settings[0x57] = 0 if replace_mode else 1
    struct.pack_into("<I", settings, 0x67, update_rate_ms)
    struct.pack_into("<I", settings, 0x6F, display_number)

    contents = bytearray(b"PVG1\x00\x00\x00\x00")
    for w in widgets:
        left = int(w.get("x", 0))
        top = int(w.get("y", 0))
        right = left + int(w.get("width", 100))
        bottom = top + int(w.get("height", 40))
        sid = int(w.get("sid", 0))
        wname = str(w.get("name", "Widget"))
        wtype = str(w.get("widget_type", "Rectangle"))
        tag_expr = str(w.get("tag_expr", ""))

        contents.extend(struct.pack("<6f", 1.0, 0.0, 0.0, 1.0, 0.0, 0.0))
        contents.extend(_RECT_MARKER)
        contents.extend(struct.pack("<4H", left, top, right, bottom))
        contents.extend(_TRAILER_MAGIC)
        contents.extend(struct.pack("<I", sid))
        for field_val in (wname, wtype, tag_expr):
            fb = field_val.encode("utf-8")
            contents.extend(struct.pack("<H", len(fb)))
            contents.extend(fb)

    r, g, b = background_rgb
    rgb_val = (b << 16) | (g << 8) | r
    trailer_len = 90 if newer_ni else 66
    marker = b"*NI" if newer_ni else b"*KI"
    footer = bytearray(trailer_len)
    footer[0:12] = struct.pack("<III", width, height, rgb_val)
    footer[12 : 12 + len(marker)] = marker
    contents.extend(footer)

    ole_bytes = write_ole2_bytes(
        {
            "Settings": bytes(settings),
            "Contents": bytes(contents),
        }
    )
    if compress_lzss:
        return compress_ftview_lzss(ole_bytes)
    return ole_bytes


def build_pvplus_apa_bytes(
    screens: dict[str, bytes],
    captions: dict[int, str],
    hmi_tags: list[tuple[str, str, str, str]] | None = None,
    *,
    compress_members: bool = True,
) -> bytes:
    """Build a synthetic PanelView Plus ``.apa`` OLE2 archive with optional LZSS compression."""
    streams: dict[str, bytes] = {}
    ls_bytes = build_ls00000409_bytes(captions)
    streams["TAG/ls00000409"] = compress_ftview_lzss(ls_bytes) if compress_members else ls_bytes

    for name, gfx_bytes in screens.items():
        path = name if name.startswith("Gfx/") else f"Gfx/{name}"
        payload = gfx_bytes
        if compress_members and payload[4:8] != FTVIEW_LZSS_MAGIC:
            payload = compress_ftview_lzss(payload)
        streams[path] = payload

    if hmi_tags:
        lines = ["Name,DataType,Address,Description"]
        for name, dtype, addr, desc in hmi_tags:
            lines.append(f"{name},{dtype},{addr},{desc}")
        streams["HMI_TAGS"] = ("\n".join(lines) + "\n").encode("utf-8")

    return write_ole2_bytes(streams)
