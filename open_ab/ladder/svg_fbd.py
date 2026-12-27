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


def _assign_columns(nodes: dict[str, _FbdNode], wires: list[_FbdWire]) -> set[tuple[str, str]]:
    """Assign left-to-right dataflow columns using DFS back-edge cycle breaking.

    Returns the set of ``(from_id, to_id)`` edges identified as cycle back-edges
    (feedback edges). Non-back-edges form a DAG relaxed to longest-path depth.
    """
    outgoing: dict[str, list[str]] = defaultdict(list)
    indegree: dict[str, int] = {nid: 0 for nid in nodes}
    for w in wires:
        if (
            w.from_id in nodes
            and w.to_id in nodes
            and w.from_id != w.to_id
            and w.to_id not in outgoing[w.from_id]
        ):
            outgoing[w.from_id].append(w.to_id)
            indegree[w.to_id] += 1

    # Deterministic traversal order
    for nbrs in outgoing.values():
        nbrs.sort(key=lambda t: (nodes[t].raw_y, nodes[t].raw_x, nodes[t].node_id))

    # Root priority: IRefs first, then 0-indegree nodes, then remaining (lowest indegree / controller hint)
    iref_roots = sorted(
        (nid for nid, n in nodes.items() if n.kind == "iref"),
        key=lambda t: (nodes[t].raw_y, nodes[t].raw_x, t),
    )
    zero_in_roots = sorted(
        (nid for nid, n in nodes.items() if n.kind != "iref" and indegree[nid] == 0),
        key=lambda t: (nodes[t].raw_y, nodes[t].raw_x, t),
    )
    other_roots = sorted(
        (nid for nid, n in nodes.items() if n.kind != "iref" and indegree[nid] > 0),
        key=lambda t: (
            0 if nodes[t].label.upper() in ("PIDE", "PID") else 1,
            indegree[t],
            nodes[t].raw_y,
            t,
        ),
    )
    root_order = iref_roots + zero_in_roots + other_roots

    # 3-color iterative DFS to detect true back-edges (gray targets)
    color: dict[str, int] = {nid: 0 for nid in nodes}  # 0=white, 1=gray, 2=black
    back_edges: set[tuple[str, str]] = set()
    for start in root_order:
        if color[start] != 0:
            continue
        color[start] = 1
        stack: list[tuple[str, int]] = [(start, 0)]
        while stack:
            u, idx = stack[-1]
            nbrs = outgoing.get(u, [])
            if idx >= len(nbrs):
                color[u] = 2
                stack.pop()
                continue
            stack[-1] = (u, idx + 1)
            v = nbrs[idx]
            if color[v] == 1:
                back_edges.add((u, v))
            elif color[v] == 0:
                color[v] = 1
                stack.append((v, 0))

    # Also treat any self-loop or edge back into an IRef as feedback
    for w in wires:
        if (
            w.from_id in nodes
            and w.to_id in nodes
            and (w.from_id == w.to_id or nodes[w.to_id].kind == "iref")
        ):
            back_edges.add((w.from_id, w.to_id))

    # Initial column hints
    for node in nodes.values():
        node.col = 0 if node.kind == "iref" else 1

    # Longest-path relaxation strictly over the DAG (excluding back-edges)
    max_passes = max(1, len(nodes))
    for _ in range(max_passes):
        changed = False
        for src_id, targets in outgoing.items():
            src = nodes[src_id]
            for dst_id in targets:
                if (src_id, dst_id) in back_edges:
                    continue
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

    # Compact column indices to 0, 1, 2, ... without empty gap columns
    used_cols = sorted({n.col for n in nodes.values()})
    remap = {old: new for new, old in enumerate(used_cols)}
    for node in nodes.values():
        node.col = remap[node.col]

    return back_edges


def _order_columns_barycenter(
    col_groups: dict[int, list[_FbdNode]],
    sorted_cols: list[int],
    nodes: dict[str, _FbdNode],
    wires: list[_FbdWire],
    back_edges: set[tuple[str, str]],
) -> None:
    """Minimize wire crossings across columns using alternating Sugiyama barycenter sweeps."""
    # Initial deterministic order: respect raw coordinates when present, else natural label/instance order
    for col_idx in sorted_cols:
        col_groups[col_idx].sort(
            key=lambda n: (n.raw_y, n.raw_x, n.instance or n.label, n.node_id)
        )

    if len(sorted_cols) <= 1:
        return

    # Build neighbor lists (node_id -> list of (neighbor_id, pin_offset_fraction))
    preds: dict[str, list[tuple[str, float]]] = defaultdict(list)
    succs: dict[str, list[tuple[str, float]]] = defaultdict(list)
    for w in wires:
        if (w.from_id, w.to_id) in back_edges:
            continue
        src = nodes.get(w.from_id)
        dst = nodes.get(w.to_id)
        if src is None or dst is None or src.col >= dst.col:
            continue
        src_pin = w.from_param or "ENO"
        dst_pin = w.to_param or "EN"
        src_frac = 0.0
        if src.kind == "block" and src.out_pins and src_pin in src.out_pins:
            src_frac = src.out_pins.index(src_pin) / max(1, len(src.out_pins)) * 0.4
        dst_frac = 0.0
        if dst.kind == "block" and dst.in_pins and dst_pin in dst.in_pins:
            dst_frac = dst.in_pins.index(dst_pin) / max(1, len(dst.in_pins)) * 0.4
        preds[dst.node_id].append((src.node_id, src_frac))
        succs[src.node_id].append((dst.node_id, dst_frac))

    def _positions() -> dict[str, float]:
        pos: dict[str, float] = {}
        for c in sorted_cols:
            for idx, node in enumerate(col_groups[c]):
                pos[node.node_id] = float(idx)
        return pos

    for _ in range(6):
        # Forward sweep (left -> right)
        pos = _positions()
        for col_idx in sorted_cols[1:]:
            group = col_groups[col_idx]
            keyed: list[tuple[float, int, _FbdNode]] = []
            for idx, node in enumerate(group):
                nbrs = preds.get(node.node_id)
                if nbrs:
                    bary = sum(pos[nid] + frac for nid, frac in nbrs) / len(nbrs)
                else:
                    bary = pos[node.node_id]
                keyed.append((bary, idx, node))
            keyed.sort(key=lambda item: (item[0], item[1]))
            col_groups[col_idx] = [item[2] for item in keyed]

        # Backward sweep (right -> left) with target-pin offset propagation
        # through single-input/single-output chain blocks (e.g. NOT feeding AND.In2).
        pos = _positions()
        eff_pos: dict[str, float] = dict(pos)
        for col_idx in reversed(sorted_cols[:-1]):
            group = col_groups[col_idx]
            keyed = []
            bary_by_id: dict[str, float] = {}
            for idx, node in enumerate(group):
                nbrs = succs.get(node.node_id)
                if nbrs:
                    bary = sum(eff_pos[nid] + frac for nid, frac in nbrs) / len(nbrs)
                else:
                    bary = pos[node.node_id]
                bary_by_id[node.node_id] = bary
                keyed.append((bary, idx, node))
            keyed.sort(key=lambda item: (item[0], item[1]))
            col_groups[col_idx] = [item[2] for item in keyed]
            for rank, node in enumerate(col_groups[col_idx]):
                pos[node.node_id] = float(rank)
                is_chain_block = (
                    node.kind == "block"
                    and len(node.in_pins) == 1
                    and len(node.out_pins) == 1
                    and len(succs.get(node.node_id, ())) == 1
                )
                eff_pos[node.node_id] = bary_by_id[node.node_id] if is_chain_block else float(rank)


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
        back_edges = _assign_columns(nodes, wires)
        col_groups: dict[int, list[_FbdNode]] = defaultdict(list)
        for node in nodes.values():
            col_groups[node.col].append(node)

        sorted_cols = sorted(col_groups)
        _order_columns_barycenter(col_groups, sorted_cols, nodes, wires, back_edges)
        last_col = sorted_cols[-1]
        col_widths: dict[int, float] = {
            col_idx: max(n.width for n in col_groups[col_idx]) for col_idx in sorted_cols
        }

        # Group valid wires by source port (from_id, from_param) and classify as:
        # - adjacent forward: dst.col == src.col + 1 (shared trunk in gap between col and col+1)
        # - corridor (skip/feedback/same-col): dst.col > src.col + 1 or dst.col <= src.col
        port_wires: dict[tuple[str, str], list[tuple[_FbdNode, _FbdNode, str, str, bool]]] = defaultdict(list)
        for w in wires:
            src = nodes.get(w.from_id)
            dst = nodes.get(w.to_id)
            if src is None or dst is None:
                continue
            from_pin = w.from_param or "ENO"
            to_pin = w.to_param or "EN"
            is_adj = dst.col == src.col + 1 and (w.from_id, w.to_id) not in back_edges
            port_wires[(w.from_id, from_pin)].append((src, dst, from_pin, to_pin, is_adj))

        # Pre-count vertical lanes needed per gap (gap g is left of col g; gap last_col+1 is right of last_col)
        LANE_STEP = 10.0
        GUTTER_PAD = 12.0
        gap_right_ports: dict[int, list[tuple[str, str]]] = defaultdict(list)  # gap -> ports exiting src.col = gap-1
        gap_enter_lanes: dict[int, int] = defaultdict(int)  # gap -> count of skip/fb enters into dst.col = gap
        corridor_count = 0
        for pk, entries in port_wires.items():
            src0 = entries[0][0]
            exit_gap = src0.col + 1
            gap_right_ports[exit_gap].append(pk)
            for _src, dst, _fp, _tp, is_adj in entries:
                if not is_adj:
                    gap_enter_lanes[dst.col] += 1
                    corridor_count += 1

        # Compute dynamic gap widths so vertical lanes never collide with boxes
        left_margin_extra = (
            max(0, gap_enter_lanes[0]) * LANE_STEP + GUTTER_PAD
            if gap_enter_lanes[0] > 0
            else 0.0
        )
        right_margin_extra = (
            max(0, len(gap_right_ports[last_col + 1])) * LANE_STEP + GUTTER_PAD
            if gap_right_ports[last_col + 1]
            else 0.0
        )
        gap_widths: dict[int, float] = {}
        for col_idx in sorted_cols[:-1]:
            g = col_idx + 1
            n_lanes = len(gap_right_ports[g]) + gap_enter_lanes[g]
            needed = max(COL_GAP, GUTTER_PAD * 2 + max(0, n_lanes) * LANE_STEP)
            gap_widths[g] = needed

        # Position columns and nodes
        col_x0: dict[int, float] = {}
        col_x1: dict[int, float] = {}
        cur_x = CANVAS_PAD_X + left_margin_extra
        max_bottom = HEADER_HEIGHT + CANVAS_PAD_TOP
        # Record per-row node bounds to find guaranteed-clear horizontal inter-row corridors
        all_obstacles: list[tuple[float, float, float, float]] = []

        for col_idx in sorted_cols:
            group = col_groups[col_idx]
            col_w = col_widths[col_idx]
            col_x0[col_idx] = cur_x
            col_x1[col_idx] = cur_x + col_w

            cur_y = HEADER_HEIGHT + CANVAS_PAD_TOP
            for node in group:
                has_inst = node.kind == "block" and bool(node.instance)
                if has_inst:
                    cur_y += 16.0  # room for instance label above box
                node.x = cur_x + (col_w - node.width) / 2.0
                node.y = cur_y
                obs_top = node.y - (18.0 if has_inst else 2.0)
                all_obstacles.append((node.x - 2.0, obs_top, node.x + node.width + 2.0, node.y + node.height + 2.0))
                cur_y += node.height + ROW_GAP
            max_bottom = max(max_bottom, cur_y - ROW_GAP)
            if col_idx < last_col:
                cur_x += col_w + gap_widths[col_idx + 1]
            else:
                cur_x += col_w

        # Align single-side IRef/ORef columns vertically to their connected pin center
        # (sorted by desired Y and spaced by ROW_GAP so zero overlaps or unnecessary crossings occur).
        for col_idx in sorted_cols:
            group = col_groups[col_idx]
            if not all(n.kind in ("iref", "oref") for n in group):
                continue
            targets: list[tuple[float, int, _FbdNode]] = []
            for idx, node in enumerate(group):
                ys: list[float] = []
                for w in wires:
                    if node.kind == "iref" and w.from_id == node.node_id:
                        dst = nodes.get(w.to_id)
                        if dst is not None and dst.kind == "block":
                            ys.append(_pin_y(dst, "in", w.to_param or "EN"))
                    elif node.kind == "oref" and w.to_id == node.node_id:
                        src = nodes.get(w.from_id)
                        if src is not None and src.kind == "block":
                            ys.append(_pin_y(src, "out", w.from_param or "ENO"))
                desired_y = (sum(ys) / len(ys) - node.height / 2.0) if ys else node.y
                targets.append((desired_y, idx, node))
            targets.sort(key=lambda item: (item[0], item[1]))
            col_groups[col_idx] = [item[2] for item in targets]
            min_y = float(HEADER_HEIGHT + CANVAS_PAD_TOP)
            for desired_y, _idx, node in targets:
                node.y = max(min_y, desired_y)
                min_y = node.y + node.height + ROW_GAP
                max_bottom = max(max_bottom, node.y + node.height)

        # Refresh obstacle list after Y-alignment
        all_obstacles = [
            (
                n.x - 2.0,
                n.y - (18.0 if (n.kind == "block" and bool(n.instance)) else 2.0),
                n.x + n.width + 2.0,
                n.y + n.height + 2.0,
            )
            for n in nodes.values()
        ]

        natural_w = cur_x + right_margin_extra + CANVAS_PAD_X
        width = float(max(MIN_FBD_WIDTH, round(natural_w)))

        # Assign staggered exit x_lane per source port inside gap (src.col + 1)
        exit_x_map: dict[tuple[str, str], float] = {}
        enter_cursor: dict[int, int] = defaultdict(int)

        def _gap_bounds(gap_idx: int) -> tuple[float, float]:
            if gap_idx == 0:
                return CANVAS_PAD_X + 4.0, col_x0[0] - 10.0
            if gap_idx == last_col + 1:
                return col_x1[last_col] + 10.0, width - CANVAS_PAD_X - 4.0
            return col_x1[gap_idx - 1] + 10.0, col_x0[gap_idx] - 10.0

        for g, pks in gap_right_ports.items():
            pks_sorted = sorted(
                pks,
                key=lambda pk: (_pin_y(port_wires[pk][0][0], "out", pk[1]), pk),
            )
            gl, gr = _gap_bounds(g)
            n_enter = gap_enter_lanes[g]
            # Reserve the right portion of the gap for entering skip/feedback lanes
            right_reserve = n_enter * LANE_STEP + (6.0 if n_enter > 0 else 0.0)
            avail_r = max(gl, gr - right_reserve)
            k = len(pks_sorted)
            if k == 1:
                exit_x_map[pks_sorted[0]] = (gl + avail_r) / 2.0
            else:
                step = min(LANE_STEP, (avail_r - gl) / (k - 1)) if avail_r > gl else 0.0
                start_x = (gl + avail_r) / 2.0 - step * (k - 1) / 2.0
                for idx, pk in enumerate(pks_sorted):
                    exit_x_map[pk] = start_x + idx * step

        def _alloc_enter_x(dst_col: int) -> float:
            gl, gr = _gap_bounds(dst_col)
            n_enter = max(1, gap_enter_lanes[dst_col])
            idx = enter_cursor[dst_col]
            enter_cursor[dst_col] += 1
            if n_enter == 1:
                return max(gl, gr - 2.0) if dst_col > 0 else (gl + gr) / 2.0
            enter_span = min(max(0.0, gr - gl), (n_enter - 1) * LANE_STEP)
            start_x = gr - enter_span
            step = enter_span / (n_enter - 1) if n_enter > 1 else 0.0
            return start_x + idx * step

        # Precompute horizontal/vertical extents of adjacent wires so corridor routing
        # can pick the clear top or bottom gutter that minimizes wire crossings.
        adj_hsegs: list[tuple[float, float, float]] = []  # (y, x_lo, x_hi)
        adj_vsegs: list[tuple[float, float, float]] = []  # (x, y_lo, y_hi)
        for pk, entries in port_wires.items():
            src = entries[0][0]
            sx_a = src.x + src.width
            sy_a = _pin_y(src, "out", pk[1])
            x_ex_a = exit_x_map[pk]
            adj_ys = [_pin_y(dst, "in", tp) for _s, dst, _fp, tp, is_adj in entries if is_adj]
            if not adj_ys:
                continue
            adj_hsegs.append((sy_a, min(sx_a, x_ex_a), max(sx_a, x_ex_a)))
            for _s, dst, _fp, tp, is_adj in entries:
                if is_adj:
                    dy_a = _pin_y(dst, "in", tp)
                    adj_hsegs.append((dy_a, min(x_ex_a, dst.x), max(x_ex_a, dst.x)))
            ys_all = [sy_a, *adj_ys]
            if max(ys_all) - min(ys_all) >= 0.2:
                adj_vsegs.append((x_ex_a, min(ys_all), max(ys_all)))

        # Candidate inter-row horizontal corridors (between adjacent obstacles vertically)
        used_corridor_ys: list[tuple[float, float, float]] = []  # (y, min_x, max_x)
        bottom_bus_lane = 0

        def _pick_corridor_y(
            x_a: float,
            x_b: float,
            prefer_y: float,
            sy: float | None = None,
            dy: float | None = None,
        ) -> float:
            nonlocal bottom_bus_lane
            lo_x = min(x_a, x_b)
            hi_x = max(x_a, x_b)

            def _is_clear(yc: float) -> bool:
                for ox0, oy0, ox1, oy1 in all_obstacles:
                    if ox1 >= lo_x and ox0 <= hi_x and oy0 <= yc <= oy1:
                        return False
                for uy, ux0, ux1 in used_corridor_ys:
                    if ux1 >= lo_x and ux0 <= hi_x and abs(uy - yc) < 6.0:
                        return False
                return True

            def _crossing_score(yc: float) -> int:
                cross = 0
                # Horizontal corridor crossing precomputed vertical adjacent segments
                for vx, vy0, vy1 in adj_vsegs:
                    if lo_x + 0.5 < vx < hi_x - 0.5 and vy0 + 0.5 < yc < vy1 - 0.5:
                        cross += 1
                # Entry/exit vertical legs crossing precomputed horizontal adjacent segments
                if sy is not None:
                    yl, yh = min(sy, yc), max(sy, yc)
                    for hy, hx0, hx1 in adj_hsegs:
                        if hx0 + 0.5 < x_a < hx1 - 0.5 and yl + 0.5 < hy < yh - 0.5:
                            cross += 1
                if dy is not None:
                    yl, yh = min(dy, yc), max(dy, yc)
                    for hy, hx0, hx1 in adj_hsegs:
                        if hx0 + 0.5 < x_b < hx1 - 0.5 and yl + 0.5 < hy < yh - 0.5:
                            cross += 1
                return cross

            # Try tight inter-row gutters strictly above and below obstacles first
            candidates: list[float] = []
            for ox0, oy0, ox1, oy1 in all_obstacles:
                if ox1 >= lo_x and ox0 <= hi_x:
                    cand_above = oy0 - 7.0
                    cand_below = oy1 + 7.0
                    if HEADER_HEIGHT + 8.0 <= cand_above < max_bottom + 4.0:
                        candidates.append(cand_above)
                    if HEADER_HEIGHT + 8.0 < cand_below < max_bottom + 4.0:
                        candidates.append(cand_below)
            candidates = sorted(
                set(candidates),
                key=lambda yc: (_crossing_score(yc), abs(yc - prefer_y)),
            )
            for cand in candidates:
                if _is_clear(cand):
                    used_corridor_ys.append((cand, lo_x, hi_x))
                    return cand

            # Guaranteed-clear bottom bus below all blocks
            yc = max_bottom + 18.0 + bottom_bus_lane * 10.0
            bottom_bus_lane += 1
            used_corridor_ys.append((yc, lo_x, hi_x))
            return yc

        # 1. Orthogonal Manhattan wires (drawn behind boxes)
        def _emit_seg(x1: float, y1: float, x2: float, y2: float, is_fb: bool = False) -> None:
            cls = "wire wire-fb" if is_fb else "wire"
            svg_body.append(
                f'<path class="{cls}" d="M {x1:.1f} {y1:.1f} L {x2:.1f} {y2:.1f}" '
                f'fill="none" stroke="var(--svg-wire, #525D6B)" stroke-width="1.6"/>'
            )

        def _emit_dot(cx: float, cy: float) -> None:
            svg_body.append(
                f'<circle class="wire-dot" cx="{cx:.1f}" cy="{cy:.1f}" r="3" '
                f'fill="var(--svg-wire, #525D6B)"/>'
            )

        # Route deterministically by source port (top-to-bottom)
        for pk in sorted(port_wires.keys(), key=lambda p: (_pin_y(port_wires[p][0][0], "out", p[1]), p)):
            entries = port_wires[pk]
            src = entries[0][0]
            sx = src.x + src.width
            sy = _pin_y(src, "out", pk[1])
            x_exit = exit_x_map[pk]

            adj_targets: list[tuple[float, float]] = []
            corridor_targets: list[tuple[_FbdNode, float, float, bool]] = []
            for _s, dst, _fp, to_pin, is_adj in entries:
                dx = dst.x
                dy = _pin_y(dst, "in", to_pin)
                if is_adj:
                    adj_targets.append((dx, dy))
                else:
                    is_fb = dst.col <= src.col or (src.node_id, dst.node_id) in back_edges
                    corridor_targets.append((dst, dx, dy, is_fb))

            total_targets = len(adj_targets) + len(corridor_targets)

            # Single adjacent-column forward wire (classic 3-segment Manhattan)
            if total_targets == 1 and len(adj_targets) == 1:
                dx, dy = adj_targets[0]
                if abs(sy - dy) < 0.2:
                    _emit_seg(sx, sy, dx, dy)
                else:
                    svg_body.append(
                        f'<path class="wire" d="M {sx:.1f} {sy:.1f} L {x_exit:.1f} {sy:.1f} '
                        f'L {x_exit:.1f} {dy:.1f} L {dx:.1f} {dy:.1f}" fill="none" '
                        f'stroke="var(--svg-wire, #525D6B)" stroke-width="1.6"/>'
                    )
                continue

            # Shared horizontal stem from source pin to x_exit
            _emit_seg(sx, sy, x_exit, sy)

            # Collect vertical trunk ys attached directly to x_exit
            trunk_ys: list[float] = [sy]
            target_ys_on_trunk: set[float] = set()

            for dx, dy in adj_targets:
                trunk_ys.append(dy)
                target_ys_on_trunk.add(round(dy, 1))
                _emit_seg(x_exit, dy, dx, dy)

            # 5-segment corridor paths for skip wires and feedback loops
            corridor_ys_at_exit: list[float] = []
            for dst, dx, dy, is_fb in corridor_targets:
                x_enter = _alloc_enter_x(dst.col)
                prefer_y = (sy + dy) / 2.0
                y_corr = _pick_corridor_y(x_exit, x_enter, prefer_y, sy=sy, dy=dy)
                trunk_ys.append(y_corr)
                corridor_ys_at_exit.append(y_corr)
                target_ys_on_trunk.add(round(y_corr, 1))
                _emit_seg(x_exit, y_corr, x_enter, y_corr, is_fb=is_fb)
                _emit_seg(x_enter, y_corr, x_enter, dy, is_fb=is_fb)
                _emit_seg(x_enter, dy, dx, dy, is_fb=is_fb)

            y_min = min(trunk_ys)
            y_max = max(trunk_ys)
            if y_max > y_min:
                _emit_seg(x_exit, y_min, x_exit, y_max)

            # ISA-101 junction dots at every tee/cross along x_exit (degree >= 3)
            if y_max > y_min and total_targets >= 2:
                sy_r = round(sy, 1)
                y_min_r = round(y_min, 1)
                y_max_r = round(y_max, 1)
                for jy in sorted({round(y, 1) for y in trunk_ys}):
                    is_interior = y_min_r < jy < y_max_r
                    is_shared_src = jy == sy_r and jy in target_ys_on_trunk
                    if is_interior or is_shared_src:
                        _emit_dot(x_exit, jy)

        # Extend canvas height dynamically to fit bottom bus corridors cleanly
        if used_corridor_ys:
            max_bus_y = max(yc for yc, _lx, _hx in used_corridor_ys)
            max_bottom = max(max_bottom, max_bus_y)
        height = float(round(max_bottom + CANVAS_PAD_BOTTOM))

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
