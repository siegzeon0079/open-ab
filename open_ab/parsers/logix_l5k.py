"""RSLogix 5000 / Studio 5000 plain-text .L5K parser (IE_VER := 2.2+)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from open_ab.ir.model import (
    ControllerInfo,
    HardwareNode,
    ProgramInfo,
    ProjectIR,
    RoutineInfo,
    RungInfo,
    SfcActionInfo,
    SfcBranchInfo,
    SfcChartInfo,
    SfcLinkInfo,
    SfcStepInfo,
    SfcStopInfo,
    SfcTransitionInfo,
    TagInfo,
    TaskInfo,
)

_IE_VER_RE = re.compile(r"IE_VER\s*:=\s*([0-9.]+)")
_CONTROLLER_RE = re.compile(r"^CONTROLLER\s+([A-Za-z_][A-Za-z0-9_]*)\s*(?:\(([^)]*)\))?")
_MODULE_RE = re.compile(r"^MODULE\s+([A-Za-z_][A-Za-z0-9_]*)\s*(?:\(([^)]*)\))?")
_TASK_RE = re.compile(r"^TASK\s+([A-Za-z_][A-Za-z0-9_]*)\s*(?:\(([^)]*)\))?")
_PROGRAM_RE = re.compile(r"^PROGRAM\s+([A-Za-z_][A-Za-z0-9_]*)\s*(?:\(([^)]*)\))?")
_ROUTINE_RE = re.compile(r"^(ROUTINE|ST_ROUTINE|FBD_ROUTINE|SFC_ROUTINE)\s+([A-Za-z_][A-Za-z0-9_]*)")
_SFC_ITEM_RE = re.compile(r"^(STEP|TRANSITION|ACTION|BRANCH|STOP|LINK)\s*(?:\(([^)]*)\))?")
_TAG_LINE_RE = re.compile(
    r"^([A-Za-z_][A-Za-z0-9_]*)\s*:\s*([A-Za-z_][A-Za-z0-9_\[\]]*)(?:\s*\(([^)]*)\))?"
)
_RUNG_LINE_RE = re.compile(r"^(?:N\s*:)?\s*(.+?)\s*;\s*$")
_KV_RE = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)\s*:=\s*(?:\"([^\"]*)\"|([^,\)]+))")
_L5K_STR_SEG_RE = re.compile(r'"((?:\$.|[^"])*)"')
_L5K_ESC_RE = re.compile(r"\$([NnQq'\$RrLlTt])")
_L5K_ESC_MAP = {
    "n": "\n",
    "N": "\n",
    "q": '"',
    "Q": '"',
    "'": "'",
    "$": "$",
    "r": "\r",
    "R": "\r",
    "l": "\n",
    "L": "\n",
    "t": "\t",
    "T": "\t",
}
_FBD_ITEM_RE = re.compile(
    r"^(SHEET|IREF|OREF|ICON|OCON|WIRE|[A-Z0-9_]+_BLOCK)\s*(?:\(([^)]*)\))?"
)


def _decode_l5k_comment(lines: list[str]) -> str:
    """Extract and join quoted string segments from L5K ``RC:`` comment lines."""
    raw = "\n".join(lines)
    segments = _L5K_STR_SEG_RE.findall(raw)
    if not segments:
        return ""
    decoded = [
        _L5K_ESC_RE.sub(lambda m: _L5K_ESC_MAP.get(m.group(1), m.group(0)), seg)
        for seg in segments
    ]
    return "".join(decoded).strip("\r\n")


def _parse_attrs(attr_str: str | None) -> dict[str, str]:
    attrs: dict[str, str] = {}
    if not attr_str:
        return attrs
    for match in _KV_RE.finditer(attr_str):
        key = match.group(1)
        val = match.group(2) if match.group(2) is not None else match.group(3).strip()
        attrs[key] = val
    return attrs


def _parse_float(val: str | None) -> float | None:
    if not val:
        return None
    try:
        return float(val)
    except ValueError:
        return None


def _parse_int(val: str | None) -> int | None:
    if not val:
        return None
    try:
        return int(val)
    except ValueError:
        return None


def parse_l5k(data: bytes | str, source_name: str = "") -> ProjectIR:
    """Parse a plain-text .L5K file (IE_VER := 2.2+) into ProjectIR."""
    if isinstance(data, bytes):
        text = data.decode("utf-8-sig", errors="replace")
    else:
        text = data.lstrip("\ufeff")

    ie_ver = ""
    ie_match = _IE_VER_RE.search(text)
    if ie_match:
        ie_ver = ie_match.group(1)

    ctrl_name = Path(source_name).stem if source_name else "L5K_Controller"
    ctrl_attrs: dict[str, str] = {}
    tasks: list[TaskInfo] = []
    hardware: list[HardwareNode] = []
    tags: list[TagInfo] = []
    programs: list[ProgramInfo] = []

    current_program: ProgramInfo | None = None
    current_task: TaskInfo | None = None
    current_routine: RoutineInfo | None = None
    in_tag_block = False
    in_module = False
    in_fbd_sheet = "1"
    in_rc = False
    rc_buf: list[str] = []
    pending_comment = ""
    rung_buf: list[str] = []
    in_ctrl_header = False
    ctrl_buf: list[str] = []

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith(("//", "(*")):
            continue

        # Multi-line CONTROLLER (...) header continuation
        if in_ctrl_header:
            ctrl_buf.append(line)
            if ")" in _L5K_STR_SEG_RE.sub("", line):
                in_ctrl_header = False
                joined = " ".join(ctrl_buf)
                close_idx = joined.rfind(")")
                ctrl_attrs = _parse_attrs(joined[:close_idx] if close_idx >= 0 else joined)
                ctrl_buf.clear()
            continue

        # End markers
        if line == "END_TAG":
            in_tag_block = False
            continue
        if line == "END_MODULE":
            in_module = False
            continue
        if line == "END_TASK":
            current_task = None
            continue
        if line in ("END_ROUTINE", "END_ST_ROUTINE", "END_FBD_ROUTINE", "END_SFC_ROUTINE"):
            if current_routine is not None and current_program is not None:
                current_program.routines.append(current_routine)
            current_routine = None
            in_rc = False
            rc_buf.clear()
            pending_comment = ""
            rung_buf.clear()
            continue
        if line == "END_PROGRAM":
            if current_program is not None:
                programs.append(current_program)
            current_program = None
            continue
        if line == "END_SHEET":
            continue

        # Routine bodies
        if current_routine is not None:
            if current_routine.language == "RLL":
                if in_rc:
                    rc_buf.append(line)
                    if line.endswith(";"):
                        in_rc = False
                        pending_comment = _decode_l5k_comment(rc_buf)
                        rc_buf.clear()
                    continue
                if line.startswith("RC:"):
                    after = line[3:].strip()
                    rc_buf = [after]
                    if after.endswith(";"):
                        pending_comment = _decode_l5k_comment(rc_buf)
                        rc_buf.clear()
                        in_rc = False
                    else:
                        in_rc = True
                    continue
                if rung_buf or line.startswith("N:"):
                    part = line[2:].strip() if (not rung_buf and line.startswith("N:")) else line
                    rung_buf.append(part)
                    if line.endswith(";"):
                        nt = " ".join(p for p in rung_buf if p).strip()
                        if nt and not nt.startswith('"'):
                            current_routine.rungs.append(
                                RungInfo(
                                    number=len(current_routine.rungs),
                                    neutral_text=nt,
                                    comment=pending_comment,
                                    source=source_name,
                                    dialect="logix",
                                )
                            )
                        pending_comment = ""
                        rung_buf.clear()
                    continue
                if line.startswith('"'):
                    continue
                rm = _RUNG_LINE_RE.match(line)
                if rm:
                    nt = rm.group(1).strip() + ";"
                    current_routine.rungs.append(
                        RungInfo(
                            number=len(current_routine.rungs),
                            neutral_text=nt,
                            comment=pending_comment,
                            source=source_name,
                            dialect="logix",
                        )
                    )
                    pending_comment = ""
            elif current_routine.language == "ST":
                current_routine.st_lines.append(line)
            elif current_routine.language == "FBD":
                if line.startswith("END_"):
                    continue
                fm = _FBD_ITEM_RE.match(line)
                if fm:
                    kind = fm.group(1)
                    attrs = _parse_attrs(fm.group(2))
                    if kind == "SHEET":
                        in_fbd_sheet = attrs.get("Number", in_fbd_sheet)
                    elem: dict[str, Any] = {"kind": kind, "sheet": in_fbd_sheet}
                    elem.update(attrs)
                    current_routine.fbd_elements.append(elem)
            elif current_routine.language == "SFC":
                if line.startswith("END_"):
                    continue
                if current_routine.sfc is None:
                    current_routine.sfc = SfcChartInfo()
                sm = _SFC_ITEM_RE.match(line)
                if sm:
                    skind = sm.group(1)
                    sattrs = _parse_attrs(sm.group(2))
                    if skind == "STEP":
                        init_val = sattrs.get("InitialStep", sattrs.get("Initial", "false"))
                        current_routine.sfc.steps.append(
                            SfcStepInfo(
                                id=sattrs.get("ID", str(len(current_routine.sfc.steps))),
                                operand=sattrs.get("Operand", sattrs.get("Name", "")),
                                initial=init_val.strip().lower() in ("true", "1", "yes"),
                            )
                        )
                    elif skind == "ACTION":
                        action = SfcActionInfo(
                            id=sattrs.get("ID", ""),
                            operand=sattrs.get("Operand", sattrs.get("Name", "")),
                            qualifier=sattrs.get("Qualifier", "N") or "N",
                            preset=sattrs.get("Preset", ""),
                            body=sattrs.get("Body", ""),
                        )
                        if current_routine.sfc.steps:
                            current_routine.sfc.steps[-1].actions.append(action)
                    elif skind == "TRANSITION":
                        current_routine.sfc.transitions.append(
                            SfcTransitionInfo(
                                id=sattrs.get("ID", str(len(current_routine.sfc.transitions))),
                                operand=sattrs.get("Operand", sattrs.get("Name", "")),
                                condition=sattrs.get("Condition", ""),
                            )
                        )
                    elif skind == "BRANCH":
                        legs_raw = sattrs.get("Legs", "")
                        legs = [
                            lg.strip()
                            for lg in legs_raw.replace(";", ",").split(",")
                            if lg.strip()
                        ]
                        current_routine.sfc.branches.append(
                            SfcBranchInfo(
                                id=sattrs.get("ID", str(len(current_routine.sfc.branches))),
                                branch_type=sattrs.get("BranchType", "Selection") or "Selection",
                                branch_flow=sattrs.get("BranchFlow", "Diverge") or "Diverge",
                                legs=legs,
                            )
                        )
                    elif skind == "STOP":
                        current_routine.sfc.stops.append(
                            SfcStopInfo(id=sattrs.get("ID", str(len(current_routine.sfc.stops))))
                        )
                    elif skind == "LINK":
                        fid = sattrs.get("FromID", sattrs.get("From", ""))
                        tid = sattrs.get("ToID", sattrs.get("To", ""))
                        if fid and tid:
                            current_routine.sfc.links.append(SfcLinkInfo(from_id=fid, to_id=tid))
            continue

        # Tag block
        if in_tag_block:
            if ":=" in line and ":" not in line.split(":=", 1)[0]:
                continue
            tm = _TAG_LINE_RE.match(line)
            if tm:
                tname = tm.group(1)
                tdtype = tm.group(2)
                tattrs = _parse_attrs(tm.group(3))
                scope = current_program.name if current_program is not None else "Controller"
                tags.append(
                    TagInfo(
                        name=tname,
                        data_type=tdtype,
                        scope=scope,
                        description=tattrs.get("Description", ""),
                        alias_for=tattrs.get("AliasFor", ""),
                        external_access=tattrs.get("ExternalAccess", ""),
                    )
                )
            continue

        if in_module:
            continue

        # Inside TASK: scheduled program names
        if current_task is not None:
            pname = line.rstrip(";").strip()
            if pname and re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", pname):
                current_task.scheduled_programs.append(pname)
            continue

        # Top-level / program-level keywords
        cm = _CONTROLLER_RE.match(line)
        if cm:
            ctrl_name = cm.group(1)
            if cm.group(2) is not None:
                ctrl_attrs = _parse_attrs(cm.group(2))
            elif "(" in line:
                ctrl_buf = [line.split("(", 1)[1]]
                in_ctrl_header = True
            else:
                ctrl_attrs = {}
            continue

        if line == "TAG":
            in_tag_block = True
            continue

        mm = _MODULE_RE.match(line)
        if mm:
            mname = mm.group(1)
            mattrs = _parse_attrs(mm.group(2))
            cat = mattrs.get("CatalogNumber", "")
            is_safety = (
                "safety" in mname.lower()
                or mattrs.get("Class", "").lower() == "safety"
                or "1791DS" in cat.upper()
            )
            hardware.append(
                HardwareNode(
                    name=mname,
                    catalog_number=cat,
                    category="SAFETY" if is_safety else "DEVICE",
                    vendor=mattrs.get("Vendor", "Rockwell Automation"),
                    parent=mattrs.get("Parent", ""),
                    rack_slot_addr=mattrs.get("Slot", mattrs.get("Address", "-")),
                    firmware=mattrs.get("Major", ""),
                    is_safety=is_safety,
                )
            )
            in_module = True
            continue

        tkm = _TASK_RE.match(line)
        if tkm:
            tkname = tkm.group(1)
            tkattrs = _parse_attrs(tkm.group(2))
            tktype = tkattrs.get("Type", "CONTINUOUS").upper()
            is_safety = tkattrs.get("Class", "").lower() == "safety" or tktype == "SAFETY"
            task = TaskInfo(
                name=tkname,
                task_type=tktype,
                rate_ms=_parse_float(tkattrs.get("Rate")),
                priority=_parse_int(tkattrs.get("Priority")),
                watchdog_ms=_parse_float(tkattrs.get("Watchdog")),
                is_safety=is_safety,
            )
            tasks.append(task)
            current_task = task
            continue

        pm = _PROGRAM_RE.match(line)
        if pm:
            pname = pm.group(1)
            pattrs = _parse_attrs(pm.group(2))
            current_program = ProgramInfo(
                name=pname,
                main_routine=pattrs.get("Main", ""),
                description=pattrs.get("Description", ""),
                is_safety=pattrs.get("Class", "").lower() == "safety",
            )
            continue

        rtm = _ROUTINE_RE.match(line)
        if rtm:
            rkind, rname = rtm.group(1), rtm.group(2)
            lang = {
                "ROUTINE": "RLL",
                "ST_ROUTINE": "ST",
                "FBD_ROUTINE": "FBD",
                "SFC_ROUTINE": "SFC",
            }[rkind]
            current_routine = RoutineInfo(
                name=rname,
                language=lang,
                program=current_program.name if current_program is not None else "",
                sfc=SfcChartInfo() if lang == "SFC" else None,
            )
            in_rc = False
            rc_buf.clear()
            pending_comment = ""
            rung_buf.clear()
            continue

    # Link tasks to programs
    prog_to_task: dict[str, TaskInfo] = {}
    for task in tasks:
        for sp in task.scheduled_programs:
            prog_to_task[sp] = task
    for prog in programs:
        task_ref = prog_to_task.get(prog.name)
        if task_ref is not None:
            prog.task = task_ref.name
            if task_ref.is_safety:
                prog.is_safety = True

    major_rev = ctrl_attrs.get("Major", "")
    minor_rev = ctrl_attrs.get("Minor", "")
    if major_rev:
        minor_int = _parse_int(minor_rev)
        software_version = (
            f"{major_rev}.{minor_int:02d}" if minor_int is not None else f"{major_rev}.00"
        )
    else:
        software_version = ie_ver

    controller = ControllerInfo(
        name=ctrl_name,
        processor_type=ctrl_attrs.get("ProcessorType", ""),
        family="ControlLogix",
        software_version=software_version,
        major_rev=major_rev,
        minor_rev=minor_rev,
        description=ctrl_attrs.get("Description", ""),
    )

    metadata: dict[str, Any] = {}
    if ie_ver:
        metadata["ie_ver"] = ie_ver

    return ProjectIR(
        source_name=source_name,
        format_id="l5k",
        controller=controller,
        tasks=tasks,
        programs=programs,
        tags=tags,
        hardware=hardware,
        metadata=metadata,
    )
