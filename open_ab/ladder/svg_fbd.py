"""ISA-101.01 & IEC 61131-3 compliant SVG renderer for Function Block Diagrams (FBD).

Renders :class:`open_ab.ir.model.RoutineInfo` (``language == "FBD"``) from ``.L5X``,
``.L5K``, and ``.ACD`` parsers using:
- Canonical ``--svg-*`` CSS custom properties with Light hex fallbacks.
- 44px ``<g class="svg-hdr">`` banner with solid ``#2563EB`` ``FBD`` pill.
- Sharp ``rx="0"`` neutral-slate function blocks with shaded header bands and pin rows.
- ``IREF`` / ``OREF`` / ``ICON`` / ``OCON`` operand boxes.
- Orthogonal Manhattan wire routing with exact pin endpoint alignment.
- ``class="logic-svg fbd-svg"``, explicit numeric ``width``/``height``/``viewBox``.
- Pure Python stdlib only, guaranteed valid XML via ``xml.etree.ElementTree.fromstring``.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any
from xml.sax.saxutils import escape as xml_escape

from open_ab.ir.model import RoutineInfo

_XML_ILLEGAL_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _xml_text(value: str) -> str:
    """Strip XML 1.0 illegal control characters and escape markup."""
    return xml_escape(_XML_ILLEGAL_CTRL_RE.sub("", value))

MIN_FBD_WIDTH = 720
HEADER_HEIGHT = 44.0
CANVAS_PAD_X = 28.0
CANVAS_PAD_TOP = 24.0
CANVAS_PAD_BOTTOM = 24.0
COL_GAP = 76.0
ROW_GAP = 24.0
BOX_HDR_HEIGHT = 22.0
PIN_ROW_HEIGHT = 18.0
REF_HEIGHT = 28.0
MIN_BLOCK_WIDTH = 128.0
MIN_REF_WIDTH = 88.0
BOX_PAD_X = 12.0

FONT_STACK = 'ui-monospace, "Cascadia Code", "JetBrains Mono", Consolas, monospace'
CHAR_W_115 = 7.4
CHAR_W_105 = 6.8


@dataclass(frozen=True)
class FbdBoxRect:
    x: float
    y: float
    width: float
    height: float
    label: str
    kind: str


@dataclass
class FbdLayout:
    width: float
    height: float
    boxes: list[FbdBoxRect]
    text_boxes: list[FbdBoxRect]
    svg: str


@dataclass
class _FbdNode:
    node_id: str
    kind: str  # "iref" | "oref" | "block"
    label: str  # block type or operand
    instance: str = ""
    raw_x: float = 0.0
    raw_y: float = 0.0
    in_pins: list[str] = field(default_factory=list)
    out_pins: list[str] = field(default_factory=list)
    width: float = 0.0
    height: float = 0.0
    x: float = 0.0
    y: float = 0.0
    col: int = 0


@dataclass
class _FbdWire:
    from_id: str
    from_param: str
    to_id: str
    to_param: str


def _text_width(text: str, char_w: float = CHAR_W_115) -> float:
    return max(0.0, len(text) * char_w)


def _attr(elem: dict[str, Any], *keys: str, default: str = "") -> str:
    lower_map = {str(k).lower(): v for k, v in elem.items()}
    for key in keys:
        val = lower_map.get(key.lower())
        if val is not None and str(val).strip() != "":
            return str(val).strip()
    return default


def _attr_float(elem: dict[str, Any], *keys: str) -> float:
    raw = _attr(elem, *keys, default="0")
    try:
        return float(raw)
    except ValueError:
        return 0.0


def _classify_kind(raw_kind: str) -> str:
    upper = raw_kind.upper()
    if upper in ("IREF", "ICON"):
        return "iref"
    if upper in ("OREF", "OCON"):
        return "oref"
    if upper in ("WIRE",):
        return "wire"
    if upper in ("SHEET",):
        return "sheet"
    if (
        upper in ("BLOCK", "ADDONINSTRUCTION", "FUNCTION", "JSR", "SHEET_BLOCK", "REGION_NT")
        or upper.endswith("_BLOCK")
    ):
        return "block"
    return "block"


def _normalize_block_type(raw_kind: str, elem: dict[str, Any]) -> str:
    explicit = _attr(elem, "type", "name")
    if explicit:
        return explicit
    upper = raw_kind.upper()
    if upper.endswith("_BLOCK") and len(upper) > 6:
        return upper[:-6]
    if upper == "REGION_NT":
        return "REGION"
    return upper or "BLOCK"


def _parse_elements(
    fbd_elements: list[dict[str, Any]],
) -> tuple[dict[str, _FbdNode], list[_FbdWire]]:
    nodes: dict[str, _FbdNode] = {}
    wires: list[_FbdWire] = []
    auto_idx = 0

    for elem in fbd_elements:
        if not isinstance(elem, dict):
            continue
        raw_kind = _attr(elem, "kind", default="BLOCK")
        category = _classify_kind(raw_kind)

        if category == "sheet":
            continue

        if category == "wire":
            from_id = _attr(elem, "from_id", "fromid")
            to_id = _attr(elem, "to_id", "toid")
            if from_id and to_id:
                wires.append(
                    _FbdWire(
                        from_id=from_id,
                        from_param=_attr(elem, "from_param", "fromparam"),
                        to_id=to_id,
                        to_param=_attr(elem, "to_param", "toparam"),
                    )
                )
            continue

        auto_idx += 1
        nid = _attr(elem, "id", default=f"auto_{auto_idx}")
        if nid in nodes:
            nid = f"{nid}_{auto_idx}"

        rx = _attr_float(elem, "x")
        ry = _attr_float(elem, "y")

        if category in ("iref", "oref"):
            label = _attr(elem, "operand", "name", "text", default=f"Ref{auto_idx}")
            nodes[nid] = _FbdNode(
                node_id=nid,
                kind=category,
                label=label,
                raw_x=rx,
                raw_y=ry,
            )
        else:
            btype = _normalize_block_type(raw_kind, elem)
            instance = _attr(elem, "operand", "text")
            if instance == btype:
                instance = ""
            nodes[nid] = _FbdNode(
                node_id=nid,
                kind="block",
                label=btype,
                instance=instance,
                raw_x=rx,
                raw_y=ry,
            )

    # Attach wire pins to source/target block nodes
    for w in wires:
        src = nodes.get(w.from_id)
        dst = nodes.get(w.to_id)
        if src is not None and src.kind == "block":
            pin = w.from_param or "ENO"
            if pin not in src.out_pins:
                src.out_pins.append(pin)
        if dst is not None and dst.kind == "block":
            pin = w.to_param or "EN"
            if pin not in dst.in_pins:
                dst.in_pins.append(pin)

    # Ensure every block has at least EN/ENO pins if unwired
    for node in nodes.values():
        if node.kind == "block":
            if not node.in_pins and not node.out_pins:
                node.in_pins = ["EN"]
                node.out_pins = ["ENO"]
            elif not node.in_pins:
                node.in_pins = ["EN"]
            elif not node.out_pins:
                node.out_pins = ["ENO"]

    return nodes, wires


def _measure_nodes(nodes: dict[str, _FbdNode]) -> None:
    for node in nodes.values():
        if node.kind in ("iref", "oref"):
            node.width = max(MIN_REF_WIDTH, _text_width(node.label, CHAR_W_115) + BOX_PAD_X * 2)
            node.height = REF_HEIGHT
        else:
            title_w = _text_width(node.label, CHAR_W_115)
            max_in_w = max((_text_width(p, CHAR_W_105) for p in node.in_pins), default=0.0)
            max_out_w = max((_text_width(p, CHAR_W_105) for p in node.out_pins), default=0.0)
            pin_row_w = max_in_w + max_out_w + (26.0 if (max_in_w and max_out_w) else 10.0)
            inst_w = _text_width(node.instance, CHAR_W_105)
            node.width = max(MIN_BLOCK_WIDTH, max(title_w, pin_row_w, inst_w) + BOX_PAD_X * 2)
            n_rows = max(len(node.in_pins), len(node.out_pins), 1)
            node.height = BOX_HDR_HEIGHT + n_rows * PIN_ROW_HEIGHT + 8.0


def _assign_columns(nodes: dict[str, _FbdNode], wires: list[_FbdWire]) -> None:
    """Assign left-to-right dataflow columns via cycle-safe longest-path depth."""
    outgoing: dict[str, list[str]] = defaultdict(list)
    incoming_count: dict[str, int] = {nid: 0 for nid in nodes}
    for w in wires:
        if w.from_id in nodes and w.to_id in nodes and w.from_id != w.to_id:
            outgoing[w.from_id].append(w.to_id)
            incoming_count[w.to_id] += 1

    # Initial column hints
    for node in nodes.values():
        node.col = 0 if node.kind == "iref" else 1

    # Relax edges (at most |V| passes to stay cycle-safe)
    max_passes = max(1, len(nodes))
    for _ in range(max_passes):
        changed = False
        for src_id, targets in outgoing.items():
            src = nodes[src_id]
            for dst_id in targets:
                dst = nodes[dst_id]
                if dst.kind == "iref":
                    continue
                target_col = src.col + 1
                if target_col > dst.col:
                    dst.col = target_col
                    changed = True
        if not changed:
            break

    block_cols = [n.col for n in nodes.values() if n.kind == "block"]
    max_block_col = max(block_cols) if block_cols else 0
    oref_col = max(1, max_block_col + 1)
    for node in nodes.values():
        if node.kind == "oref":
            node.col = max(node.col, oref_col)


def _pin_y(node: _FbdNode, side: str, pin_name: str) -> float:
    if node.kind in ("iref", "oref"):
        return node.y + node.height / 2.0
    pins = node.in_pins if side == "in" else node.out_pins
    if not pins:
        return node.y + BOX_HDR_HEIGHT + PIN_ROW_HEIGHT / 2.0
    idx = pins.index(pin_name) if pin_name in pins else 0
    return node.y + BOX_HDR_HEIGHT + 4.0 + (idx + 0.5) * PIN_ROW_HEIGHT


def _render_styles() -> str:
    return (
        "<style>"
        ".svg-hdr-bg{fill:var(--svg-hdr-bg,#E8EDF3);}"
        ".svg-hdr-line{stroke:var(--svg-hdr-border,#CBD5E1);stroke-width:1;}"
        f".rung-title{{font-family:{FONT_STACK};font-size:12px;font-weight:700;"
        "fill:var(--svg-var-lbl,#1E242B);}"
        f".fbd-pill-txt{{font-family:{FONT_STACK};font-size:11px;font-weight:700;fill:#FFFFFF;}}"
        ".canvas-bg{fill:var(--svg-bg,#FFFFFF);}"
        ".wire{stroke:var(--svg-wire,#525D6B);stroke-width:1.6;fill:none;}"
        ".wire-dot{fill:var(--svg-wire,#525D6B);}"
        ".fn-box{fill:var(--svg-box,#FFFFFF);stroke:var(--svg-box-stroke,#525D6B);"
        "stroke-width:1.5;}"
        ".fn-hdr{fill:var(--svg-box-hdr,#E2E8F0);stroke:var(--svg-box-stroke,#525D6B);"
        "stroke-width:1;}"
        ".ref-box{fill:var(--svg-box-hdr,#E2E8F0);stroke:var(--svg-box-stroke,#525D6B);"
        "stroke-width:1.5;}"
        f".fn-title{{font-family:{FONT_STACK};font-size:11.5px;font-weight:700;"
        "fill:var(--svg-var-lbl,#1E242B);}"
        f".var-lbl{{font-family:{FONT_STACK};font-size:11.5px;font-weight:600;"
        "fill:var(--svg-var-lbl,#1E242B);}"
        f".pin-lbl{{font-family:{FONT_STACK};font-size:10.5px;font-weight:500;"
        "fill:var(--svg-pin-lbl,#525D6B);}"
        f".inst-lbl{{font-family:{FONT_STACK};font-size:10.5px;font-weight:600;"
        "fill:var(--svg-inst-lbl,#525D6B);}"
        f".empty-lbl{{font-family:{FONT_STACK};font-size:12px;font-weight:500;"
        "fill:var(--svg-pin-lbl,#525D6B);}"
        "</style>"
    )


def _truncate_header_title(title: str, avail_w: float) -> str:
    max_chars = max(8, int(avail_w / 7.4))
    if len(title) <= max_chars:
        return title
    return title[: max_chars - 1].rstrip() + "…"


def layout_fbd(routine: RoutineInfo) -> FbdLayout:
    """Compute non-overlapping layout and render an FBD :class:`RoutineInfo` as SVG."""
    nodes, wires = _parse_elements(routine.fbd_elements)
    _measure_nodes(nodes)

    boxes: list[FbdBoxRect] = []
    text_boxes: list[FbdBoxRect] = []
    svg_body: list[str] = []

    if not nodes:
        width = float(MIN_FBD_WIDTH)
        height = float(HEADER_HEIGHT + 96.0)
        svg_body.append(
            f'<text class="empty-lbl" x="{width / 2.0:.1f}" '
            f'y="{HEADER_HEIGHT + 52.0:.1f}" text-anchor="middle" '
            f'fill="var(--svg-pin-lbl, #525D6B)">No FBD elements</text>'
        )
    else:
        _assign_columns(nodes, wires)
        col_groups: dict[int, list[_FbdNode]] = defaultdict(list)
        for node in nodes.values():
            col_groups[node.col].append(node)

        sorted_cols = sorted(col_groups)
        col_widths: dict[int, float] = {}
        cur_x = CANVAS_PAD_X
        max_bottom = HEADER_HEIGHT + CANVAS_PAD_TOP

        for col_idx in sorted_cols:
            group = sorted(col_groups[col_idx], key=lambda n: (n.raw_y, n.raw_x, n.node_id))
            col_w = max(n.width for n in group)
            col_widths[col_idx] = col_w

            cur_y = HEADER_HEIGHT + CANVAS_PAD_TOP
            for node in group:
                if node.kind == "block" and node.instance:
                    cur_y += 16.0  # room for instance label above box
                node.x = cur_x + (col_w - node.width) / 2.0
                node.y = cur_y
                cur_y += node.height + ROW_GAP
            max_bottom = max(max_bottom, cur_y - ROW_GAP)
            cur_x += col_w + COL_GAP

        natural_w = cur_x - COL_GAP + CANVAS_PAD_X
        width = float(max(MIN_FBD_WIDTH, round(natural_w)))
        height = float(round(max_bottom + CANVAS_PAD_BOTTOM))

        # 1. Orthogonal Manhattan wires with shared-trunk fan-out (drawn behind boxes)
        # Group outgoing wires by source port (from_id, from_param) so fan-outs share
        # a single vertical trunk with ISA-101 junction dots instead of crossing.
        fwd_by_port: dict[tuple[str, str], list[tuple[float, float, float, float, int, int]]] = defaultdict(list)
        fb_wires: list[tuple[_FbdNode, _FbdNode, float, float, float, float]] = []
        for w in wires:
            src = nodes.get(w.from_id)
            dst = nodes.get(w.to_id)
            if src is None or dst is None:
                continue
            from_pin = w.from_param or "ENO"
            to_pin = w.to_param or "EN"
            sx = src.x + src.width
            sy = _pin_y(src, "out", from_pin)
            dx = dst.x
            dy = _pin_y(dst, "in", to_pin)
            if dx > sx + 8.0:
                fwd_by_port[(w.from_id, from_pin)].append((sx, sy, dx, dy, src.col, dst.col))
            else:
                fb_wires.append((src, dst, sx, sy, dx, dy))

        # Assign one distinct trunk_x lane per forward source port inside each column gap.
        ports_by_gap: dict[tuple[int, int], list[tuple[str, str]]] = defaultdict(list)
        for port_key, segs in fwd_by_port.items():
            # Group by the source col and earliest destination col for clean lane spacing.
            src_col = segs[0][4]
            dst_col = min(s[5] for s in segs)
            ports_by_gap[(src_col, dst_col)].append(port_key)

        trunk_x_map: dict[tuple[str, str], float] = {}
        for port_keys in ports_by_gap.values():
            port_keys_sorted = sorted(port_keys, key=lambda pk: (fwd_by_port[pk][0][1], pk))
            k = len(port_keys_sorted)
            gap_l = max(fwd_by_port[pk][0][0] for pk in port_keys_sorted) + 12.0
            gap_r = min(min(s[2] for s in fwd_by_port[pk]) for pk in port_keys_sorted) - 12.0
            if gap_r >= gap_l:
                center = (gap_l + gap_r) / 2.0
                if k == 1:
                    trunk_x_map[port_keys_sorted[0]] = center
                else:
                    step = min(14.0, (gap_r - gap_l) / (k - 1))
                    start_x = center - step * (k - 1) / 2.0
                    for idx, pk in enumerate(port_keys_sorted):
                        trunk_x_map[pk] = start_x + idx * step
            else:
                for idx, pk in enumerate(port_keys_sorted):
                    segs = fwd_by_port[pk]
                    sx0 = segs[0][0]
                    min_dx = min(s[2] for s in segs)
                    frac = (idx + 1) / (k + 1)
                    trunk_x_map[pk] = max(sx0 + 8.0, min(min_dx - 8.0, sx0 + (min_dx - sx0) * frac))

        for port_key, segs in fwd_by_port.items():
            sx = segs[0][0]
            sy = segs[0][1]
            mx = trunk_x_map[port_key]

            if len(segs) == 1:
                _, _, dx, dy, _, _ = segs[0]
                d_attr = f"M {sx:.1f} {sy:.1f} L {mx:.1f} {sy:.1f} L {mx:.1f} {dy:.1f} L {dx:.1f} {dy:.1f}"
                svg_body.append(
                    f'<path class="wire" d="{d_attr}" fill="none" '
                    f'stroke="var(--svg-wire, #525D6B)" stroke-width="1.6"/>'
                )
                continue

            # Fan-out (2+ targets): single stem + single shared vertical trunk + horizontal stubs
            all_ys = [sy] + [s[3] for s in segs]
            y_min = min(all_ys)
            y_max = max(all_ys)

            svg_body.append(
                f'<path class="wire" d="M {sx:.1f} {sy:.1f} L {mx:.1f} {sy:.1f}" fill="none" '
                f'stroke="var(--svg-wire, #525D6B)" stroke-width="1.6"/>'
            )
            if y_max > y_min:
                svg_body.append(
                    f'<path class="wire" d="M {mx:.1f} {y_min:.1f} L {mx:.1f} {y_max:.1f}" '
                    f'fill="none" stroke="var(--svg-wire, #525D6B)" stroke-width="1.6"/>'
                )
            for _, _, dx, dy, _, _ in segs:
                svg_body.append(
                    f'<path class="wire" d="M {mx:.1f} {dy:.1f} L {dx:.1f} {dy:.1f}" '
                    f'fill="none" stroke="var(--svg-wire, #525D6B)" stroke-width="1.6"/>'
                )

            # ISA-101 junction dots at intermediate tees/crosses along the shared trunk
            if y_max > y_min:
                sy_r = round(sy, 1)
                target_ys_r = {round(s[3], 1) for s in segs}
                y_min_r = round(y_min, 1)
                y_max_r = round(y_max, 1)
                unique_ys = sorted({round(y, 1) for y in all_ys})
                for jy in unique_ys:
                    is_interior = y_min_r < jy < y_max_r
                    is_shared_endpoint = jy == sy_r and jy in target_ys_r
                    if is_interior or is_shared_endpoint:
                        svg_body.append(
                            f'<circle class="wire-dot" cx="{mx:.1f}" cy="{jy:.1f}" r="3" '
                            f'fill="var(--svg-wire, #525D6B)"/>'
                        )

        # Feedback / same-column wires routed safely beneath the lower node
        for lane, (src, dst, sx, sy, dx, dy) in enumerate(fb_wires):
            mid_y = max(src.y + src.height, dst.y + dst.height) + 12.0 + (lane % 3) * 6.0
            d_attr = (
                f"M {sx:.1f} {sy:.1f} L {sx + 14.0:.1f} {sy:.1f} "
                f"L {sx + 14.0:.1f} {mid_y:.1f} L {dx - 14.0:.1f} {mid_y:.1f} "
                f"L {dx - 14.0:.1f} {dy:.1f} L {dx:.1f} {dy:.1f}"
            )
            svg_body.append(
                f'<path class="wire" d="{d_attr}" fill="none" '
                f'stroke="var(--svg-wire, #525D6B)" stroke-width="1.6"/>'
            )

        # 2. Nodes (IREF / OREF pills and sharp rx="0" function blocks)
        for node in sorted(nodes.values(), key=lambda n: (n.col, n.y, n.node_id)):
            cx = node.x + node.width / 2.0
            if node.kind in ("iref", "oref"):
                svg_body.append(
                    f'<rect class="ref-box" x="{node.x:.1f}" y="{node.y:.1f}" '
                    f'width="{node.width:.1f}" height="{node.height:.1f}" rx="0" '
                    f'fill="var(--svg-box-hdr, #E2E8F0)" stroke="var(--svg-box-stroke, #525D6B)" '
                    f'stroke-width="1.5"/>'
                )
                txt_y = node.y + node.height / 2.0 + 4.0
                svg_body.append(
                    f'<text class="var-lbl" x="{cx:.1f}" y="{txt_y:.1f}" text-anchor="middle" '
                    f'fill="var(--svg-var-lbl, #1E242B)">{_xml_text(node.label)}</text>'
                )
                boxes.append(
                    FbdBoxRect(
                        x=node.x,
                        y=node.y,
                        width=node.width,
                        height=node.height,
                        label=node.label,
                        kind=node.kind,
                    )
                )
                tw = _text_width(node.label, CHAR_W_115)
                text_boxes.append(
                    FbdBoxRect(
                        x=cx - tw / 2.0,
                        y=txt_y - 11.5,
                        width=tw,
                        height=13.0,
                        label=node.label,
                        kind="label",
                    )
                )
            else:
                if node.instance:
                    inst_y = node.y - 5.0
                    svg_body.append(
                        f'<text class="inst-lbl" x="{cx:.1f}" y="{inst_y:.1f}" text-anchor="middle" '
                        f'fill="var(--svg-inst-lbl, #525D6B)">{_xml_text(node.instance)}</text>'
                    )
                    tw = _text_width(node.instance, CHAR_W_105)
                    text_boxes.append(
                        FbdBoxRect(
                            x=cx - tw / 2.0,
                            y=inst_y - 10.5,
                            width=tw,
                            height=12.0,
                            label=node.instance,
                            kind="instance",
                        )
                    )

                svg_body.append(
                    f'<rect class="fn-box" x="{node.x:.1f}" y="{node.y:.1f}" '
                    f'width="{node.width:.1f}" height="{node.height:.1f}" rx="0" '
                    f'fill="var(--svg-box, #FFFFFF)" stroke="var(--svg-box-stroke, #525D6B)" '
                    f'stroke-width="1.5"/>'
                )
                svg_body.append(
                    f'<rect class="fn-hdr" x="{node.x:.1f}" y="{node.y:.1f}" '
                    f'width="{node.width:.1f}" height="{BOX_HDR_HEIGHT:.1f}" rx="0" '
                    f'fill="var(--svg-box-hdr, #E2E8F0)" stroke="var(--svg-box-stroke, #525D6B)" '
                    f'stroke-width="1"/>'
                )
                svg_body.append(
                    f'<text class="fn-title" x="{cx:.1f}" y="{node.y + 15.0:.1f}" '
                    f'text-anchor="middle" fill="var(--svg-var-lbl, #1E242B)">'
                    f"{_xml_text(node.label)}</text>"
                )

                for pin in node.in_pins:
                    py = _pin_y(node, "in", pin)
                    svg_body.append(
                        f'<text class="pin-lbl" x="{node.x + 6.0:.1f}" y="{py + 3.5:.1f}" '
                        f'text-anchor="start" fill="var(--svg-pin-lbl, #525D6B)">'
                        f"{_xml_text(pin)}</text>"
                    )
                for pin in node.out_pins:
                    py = _pin_y(node, "out", pin)
                    svg_body.append(
                        f'<text class="pin-lbl" x="{node.x + node.width - 6.0:.1f}" '
                        f'y="{py + 3.5:.1f}" text-anchor="end" '
                        f'fill="var(--svg-pin-lbl, #525D6B)">{_xml_text(pin)}</text>'
                    )

                boxes.append(
                    FbdBoxRect(
                        x=node.x,
                        y=node.y,
                        width=node.width,
                        height=node.height,
                        label=node.label,
                        kind="block",
                    )
                )

    w_int = round(width)
    h_int = round(height)
    pill_w = 44.0
    pill_h = 22.0
    pill_x = width - 14.0 - pill_w
    pill_y = (HEADER_HEIGHT - pill_h) / 2.0
    raw_title = (
        f"{routine.name} — {routine.description.strip()}"
        if routine.description.strip()
        else routine.name
    )
    header_title = _truncate_header_title(raw_title, pill_x - 28.0)

    hdr_h = int(HEADER_HEIGHT)
    svg_parts: list[str] = [
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{w_int}" height="{h_int}" '
            f'viewBox="0 0 {w_int} {h_int}" class="logic-svg fbd-svg" role="img" '
            f'aria-label="{_xml_text(routine.name)}">'
        ),
        _render_styles(),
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
            f'<text class="rung-title" x="14" y="26" fill="var(--svg-var-lbl, #1E242B)">'
            f"{_xml_text(header_title)}</text>"
        ),
        (
            f'<rect x="{pill_x:.1f}" y="{pill_y:.1f}" width="{pill_w:.1f}" height="{pill_h:.1f}" '
            'rx="4" fill="#2563EB"/>'
        ),
        (
            f'<text class="fbd-pill-txt" x="{pill_x + pill_w / 2.0:.1f}" y="{pill_y + 15.0:.1f}" '
            'text-anchor="middle" fill="#FFFFFF">FBD</text>'
        ),
        "</g>",
        (
            f'<rect class="canvas-bg" x="0" y="{hdr_h}" width="{w_int}" height="{h_int - hdr_h}" '
            'fill="var(--svg-bg, #FFFFFF)"/>'
        ),
        *svg_body,
        "</svg>",
    ]

    return FbdLayout(
        width=width,
        height=height,
        boxes=boxes,
        text_boxes=text_boxes,
        svg="\n".join(svg_parts),
    )


def render_fbd_svg(routine: RoutineInfo) -> str:
    """Render an FBD :class:`RoutineInfo` as an ISA-101/IEC 61131-3 SVG string."""
    return layout_fbd(routine).svg


def _rects_overlap(a: FbdBoxRect, b: FbdBoxRect, tol: float = 0.5) -> bool:
    return (
        a.x < b.x + b.width - tol
        and a.x + a.width > b.x + tol
        and a.y < b.y + b.height - tol
        and a.y + a.height > b.y + tol
    )


def check_fbd_geometry(layout: FbdLayout) -> list[str]:
    """Check an :class:`FbdLayout` for overlapping boxes, text collisions, or bounds overflows."""
    violations: list[str] = []

    for i, a in enumerate(layout.boxes):
        if (
            a.x < 0
            or a.y < HEADER_HEIGHT
            or a.x + a.width > layout.width
            or a.y + a.height > layout.height
        ):
            violations.append(
                f"FBD box out of bounds: {a.kind} {a.label!r} at ({a.x:.1f},{a.y:.1f},"
                f"{a.width:.1f}x{a.height:.1f}) in {layout.width:.0f}x{layout.height:.0f}"
            )
        for b in layout.boxes[i + 1 :]:
            if _rects_overlap(a, b):
                violations.append(
                    f"Overlapping FBD boxes: {a.kind} {a.label!r} and {b.kind} {b.label!r}"
                )

    for i, a in enumerate(layout.text_boxes):
        if (
            a.x < 0
            or a.y < HEADER_HEIGHT
            or a.x + a.width > layout.width
            or a.y + a.height > layout.height
        ):
            violations.append(
                f"FBD text box out of bounds: {a.label!r} at ({a.x:.1f},{a.y:.1f},"
                f"{a.width:.1f}x{a.height:.1f}) in {layout.width:.0f}x{layout.height:.0f}"
            )
        for b in layout.text_boxes[i + 1 :]:
            if _rects_overlap(a, b):
                violations.append(f"Overlapping FBD text boxes: {a.label!r} and {b.label!r}")

    return violations


def assert_no_fbd_overlaps(layout: FbdLayout) -> None:
    """Raise :class:`AssertionError` if ``layout`` has overlapping boxes or bounds overflows."""
    violations = check_fbd_geometry(layout)
    if violations:
        raise AssertionError("FBD layout violations:\n- " + "\n- ".join(violations))
