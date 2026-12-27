"""ISA-101.01 & IEC 61131-3 (GRAFCET) SVG renderer for Sequential Function Charts (SFC).

Renders :class:`open_ab.ir.model.RoutineInfo` (``language == "SFC"``) using:
- Canonical ``--svg-*`` CSS custom properties with Light hex fallbacks.
- 44px ``<g class="svg-hdr">`` banner with solid ``#2563EB`` ``SFC`` pill badge.
- Initial Steps (double-bordered rectangle with 4px inset inner box).
- Standard Steps (single-bordered rectangle).
- Action Blocks linked horizontally to the right of their parent step, split into
  a compact qualifier cell (``N``, ``S``, ``R``, ``P1``, ``P0``, ``L``, ``D``,
  ``SD``, ``DS``, ``SL``) and an operand / ST body preview cell.
- Transitions drawn as centered thick horizontal bars (36×4px) on the vertical flow
  line with transition name and condition expression positioned neatly beside the bar.
- Simultaneous (double horizontal bar) and Selection (single horizontal bar) branches.
- Stop terminator nodes and orthogonal loop-back feedback rails.
- Pure Python stdlib only, guaranteed valid XML via ``xml.etree.ElementTree.fromstring``.
"""

from __future__ import annotations

import re
from collections import defaultdict, deque
from dataclasses import dataclass
from xml.sax.saxutils import escape as xml_escape

from open_ab.ir.model import (
    RoutineInfo,
    SfcActionInfo,
    SfcBranchInfo,
    SfcChartInfo,
    SfcStepInfo,
    SfcStopInfo,
    SfcTransitionInfo,
)

_XML_ILLEGAL_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _xml_text(value: str) -> str:
    """Strip XML 1.0 illegal control characters and escape markup."""
    return xml_escape(_XML_ILLEGAL_CTRL_RE.sub("", value))


MIN_SFC_WIDTH = 720
HEADER_HEIGHT = 44.0
CANVAS_PAD_TOP = 28.0
CANVAS_PAD_BOTTOM = 28.0
CANVAS_PAD_RIGHT = 32.0
LEFT_RAIL_MARGIN = 40.0
FEEDBACK_LANE_GAP = 16.0

STEP_MIN_W = 136.0
STEP_H = 38.0
STEP_INSET = 4.0

ACTION_STUB_W = 20.0
QUAL_W = 32.0
QUAL_PRESET_MIN_W = 48.0
ACTION_BODY_MIN_W = 152.0
ACTION_BODY_MAX_W = 260.0
ACTION_ROW_H = 26.0
ACTION_BODY_LINE_H = 14.0
ACTION_GAP_Y = 4.0

TRANS_BAR_W = 36.0
TRANS_BAR_H = 4.0
TRANS_ROW_H = 30.0

STOP_W = 32.0
STOP_H = 12.0

BRANCH_H = 14.0
ROW_GAP = 26.0
COL_GAP = 42.0

FONT_STACK = 'ui-monospace, "Cascadia Code", "JetBrains Mono", Consolas, monospace'
CHAR_W_115 = 7.2
CHAR_W_105 = 6.6
CHAR_W_100 = 6.3


@dataclass(frozen=True)
class SfcBoxRect:
    x: float
    y: float
    width: float
    height: float
    label: str
    kind: str


@dataclass
class SfcLayout:
    width: float
    height: float
    boxes: list[SfcBoxRect]
    svg: str


def _text_w(text: str, char_w: float = CHAR_W_115) -> float:
    return max(0.0, len(text) * char_w)


def _truncate(text: str, max_px: float, char_w: float = CHAR_W_100) -> str:
    clean = " ".join(text.replace("\r", " ").replace("\n", " ").split())
    max_chars = max(6, int(max_px / char_w))
    if len(clean) <= max_chars:
        return clean
    return clean[: max_chars - 1].rstrip() + "…"


def _truncate_header_title(title: str, avail_w: float) -> str:
    max_chars = max(8, int(avail_w / 7.4))
    if len(title) <= max_chars:
        return title
    return title[: max_chars - 1].rstrip() + "…"


def _render_styles() -> str:
    return (
        "<style>"
        ".svg-hdr-bg{fill:var(--svg-hdr-bg,#E8EDF3);}"
        ".svg-hdr-line{stroke:var(--svg-hdr-border,#CBD5E1);stroke-width:1;}"
        f".sfc-title{{font-family:{FONT_STACK};font-size:12px;font-weight:700;"
        "fill:var(--svg-var-lbl,#1E242B);}"
        f".sfc-pill-txt{{font-family:{FONT_STACK};font-size:11px;font-weight:700;fill:#FFFFFF;}}"
        ".canvas-bg{fill:var(--svg-bg,#FFFFFF);}"
        ".sfc-wire{stroke:var(--svg-wire,#525D6B);stroke-width:1.6;fill:none;}"
        ".sfc-fb-wire{stroke:var(--accent-info,#2563EB);stroke-width:1.4;fill:none;"
        "stroke-dasharray:5 3;}"
        ".sfc-step{fill:var(--svg-box,#FFFFFF);stroke:var(--svg-box-stroke,#525D6B);"
        "stroke-width:1.6;}"
        ".sfc-step-init-inner{fill:none;stroke:var(--accent-info,#2563EB);stroke-width:1.2;}"
        ".sfc-action-qual{fill:var(--svg-box-hdr,#E2E8F0);stroke:var(--svg-box-stroke,#525D6B);"
        "stroke-width:1.2;}"
        ".sfc-action-body{fill:var(--svg-box,#FFFFFF);stroke:var(--svg-box-stroke,#525D6B);"
        "stroke-width:1.2;}"
        ".sfc-trans-bar{fill:var(--svg-wire,#525D6B);stroke:none;}"
        ".sfc-branch-bar{stroke:var(--svg-wire,#525D6B);stroke-width:2;fill:none;}"
        ".sfc-stop{fill:var(--svg-box-hdr,#E2E8F0);stroke:var(--svg-box-stroke,#525D6B);"
        "stroke-width:1.5;}"
        f".sfc-step-lbl{{font-family:{FONT_STACK};font-size:11.5px;font-weight:700;"
        "fill:var(--svg-var-lbl,#1E242B);}"
        f".sfc-qual-lbl{{font-family:{FONT_STACK};font-size:10.5px;font-weight:700;"
        "fill:var(--svg-var-lbl,#1E242B);}"
        f".sfc-action-lbl{{font-family:{FONT_STACK};font-size:10.5px;font-weight:600;"
        "fill:var(--svg-var-lbl,#1E242B);}"
        f".sfc-action-code{{font-family:{FONT_STACK};font-size:10px;font-weight:400;"
        "fill:var(--svg-pin-lbl,#525D6B);}"
        f".sfc-trans-name{{font-family:{FONT_STACK};font-size:10.5px;font-weight:700;"
        "fill:var(--accent-info,#2563EB);}"
        f".sfc-trans-cond{{font-family:{FONT_STACK};font-size:10.5px;font-weight:500;"
        "fill:var(--svg-pin-lbl,#525D6B);}"
        f".empty-lbl{{font-family:{FONT_STACK};font-size:12px;font-weight:500;"
        "fill:var(--svg-pin-lbl,#525D6B);}"
        "</style>"
    )


def _step_box_width(step: SfcStepInfo) -> float:
    label = step.operand or f"Step_{step.id}"
    return max(STEP_MIN_W, _text_w(label, CHAR_W_115) + 28.0)


_QUALIFIER_SHORT_MAP = {
    "nonstored": "N",
    "stored": "S",
    "reset": "R",
    "pulserising": "P1",
    "pulsefalling": "P0",
    "timelimited": "L",
    "timedelayed": "D",
    "storedandtimedelayed": "SD",
    "delayedandstored": "DS",
    "storedandtimelimited": "SL",
}
_ACTION_BODY_MAX_LINES = 6


def _normalize_qualifier(raw: str) -> str:
    q = (raw or "").strip()
    if not q:
        return "N"
    return _QUALIFIER_SHORT_MAP.get(q.lower(), q)


def _action_dims(action: SfcActionInfo) -> tuple[float, float, float, list[str]]:
    qual_code = _normalize_qualifier(action.qualifier)
    qual_text = f"{qual_code} {action.preset}".strip() if action.preset else qual_code
    qw = max(QUAL_PRESET_MIN_W if action.preset else QUAL_W, _text_w(qual_text, CHAR_W_105) + 12.0)

    non_empty_lines: list[str] = []
    if action.body:
        for raw_ln in action.body.splitlines():
            ln = raw_ln.strip()
            if ln:
                non_empty_lines.append(ln)

    if len(non_empty_lines) > _ACTION_BODY_MAX_LINES:
        remaining = len(non_empty_lines) - _ACTION_BODY_MAX_LINES
        body_lines = [*non_empty_lines[:_ACTION_BODY_MAX_LINES], f"+{remaining} more"]
    else:
        body_lines = non_empty_lines

    op_label = action.operand or action.id or "Action"
    max_line_w = _text_w(op_label, CHAR_W_105)
    for bl in body_lines:
        max_line_w = max(max_line_w, _text_w(bl, CHAR_W_100))
    bw = min(ACTION_BODY_MAX_W, max(ACTION_BODY_MIN_W, max_line_w + 16.0))
    ah = ACTION_ROW_H if not body_lines else (22.0 + len(body_lines) * ACTION_BODY_LINE_H)
    return qw, bw, ah, body_lines


def _node_footprint(
    node_id: str,
    step_map: dict[str, SfcStepInfo],
    trans_map: dict[str, SfcTransitionInfo],
    branch_map: dict[str, SfcBranchInfo],
    stop_map: dict[str, SfcStopInfo],
) -> tuple[float, float, float]:
    """Return ``(left_half_w, right_half_w, total_height)`` around the node's flow center X."""
    if node_id in step_map:
        step = step_map[node_id]
        sw = _step_box_width(step)
        if not step.actions:
            return sw / 2.0, sw / 2.0, STEP_H
        max_act_w = 0.0
        total_act_h = 0.0
        for idx, act in enumerate(step.actions):
            qw, bw, ah, _ = _action_dims(act)
            max_act_w = max(max_act_w, qw + bw)
            total_act_h += ah + (ACTION_GAP_Y if idx > 0 else 0.0)
        right_w = sw / 2.0 + ACTION_STUB_W + max_act_w
        return sw / 2.0, right_w, max(STEP_H, total_act_h)

    if node_id in trans_map:
        tr = trans_map[node_id]
        name = tr.operand or f"T_{tr.id}"
        cond = _truncate(tr.condition or "", 280.0, CHAR_W_105)
        lbl_w = _text_w(name, CHAR_W_105) + (10.0 + _text_w(cond, CHAR_W_105) if cond else 0.0)
        right_w = TRANS_BAR_W / 2.0 + 12.0 + lbl_w
        return TRANS_BAR_W / 2.0, right_w, TRANS_ROW_H

    if node_id in branch_map:
        return 30.0, 30.0, BRANCH_H

    if node_id in stop_map:
        return STOP_W / 2.0, STOP_W / 2.0, STOP_H

    return 40.0, 40.0, 24.0


def layout_sfc(routine: RoutineInfo) -> SfcLayout:
    """Compute an ISA-101 / IEC 61131-3 GRAFCET layout and SVG string for an SFC routine."""
    sfc: SfcChartInfo | None = routine.sfc
    if sfc is None or sfc.is_empty:
        w = float(MIN_SFC_WIDTH)
        h = HEADER_HEIGHT + 84.0
        svg = _wrap_svg(
            routine=routine,
            width=w,
            height=h,
            body=[
                (
                    f'<text class="empty-lbl" x="{w / 2.0:.1f}" y="{HEADER_HEIGHT + 46.0:.1f}" '
                    'text-anchor="middle">No SFC steps or transitions extracted for this routine.</text>'
                )
            ],
        )
        return SfcLayout(width=w, height=h, boxes=[], svg=svg)

    step_map = {s.id: s for s in sfc.steps}
    trans_map = {t.id: t for t in sfc.transitions}
    branch_map = {b.id: b for b in sfc.branches}
    stop_map = {st.id: st for st in sfc.stops}

    all_ids: list[str] = []
    seen_ids: set[str] = set()
    for nid in [*step_map, *trans_map, *branch_map, *stop_map]:
        if nid not in seen_ids:
            seen_ids.add(nid)
            all_ids.append(nid)

    # Build adjacency from DirectedLinks, resolving Studio 5000 <Branch>/<Leg ID> endpoints
    leg_to_branch: dict[str, str] = {leg: b.id for b in sfc.branches for leg in b.legs}
    outgoing: dict[str, list[str]] = defaultdict(list)
    incoming: dict[str, list[str]] = defaultdict(list)
    edges: list[tuple[str, str]] = []
    seen_edges: set[tuple[str, str]] = set()
    for lnk in sfc.links:
        u = leg_to_branch.get(lnk.from_id, lnk.from_id)
        v = leg_to_branch.get(lnk.to_id, lnk.to_id)
        if u == v or u not in seen_ids or v not in seen_ids:
            continue
        if (u, v) in seen_edges:
            continue
        seen_edges.add((u, v))
        edges.append((u, v))
        if v not in outgoing[u]:
            outgoing[u].append(v)
        if u not in incoming[v]:
            incoming[v].append(u)

    # Detect back-edges (feedback loops) via 3-color DFS starting from initial steps
    init_roots = [s.id for s in sfc.steps if s.initial]
    zero_in_roots = [nid for nid in all_ids if not incoming[nid] and nid not in init_roots]
    root_order = init_roots + zero_in_roots + [nid for nid in all_ids if nid not in init_roots and nid not in zero_in_roots]

    color: dict[str, int] = {nid: 0 for nid in all_ids}
    back_edges: set[tuple[str, str]] = set()
    for root in root_order:
        if color[root] != 0:
            continue
        stack: list[tuple[str, int]] = [(root, 0)]
        color[root] = 1
        while stack:
            u, idx = stack[-1]
            nbrs = outgoing[u]
            if idx < len(nbrs):
                stack[-1] = (u, idx + 1)
                v = nbrs[idx]
                if color[v] == 1:
                    back_edges.add((u, v))
                elif color[v] == 0:
                    color[v] = 1
                    stack.append((v, 0))
            else:
                color[u] = 2
                stack.pop()

    # Assign vertical rows using longest path on the forward DAG
    row_of: dict[str, int] = {nid: 0 for nid in all_ids}
    dag_in: dict[str, int] = {nid: 0 for nid in all_ids}
    dag_out: dict[str, list[str]] = defaultdict(list)
    for u, v in edges:
        if (u, v) in back_edges or u == v:
            continue
        dag_out[u].append(v)
        dag_in[v] += 1

    queue: deque[str] = deque(nid for nid in all_ids if dag_in[nid] == 0)
    topo_order: list[str] = []
    while queue:
        u = queue.popleft()
        topo_order.append(u)
        for v in dag_out[u]:
            row_of[v] = max(row_of[v], row_of[u] + 1)
            dag_in[v] -= 1
            if dag_in[v] == 0:
                queue.append(v)
    for nid in all_ids:
        if nid not in topo_order:
            topo_order.append(nid)

    # Group by row and compute horizontal slot indices
    rows: dict[int, list[str]] = defaultdict(list)
    for nid in all_ids:
        rows[row_of[nid]].append(nid)

    max_row = max(rows) if rows else 0
    # Compute footprints
    footprints: dict[str, tuple[float, float, float]] = {
        nid: _node_footprint(nid, step_map, trans_map, branch_map, stop_map)
        for nid in all_ids
    }

    # Assign lane centers per row: keep single-node rows centered under column 0,
    # and spread multi-node branch rows cleanly left-to-right.
    node_cx: dict[str, float] = {}
    node_top: dict[str, float] = {}
    node_bottom: dict[str, float] = {}
    row_top_y: dict[int, float] = {}
    row_bot_y: dict[int, float] = {}

    feedback_edges = [(u, v) for (u, v) in edges if (u, v) in back_edges]
    left_gutter = LEFT_RAIL_MARGIN + len(feedback_edges) * FEEDBACK_LANE_GAP

    # First pass: estimate column 0 center X using widest single-node left half
    max_left_half = max((fp[0] for fp in footprints.values()), default=STEP_MIN_W / 2.0)
    base_cx = left_gutter + max_left_half + 16.0

    # Place rows vertically and nodes horizontally
    y_cursor = HEADER_HEIGHT + CANVAS_PAD_TOP
    max_right = float(MIN_SFC_WIDTH - CANVAS_PAD_RIGHT)

    # Deterministic ordering within each row: follow parent order from previous row
    for r in range(max_row + 1):
        rnodes = rows.get(r, [])
        if not rnodes:
            continue
        if r > 0:
            def _sort_key(nid: str) -> tuple[float, int]:
                parents = [p for p in incoming[nid] if (p, nid) not in back_edges and p in node_cx]
                avg_px = sum(node_cx[p] for p in parents) / len(parents) if parents else base_cx
                return (avg_px, all_ids.index(nid))
            rnodes.sort(key=_sort_key)

        row_h = max(footprints[nid][2] for nid in rnodes)
        row_top_y[r] = y_cursor
        row_bot_y[r] = y_cursor + row_h

        if len(rnodes) == 1:
            nid = rnodes[0]
            parents = [p for p in incoming[nid] if (p, nid) not in back_edges and p in node_cx]
            if nid in branch_map and len(parents) > 1:
                cx = (min(node_cx[p] for p in parents) + max(node_cx[p] for p in parents)) / 2.0
            elif len(parents) == 1 and parents[0] not in branch_map:
                cx = node_cx[parents[0]]
            else:
                cx = base_cx
            node_cx[nid] = cx
            lx, rx, nh = footprints[nid]
            node_top[nid] = y_cursor + (row_h - nh) / 2.0
            node_bottom[nid] = node_top[nid] + nh
            max_right = max(max_right, cx + rx)
        else:
            x_cursor = left_gutter + 16.0
            for idx, nid in enumerate(rnodes):
                lx, rx, nh = footprints[nid]
                if idx > 0:
                    x_cursor += COL_GAP
                cx = x_cursor + lx
                node_cx[nid] = cx
                node_top[nid] = y_cursor + (row_h - nh) / 2.0
                node_bottom[nid] = node_top[nid] + nh
                x_cursor = cx + rx
                max_right = max(max_right, x_cursor)

        y_cursor += row_h + ROW_GAP

    width = float(round(max(float(MIN_SFC_WIDTH), max_right + CANVAS_PAD_RIGHT)))
    height = float(round(max(HEADER_HEIGHT + 90.0, y_cursor - ROW_GAP + CANVAS_PAD_BOTTOM)))

    body: list[str] = []
    boxes: list[SfcBoxRect] = []

    # 1. Draw forward edges first (underneath nodes)
    for u, v in edges:
        if (u, v) in back_edges:
            continue
        x1, y1 = node_cx[u], node_bottom[u]
        x2, y2 = node_cx[v], node_top[v]
        if u in branch_map:
            # Diverge bar drops vertically from bar Y to child center X
            bar_y = node_top[u] + BRANCH_H / 2.0
            body.append(
                f'<path class="sfc-wire" d="M {x2:.1f} {bar_y:.1f} L {x2:.1f} {y2:.1f}"/>'
            )
        elif v in branch_map:
            # Child connects straight down to converge bar Y
            bar_y = node_top[v] + BRANCH_H / 2.0
            body.append(
                f'<path class="sfc-wire" d="M {x1:.1f} {y1:.1f} L {x1:.1f} {bar_y:.1f}"/>'
            )
        elif abs(x1 - x2) < 0.5:
            body.append(
                f'<line class="sfc-wire" x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}"/>'
            )
        else:
            mid_y = (y1 + y2) / 2.0
            body.append(
                f'<path class="sfc-wire" d="M {x1:.1f} {y1:.1f} L {x1:.1f} {mid_y:.1f} '
                f'L {x2:.1f} {mid_y:.1f} L {x2:.1f} {y2:.1f}"/>'
            )

    # 2. Draw feedback loop-back edges along clean left-side orthogonal rails
    for lane_idx, (u, v) in enumerate(feedback_edges):
        rail_x = LEFT_RAIL_MARGIN - 8.0 + lane_idx * FEEDBACK_LANE_GAP
        x1, y1 = node_cx[u], node_bottom[u]
        x2, y2 = node_cx[v], node_top[v]
        exit_y = y1 + 12.0
        entry_y = max(HEADER_HEIGHT + 12.0, y2 - 12.0)
        body.append(
            f'<path class="sfc-fb-wire" d="M {x1:.1f} {y1:.1f} L {x1:.1f} {exit_y:.1f} '
            f'L {rail_x:.1f} {exit_y:.1f} L {rail_x:.1f} {entry_y:.1f} '
            f'L {x2:.1f} {entry_y:.1f} L {x2:.1f} {y2:.1f}"/>'
        )
        # Small downward arrow head entering target step top
        body.append(
            f'<polygon points="{x2 - 4.0:.1f},{y2 - 6.0:.1f} {x2 + 4.0:.1f},{y2 - 6.0:.1f} '
            f'{x2:.1f},{y2:.1f}" fill="var(--accent-info, #2563EB)"/>'
        )

    # 3. Draw branch horizontal bars (single=Selection, double=Simultaneous)
    for bid, branch in branch_map.items():
        if bid not in node_cx:
            continue
        is_div = branch.branch_flow.lower().startswith("div")
        connected = (
            [v for v in outgoing[bid] if (bid, v) not in back_edges and v in node_cx]
            if is_div
            else [u for u in incoming[bid] if (u, bid) not in back_edges and u in node_cx]
        )
        xs = [node_cx[n] for n in connected] or [node_cx[bid] - 30.0, node_cx[bid] + 30.0]
        x_min = min(xs)
        x_max = max(xs)
        bar_y = node_top[bid] + BRANCH_H / 2.0
        is_sim = branch.branch_type.lower().startswith("sim")
        if is_sim:
            body.append(
                f'<line class="sfc-branch-bar" x1="{x_min:.1f}" y1="{bar_y - 2.0:.1f}" '
                f'x2="{x_max:.1f}" y2="{bar_y - 2.0:.1f}"/>'
            )
            body.append(
                f'<line class="sfc-branch-bar" x1="{x_min:.1f}" y1="{bar_y + 2.0:.1f}" '
                f'x2="{x_max:.1f}" y2="{bar_y + 2.0:.1f}"/>'
            )
        else:
            body.append(
                f'<line class="sfc-branch-bar" x1="{x_min:.1f}" y1="{bar_y:.1f}" '
                f'x2="{x_max:.1f}" y2="{bar_y:.1f}"/>'
            )

    # 4. Draw Steps + attached Action blocks
    for sid, step in step_map.items():
        cx = node_cx[sid]
        sw = _step_box_width(step)
        sx = cx - sw / 2.0
        sy = node_top[sid]
        label = step.operand or f"Step_{step.id}"
        body.append(
            f'<rect class="sfc-step" x="{sx:.1f}" y="{sy:.1f}" '
            f'width="{sw:.1f}" height="{STEP_H:.1f}" rx="0"/>'
        )
        if step.initial:
            body.append(
                f'<rect class="sfc-step-init-inner" x="{sx + STEP_INSET:.1f}" '
                f'y="{sy + STEP_INSET:.1f}" width="{sw - 2 * STEP_INSET:.1f}" '
                f'height="{STEP_H - 2 * STEP_INSET:.1f}" rx="0"/>'
            )
        body.append(
            f'<text class="sfc-step-lbl" x="{cx:.1f}" y="{sy + STEP_H / 2.0 + 4.0:.1f}" '
            f'text-anchor="middle">{_xml_text(label)}</text>'
        )
        boxes.append(SfcBoxRect(x=sx, y=sy, width=sw, height=STEP_H, label=label, kind="step"))

        if step.actions:
            act_x = sx + sw + ACTION_STUB_W
            stub_y = sy + STEP_H / 2.0
            body.append(
                f'<line class="sfc-wire" x1="{sx + sw:.1f}" y1="{stub_y:.1f}" '
                f'x2="{act_x:.1f}" y2="{stub_y:.1f}"/>'
            )
            ay = sy
            for aidx, act in enumerate(step.actions):
                qw, bw, ah, blines = _action_dims(act)
                qual_code = _normalize_qualifier(act.qualifier)
                qual_text = f"{qual_code} {act.preset}".strip() if act.preset else qual_code
                if aidx > 0:
                    spine_x = act_x - 8.0
                    body.append(
                        f'<line class="sfc-wire" x1="{spine_x:.1f}" y1="{stub_y:.1f}" '
                        f'x2="{spine_x:.1f}" y2="{ay + ah / 2.0:.1f}"/>'
                    )
                    body.append(
                        f'<line class="sfc-wire" x1="{spine_x:.1f}" y1="{ay + ah / 2.0:.1f}" '
                        f'x2="{act_x:.1f}" y2="{ay + ah / 2.0:.1f}"/>'
                    )
                body.append(
                    f'<rect class="sfc-action-qual" x="{act_x:.1f}" y="{ay:.1f}" '
                    f'width="{qw:.1f}" height="{ah:.1f}" rx="0"/>'
                )
                body.append(
                    f'<text class="sfc-qual-lbl" x="{act_x + qw / 2.0:.1f}" '
                    f'y="{ay + ah / 2.0 + 3.5:.1f}" text-anchor="middle">'
                    f"{_xml_text(qual_text)}</text>"
                )
                body.append(
                    f'<rect class="sfc-action-body" x="{act_x + qw:.1f}" y="{ay:.1f}" '
                    f'width="{bw:.1f}" height="{ah:.1f}" rx="0"/>'
                )
                op_lbl = _truncate(act.operand or act.id or "Action", bw - 12.0, CHAR_W_105)
                if not blines:
                    body.append(
                        f'<text class="sfc-action-lbl" x="{act_x + qw + 8.0:.1f}" '
                        f'y="{ay + ah / 2.0 + 3.5:.1f}" text-anchor="start">'
                        f"{_xml_text(op_lbl)}</text>"
                    )
                else:
                    body.append(
                        f'<text class="sfc-action-lbl" x="{act_x + qw + 8.0:.1f}" '
                        f'y="{ay + 14.0:.1f}" text-anchor="start">{_xml_text(op_lbl)}</text>'
                    )
                    for bidx, bl in enumerate(blines):
                        clipped = _truncate(bl, bw - 14.0, CHAR_W_100)
                        body.append(
                            f'<text class="sfc-action-code" x="{act_x + qw + 8.0:.1f}" '
                            f'y="{ay + 28.0 + bidx * ACTION_BODY_LINE_H:.1f}" text-anchor="start">'
                            f"{_xml_text(clipped)}</text>"
                        )
                boxes.append(
                    SfcBoxRect(
                        x=act_x,
                        y=ay,
                        width=qw + bw,
                        height=ah,
                        label=act.operand or qual_text,
                        kind="action",
                    )
                )
                ay += ah + ACTION_GAP_Y

    # 5. Draw Transitions (36×4px bar + name + condition expression)
    for tid, tr in trans_map.items():
        cx = node_cx[tid]
        cy = node_top[tid] + TRANS_ROW_H / 2.0
        bx = cx - TRANS_BAR_W / 2.0
        by = cy - TRANS_BAR_H / 2.0
        body.append(
            f'<rect class="sfc-trans-bar" x="{bx:.1f}" y="{by:.1f}" '
            f'width="{TRANS_BAR_W:.1f}" height="{TRANS_BAR_H:.1f}"/>'
        )
        tname = tr.operand or f"T_{tr.id}"
        name_x = cx + TRANS_BAR_W / 2.0 + 10.0
        cond_text = _truncate(tr.condition or "", 280.0, CHAR_W_105)
        body.append(
            f'<text class="sfc-trans-name" x="{name_x:.1f}" y="{cy + 4.0:.1f}" '
            f'text-anchor="start">{_xml_text(tname)}</text>'
        )
        if cond_text:
            cond_x = name_x + _text_w(tname, CHAR_W_105) + 10.0
            body.append(
                f'<text class="sfc-trans-cond" x="{cond_x:.1f}" y="{cy + 4.0:.1f}" '
                f'text-anchor="start">{_xml_text(cond_text)}</text>'
            )
        boxes.append(
            SfcBoxRect(x=bx, y=by, width=TRANS_BAR_W, height=TRANS_BAR_H, label=tname, kind="transition")
        )

    # 6. Draw Stop nodes
    for stid in stop_map:
        cx = node_cx[stid]
        sy = node_top[stid]
        sx = cx - STOP_W / 2.0
        body.append(
            f'<rect class="sfc-stop" x="{sx:.1f}" y="{sy:.1f}" '
            f'width="{STOP_W:.1f}" height="{STOP_H:.1f}" rx="0"/>'
        )
        boxes.append(SfcBoxRect(x=sx, y=sy, width=STOP_W, height=STOP_H, label="STOP", kind="stop"))

    svg = _wrap_svg(routine=routine, width=width, height=height, body=body)
    return SfcLayout(width=width, height=height, boxes=boxes, svg=svg)


def _wrap_svg(routine: RoutineInfo, width: float, height: float, body: list[str]) -> str:
    w_int = round(width)
    h_int = round(height)
    hdr_h = int(HEADER_HEIGHT)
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

    parts = [
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{w_int}" height="{h_int}" '
            f'viewBox="0 0 {w_int} {h_int}" class="logic-svg sfc-svg" role="img" '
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
            f'<text class="sfc-title" x="14" y="26" fill="var(--svg-var-lbl, #1E242B)">'
            f"{_xml_text(header_title)}</text>"
        ),
        (
            f'<rect x="{pill_x:.1f}" y="{pill_y:.1f}" width="{pill_w:.1f}" height="{pill_h:.1f}" '
            'rx="4" fill="#2563EB"/>'
        ),
        (
            f'<text class="sfc-pill-txt" x="{pill_x + pill_w / 2.0:.1f}" y="{pill_y + 15.0:.1f}" '
            'text-anchor="middle" fill="#FFFFFF">SFC</text>'
        ),
        "</g>",
        (
            f'<rect class="canvas-bg" x="0" y="{hdr_h}" width="{w_int}" height="{h_int - hdr_h}" '
            'fill="var(--svg-bg, #FFFFFF)"/>'
        ),
        *body,
        "</svg>",
    ]
    return "\n".join(parts)


def render_sfc_svg(routine: RoutineInfo) -> str:
    """Render an SFC :class:`RoutineInfo` as an ISA-101/IEC 61131-3 GRAFCET SVG string."""
    return layout_sfc(routine).svg


def _rects_overlap(a: SfcBoxRect, b: SfcBoxRect, tol: float = 0.5) -> bool:
    return (
        a.x < b.x + b.width - tol
        and a.x + a.width > b.x + tol
        and a.y < b.y + b.height - tol
        and a.y + a.height > b.y + tol
    )


def check_sfc_geometry(layout: SfcLayout) -> list[str]:
    """Check an :class:`SfcLayout` for overlapping boxes or bounds overflows."""
    violations: list[str] = []
    for i, a in enumerate(layout.boxes):
        if (
            a.x < 0
            or a.y < HEADER_HEIGHT
            or a.x + a.width > layout.width
            or a.y + a.height > layout.height
        ):
            violations.append(
                f"SFC box out of bounds: {a.kind} {a.label!r} at ({a.x:.1f},{a.y:.1f},"
                f"{a.width:.1f}x{a.height:.1f}) in {layout.width:.0f}x{layout.height:.0f}"
            )
        for b in layout.boxes[i + 1 :]:
            if _rects_overlap(a, b):
                violations.append(
                    f"Overlapping SFC boxes: {a.kind} {a.label!r} and {b.kind} {b.label!r}"
                )
    return violations


def assert_no_sfc_overlaps(layout: SfcLayout) -> None:
    """Raise :class:`AssertionError` if ``layout`` has overlapping boxes or bounds overflows."""
    violations = check_sfc_geometry(layout)
    if violations:
        raise AssertionError("SFC layout violations:\n- " + "\n- ".join(violations))
