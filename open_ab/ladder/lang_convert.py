"""Clean-room IEC 61131-3 multi-view converters (LAD -> ST, LAD -> FBD, FBD -> ST, SFC -> ST).

Pure Python stdlib only. Used by ``open_ab.exporters.html_dossier`` to power the
two-level ISA-101 language switcher (global ``Default | All LAD | All FBD | All ST``
bar and per-card ``LAD | FBD | ST`` / ``SFC | ST`` segmented pills).
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from open_ab.ir.model import RoutineInfo
from open_ab.ladder.neutral_ladder import (
    BranchNode,
    InstructionNode,
    LadderSyntaxError,
    SeriesNode,
    parse_neutral_ladder,
)

Node = InstructionNode | SeriesNode | BranchNode

_MATH_OPS = {
    "ADD": "+",
    "SUB": "-",
    "MUL": "*",
    "DIV": "/",
    "MOD": "MOD",
}

_CMP_OPS = {
    "EQU": "=",
    "NEQ": "<>",
    "GRT": ">",
    "LES": "<",
    "GEQ": ">=",
    "LEQ": "<=",
}


def _cond_expr(node: Node) -> str:
    if isinstance(node, InstructionNode):
        mn = node.mnemonic.upper()
        op = node.operands[0] if node.operands else "?"
        if mn in ("XIO", "NC"):
            return f"NOT {op}"
        if mn in ("ONS", "XIP"):
            return f"R_TRIG({op})"
        if mn == "XIN":
            return f"F_TRIG({op})"
        if mn in _CMP_OPS and len(node.operands) >= 2:
            return f"({node.operands[0]} {_CMP_OPS[mn]} {node.operands[1]})"
        if mn == "LIM" and len(node.operands) >= 3:
            return f"({node.operands[1]} >= {node.operands[0]} AND {node.operands[1]} <= {node.operands[2]})"
        if mn == "AFI":
            return "FALSE"
        if mn in ("XIC", "NO"):
            return op
        args = ", ".join(node.operands)
        return f"{mn}({args})"

    if isinstance(node, SeriesNode):
        parts = [_cond_expr(item) for item in node.elements]
        parts = [p for p in parts if p]
        return " AND ".join(parts) if parts else "TRUE"

    if isinstance(node, BranchNode):
        legs = []
        for leg in node.branches:
            expr = _cond_expr(leg)
            if expr:
                legs.append(expr)
        if not legs:
            return "TRUE"
        if len(legs) == 1:
            return legs[0]
        return "(" + " OR ".join(legs) + ")"

    return "TRUE"


def _emit_output_stmt(node: InstructionNode, indent: str = "") -> str:
    mn = node.mnemonic.upper()
    ops = node.operands
    if mn == "OTE" and ops:
        return f"{indent}{ops[0]} := TRUE;"
    if mn in ("OTL", "OTS", "SET", "S") and ops:
        return f"{indent}{ops[0]} := TRUE;"
    if mn in ("OTU", "OTR", "RST", "R") and ops:
        return f"{indent}{ops[0]} := FALSE;"
    if mn == "RES" and ops:
        return f"{indent}{ops[0]}.ACC := 0;"
    if mn == "MOV" and len(ops) >= 2:
        return f"{indent}{ops[1]} := {ops[0]};"
    if mn in _MATH_OPS and len(ops) >= 3:
        return f"{indent}{ops[2]} := {ops[0]} {_MATH_OPS[mn]} {ops[1]};"
    args = ", ".join(ops)
    return f"{indent}{mn}({args});"


def _is_output_branch(br: BranchNode) -> bool:
    for leg in br.branches:
        for el in leg.elements:
            if isinstance(el, InstructionNode) and el.kind in ("coil", "box") and el.mnemonic.upper() not in _CMP_OPS and el.mnemonic.upper() != "LIM":
                return True
            if isinstance(el, BranchNode) and _is_output_branch(el):
                return True
    return False


def _split_cond_and_outputs(elements: list[Node]) -> tuple[list[Node], list[Node]]:
    conds: list[Node] = []
    outs: list[Node] = []
    in_out = False
    for item in elements:
        if in_out:
            outs.append(item)
            continue
        if isinstance(item, InstructionNode) and item.kind in ("coil", "box"):
            mn = item.mnemonic.upper()
            if mn in _CMP_OPS or mn == "LIM":
                conds.append(item)
            else:
                in_out = True
                outs.append(item)
        elif isinstance(item, BranchNode) and _is_output_branch(item):
            in_out = True
            outs.append(item)
        else:
            conds.append(item)
    return conds, outs


def _collect_output_stmts(node: Node, indent: str, out: list[str]) -> None:
    if isinstance(node, InstructionNode):
        out.append(_emit_output_stmt(node, indent))
    elif isinstance(node, SeriesNode):
        leg_conds, leg_outs = _split_cond_and_outputs(node.elements)
        if leg_conds and leg_outs:
            leg_cond_str = " AND ".join(_cond_expr(c) for c in leg_conds)
            out.append(f"{indent}IF {leg_cond_str} THEN")
            for item in leg_outs:
                _collect_output_stmts(item, indent + "  ", out)
            out.append(f"{indent}END_IF;")
        else:
            for item in leg_outs or node.elements:
                _collect_output_stmts(item, indent, out)
    elif isinstance(node, BranchNode):
        for leg in node.branches:
            _collect_output_stmts(leg, indent, out)


def rung_to_st(neutral_text: str, rung_number: int = 0, comment: str = "") -> str:
    """Convert an Allen-Bradley neutral ladder rung into readable IEC 61131-3 ST."""
    lines: list[str] = []
    if comment.strip():
        lines.append(f"// Rung {rung_number}: {comment.strip()}")
    else:
        lines.append(f"// Rung {rung_number}")
    lines.append(f"// Source: {neutral_text.strip()}")

    try:
        ast = parse_neutral_ladder(neutral_text)
    except LadderSyntaxError:
        lines.append(f"(* Raw ladder: {neutral_text.strip()} *)")
        return "\n".join(lines)

    conds, outs = _split_cond_and_outputs(ast.root.elements)
    cond_str = " AND ".join(_cond_expr(c) for c in conds) if conds else ""

    if not outs:
        if cond_str:
            lines.append(f"// Condition: {cond_str}")
        return "\n".join(lines)

    # Single OTE coil with a condition maps cleanly to both direct assignment or IF block.
    if (
        len(outs) == 1
        and isinstance(outs[0], InstructionNode)
        and outs[0].mnemonic.upper() == "OTE"
        and outs[0].operands
    ):
        target = outs[0].operands[0]
        if cond_str:
            lines.append(f"{target} := {cond_str};")
        else:
            lines.append(f"{target} := TRUE;")
        return "\n".join(lines)

    stmts: list[str] = []
    for o in outs:
        _collect_output_stmts(o, "  " if cond_str else "", stmts)

    if cond_str:
        lines.append(f"IF {cond_str} THEN")
        lines.extend(stmts)
        lines.append("END_IF;")
    else:
        lines.extend(stmts)
    return "\n".join(lines)


def rung_to_fbd_routine(
    neutral_text: str,
    rung_number: int = 0,
    comment: str = "",
) -> RoutineInfo:
    """Convert a parsed ladder rung AST into an equivalent FBD ``RoutineInfo``."""
    elements: list[dict[str, Any]] = []
    next_id = 0

    def _new_id(prefix: str = "n") -> str:
        nonlocal next_id
        next_id += 1
        return f"{prefix}{next_id}"

    def _build_cond(node: Node) -> str:
        if isinstance(node, InstructionNode):
            mn = node.mnemonic.upper()
            op = node.operands[0] if node.operands else "?"
            if mn in ("XIO", "NC"):
                in_id = _new_id("ir")
                elements.append({"kind": "IREF", "id": in_id, "operand": op})
                not_id = _new_id("blk")
                elements.append({"kind": "BLOCK", "id": not_id, "type": "NOT"})
                elements.append(
                    {"kind": "WIRE", "from_id": in_id, "from_param": "", "to_id": not_id, "to_param": "In"}
                )
                return not_id
            if mn in _CMP_OPS and len(node.operands) >= 2:
                a_id = _new_id("ir")
                b_id = _new_id("ir")
                cmp_id = _new_id("blk")
                elements.append({"kind": "IREF", "id": a_id, "operand": node.operands[0]})
                elements.append({"kind": "IREF", "id": b_id, "operand": node.operands[1]})
                elements.append({"kind": "BLOCK", "id": cmp_id, "type": mn})
                elements.append(
                    {"kind": "WIRE", "from_id": a_id, "from_param": "", "to_id": cmp_id, "to_param": "SourceA"}
                )
                elements.append(
                    {"kind": "WIRE", "from_id": b_id, "from_param": "", "to_id": cmp_id, "to_param": "SourceB"}
                )
                return cmp_id
            if mn in ("XIC", "NO", "ONS", "XIP", "XIN"):
                in_id = _new_id("ir")
                elements.append({"kind": "IREF", "id": in_id, "operand": op})
                if mn in ("XIP", "XIN"):
                    trig_id = _new_id("blk")
                    elements.append({"kind": "BLOCK", "id": trig_id, "type": "R_TRIG" if mn == "XIP" else "F_TRIG"})
                    elements.append(
                        {"kind": "WIRE", "from_id": in_id, "from_param": "", "to_id": trig_id, "to_param": "CLK"}
                    )
                    return trig_id
                return in_id
            blk_id = _new_id("blk")
            elements.append({"kind": "BLOCK", "id": blk_id, "type": mn, "operand": op})
            return blk_id

        if isinstance(node, SeriesNode):
            src_ids = [_build_cond(item) for item in node.elements]
            if not src_ids:
                return ""
            if len(src_ids) == 1:
                return src_ids[0]
            and_id = _new_id("blk")
            elements.append({"kind": "BLOCK", "id": and_id, "type": "AND"})
            for idx, sid in enumerate(src_ids, start=1):
                elements.append(
                    {"kind": "WIRE", "from_id": sid, "from_param": "", "to_id": and_id, "to_param": f"In{idx}"}
                )
            return and_id

        if isinstance(node, BranchNode):
            src_ids = [_build_cond(leg) for leg in node.branches]
            src_ids = [s for s in src_ids if s]
            if not src_ids:
                return ""
            if len(src_ids) == 1:
                return src_ids[0]
            or_id = _new_id("blk")
            elements.append({"kind": "BLOCK", "id": or_id, "type": "OR"})
            for idx, sid in enumerate(src_ids, start=1):
                elements.append(
                    {"kind": "WIRE", "from_id": sid, "from_param": "", "to_id": or_id, "to_param": f"In{idx}"}
                )
            return or_id

        return ""

    def _wire_output(node: Node, src_id: str) -> None:
        if isinstance(node, InstructionNode):
            mn = node.mnemonic.upper()
            op = node.operands[0] if node.operands else "?"
            if mn == "OTE":
                out_id = _new_id("or")
                elements.append({"kind": "OREF", "id": out_id, "operand": op})
                if src_id:
                    elements.append(
                        {"kind": "WIRE", "from_id": src_id, "from_param": "", "to_id": out_id, "to_param": ""}
                    )
            elif mn in ("OTL", "OTU", "OTS", "OTR", "SET", "RST", "S", "R", "RES"):
                blk_id = _new_id("blk")
                out_id = _new_id("or")
                elements.append({"kind": "BLOCK", "id": blk_id, "type": mn, "operand": op})
                elements.append({"kind": "OREF", "id": out_id, "operand": op})
                if src_id:
                    elements.append(
                        {"kind": "WIRE", "from_id": src_id, "from_param": "", "to_id": blk_id, "to_param": "IN"}
                    )
                else:
                    pwr_id = _new_id("ir")
                    elements.append({"kind": "IREF", "id": pwr_id, "operand": "TRUE"})
                    elements.append(
                        {"kind": "WIRE", "from_id": pwr_id, "from_param": "", "to_id": blk_id, "to_param": "IN"}
                    )
                elements.append(
                    {"kind": "WIRE", "from_id": blk_id, "from_param": "Q", "to_id": out_id, "to_param": ""}
                )
            elif mn == "MOV" and len(node.operands) >= 2:
                blk_id = _new_id("blk")
                s_id = _new_id("ir")
                d_id = _new_id("or")
                elements.append({"kind": "BLOCK", "id": blk_id, "type": "MOV"})
                elements.append({"kind": "IREF", "id": s_id, "operand": node.operands[0]})
                elements.append({"kind": "OREF", "id": d_id, "operand": node.operands[1]})
                if src_id:
                    elements.append(
                        {"kind": "WIRE", "from_id": src_id, "from_param": "", "to_id": blk_id, "to_param": "EN"}
                    )
                elements.append(
                    {"kind": "WIRE", "from_id": s_id, "from_param": "", "to_id": blk_id, "to_param": "Source"}
                )
                elements.append(
                    {"kind": "WIRE", "from_id": blk_id, "from_param": "Dest", "to_id": d_id, "to_param": ""}
                )
            else:
                blk_id = _new_id("blk")
                elements.append({"kind": "BLOCK", "id": blk_id, "type": mn, "operand": op})
                if src_id:
                    elements.append(
                        {"kind": "WIRE", "from_id": src_id, "from_param": "", "to_id": blk_id, "to_param": "EN"}
                    )
                bound_in = 0
                for raw_arg in node.operands[1:] if len(node.operands) > 1 else ():
                    if "=" in raw_arg:
                        pin, val = raw_arg.split("=", 1)
                        pin = pin.strip()
                        val = val.strip()
                        if pin and val:
                            arg_id = _new_id("ir")
                            elements.append({"kind": "IREF", "id": arg_id, "operand": val})
                            elements.append(
                                {"kind": "WIRE", "from_id": arg_id, "from_param": "", "to_id": blk_id, "to_param": pin}
                            )
                            bound_in += 1
                if not src_id and bound_in == 0:
                    pwr_id = _new_id("ir")
                    elements.append({"kind": "IREF", "id": pwr_id, "operand": "TRUE"})
                    elements.append(
                        {"kind": "WIRE", "from_id": pwr_id, "from_param": "", "to_id": blk_id, "to_param": "EN"}
                    )
                out_id = _new_id("or")
                elements.append({"kind": "OREF", "id": out_id, "operand": op})
                elements.append(
                    {"kind": "WIRE", "from_id": blk_id, "from_param": "ENO", "to_id": out_id, "to_param": ""}
                )
        elif isinstance(node, SeriesNode):
            leg_conds, leg_outs = _split_cond_and_outputs(node.elements)
            if leg_conds:
                leg_cond_id = _build_cond(
                    leg_conds[0] if len(leg_conds) == 1 else SeriesNode(elements=leg_conds)
                )
                if src_id and leg_cond_id:
                    and_id = _new_id("blk")
                    elements.append({"kind": "BLOCK", "id": and_id, "type": "AND"})
                    elements.append(
                        {"kind": "WIRE", "from_id": src_id, "from_param": "", "to_id": and_id, "to_param": "In1"}
                    )
                    elements.append(
                        {"kind": "WIRE", "from_id": leg_cond_id, "from_param": "", "to_id": and_id, "to_param": "In2"}
                    )
                    eff_src = and_id
                else:
                    eff_src = leg_cond_id or src_id
                for item in leg_outs:
                    _wire_output(item, eff_src)
            else:
                for item in leg_outs:
                    _wire_output(item, src_id)
        elif isinstance(node, BranchNode):
            for leg in node.branches:
                _wire_output(leg, src_id)

    try:
        ast = parse_neutral_ladder(neutral_text)
        conds, outs = _split_cond_and_outputs(ast.root.elements)
        cond_src = ""
        if len(conds) == 1:
            cond_src = _build_cond(conds[0])
        elif len(conds) > 1:
            cond_src = _build_cond(SeriesNode(elements=conds))
        for o in outs:
            _wire_output(o, cond_src)
    except LadderSyntaxError:
        elements.append({"kind": "BLOCK", "id": "b1", "type": "RLL", "operand": neutral_text[:40]})

    return RoutineInfo(
        name=f"Rung {rung_number}",
        language="FBD",
        description=comment,
        fbd_elements=elements,
    )


def fbd_routine_to_st(routine: RoutineInfo) -> str:
    """Convert an FBD ``RoutineInfo`` into readable IEC 61131-3 ST assignments & calls."""
    lines = [f"// Function Block Diagram: {routine.name}"]
    if routine.description.strip():
        lines.append(f"// {routine.description.strip()}")

    nodes: dict[str, dict[str, Any]] = {}
    wires_in: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for elem in routine.fbd_elements:
        kind = str(elem.get("kind", "")).upper()
        if kind == "SHEET":
            continue
        if kind == "WIRE":
            tid = str(elem.get("to_id", ""))
            if tid:
                wires_in[tid].append(elem)
            continue
        nid = str(elem.get("id", ""))
        if nid:
            nodes[nid] = elem

    def _expr_for(nid: str, param: str = "") -> str:
        node = nodes.get(nid)
        if not node:
            return nid
        kind = str(node.get("kind", "")).upper()
        if kind in ("IREF", "ICON", "OREF", "OCON"):
            return str(node.get("operand") or node.get("name") or nid)
        btype = str(node.get("type") or kind).replace("_BLOCK", "")
        inst = str(node.get("operand") or node.get("name") or btype)
        return f"{inst}.{param}" if param else inst

    for nid, node in nodes.items():
        kind = str(node.get("kind", "")).upper()
        if kind in ("IREF", "ICON"):
            continue
        incoming = wires_in.get(nid, [])
        if kind in ("OREF", "OCON"):
            target = str(node.get("operand") or node.get("name") or nid)
            if incoming:
                src = _expr_for(
                    str(incoming[0].get("from_id", "")),
                    str(incoming[0].get("from_param", "")),
                )
                lines.append(f"{target} := {src};")
            else:
                lines.append(f"// ORef {target}")
        else:
            btype = str(node.get("type") or kind).replace("_BLOCK", "")
            inst = str(node.get("operand") or node.get("name") or nid)
            args = []
            for w in incoming:
                tp = str(w.get("to_param", ""))
                src = _expr_for(str(w.get("from_id", "")), str(w.get("from_param", "")))
                args.append(f"{tp} := {src}" if tp else src)
            call_name = inst if inst != btype else btype
            lines.append(f"{call_name}({', '.join(args)}); // {btype}")

    return "\n".join(lines)


def sfc_routine_to_st(routine: RoutineInfo) -> str:
    """Convert an SFC ``RoutineInfo`` into a structured IEC 61131-3 ST listing."""
    lines = [f"// Sequential Function Chart: {routine.name}"]
    if routine.description.strip():
        lines.append(f"// {routine.description.strip()}")

    sfc = routine.sfc
    if sfc is None or sfc.is_empty:
        lines.append("// (empty SFC chart)")
        return "\n".join(lines)

    for step in sfc.steps:
        init_tag = " INITIAL" if step.initial else ""
        lines.append(f"\nSTEP {step.operand or step.id}{init_tag}:")
        for act in step.actions:
            qual = act.qualifier or "N"
            preset = f" ({act.preset})" if act.preset else ""
            lines.append(f"  ACTION [{qual}]{preset} {act.operand or act.id}:")
            if act.body:
                for bl in act.body.splitlines():
                    lines.append(f"    {bl}")
        lines.append("END_STEP;")

    for tr in sfc.transitions:
        cond = tr.condition.strip().rstrip(";").strip() or "TRUE"
        lines.append(f"\nTRANSITION {tr.operand or tr.id}:")
        lines.append(f"  IF {cond} THEN /* advance */; END_IF;")
        lines.append("END_TRANSITION;")

    for br in sfc.branches:
        legs = ", ".join(br.legs)
        lines.append(f"// BRANCH {br.id}: {br.branch_type} {br.branch_flow} [{legs}]")

    if sfc.stops:
        lines.append("// STOP: " + ", ".join(s.id for s in sfc.stops))

    if sfc.links:
        lines.append("// LINKS: " + ", ".join(f"{lk.from_id}->{lk.to_id}" for lk in sfc.links))

    return "\n".join(lines)
