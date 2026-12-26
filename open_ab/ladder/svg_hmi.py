"""ISA-101.01 HMI Screen & 4-Layer Optix P&ID SVG wireframe renderer (pure stdlib).

Follows ``docs/design_guidelines.md`` Sections 1, 3d, and 4:
- Uses canonical ``--svg-*`` / ``--bg-*`` / ``--ink-*`` / ``--border`` / ``--accent-active``
  CSS custom properties with Light hex fallbacks.
- 44px ``<g class="svg-hdr">`` banner with ``<Screen Name> (<W>x<H>) — <N> widgets``
  left and solid ``#2563EB`` ``HMI`` or ``P&ID`` pill right.
- Shape & frame rules:
  - ``Triangle`` / ``Arrow`` / ``Valve`` -> ``<polygon>`` with ``<title>`` tooltip only.
  - ``Circle`` / ``Ellipse`` / ``Led`` / ``Indicator`` / ``Pump`` / ``Instrument`` -> ``<ellipse>``.
  - ``Line`` / ``Pipe`` -> ``<polyline>`` / ``<line>``.
  - Uncaptioned ``Rectangle`` / ``Frame`` / ``Container`` / ``Panel`` -> suppress centered
    label (retain ``<title>`` tooltip) so generic names never collide with children.
- Adaptive font sizing (``11.0px`` standard, ``9.5px`` compact when ``height < 30``) with
  2-line ``<tspan>`` wrap on controls with ``height >= 34``, bounded by per-widget ``<clipPath>``.
"""

from __future__ import annotations

import math
import re
from collections import defaultdict
from dataclasses import dataclass
from xml.sax.saxutils import escape as xml_escape

from open_ab.ir.model import HmiScreenInfo, HmiWidgetInfo

_XML_ILLEGAL_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _xml_text(value: str) -> str:
    """Strip XML 1.0 illegal control characters and escape markup."""
    return xml_escape(_XML_ILLEGAL_CTRL_RE.sub("", value))

HEADER_HEIGHT = 44.0
PAD_X = 24.0
PAD_Y = 20.0
DEFAULT_WIDTH = 800
DEFAULT_HEIGHT = 480
FONT_UI = '"Segoe UI", system-ui, -apple-system, Arial, sans-serif'
FONT_MONO = 'ui-monospace, "Cascadia Code", Consolas, monospace'

_FRAME_TYPES = frozenset({"rectangle", "frame", "container", "panel", "group", "box"})
_VALVE_TYPES = frozenset({"triangle", "arrow", "valve"})
_CIRCLE_TYPES = frozenset({"circle", "ellipse", "led", "indicator", "pump", "instrument"})
_PIPE_TYPES = frozenset({"line", "pipe", "polyline"})
_BUTTON_TYPES = frozenset({"button", "pushbutton", "momentarypushbutton", "switch"})
_IO_TYPES = frozenset(
    {
        "numericdisplay",
        "numericinput",
        "iofield",
        "spinbox",
        "gauge",
        "lineargauge",
        "stringdisplay",
        "alarmbanner",
    }
)


@dataclass(frozen=True)
class HmiBoxRect:
    x: float
    y: float
    width: float
    height: float
    label: str
    kind: str


@dataclass
class HmiLayout:
    width: float
    height: float
    boxes: list[HmiBoxRect]
    text_boxes: list[HmiBoxRect]
    svg: str


def _wrap_caption(text: str, max_width: float, font_size: float, max_lines: int = 2) -> list[str]:
    clean = " ".join(text.split())
    if not clean:
        return []
    char_w = font_size * 0.56
    max_chars = max(3, int(max(12.0, max_width - 10.0) / char_w))
    if len(clean) <= max_chars:
        return [clean]
    if max_lines == 1:
        return [clean[: max(1, max_chars - 1)].rstrip() + "…"]

    words = clean.split(" ")
    lines: list[str] = []
    cur = ""
    for word in words:
        candidate = f"{cur} {word}".strip() if cur else word
        if len(candidate) <= max_chars:
            cur = candidate
        else:
            if cur:
                lines.append(cur)
                if len(lines) == max_lines - 1:
                    rest = " ".join([word] + words[words.index(word) + 1 :])
                    lines.append(
                        rest if len(rest) <= max_chars else rest[: max(1, max_chars - 1)].rstrip() + "…"
                    )
                    return lines
            cur = word if len(word) <= max_chars else word[: max(1, max_chars - 1)] + "…"
    if cur:
        lines.append(cur)
    return lines[:max_lines]


def _normalize_widgets(screen: HmiScreenInfo) -> tuple[int, int, list[HmiWidgetInfo]]:
    """Return ``(viewport_w, viewport_h, positioned_widgets)``, auto-gridding unpositioned items."""
    vw = screen.width if screen.width >= 200 else DEFAULT_WIDTH
    vh = screen.height if screen.height >= 160 else DEFAULT_HEIGHT
    widgets = list(screen.widgets)

    # Auto-grid unpositioned widgets cleanly so they never stack at (0,0)
    unpos = [w for w in widgets if w.width <= 0 and w.height <= 0 and not w.points]
    if unpos:
        cols = max(1, min(3, math.ceil(math.sqrt(len(unpos)))))
        gap = 20.0
        cell_w = min(200.0, (vw - PAD_X * 2 - gap * (cols - 1)) / cols)
        cell_h = 48.0
        for idx, w in enumerate(unpos):
            r = idx // cols
            c = idx % cols
            w.x = PAD_X + c * (cell_w + gap)
            w.y = PAD_Y + r * (cell_h + gap)
            w.width = cell_w
            w.height = cell_h
            vh = max(vh, int(w.y + w.height + PAD_Y * 2))

    for w in widgets:
        if w.points:
            xs = [p[0] for p in w.points]
            ys = [p[1] for p in w.points]
            vw = max(vw, math.ceil(max(xs) + PAD_X))
            vh = max(vh, math.ceil(max(ys) + PAD_Y))
        else:
            vw = max(vw, math.ceil(w.x + max(w.width, 1.0) + PAD_X))
            vh = max(vh, math.ceil(w.y + max(w.height, 1.0) + PAD_Y))

    return vw, vh, widgets


def _layer_sort_key(layer: str) -> tuple[int, str]:
    low = layer.lower()
    if "pipe" in low or "piping" in low or "layer_01" in low:
        return (1, layer)
    if "vessel" in low or "tank" in low or "layer_02" in low:
        return (2, layer)
    if "instrument" in low or "valve" in low or "pump" in low or "layer_03" in low:
        return (3, layer)
    if "annot" in low or "label" in low or "text" in low:
        return (4, layer)
    if "control" in low or "ui" in low or "layer_04" in low:
        return (5, layer)
    return (3, layer)


def _render_styles() -> str:
    return (
        "<style>"
        ".svg-hdr-bg{fill:var(--svg-hdr-bg,#E8EDF3);}"
        ".svg-hdr-line{stroke:var(--svg-hdr-border,#CBD5E1);stroke-width:1;}"
        f".hmi-hdr-title{{font-family:{FONT_UI};font-size:12px;font-weight:700;"
        "fill:var(--svg-var-lbl,#1E242B);}"
        f".hmi-pill-txt{{font-family:{FONT_MONO};font-size:11px;font-weight:700;fill:#FFFFFF;}}"
        ".hmi-canvas-bg{fill:var(--svg-bg,#FFFFFF);}"
        ".hmi-frame{fill:var(--bg-surface,#F7F8FA);stroke:var(--border,#CFD5DE);stroke-width:1;}"
        ".hmi-empty-card{fill:var(--bg-elevated,#FFFFFF);stroke:var(--border,#CFD5DE);"
        "stroke-width:1.2;stroke-dasharray:5 4;}"
        f".hmi-empty-title{{font-family:{FONT_UI};font-size:13px;font-weight:700;"
        "fill:var(--ink-primary,#1E242B);}"
        f".hmi-empty-sub{{font-family:{FONT_UI};font-size:11.5px;font-weight:400;"
        "fill:var(--ink-secondary,#525D6B);}"
        ".hmi-oa-pill{fill:var(--accent-info-bg,#E0F2FE);stroke:var(--accent-info,#0369A1);"
        "stroke-width:1;}"
        f".hmi-oa-txt{{font-family:{FONT_MONO};font-size:10.5px;font-weight:700;"
        "fill:var(--accent-info-ink,#0369A1);}"
        ".hmi-pipe{fill:none;stroke:var(--svg-wire,#525D6B);stroke-width:3;stroke-linecap:round;stroke-linejoin:round;}"
        ".hmi-vessel{fill:var(--svg-box-hdr,#E2E8F0);stroke:var(--svg-box-stroke,#525D6B);stroke-width:1.6;}"
        ".hmi-valve{fill:var(--svg-box,#FFFFFF);stroke:var(--svg-sym,#1E242B);stroke-width:1.5;}"
        ".hmi-btn{fill:var(--svg-box,#FFFFFF);stroke:var(--accent-active,#2563EB);stroke-width:1.5;}"
        ".hmi-io{fill:var(--svg-box,#FFFFFF);stroke:var(--svg-box-stroke,#525D6B);stroke-width:1.4;}"
        ".hmi-other{fill:var(--svg-box-hdr,#E2E8F0);stroke:var(--svg-box-stroke,#525D6B);stroke-width:1.2;}"
        ".hmi-frame-box{fill:none;stroke:var(--border,#94A3B8);stroke-width:1;stroke-dasharray:4 3;}"
        ".hmi-circle{fill:var(--svg-box,#FFFFFF);stroke:var(--accent-active,#2563EB);stroke-width:1.5;}"
        f".hmi-lbl{{font-family:{FONT_UI};font-weight:600;fill:var(--svg-var-lbl,#1E242B);}}"
        f".hmi-annot{{font-family:{FONT_UI};font-size:11px;font-weight:600;fill:var(--svg-pin-lbl,#525D6B);}}"
        f".hmi-tag{{font-family:{FONT_MONO};font-size:9px;font-weight:500;fill:var(--svg-pin-lbl,#525D6B);}}"
        "</style>"
    )


def layout_hmi_screen(screen: HmiScreenInfo) -> HmiLayout:
    """Layout and render an :class:`HmiScreenInfo` into an ISA-101.01 SVG wireframe."""
    vw, vh, widgets = _normalize_widgets(screen)
    ox = PAD_X
    oy = HEADER_HEIGHT + PAD_Y
    canvas_w = float(vw) + PAD_X * 2.0
    canvas_h = float(vh) + HEADER_HEIGHT + PAD_Y * 2.0

    is_pid = screen.display_mode.upper() == "P&ID" or any(
        w.layer and "pipe" in w.layer.lower() for w in widgets
    )
    pill_label = "P&ID" if is_pid else "HMI"

    # Collect explicit annotation captions so P&ID symbols don't double-render identical labels
    annot_labels = {
        " ".join((w.caption or w.name).split()).lower()
        for w in widgets
        if w.widget_type.strip().lower() == "annotation" and (w.caption or w.name).strip()
    }

    # Group widgets by layer (default single layer if unspecified)
    layered: dict[str, list[HmiWidgetInfo]] = defaultdict(list)
    for w in widgets:
        layered[w.layer or "Layer_Main"].append(w)

    defs_parts: list[str] = []
    layer_parts: list[str] = []
    boxes: list[HmiBoxRect] = []
    text_boxes: list[HmiBoxRect] = []
    clip_idx = 0

    for layer_name in sorted(layered, key=_layer_sort_key):
        elems: list[str] = [f'<g class="hmi-layer" data-layer="{_xml_text(layer_name)}">']
        for w in layered[layer_name]:
            wtype_low = w.widget_type.strip().lower()
            x = ox + w.x
            y = oy + w.y
            bw = max(w.width, 0.0)
            bh = max(w.height, 0.0)
            cx = x + bw / 2.0
            cy = y + bh / 2.0
            tags_str = ", ".join(w.tag_refs)
            tip_parts = [f"{w.name} ({w.widget_type})"]
            if w.caption:
                tip_parts.insert(0, f'"{w.caption}"')
            if tags_str:
                tip_parts.append(f"Tags: {tags_str}")
            tip = " — ".join(tip_parts)

            elems.append("<g>")
            elems.append(f"<title>{_xml_text(tip)}</title>")

            if wtype_low in _PIPE_TYPES:
                if w.points:
                    pts_str = " ".join(f"{ox + px:.1f},{oy + py:.1f}" for px, py in w.points)
                    elems.append(
                        f'<polyline class="hmi-pipe" points="{pts_str}" fill="none" '
                        'stroke="var(--svg-wire, #525D6B)" stroke-width="3"/>'
                    )
                else:
                    elems.append(
                        f'<line class="hmi-pipe" x1="{x:.1f}" y1="{y:.1f}" '
                        f'x2="{x + bw:.1f}" y2="{y + bh:.1f}" stroke="var(--svg-wire, #525D6B)" '
                        'stroke-width="3"/>'
                    )
            elif wtype_low in _VALVE_TYPES:
                if w.points:
                    pts_str = " ".join(f"{ox + px:.1f},{oy + py:.1f}" for px, py in w.points)
                else:
                    # Standard ISA bow-tie valve polygon
                    pts_str = (
                        f"{x:.1f},{y:.1f} {x + bw:.1f},{y + bh:.1f} "
                        f"{x + bw:.1f},{y:.1f} {x:.1f},{y + bh:.1f}"
                    )
                elems.append(
                    f'<polygon class="hmi-valve" points="{pts_str}" '
                    'fill="var(--svg-box, #FFFFFF)" stroke="var(--svg-sym, #1E242B)" stroke-width="1.5"/>'
                )
                if bw > 0 and bh > 0 and not w.layer:
                    boxes.append(HmiBoxRect(x, y, bw, bh, w.name, w.widget_type))
            elif wtype_low == "annotation":
                label = w.caption or w.name
                txt_y = y + 12.0
                elems.append(
                    f'<text class="hmi-annot" x="{x:.1f}" y="{txt_y:.1f}" '
                    f'fill="var(--svg-pin-lbl, #525D6B)">{_xml_text(label)}</text>'
                )
                est_w = max(20.0, len(label) * 6.4)
                text_boxes.append(HmiBoxRect(x, txt_y - 11.0, est_w, 13.0, label, "annotation"))
            elif wtype_low in _CIRCLE_TYPES:
                rx = max(6.0, bw / 2.0)
                ry = max(6.0, bh / 2.0)
                elems.append(
                    f'<ellipse class="hmi-circle" cx="{cx:.1f}" cy="{cy:.1f}" '
                    f'rx="{rx:.1f}" ry="{ry:.1f}" fill="var(--svg-box, #FFFFFF)" '
                    'stroke="var(--accent-active, #2563EB)" stroke-width="1.5"/>'
                )
                cap_norm = " ".join(w.caption.split()).lower()
                is_dup_annot = bool(cap_norm and cap_norm in annot_labels and w.layer)
                if w.caption and not is_dup_annot and bw >= 28 and bh >= 24:
                    font_sz = 9.5 if bh < 30 else 11.0
                    max_lines = 2 if bh >= 36 else 1
                    usable_w = bw * (0.84 if max_lines == 1 else 0.78)
                    wrapped = _wrap_caption(w.caption, usable_w, font_sz, max_lines=max_lines)
                    # If single line fits cleanly inside a wide oval, keep single line; else wrap
                    if len(wrapped) == 1 and len(wrapped[0]) * font_sz * 0.56 > usable_w and max_lines > 1:
                        wrapped = _wrap_caption(w.caption, usable_w, font_sz, max_lines=max_lines)
                    if wrapped:
                        clip_idx += 1
                        cid = f"hmi-clip-{clip_idx}"
                        defs_parts.append(
                            f'<clipPath id="{cid}"><ellipse cx="{cx:.1f}" cy="{cy:.1f}" '
                            f'rx="{max(2.0, rx - 3.0):.1f}" ry="{max(2.0, ry - 2.0):.1f}"/></clipPath>'
                        )
                        line_h = font_sz * 1.22
                        start_y = cy - (len(wrapped) - 1) * line_h / 2.0 + font_sz * 0.35
                        tspans = "".join(
                            f'<tspan x="{cx:.1f}" dy="{0.0 if i == 0 else line_h:.1f}">'
                            f"{_xml_text(ln)}</tspan>"
                            for i, ln in enumerate(wrapped)
                        )
                        elems.append(
                            f'<text class="hmi-lbl" x="{cx:.1f}" y="{start_y:.1f}" '
                            f'text-anchor="middle" font-size="{font_sz:.1f}" '
                            f'clip-path="url(#{cid})" fill="var(--svg-var-lbl, #1E242B)">'
                            f"{tspans}</text>"
                        )
                        tw = min(usable_w, max(len(ln) for ln in wrapped) * font_sz * 0.56)
                        th = len(wrapped) * line_h
                        text_boxes.append(
                            HmiBoxRect(cx - tw / 2.0, start_y - font_sz, tw, th, w.caption, "label")
                        )
                if bw > 0 and bh > 0 and wtype_low not in ("pump", "instrument"):
                    boxes.append(HmiBoxRect(x, y, bw, bh, w.name, w.widget_type))
            elif wtype_low == "vessel":
                elems.append(
                    f'<rect class="hmi-vessel" x="{x:.1f}" y="{y:.1f}" '
                    f'width="{bw:.1f}" height="{bh:.1f}" rx="0" '
                    'fill="var(--svg-box-hdr, #E2E8F0)" stroke="var(--svg-box-stroke, #525D6B)" '
                    'stroke-width="1.6"/>'
                )
                if w.caption:
                    elems.append(
                        f'<text class="hmi-lbl" x="{cx:.1f}" y="{y + 18.0:.1f}" '
                        'text-anchor="middle" font-size="11.0" '
                        f'fill="var(--svg-var-lbl, #1E242B)">{_xml_text(w.caption)}</text>'
                    )
            else:
                # Button, IOField, NumericDisplay, Rectangle/Frame, or generic widget
                is_frame = wtype_low in _FRAME_TYPES
                if is_frame and not w.caption:
                    rect_cls = "hmi-frame-box"
                    rx_val = 0
                elif wtype_low in _BUTTON_TYPES:
                    rect_cls = "hmi-btn"
                    rx_val = 4
                elif wtype_low in _IO_TYPES:
                    rect_cls = "hmi-io"
                    rx_val = 2
                else:
                    rect_cls = "hmi-other"
                    rx_val = 2

                elems.append(
                    f'<rect class="{rect_cls}" x="{x:.1f}" y="{y:.1f}" '
                    f'width="{bw:.1f}" height="{bh:.1f}" rx="{rx_val}"/>'
                )

                # Suppress centered text on uncaptioned Rectangle/Frame/Container per Section 4
                display_text = w.caption if is_frame else (w.caption or w.name)
                if display_text and bw >= 20 and bh >= 16:
                    clip_idx += 1
                    cid = f"hmi-clip-{clip_idx}"
                    defs_parts.append(
                        f'<clipPath id="{cid}"><rect x="{x + 2:.1f}" y="{y + 2:.1f}" '
                        f'width="{max(1.0, bw - 4):.1f}" height="{max(1.0, bh - 4):.1f}"/></clipPath>'
                    )
                    font_sz = 9.5 if bh < 30 else 11.0
                    max_lines = 2 if bh >= 34 else 1
                    wrapped = _wrap_caption(display_text, bw, font_sz, max_lines=max_lines)
                    if wrapped:
                        line_h = font_sz * 1.25
                        start_y = cy - (len(wrapped) - 1) * line_h / 2.0 + font_sz * 0.35
                        tspans = "".join(
                            f'<tspan x="{cx:.1f}" dy="{0.0 if i == 0 else line_h:.1f}">'
                            f"{_xml_text(ln)}</tspan>"
                            for i, ln in enumerate(wrapped)
                        )
                        elems.append(
                            f'<text class="hmi-lbl" x="{cx:.1f}" y="{start_y:.1f}" '
                            f'text-anchor="middle" font-size="{font_sz:.1f}" '
                            f'clip-path="url(#{cid})" fill="var(--svg-var-lbl, #1E242B)">'
                            f"{tspans}</text>"
                        )
                        tw = min(bw, max(len(ln) for ln in wrapped) * font_sz * 0.56)
                        th = len(wrapped) * line_h
                        text_boxes.append(
                            HmiBoxRect(
                                cx - tw / 2.0,
                                start_y - font_sz,
                                tw,
                                th,
                                display_text,
                                "label",
                            )
                        )

                if not is_frame and bw > 0 and bh > 0:
                    boxes.append(HmiBoxRect(x, y, bw, bh, w.name, w.widget_type))

            elems.append("</g>")
        elems.append("</g>")
        layer_parts.append("\n".join(elems))

    if not widgets:
        card_w = min(480.0, max(260.0, float(vw) - 80.0))
        card_h = 132.0
        card_x = ox + (float(vw) - card_w) / 2.0
        card_y = oy + (float(vh) - card_h) / 2.0
        mid_x = card_x + card_w / 2.0
        meta_txt = (
            screen.details.strip()
            if screen.details.strip()
            else f"{screen.hmi_family or 'HMI'} metadata only"
        )
        max_sub_chars = max(24, int((card_w - 40.0) / 6.4))
        if len(meta_txt) > max_sub_chars:
            meta_txt = meta_txt[: max_sub_chars - 1].rstrip() + "…"
        note_txt = "Only screen metadata is available (no display widgets decoded)."
        layer_parts.append(
            '<g class="hmi-empty-state">'
            f'<rect class="hmi-empty-card" x="{card_x:.1f}" y="{card_y:.1f}" '
            f'width="{card_w:.1f}" height="{card_h:.1f}" rx="6"/>'
            f'<rect class="hmi-oa-pill" x="{mid_x - 32.0:.1f}" y="{card_y + 18.0:.1f}" '
            'width="64" height="22" rx="4"/>'
            f'<text class="hmi-oa-txt" x="{mid_x:.1f}" y="{card_y + 33.0:.1f}" '
            'text-anchor="middle">OA004</text>'
            f'<text class="hmi-empty-title" x="{mid_x:.1f}" y="{card_y + 66.0:.1f}" '
            'text-anchor="middle">Metadata-Only HMI Screen</text>'
            f'<text class="hmi-empty-sub" x="{mid_x:.1f}" y="{card_y + 88.0:.1f}" '
            f'text-anchor="middle">{_xml_text(meta_txt)}</text>'
            f'<text class="hmi-empty-sub" x="{mid_x:.1f}" y="{card_y + 109.0:.1f}" '
            f'text-anchor="middle">{_xml_text(note_txt)}</text>'
            "</g>"
        )

    w_int = round(canvas_w)
    h_int = round(canvas_h)
    pill_w = 50.0
    pill_h = 22.0
    pill_x = canvas_w - 14.0 - pill_w
    pill_y = (HEADER_HEIGHT - pill_h) / 2.0
    hdr_title = f"{screen.name} ({vw}x{vh}) — {len(widgets)} widget(s)"
    max_title_chars = max(12, int((pill_x - 28.0) / 7.2))
    if len(hdr_title) > max_title_chars:
        hdr_title = hdr_title[: max_title_chars - 1].rstrip() + "…"

    hdr_h = int(HEADER_HEIGHT)
    defs_block = f"<defs>{''.join(defs_parts)}</defs>" if defs_parts else ""
    svg_parts = [
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{w_int}" height="{h_int}" '
            f'viewBox="0 0 {w_int} {h_int}" class="logic-svg hmi-svg" role="img" '
            f'aria-label="{_xml_text(screen.name)}">'
        ),
        _render_styles(),
        defs_block,
        '<g class="svg-hdr">',
        (
            f'<rect class="svg-hdr-bg" x="0" y="0" width="{w_int}" height="{hdr_h}" '
            'fill="var(--svg-hdr-bg, #E8EDF3)"/>'
        ),
        (
            f'<line class="svg-hdr-line" x1="0" y1="{hdr_h}" x2="{w_int}" y2="{hdr_h}" '
            'stroke="var(--svg-hdr-border, #CBD5E1)" stroke-width="1"/>'
        ),
        (
            f'<text class="hmi-hdr-title" x="14" y="26" fill="var(--svg-var-lbl, #1E242B)">'
            f"{_xml_text(hdr_title)}</text>"
        ),
        (
            f'<rect x="{pill_x:.1f}" y="{pill_y:.1f}" width="{pill_w:.1f}" height="{pill_h:.1f}" '
            'rx="4" fill="#2563EB"/>'
        ),
        (
            f'<text class="hmi-pill-txt" x="{pill_x + pill_w / 2.0:.1f}" y="{pill_y + 15.0:.1f}" '
            f'text-anchor="middle" fill="#FFFFFF">{_xml_text(pill_label)}</text>'
        ),
        "</g>",
        (
            f'<rect class="hmi-canvas-bg" x="0" y="{hdr_h}" width="{w_int}" height="{h_int - hdr_h}" '
            'fill="var(--svg-bg, #FFFFFF)"/>'
        ),
        (
            f'<rect class="hmi-frame" x="{ox:.1f}" y="{oy:.1f}" width="{vw:.1f}" height="{vh:.1f}" '
            'rx="2" fill="var(--bg-surface, #F7F8FA)" stroke="var(--border, #CFD5DE)"/>'
        ),
        *layer_parts,
        "</svg>",
    ]

    return HmiLayout(
        width=canvas_w,
        height=canvas_h,
        boxes=boxes,
        text_boxes=text_boxes,
        svg="\n".join(p for p in svg_parts if p),
    )


def render_hmi_svg(screen: HmiScreenInfo) -> str:
    """Render an :class:`HmiScreenInfo` as an ISA-101.01 SVG string."""
    return layout_hmi_screen(screen).svg


def _rects_overlap(a: HmiBoxRect, b: HmiBoxRect, tol: float = 0.5) -> bool:
    return (
        a.x < b.x + b.width - tol
        and a.x + a.width > b.x + tol
        and a.y < b.y + b.height - tol
        and a.y + a.height > b.y + tol
    )


def check_hmi_geometry(layout: HmiLayout) -> list[str]:
    """Validate an :class:`HmiLayout` for overlapping foreground widgets or bounds overflows."""
    violations: list[str] = []
    for i, a in enumerate(layout.boxes):
        if (
            a.x < 0
            or a.y < HEADER_HEIGHT
            or a.x + a.width > layout.width + 0.5
            or a.y + a.height > layout.height + 0.5
        ):
            violations.append(
                f"HMI widget out of bounds: {a.label!r} at ({a.x:.1f},{a.y:.1f},"
                f"{a.width:.1f}x{a.height:.1f}) in {layout.width:.0f}x{layout.height:.0f}"
            )
        for b in layout.boxes[i + 1 :]:
            if _rects_overlap(a, b):
                violations.append(
                    f"Overlapping HMI widgets: {a.label!r} ({a.kind}) and {b.label!r} ({b.kind})"
                )

    for i, a in enumerate(layout.text_boxes):
        if (
            a.x < 0
            or a.y < HEADER_HEIGHT
            or a.x + a.width > layout.width + 1.0
            or a.y + a.height > layout.height + 1.0
        ):
            violations.append(f"HMI text out of bounds: {a.label!r}")
        for b in layout.text_boxes[i + 1 :]:
            if _rects_overlap(a, b):
                violations.append(f"Overlapping HMI labels: {a.label!r} and {b.label!r}")

    return violations


def assert_no_hmi_overlaps(layout: HmiLayout) -> None:
    """Raise :class:`AssertionError` if ``layout`` contains overlaps or out-of-bounds widgets."""
    violations = check_hmi_geometry(layout)
    if violations:
        raise AssertionError("HMI layout violations:\n- " + "\n- ".join(violations))
