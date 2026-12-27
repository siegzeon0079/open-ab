"""ISA-101.01 & IEC 61131-3 compliant SVG renderer for neutral ladder ASTs.

Implements ``docs/design_guidelines.md`` Sections 3 and 3d:
- Canonical ``--svg-*`` CSS custom properties with Light hex fallbacks.
- 44px ``<g class="svg-hdr">`` banner with ``Rung N`` and solid ``#2563EB`` ``LAD`` pill.
- ``MIN_LAD_WIDTH = 960`` with 24px left/right power rail margins.
- Zero-gap contacts (24px tall) and curved SVG ``<path>`` arc coils flush to wire midpoints.
- Modifiers (``L``, ``U``, ``S``, ``R``, ``/``, ``P``) in ``--svg-sym-accent``.
- Sharp ``rx="0"`` neutral-slate instruction boxes with shaded header band and uppercase
  ``EN``/``ENO`` pin row aligned to signal wires.
- ``class="logic-svg lad-svg"`` (or ``"logic-svg lad-svg wide-svg"`` when ``width > 1600``).
- Pure Python stdlib only, guaranteed valid XML via ``xml.etree.ElementTree.fromstring``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from xml.sax.saxutils import escape as xml_escape

from open_ab.ladder.neutral_ladder import (
    ASTNode,
    BranchNode,
    InstructionNode,
    RungAST,
    SeriesNode,
    parse_neutral_ladder,
)

_XML_ILLEGAL_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _xml_text(value: str) -> str:
    """Strip XML 1.0 illegal control characters and escape markup."""
    return xml_escape(_XML_ILLEGAL_CTRL_RE.sub("", value))

MIN_LAD_WIDTH = 960
HEADER_HEIGHT = 44.0
RAIL_MARGIN = 24.0
BODY_TOP_PAD = 18.0
BODY_BOTTOM_PAD = 14.0
BRANCH_GAP = 12.0
BRANCH_PAD = 16.0
SERIES_GAP = 16.0
MIN_CELL_WIDTH = 96.0
CONTACT_BAR_HEIGHT = 24.0
CONTACT_HALF_GAP = 7.0
COIL_HALF_HEIGHT = 12.0
BOX_HDR_HEIGHT = 22.0
BOX_EN_ROW_HEIGHT = 20.0
BOX_PARAM_ROW_HEIGHT = 16.0
BOX_MIN_WIDTH = 112.0
BOX_PAD_X = 10.0

_BOX_PARAM_LABELS: dict[str, tuple[str, ...]] = {
    "TON": ("PRE", "ACC"),
    "TOF": ("PRE", "ACC"),
    "RTO": ("PRE", "ACC"),
    "CTU": ("PRE", "ACC"),
    "CTD": ("PRE", "ACC"),
    "MOV": ("Source", "Dest"),
    "ADD": ("Source A", "Source B", "Dest"),
    "SUB": ("Source A", "Source B", "Dest"),
    "MUL": ("Source A", "Source B", "Dest"),
    "DIV": ("Source A", "Source B", "Dest"),
    "MOD": ("Source A", "Source B", "Dest"),
    "EQU": ("Source A", "Source B"),
    "NEQ": ("Source A", "Source B"),
    "GRT": ("Source A", "Source B"),
    "LES": ("Source A", "Source B"),
    "GEQ": ("Source A", "Source B"),
    "LEQ": ("Source A", "Source B"),
    "LIM": ("Low", "Test", "High"),
    "COP": ("Source", "Dest", "Length"),
    "CPS": ("Source", "Dest", "Length"),
    "FLL": ("Source", "Dest", "Length"),
}

FONT_STACK = 'ui-monospace, "Cascadia Code", "JetBrains Mono", Consolas, monospace'
CHAR_W_115 = 7.4
CHAR_W_105 = 6.8
CHAR_W_110 = 7.1

_FB_MNEMONICS: frozenset[str] = frozenset(
    {
        "TON",
        "TOF",
        "RTO",
        "CTU",
        "CTD",
        "PID",
        "MSG",
        "OSR",
        "OSF",
    }
)

_COIL_MODIFIERS: dict[str, str] = {
    "OTE": "",
    "OTL": "L",
    "OTU": "U",
    "OTS": "S",
    "OTR": "R",
    "SET": "S",
    "S": "S",
    "RST": "R",
    "R": "R",
    "RES": "RES",
}


@dataclass(frozen=True)
class BoxRect:
    x: float
    y: float
    width: float
    height: float
    label: str
    kind: str


@dataclass
class LadderLayout:
    width: float
    height: float
    boxes: list[BoxRect]
    text_boxes: list[BoxRect]
    svg: str


@dataclass
class _NodeMetrics:
    width: float
    above: float  # height required above wire_y
    below: float  # height required below wire_y
    children: list[_NodeMetrics]
    box_w: float = 0.0
    box_h: float = 0.0
    instance_label: str = ""
    param_lines: tuple[str, ...] = ()


def _text_width(text: str, char_w: float = CHAR_W_115) -> float:
    return max(0.0, len(text) * char_w)


def _format_coil_modifier(mnemonic: str) -> str:
    return _COIL_MODIFIERS.get(mnemonic.upper(), "")


def _is_coil_or_coil_branch(node: ASTNode) -> bool:
    """Return True if a node is a coil or a branch whose paths all end in coils."""
    if isinstance(node, InstructionNode):
        return node.kind == "coil"
    if isinstance(node, BranchNode):
        if not node.branches:
            return False
        return all(
            bool(br.elements) and _is_coil_or_coil_branch(br.elements[-1]) for br in node.branches
        )
    if isinstance(node, SeriesNode):
        return bool(node.elements) and _is_coil_or_coil_branch(node.elements[-1])
    return False


def _measure_node(node: ASTNode) -> _NodeMetrics:
    if isinstance(node, InstructionNode):
        if node.kind == "contact":
            label = ",".join(node.operands) if node.operands else node.mnemonic
            lbl_w = _text_width(label, CHAR_W_115)
            cell_w = max(MIN_CELL_WIDTH, lbl_w + 24.0)
            return _NodeMetrics(width=cell_w, above=34.0, below=22.0, children=[])

        if node.kind == "coil":
            label = ",".join(node.operands) if node.operands else node.mnemonic
            lbl_w = _text_width(label, CHAR_W_115)
            min_coil_w = 104.0 if node.mnemonic.upper() == "RES" else MIN_CELL_WIDTH
            cell_w = max(min_coil_w, lbl_w + 24.0)
            return _NodeMetrics(width=cell_w, above=34.0, below=22.0, children=[])

        # Function / Function Block box
        upper = node.mnemonic.upper()
        is_fb = upper in _FB_MNEMONICS and len(node.operands) >= 1
        instance_label = node.operands[0] if is_fb else ""
        params = node.operands[1:] if is_fb else node.operands
        labels = _BOX_PARAM_LABELS.get(upper, ())
        param_lines = tuple(
            f"{labels[i]}: {p}" if i < len(labels) else p for i, p in enumerate(params)
        )

        title_w = _text_width(upper, CHAR_W_115)
        en_eno_w = _text_width("EN   ENO", CHAR_W_105)
        max_param_w = max((_text_width(p, CHAR_W_105) for p in param_lines), default=0.0)
        inst_w = _text_width(instance_label, CHAR_W_105)

        box_w = max(BOX_MIN_WIDTH, max(title_w, en_eno_w, max_param_w) + BOX_PAD_X * 2)
        box_h = BOX_HDR_HEIGHT + BOX_EN_ROW_HEIGHT
        if param_lines:
            box_h += len(param_lines) * BOX_PARAM_ROW_HEIGHT + 6.0

        # EN/ENO pin row center is at box_y + BOX_HDR_HEIGHT + BOX_EN_ROW_HEIGHT / 2
        en_offset_from_top = BOX_HDR_HEIGHT + BOX_EN_ROW_HEIGHT / 2.0
        above = en_offset_from_top + (18.0 if instance_label else 4.0)
        below = (box_h - en_offset_from_top) + 6.0
        cell_w = max(box_w, inst_w) + 16.0

        return _NodeMetrics(
            width=cell_w,
            above=above,
            below=below,
            children=[],
            box_w=box_w,
            box_h=box_h,
            instance_label=instance_label,
            param_lines=param_lines,
        )

    if isinstance(node, SeriesNode):
        if not node.elements:
            return _NodeMetrics(width=40.0, above=24.0, below=24.0, children=[])
        child_metrics = [_measure_node(el) for el in node.elements]
        total_w = sum(m.width for m in child_metrics) + SERIES_GAP * (len(child_metrics) - 1)
        max_above = max(m.above for m in child_metrics)
        max_below = max(m.below for m in child_metrics)
        return _NodeMetrics(width=total_w, above=max_above, below=max_below, children=child_metrics)

    if isinstance(node, BranchNode):
        if not node.branches:
            return _NodeMetrics(width=60.0, above=24.0, below=24.0, children=[])
        br_metrics = [_measure_node(br) for br in node.branches]
        max_br_w = max(m.width for m in br_metrics)
        total_w = max_br_w + BRANCH_PAD * 2

        # Parent wire_y aligns with branch[0]'s wire_y.
        above = br_metrics[0].above
        below = br_metrics[0].below
        for bm in br_metrics[1:]:
            below += BRANCH_GAP + bm.above + bm.below

        return _NodeMetrics(width=total_w, above=above, below=below, children=br_metrics)

    return _NodeMetrics(width=40.0, above=24.0, below=24.0, children=[])


def _wire(x1: float, y1: float, x2: float, y2: float) -> str:
    return (
        f'<line class="wire" x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
        f'stroke="var(--svg-wire, #525D6B)" stroke-width="1.6"/>'
    )


def _render_styles() -> str:
    return (
        "<style>"
        ".svg-hdr-bg{fill:var(--svg-hdr-bg,#E8EDF3);}"
        ".svg-hdr-line{stroke:var(--svg-hdr-border,#CBD5E1);stroke-width:1;}"
        f".rung-title{{font-family:{FONT_STACK};font-size:13px;font-weight:700;"
        "fill:var(--svg-var-lbl,#1E242B);}"
        f".lad-pill-txt{{font-family:{FONT_STACK};font-size:10px;font-weight:700;fill:#FFFFFF;}}"
        ".canvas-bg{fill:var(--svg-bg,#FFFFFF);}"
        ".rail{stroke:var(--svg-rail,#1E242B);stroke-width:2.5;stroke-linecap:square;}"
        ".wire{stroke:var(--svg-wire,#525D6B);stroke-width:1.6;}"
        ".sym{stroke:var(--svg-sym,#1E242B);stroke-width:2;fill:none;stroke-linecap:round;}"
        ".sym-accent{stroke:var(--svg-sym-accent,#2563EB);stroke-width:2;fill:none;"
        "stroke-linecap:round;}"
        f".sym-mod{{font-family:{FONT_STACK};font-size:12px;font-weight:700;"
        "fill:var(--svg-sym-accent,#2563EB);}"
        f".var-lbl{{font-family:{FONT_STACK};font-size:11.5px;font-weight:600;"
        "fill:var(--svg-var-lbl,#1E242B);}"
        ".fn-box{fill:var(--svg-box,#FFFFFF);stroke:var(--svg-box-stroke,#525D6B);"
        "stroke-width:1.5;}"
        ".fn-hdr{fill:var(--svg-box-hdr,#E2E8F0);stroke:var(--svg-box-stroke,#525D6B);"
        "stroke-width:1;}"
        f".fn-title{{font-family:{FONT_STACK};font-size:11.5px;font-weight:700;"
        "fill:var(--svg-var-lbl,#1E242B);}"
        f".pin-lbl{{font-family:{FONT_STACK};font-size:10.5px;font-weight:500;"
        "fill:var(--svg-pin-lbl,#525D6B);}"
        f".inst-lbl{{font-family:{FONT_STACK};font-size:10.5px;font-weight:600;"
        "fill:var(--svg-inst-lbl,#525D6B);}"
        f".param-lbl{{font-family:{FONT_STACK};font-size:10.5px;font-weight:500;"
        "fill:var(--svg-var-lbl,#1E242B);}"
        "</style>"
    )


def _draw_node(
    node: ASTNode,
    metrics: _NodeMetrics,
    x: float,
    wire_y: float,
    slot_w: float,
    svg_parts: list[str],
    boxes: list[BoxRect],
    text_boxes: list[BoxRect],
    right_align_trailing: bool = False,
) -> tuple[float, float]:
    """Draw a node inside horizontal span ``[x, x + slot_w]`` centered on ``wire_y``.

    Returns ``(left_connect_x, right_connect_x)`` — exact wire endpoints attached flush.
    """
    if isinstance(node, InstructionNode):
        cx = x + slot_w / 2.0

        if node.kind == "contact":
            label = ",".join(node.operands) if node.operands else node.mnemonic
            lx = cx - CONTACT_HALF_GAP
            rx = cx + CONTACT_HALF_GAP
            top_y = wire_y - CONTACT_BAR_HEIGHT / 2.0
            bot_y = wire_y + CONTACT_BAR_HEIGHT / 2.0

            # Flush horizontal stubs inside the cell up to contact bars
            svg_parts.append(_wire(x, wire_y, lx, wire_y))
            svg_parts.append(_wire(rx, wire_y, x + slot_w, wire_y))

            # Vertical contact bars (24px tall, zero gap)
            svg_parts.append(
                f'<line class="sym" x1="{lx:.1f}" y1="{top_y:.1f}" x2="{lx:.1f}" y2="{bot_y:.1f}" '
                f'stroke="var(--svg-sym, #1E242B)" stroke-width="2"/>'
            )
            svg_parts.append(
                f'<line class="sym" x1="{rx:.1f}" y1="{top_y:.1f}" x2="{rx:.1f}" y2="{bot_y:.1f}" '
                f'stroke="var(--svg-sym, #1E242B)" stroke-width="2"/>'
            )

            upper = node.mnemonic.upper()
            if upper in ("XIO", "NC"):
                svg_parts.append(
                    f'<line class="sym-accent" x1="{lx + 2.0:.1f}" y1="{bot_y - 2.0:.1f}" '
                    f'x2="{rx - 2.0:.1f}" y2="{top_y + 2.0:.1f}" '
                    f'stroke="var(--svg-sym-accent, #2563EB)" stroke-width="2"/>'
                )
            elif upper in ("ONS", "XIP"):
                svg_parts.append(
                    f'<text class="sym-mod" x="{cx:.1f}" y="{wire_y + 4.0:.1f}" '
                    f'text-anchor="middle" fill="var(--svg-sym-accent, #2563EB)">P</text>'
                )
            elif upper == "XIN":
                svg_parts.append(
                    f'<text class="sym-mod" x="{cx:.1f}" y="{wire_y + 4.0:.1f}" '
                    f'text-anchor="middle" fill="var(--svg-sym-accent, #2563EB)">N</text>'
                )

            lbl_y = wire_y - 18.0
            svg_parts.append(
                f'<text class="var-lbl" x="{cx:.1f}" y="{lbl_y:.1f}" text-anchor="middle" '
                f'fill="var(--svg-var-lbl, #1E242B)">{_xml_text(label)}</text>'
            )

            boxes.append(
                BoxRect(
                    x=lx,
                    y=top_y,
                    width=rx - lx,
                    height=CONTACT_BAR_HEIGHT,
                    label=node.mnemonic,
                    kind="contact",
                )
            )
            tw = _text_width(label, CHAR_W_115)
            text_boxes.append(
                BoxRect(
                    x=cx - tw / 2.0,
                    y=lbl_y - 11.5,
                    width=tw,
                    height=13.0,
                    label=label,
                    kind="label",
                )
            )
            return x, x + slot_w

        if node.kind == "coil":
            label = ",".join(node.operands) if node.operands else node.mnemonic
            mod = _format_coil_modifier(node.mnemonic)
            is_res = mod == "RES"
            # Quadratic Bezier arc midpoint: for M (cx-e) (y-h) Q (cx-c) y (cx-e) (y+h),
            # the exact curve midpoint at t=0.5 is x = cx - 0.5*(e + c).
            edge_dx = 10.0 if is_res else 5.0
            ctrl_dx = 22.0 if is_res else 17.0
            mid_dx = 0.5 * (edge_dx + ctrl_dx)  # 16.0 for RES, 11.0 for standard coils
            lx = cx - mid_dx
            rx = cx + mid_dx
            top_y = wire_y - COIL_HALF_HEIGHT
            bot_y = wire_y + COIL_HALF_HEIGHT

            svg_parts.append(_wire(x, wire_y, lx, wire_y))
            svg_parts.append(_wire(rx, wire_y, x + slot_w, wire_y))

            # Curved SVG <path> arcs flush to outer midpoints (never text parentheses)
            svg_parts.append(
                f'<path class="sym" '
                f'd="M {cx - edge_dx:.1f} {top_y:.1f} Q {cx - ctrl_dx:.1f} {wire_y:.1f} '
                f'{cx - edge_dx:.1f} {bot_y:.1f}" '
                f'stroke="var(--svg-sym, #1E242B)" stroke-width="2" fill="none"/>'
            )
            svg_parts.append(
                f'<path class="sym" '
                f'd="M {cx + edge_dx:.1f} {top_y:.1f} Q {cx + ctrl_dx:.1f} {wire_y:.1f} '
                f'{cx + edge_dx:.1f} {bot_y:.1f}" '
                f'stroke="var(--svg-sym, #1E242B)" stroke-width="2" fill="none"/>'
            )

            if mod:
                mod_size = "9.5px" if is_res else "12px"
                svg_parts.append(
                    f'<text class="sym-mod" x="{cx:.1f}" y="{wire_y + 4.0:.1f}" '
                    f'text-anchor="middle" style="font-size:{mod_size}" '
                    f'fill="var(--svg-sym-accent, #2563EB)">{_xml_text(mod)}</text>'
                )

            lbl_y = wire_y - 18.0
            svg_parts.append(
                f'<text class="var-lbl" x="{cx:.1f}" y="{lbl_y:.1f}" text-anchor="middle" '
                f'fill="var(--svg-var-lbl, #1E242B)">{_xml_text(label)}</text>'
            )

            boxes.append(
                BoxRect(
                    x=lx,
                    y=top_y,
                    width=rx - lx,
                    height=COIL_HALF_HEIGHT * 2.0,
                    label=node.mnemonic,
                    kind="coil",
                )
            )
            tw = _text_width(label, CHAR_W_115)
            text_boxes.append(
                BoxRect(
                    x=cx - tw / 2.0,
                    y=lbl_y - 11.5,
                    width=tw,
                    height=13.0,
                    label=label,
                    kind="label",
                )
            )
            return x, x + slot_w

        # Function / Function Block box (sharp rx="0", shaded header band, EN/ENO aligned to wire_y)
        box_w = metrics.box_w
        box_h = metrics.box_h
        box_x = cx - box_w / 2.0
        en_offset_from_top = BOX_HDR_HEIGHT + BOX_EN_ROW_HEIGHT / 2.0
        box_y = wire_y - en_offset_from_top

        svg_parts.append(_wire(x, wire_y, box_x, wire_y))
        svg_parts.append(_wire(box_x + box_w, wire_y, x + slot_w, wire_y))

        if metrics.instance_label:
            inst_y = box_y - 5.0
            svg_parts.append(
                f'<text class="inst-lbl" x="{cx:.1f}" y="{inst_y:.1f}" text-anchor="middle" '
                f'fill="var(--svg-inst-lbl, #525D6B)">{_xml_text(metrics.instance_label)}</text>'
            )
            tw = _text_width(metrics.instance_label, CHAR_W_105)
            text_boxes.append(
                BoxRect(
                    x=cx - tw / 2.0,
                    y=inst_y - 10.5,
                    width=tw,
                    height=12.0,
                    label=metrics.instance_label,
                    kind="instance",
                )
            )

        # Outer box (sharp corners rx="0")
        svg_parts.append(
            f'<rect class="fn-box" x="{box_x:.1f}" y="{box_y:.1f}" '
            f'width="{box_w:.1f}" height="{box_h:.1f}" rx="0" '
            f'fill="var(--svg-box, #FFFFFF)" stroke="var(--svg-box-stroke, #525D6B)" '
            f'stroke-width="1.5"/>'
        )
        # Shaded header band
        svg_parts.append(
            f'<rect class="fn-hdr" x="{box_x:.1f}" y="{box_y:.1f}" '
            f'width="{box_w:.1f}" height="{BOX_HDR_HEIGHT:.1f}" rx="0" '
            f'fill="var(--svg-box-hdr, #E2E8F0)" stroke="var(--svg-box-stroke, #525D6B)" '
            f'stroke-width="1"/>'
        )
        # Bold mnemonic title centered in header band
        title_y = box_y + 15.0
        svg_parts.append(
            f'<text class="fn-title" x="{cx:.1f}" y="{title_y:.1f}" text-anchor="middle" '
            f'fill="var(--svg-var-lbl, #1E242B)">{_xml_text(node.mnemonic.upper())}</text>'
        )

        # Uppercase EN / ENO pin row aligned to wire_y
        pin_text_y = wire_y + 3.5
        svg_parts.append(
            f'<text class="pin-lbl" x="{box_x + 6.0:.1f}" y="{pin_text_y:.1f}" '
            f'text-anchor="start" fill="var(--svg-pin-lbl, #525D6B)">EN</text>'
        )
        svg_parts.append(
            f'<text class="pin-lbl" x="{box_x + box_w - 6.0:.1f}" y="{pin_text_y:.1f}" '
            f'text-anchor="end" fill="var(--svg-pin-lbl, #525D6B)">ENO</text>'
        )

        # Parameter rows
        param_y = box_y + BOX_HDR_HEIGHT + BOX_EN_ROW_HEIGHT + 12.0
        for param in metrics.param_lines:
            svg_parts.append(
                f'<text class="param-lbl" x="{cx:.1f}" y="{param_y:.1f}" text-anchor="middle" '
                f'fill="var(--svg-var-lbl, #1E242B)">{_xml_text(param)}</text>'
            )
            param_y += BOX_PARAM_ROW_HEIGHT

        boxes.append(
            BoxRect(
                x=box_x,
                y=box_y,
                width=box_w,
                height=box_h,
                label=node.mnemonic.upper(),
                kind="box",
            )
        )
        return x, x + slot_w

    if isinstance(node, SeriesNode):
        if not node.elements:
            svg_parts.append(_wire(x, wire_y, x + slot_w, wire_y))
            return x, x + slot_w

        n_el = len(node.elements)
        child_metrics = metrics.children
        total_natural = metrics.width

        # Right-align trailing coil (or trailing coil branch) on top-level rung.
        if right_align_trailing and n_el >= 1 and _is_coil_or_coil_branch(node.elements[-1]):
            last_el = node.elements[-1]
            last_m = child_metrics[-1]
            lead_els = node.elements[:-1]
            lead_ms = child_metrics[:-1]

            cur_x = x
            prev_rx: float | None = None
            for el, cm in zip(lead_els, lead_ms, strict=True):
                lx, rx = _draw_node(el, cm, cur_x, wire_y, cm.width, svg_parts, boxes, text_boxes)
                if prev_rx is not None and lx > prev_rx:
                    svg_parts.append(_wire(prev_rx, wire_y, lx, wire_y))
                prev_rx = rx
                cur_x += cm.width + SERIES_GAP

            coil_x = x + slot_w - last_m.width
            if prev_rx is not None and coil_x > prev_rx:
                svg_parts.append(_wire(prev_rx, wire_y, coil_x, wire_y))
            elif prev_rx is None and coil_x > x:
                svg_parts.append(_wire(x, wire_y, coil_x, wire_y))

            _draw_node(last_el, last_m, coil_x, wire_y, last_m.width, svg_parts, boxes, text_boxes)
            return x, x + slot_w

        # Normal left-to-right placement inside slot_w
        cur_x = x
        prev_rx = None
        for idx, (el, cm) in enumerate(zip(node.elements, child_metrics, strict=True)):
            lx, rx = _draw_node(el, cm, cur_x, wire_y, cm.width, svg_parts, boxes, text_boxes)
            if prev_rx is not None and lx > prev_rx:
                svg_parts.append(_wire(prev_rx, wire_y, lx, wire_y))
            prev_rx = rx
            cur_x += cm.width + (SERIES_GAP if idx < n_el - 1 else 0.0)

        # Extend trailing horizontal wire if slot_w exceeds natural width
        end_x = x + slot_w
        if prev_rx is not None and end_x > prev_rx and slot_w > total_natural:
            svg_parts.append(_wire(prev_rx, wire_y, end_x, wire_y))
        return x, end_x

    if isinstance(node, BranchNode):
        if not node.branches:
            svg_parts.append(_wire(x, wire_y, x + slot_w, wire_y))
            return x, x + slot_w

        br_metrics = metrics.children
        inner_w = max(m.width for m in br_metrics)
        rail_l = x + BRANCH_PAD
        rail_r = x + slot_w - BRANCH_PAD

        # Lead-in and lead-out horizontal stubs on parent wire_y
        svg_parts.append(_wire(x, wire_y, rail_l, wire_y))
        svg_parts.append(_wire(rail_r, wire_y, x + slot_w, wire_y))

        # Compute each branch's wire_y so branch[0] sits on parent wire_y.
        branch_ys: list[float] = [wire_y]
        cur_bottom = wire_y + br_metrics[0].below
        for bm in br_metrics[1:]:
            by = cur_bottom + BRANCH_GAP + bm.above
            branch_ys.append(by)
            cur_bottom = by + bm.below

        # Vertical branch split & merge rails
        top_by = branch_ys[0]
        bot_by = branch_ys[-1]
        if bot_by > top_by:
            svg_parts.append(_wire(rail_l, top_by, rail_l, bot_by))
            svg_parts.append(_wire(rail_r, top_by, rail_r, bot_by))

        # Draw each parallel branch centered within [rail_l, rail_r]
        avail_w = rail_r - rail_l
        for br, bm, by in zip(node.branches, br_metrics, branch_ys, strict=True):
            # If this branch is wider than natural, pad cleanly with wires on both ends
            if avail_w > inner_w and _is_coil_or_coil_branch(br):
                _draw_node(
                    br,
                    bm,
                    rail_l,
                    by,
                    avail_w,
                    svg_parts,
                    boxes,
                    text_boxes,
                    right_align_trailing=True,
                )
            else:
                _draw_node(br, bm, rail_l, by, avail_w, svg_parts, boxes, text_boxes)

        return x, x + slot_w

    svg_parts.append(_wire(x, wire_y, x + slot_w, wire_y))
    return x, x + slot_w


def _truncate_header_title(title: str, avail_w: float) -> str:
    max_chars = max(8, int(avail_w / 7.8))
    if len(title) <= max_chars:
        return title
    return title[: max_chars - 1].rstrip() + "…"


def layout_rung(
    rung: RungAST | str,
    rung_number: int = 0,
    comment: str = "",
) -> LadderLayout:
    """Compute layout geometry and render a rung as an ISA-101/IEC 61131-3 SVG."""
    ast = parse_neutral_ladder(rung) if isinstance(rung, str) else rung
    metrics = _measure_node(ast.root)

    left_rail_x = RAIL_MARGIN
    content_pad_x = 18.0
    natural_w = left_rail_x + content_pad_x + metrics.width + content_pad_x + RAIL_MARGIN
    width = float(max(MIN_LAD_WIDTH, round(natural_w)))
    right_rail_x = width - RAIL_MARGIN

    wire_y = HEADER_HEIGHT + BODY_TOP_PAD + metrics.above
    height = float(round(wire_y + metrics.below + BODY_BOTTOM_PAD))

    svg_parts: list[str] = []
    boxes: list[BoxRect] = []
    text_boxes: list[BoxRect] = []

    svg_class = "logic-svg lad-svg wide-svg" if width > 1600 else "logic-svg lad-svg"
    w_int = round(width)
    h_int = round(height)
    svg_parts.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'width="{w_int}" height="{h_int}" '
        f'viewBox="0 0 {w_int} {h_int}" '
        f'class="{svg_class}" role="img" aria-label="Rung {rung_number}">'
    )
    svg_parts.append(_render_styles())

    # Self-contained 44px schematic header banner (<g class="svg-hdr">)
    pill_w = 40.0
    pill_h = 20.0
    pill_x = width - 20.0 - pill_w
    pill_y = (HEADER_HEIGHT - pill_h) / 2.0
    raw_title = f"Rung {rung_number} — {comment.strip()}" if comment.strip() else f"Rung {rung_number}"
    header_title = _truncate_header_title(raw_title, pill_x - 36.0)

    svg_parts.append('<g class="svg-hdr">')
    svg_parts.append(
        f'<rect class="svg-hdr-bg" x="0" y="0" width="{w_int}" height="{int(HEADER_HEIGHT)}" '
        f'fill="var(--svg-hdr-bg, #E8EDF3)"/>'
    )
    svg_parts.append(
        f'<line class="svg-hdr-line" x1="0" y1="{int(HEADER_HEIGHT)}" '
        f'x2="{w_int}" y2="{int(HEADER_HEIGHT)}" '
        f'stroke="var(--svg-hdr-border, #CBD5E1)" stroke-width="1"/>'
    )
    svg_parts.append(
        f'<text class="rung-title" x="20" y="27" fill="var(--svg-var-lbl, #1E242B)">'
        f"{_xml_text(header_title)}</text>"
    )
    svg_parts.append(
        f'<rect x="{pill_x:.1f}" y="{pill_y:.1f}" width="{pill_w:.1f}" height="{pill_h:.1f}" '
        f'rx="3" fill="#2563EB"/>'
    )
    svg_parts.append(
        f'<text class="lad-pill-txt" x="{pill_x + pill_w / 2.0:.1f}" y="{pill_y + 14.0:.1f}" '
        f'text-anchor="middle" fill="#FFFFFF">LAD</text>'
    )
    svg_parts.append("</g>")

    # Diagram canvas background
    svg_parts.append(
        f'<rect class="canvas-bg" x="0" y="{int(HEADER_HEIGHT)}" '
        f'width="{w_int}" height="{h_int - int(HEADER_HEIGHT)}" '
        f'fill="var(--svg-bg, #FFFFFF)"/>'
    )

    # Left & Right power rails
    rail_top = HEADER_HEIGHT + 10.0
    rail_bot = height - 10.0
    svg_parts.append(
        f'<line class="rail" x1="{left_rail_x:.1f}" y1="{rail_top:.1f}" '
        f'x2="{left_rail_x:.1f}" y2="{rail_bot:.1f}" '
        f'stroke="var(--svg-rail, #1E242B)" stroke-width="2.5"/>'
    )
    svg_parts.append(
        f'<line class="rail" x1="{right_rail_x:.1f}" y1="{rail_top:.1f}" '
        f'x2="{right_rail_x:.1f}" y2="{rail_bot:.1f}" '
        f'stroke="var(--svg-rail, #1E242B)" stroke-width="2.5"/>'
    )

    # Draw rung content between rails
    inner_left = left_rail_x + content_pad_x
    inner_right = right_rail_x - content_pad_x
    svg_parts.append(_wire(left_rail_x, wire_y, inner_left, wire_y))
    svg_parts.append(_wire(inner_right, wire_y, right_rail_x, wire_y))

    _draw_node(
        ast.root,
        metrics,
        inner_left,
        wire_y,
        inner_right - inner_left,
        svg_parts,
        boxes,
        text_boxes,
        right_align_trailing=True,
    )

    svg_parts.append("</svg>")

    return LadderLayout(
        width=width,
        height=height,
        boxes=boxes,
        text_boxes=text_boxes,
        svg="\n".join(svg_parts),
    )


def render_rung_svg(
    rung: RungAST | str,
    rung_number: int = 0,
    comment: str = "",
) -> str:
    """Render a neutral ladder rung AST or string as an ISA-101/IEC 61131-3 SVG string."""
    return layout_rung(rung, rung_number=rung_number, comment=comment).svg


def _rects_overlap(a: BoxRect, b: BoxRect, tol: float = 0.5) -> bool:
    return (
        a.x < b.x + b.width - tol
        and a.x + a.width > b.x + tol
        and a.y < b.y + b.height - tol
        and a.y + a.height > b.y + tol
    )


def check_layout_geometry(layout: LadderLayout) -> list[str]:
    """Check a :class:`LadderLayout` for overlapping boxes, text collisions, or bounds overflows."""
    violations: list[str] = []

    for i, a in enumerate(layout.boxes):
        if a.x < 0 or a.y < HEADER_HEIGHT or a.x + a.width > layout.width or a.y + a.height > layout.height:
            violations.append(
                f"Box out of bounds: {a.kind} {a.label!r} at ({a.x:.1f},{a.y:.1f},"
                f"{a.width:.1f}x{a.height:.1f}) in {layout.width:.0f}x{layout.height:.0f}"
            )
        for b in layout.boxes[i + 1 :]:
            if _rects_overlap(a, b):
                violations.append(
                    f"Overlapping boxes: {a.kind} {a.label!r} and {b.kind} {b.label!r}"
                )

    for i, a in enumerate(layout.text_boxes):
        if a.x < 0 or a.y < HEADER_HEIGHT or a.x + a.width > layout.width or a.y + a.height > layout.height:
            violations.append(
                f"Text box out of bounds: {a.label!r} at ({a.x:.1f},{a.y:.1f},"
                f"{a.width:.1f}x{a.height:.1f}) in {layout.width:.0f}x{layout.height:.0f}"
            )
        for b in layout.text_boxes[i + 1 :]:
            if _rects_overlap(a, b):
                violations.append(f"Overlapping text boxes: {a.label!r} and {b.label!r}")

    return violations


def assert_no_overlaps(layout: LadderLayout) -> None:
    """Raise :class:`AssertionError` if ``layout`` has any overlapping boxes or bounds overflows."""
    violations = check_layout_geometry(layout)
    if violations:
        raise AssertionError("Ladder layout violations:\n- " + "\n- ".join(violations))
