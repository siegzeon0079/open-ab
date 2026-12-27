"""Graph parsing, sizing, column assignment, and barycenter ordering for FBD SVGs."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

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


