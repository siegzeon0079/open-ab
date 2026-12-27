"""Cross-reference engine mapping tags/addresses to RLL, ST, FBD, and HMI locations."""

from __future__ import annotations

import re

from open_ab.ir.model import CrossRefEntry, ProjectIR, RoutineInfo

_RLL_KEYWORDS = frozenset(
    {
        "SOR",
        "BST",
        "NXB",
        "BND",
        "EOR",
        "NOP",
        "AFI",
        "END",
        "TND",
        "MCR",
        "RET",
        "LBL",
        "JMP",
    }
)

_WRITE_SINGLE_OP = frozenset(
    {
        "OTE",
        "OTL",
        "OTU",
        "RES",
        "CLR",
        "TON",
        "TOF",
        "RTO",
        "CTU",
        "CTD",
        "MSO",
        "MSF",
        "MAM",
        "MAJ",
        "MAS",
        "MAH",
        "MAW",
        "MAR",
        "MAFR",
        "MGS",
        "SQO",
    }
)

_DEST_LAST_OP = frozenset(
    {
        "MOV",
        "ADD",
        "SUB",
        "MUL",
        "DIV",
        "MOD",
        "SQR",
        "ABS",
        "NEG",
        "NOT",
        "AND",
        "OR",
        "XOR",
        "COP",
        "CPS",
        "CPW",
        "FLL",
        "SCP",
        "CPT",
        "MVM",
    }
)

_CALL_OP = frozenset({"JSR", "SBR", "FOR"})

_ST_KEYWORDS = frozenset(
    {
        "IF",
        "THEN",
        "ELSIF",
        "ELSE",
        "END_IF",
        "FOR",
        "TO",
        "BY",
        "DO",
        "END_FOR",
        "WHILE",
        "END_WHILE",
        "REPEAT",
        "UNTIL",
        "END_REPEAT",
        "CASE",
        "OF",
        "END_CASE",
        "RETURN",
        "EXIT",
        "AND",
        "OR",
        "XOR",
        "NOT",
        "MOD",
        "TRUE",
        "FALSE",
        "VAR",
        "END_VAR",
        "VAR_INPUT",
        "VAR_OUTPUT",
        "VAR_IN_OUT",
    }
)

_LOGIX_CALL_RE = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*\(([^()]*)\)")
_SLC_ADDR_RE = re.compile(r"^(?:[IOBTCRNFAS]\d*:\d+(?:/\d+)?(?:\.\w+)?|[A-Za-z_][A-Za-z0-9_.:[\]]*)$")
_NUMERIC_RE = re.compile(r"^[+-]?(?:\d+(?:\.\d+)?|0x[0-9a-fA-F]+)$")
_IDENT_RE = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*)\b")
_ST_LINE_CMT_RE = re.compile(r"//.*$")
_ST_BLK_CMT_RE = re.compile(r"\(\*.*?\*\)")
_ST_STR_RE = re.compile(r"'[^']*'")
_ST_ASSIGN_RE = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_.\[\]]*)\s*:=(.*)$")
_ST_CALL_RE = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*\(")


def _is_operand_tag(tok: str) -> bool:
    t = tok.strip()
    if not t or t in {"?", "-", "0", "1"}:
        return False
    if _NUMERIC_RE.match(t):
        return False
    if t.startswith(("#", "'", '"')):
        return False
    if t.upper() in _RLL_KEYWORDS:
        return False
    # Ignore timer presets / bases like 0.01, 1.0, 0.001 or hex literals
    if t.startswith(("16#", "2#")):
        return False
    return bool(_SLC_ADDR_RE.match(t))


def _classify_operand(mnemonic: str, idx: int, total: int, aoi_names: set[str]) -> str:
    op = mnemonic.upper()
    if op in _CALL_OP or mnemonic in aoi_names:
        return "CALL"
    if op in _WRITE_SINGLE_OP:
        return "WRITE" if idx == 0 else "READ"
    if op in _DEST_LAST_OP:
        if op in {"COP", "CPS", "CPW", "FLL"} and total >= 2 and idx == 1:
            return "WRITE"
        if op == "SCP" and total >= 6 and idx == 5:
            return "WRITE"
        if op in {"MOV", "ABS", "NEG", "NOT", "SQR"} and total >= 2 and idx == total - 1:
            return "WRITE"
        if op in {"ADD", "SUB", "MUL", "DIV", "MOD", "AND", "OR", "XOR"} and idx == total - 1:
            return "WRITE"
        if op == "CPT" and idx == 0:
            return "WRITE"
        return "READ"
    return "READ"


def _extract_rll_entries(
    neutral_text: str,
    location: str,
    aoi_names: set[str],
    entries: list[CrossRefEntry],
) -> None:
    text = neutral_text.strip().rstrip(";")
    if not text:
        return

    # Logix style: OP(arg1, arg2)
    logix_matches = list(_LOGIX_CALL_RE.finditer(text))
    if logix_matches:
        for match in logix_matches:
            mnemonic = match.group(1)
            if mnemonic.upper() in _RLL_KEYWORDS:
                continue
            raw_args = match.group(2).strip()
            if not raw_args:
                if mnemonic in aoi_names:
                    entries.append(
                        CrossRefEntry(
                            tag=mnemonic,
                            location=location,
                            access="CALL",
                            instruction=mnemonic,
                            source="RLL",
                        )
                    )
                continue
            args = [a.strip() for a in raw_args.split(",") if a.strip()]
            for idx, arg in enumerate(args):
                if not _is_operand_tag(arg):
                    continue
                if mnemonic.upper() == "JSR" and idx == 0:
                    access = "CALL"
                else:
                    access = _classify_operand(mnemonic, idx, len(args), aoi_names)
                entries.append(
                    CrossRefEntry(
                        tag=arg,
                        location=location,
                        access=access,
                        instruction=mnemonic,
                        source="RLL",
                    )
                )
        return

    # SLC/RSLogix 500 style: SOR XIC I:0/0 BST ... TON T4:0 0.01 500 0 ... EOR
    tokens = text.replace("[", " ").replace("]", " ").replace(",", " ").split()
    current_op: str | None = None
    operands: list[str] = []

    def flush() -> None:
        if current_op is None:
            return
        for idx, arg in enumerate(operands):
            if not _is_operand_tag(arg):
                continue
            access = _classify_operand(current_op, idx, len(operands), aoi_names)
            entries.append(
                CrossRefEntry(
                    tag=arg,
                    location=location,
                    access=access,
                    instruction=current_op,
                    source="RLL",
                )
            )

    # Instruction mnemonics are uppercase ASCII 2-4 chars (XIC, OTE, TON, SCP, SQO, etc.)
    for tok in tokens:
        up = tok.upper()
        if up in _RLL_KEYWORDS:
            flush()
            current_op = None
            operands = []
            continue
        if re.fullmatch(r"[A-Z]{2,4}", tok) and ":" not in tok and "/" not in tok:
            flush()
            current_op = up
            operands = []
        elif current_op is not None:
            operands.append(tok)
    flush()


def _extract_st_entries(
    routine: RoutineInfo,
    location_prefix: str,
    known_tags: set[str],
    aoi_names: set[str],
    entries: list[CrossRefEntry],
) -> None:
    for line_no, raw_line in enumerate(routine.st_lines, start=1):
        line = _ST_LINE_CMT_RE.sub("", raw_line)
        line = _ST_BLK_CMT_RE.sub("", line)
        line = _ST_STR_RE.sub("", line)
        if not line.strip():
            continue
        loc = f"{location_prefix}:Line {line_no}"

        assign = _ST_ASSIGN_RE.match(line)
        if assign:
            lhs = assign.group(1).strip()
            rhs = assign.group(2)
            base_lhs = lhs.split("[", 1)[0]
            if base_lhs in known_tags or base_lhs.split(".", 1)[0] in known_tags or not known_tags:
                entries.append(
                    CrossRefEntry(
                        tag=base_lhs,
                        location=loc,
                        access="WRITE",
                        instruction=":=",
                        source="ST",
                    )
                )
            search_text = rhs
        else:
            search_text = line

        for call_m in _ST_CALL_RE.finditer(search_text):
            callee = call_m.group(1)
            if callee in aoi_names:
                entries.append(
                    CrossRefEntry(
                        tag=callee,
                        location=loc,
                        access="CALL",
                        instruction=callee,
                        source="ST",
                    )
                )

        seen_on_line: set[str] = set()
        for ident_m in _IDENT_RE.finditer(search_text):
            ident = ident_m.group(1)
            if ident.upper() in _ST_KEYWORDS or ident in aoi_names:
                continue
            base = ident.split(".", 1)[0]
            if ident in seen_on_line:
                continue
            if ident in known_tags or base in known_tags:
                seen_on_line.add(ident)
                entries.append(
                    CrossRefEntry(
                        tag=ident,
                        location=loc,
                        access="READ",
                        instruction="ST",
                        source="ST",
                    )
                )


def _extract_fbd_entries(
    routine: RoutineInfo,
    location_prefix: str,
    known_tags: set[str],
    entries: list[CrossRefEntry],
) -> None:
    for idx, elem in enumerate(routine.fbd_elements):
        elem_type = str(elem.get("type") or elem.get("kind") or "BLOCK").upper()
        loc = f"{location_prefix}:FBD#{idx}"
        operand = elem.get("operand") or elem.get("tag") or elem.get("target")
        if isinstance(operand, str) and _is_operand_tag(operand):
            if "OREF" in elem_type or elem.get("access") == "WRITE":
                access = "WRITE"
            elif "IREF" in elem_type or elem.get("access") == "READ":
                access = "READ"
            else:
                access = "CALL"
            entries.append(
                CrossRefEntry(
                    tag=operand.strip(),
                    location=loc,
                    access=access,
                    instruction=elem_type,
                    source="FBD",
                )
            )
        for key, access in (("inputs", "READ"), ("outputs", "WRITE")):
            refs = elem.get(key)
            if isinstance(refs, list):
                for ref in refs:
                    if isinstance(ref, str) and _is_operand_tag(ref):
                        base = ref.split(".", 1)[0]
                        if not known_tags or ref in known_tags or base in known_tags:
                            entries.append(
                                CrossRefEntry(
                                    tag=ref.strip(),
                                    location=loc,
                                    access=access,
                                    instruction=elem_type,
                                    source="FBD",
                                )
                            )


def _extract_sfc_entries(
    routine: RoutineInfo,
    location_prefix: str,
    known_tags: set[str],
    entries: list[CrossRefEntry],
) -> None:
    sfc = routine.sfc
    if sfc is None:
        return
    for step in sfc.steps:
        step_loc = f"{location_prefix}:Step {step.operand or step.id}"
        if step.operand and _is_operand_tag(step.operand):
            entries.append(
                CrossRefEntry(
                    tag=step.operand.strip(),
                    location=step_loc,
                    access="WRITE",
                    instruction="STEP",
                    source="SFC",
                )
            )
        for act in step.actions:
            act_loc = f"{step_loc}:Action {act.operand or act.id}"
            if act.operand and _is_operand_tag(act.operand):
                entries.append(
                    CrossRefEntry(
                        tag=act.operand.strip(),
                        location=act_loc,
                        access="WRITE",
                        instruction=f"ACTION:{act.qualifier or 'N'}",
                        source="SFC",
                    )
                )
            if act.body:
                cleaned = _ST_LINE_CMT_RE.sub("", act.body)
                cleaned = _ST_BLK_CMT_RE.sub("", cleaned)
                cleaned = _ST_STR_RE.sub("", cleaned)
                for raw_line in cleaned.splitlines():
                    assign = _ST_ASSIGN_RE.match(raw_line)
                    if assign:
                        lhs = assign.group(1).strip().split("[", 1)[0]
                        if lhs and _is_operand_tag(lhs):
                            entries.append(
                                CrossRefEntry(
                                    tag=lhs,
                                    location=act_loc,
                                    access="WRITE",
                                    instruction=":=",
                                    source="SFC",
                                )
                            )
                        rhs = assign.group(2)
                    else:
                        rhs = raw_line
                    seen_line: set[str] = set()
                    for ident_m in _IDENT_RE.finditer(rhs):
                        ident = ident_m.group(1)
                        if ident.upper() in _ST_KEYWORDS or ident in seen_line:
                            continue
                        base = ident.split(".", 1)[0]
                        if not known_tags or ident in known_tags or base in known_tags:
                            seen_line.add(ident)
                            entries.append(
                                CrossRefEntry(
                                    tag=ident,
                                    location=act_loc,
                                    access="READ",
                                    instruction="ACTION_ST",
                                    source="SFC",
                                )
                            )
    for tr in sfc.transitions:
        tr_loc = f"{location_prefix}:Transition {tr.operand or tr.id}"
        if tr.operand and _is_operand_tag(tr.operand):
            entries.append(
                CrossRefEntry(
                    tag=tr.operand.strip(),
                    location=tr_loc,
                    access="READ",
                    instruction="TRANSITION",
                    source="SFC",
                )
            )
        if tr.condition:
            cleaned = _ST_LINE_CMT_RE.sub("", tr.condition)
            cleaned = _ST_BLK_CMT_RE.sub("", cleaned)
            cleaned = _ST_STR_RE.sub("", cleaned)
            seen_tr: set[str] = set()
            for ident_m in _IDENT_RE.finditer(cleaned):
                ident = ident_m.group(1)
                if ident.upper() in _ST_KEYWORDS or ident in seen_tr:
                    continue
                base = ident.split(".", 1)[0]
                if not known_tags or ident in known_tags or base in known_tags:
                    seen_tr.add(ident)
                    entries.append(
                        CrossRefEntry(
                            tag=ident,
                            location=tr_loc,
                            access="READ",
                            instruction="CONDITION",
                            source="SFC",
                        )
                    )


def _extract_routine_entries(
    routine: RoutineInfo,
    owner: str,
    known_tags: set[str],
    aoi_names: set[str],
    entries: list[CrossRefEntry],
) -> None:
    prefix = f"{owner}.{routine.name}" if owner else routine.name
    for rung in routine.rungs:
        loc = f"{prefix}:Rung {rung.number}"
        _extract_rll_entries(rung.neutral_text, loc, aoi_names, entries)
    if routine.st_lines:
        _extract_st_entries(routine, prefix, known_tags, aoi_names, entries)
    if routine.sfc is not None and not routine.sfc.is_empty:
        _extract_sfc_entries(routine, prefix, known_tags, entries)
    elif routine.fbd_elements:
        _extract_fbd_entries(routine, prefix, known_tags, entries)


def build_xref(ir: ProjectIR) -> list[CrossRefEntry]:
    """Build cross-reference entries linking tags to RLL, ST, FBD, and HMI locations."""
    entries: list[CrossRefEntry] = []
    seen_xref: set[tuple[str, str, str]] = set()
    for existing in ir.xref:
        if existing.source == "XRefs.Dat":
            key = (existing.tag.lower(), existing.location.lower(), existing.access.upper())
            if key not in seen_xref:
                seen_xref.add(key)
                entries.append(existing)
    known_tags: set[str] = {t.name for t in ir.tags if t.name}
    for aoi in ir.aois:
        for param in aoi.parameters:
            if param.name:
                known_tags.add(param.name)
        for local in aoi.local_tags:
            if local.name:
                known_tags.add(local.name)
    aoi_names: set[str] = {a.name for a in ir.aois if a.name}

    for prog in ir.programs:
        for routine in prog.routines:
            _extract_routine_entries(routine, prog.name, known_tags, aoi_names, entries)

    for aoi in ir.aois:
        owner = f"AOI:{aoi.name}"
        for routine in aoi.routines:
            _extract_routine_entries(routine, owner, known_tags, aoi_names, entries)

    for screen in ir.hmi_screens:
        seen_screen_tags: set[str] = set()
        for widget in screen.widgets:
            for raw_ref in widget.tag_refs:
                ref = _normalize_hmi_ref(raw_ref)
                if not ref:
                    continue
                seen_screen_tags.add(ref)
                entries.append(
                    CrossRefEntry(
                        tag=ref,
                        location=f"HMI:{screen.name}:{widget.name}",
                        access="READ",
                        instruction=widget.widget_type or "HMI",
                        source="HMI",
                    )
                )
        for raw_ref in screen.tag_refs:
            ref = _normalize_hmi_ref(raw_ref)
            if not ref or ref in seen_screen_tags:
                continue
            entries.append(
                CrossRefEntry(
                    tag=ref,
                    location=f"HMI:{screen.name}",
                    access="READ",
                    instruction="HMI_TAG",
                    source="HMI",
                )
            )

    # Drive cross-references (PLC <-> VFD parameter overrides & drive-linked tags)
    for drive in ir.drives:
        drive_prefix = drive.name.lower()
        for diff in drive.diffs:
            entries.append(
                CrossRefEntry(
                    tag=f"{drive.name}.{diff.name}" if diff.name else f"{drive.name}.P{diff.param_number}",
                    location=f"Drive:{drive.name}:{diff.param_number}",
                    access="WRITE",
                    instruction="VFD_PARAM",
                    source="DRIVE",
                )
            )
        for tag in ir.tags:
            if tag.name and drive_prefix and tag.name.lower().startswith(drive_prefix.split("_", 1)[0]):
                entries.append(
                    CrossRefEntry(
                        tag=tag.name,
                        location=f"Drive:{drive.name}",
                        access="READ",
                        instruction="VFD_TAG",
                        source="DRIVE",
                    )
                )

    return entries


_HMI_EXPR_RE = re.compile(r"\{(?:::)?\[[^\]]+\](?:Program:[^.}]+?\.)?([^}\s]+)\}")


def _normalize_hmi_ref(raw_ref: str) -> str:
    clean = raw_ref.strip()
    if not clean:
        return ""
    m = _HMI_EXPR_RE.search(clean)
    if m:
        return m.group(1).strip()
    return clean
