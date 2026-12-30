"""Studio 5000 / RSLogix 5000 .L5X XML parser."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from open_ab.containers.limits import parse_xml_safe
from open_ab.ir.model import (
    AoiInfo,
    ControllerInfo,
    HardwareNode,
    MotionAxisInfo,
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

_AXIS_TYPES = {
    "AXIS_CIP_DRIVE",
    "AXIS_VIRTUAL",
    "AXIS_SERVO",
    "AXIS_SERVO_DRIVE",
    "AXIS_GENERIC",
    "AXIS_GENERIC_DRIVE",
}

_MOTION_INSTRUCTIONS = (
    "MSO",
    "MSF",
    "MASD",
    "MASR",
    "MDO",
    "MDF",
    "MAS",
    "MAH",
    "MAJ",
    "MAM",
    "MAG",
    "MCD",
    "MRP",
    "MAFR",
    "MAT",
    "MAW",
    "MDOC",
    "MAAT",
    "MAHD",
    "MDAC",
    "MDS",
    "MCCD",
    "MCSV",
)

_MOTION_CALL_RE = re.compile(
    r"\b(" + "|".join(_MOTION_INSTRUCTIONS) + r")\s*\(\s*([A-Za-z_][A-Za-z0-9_]*)"
)

_SAFETY_CATALOG_RE = re.compile(
    r"(1791DS|1734-(?:IB8S|OB8S|IE4S|OW4S)|1756-L\w*S\b|5069-L\w*S\b|1756-RM\w*S)",
    re.IGNORECASE,
)


def _strip_ns(tag: str) -> str:
    if "}" in tag:
        return tag.split("}", 1)[1]
    return tag


def _child_text(el: ET.Element, child_name: str) -> str:
    for child in el:
        if _strip_ns(child.tag) == child_name:
            return (child.text or "").strip()
    return ""


def _find_child(el: ET.Element, child_name: str) -> ET.Element | None:
    for child in el:
        if _strip_ns(child.tag) == child_name:
            return child
    return None


def _find_children(el: ET.Element, child_name: str) -> list[ET.Element]:
    return [c for c in el if _strip_ns(c.tag) == child_name]


def _find_descendant(el: ET.Element, name: str) -> ET.Element | None:
    for node in el.iter():
        if _strip_ns(node.tag) == name:
            return node
    return None


def _infer_family(processor_type: str, has_safety_task: bool = False) -> str:
    pt = processor_type.upper()
    if has_safety_task or re.search(r"1756-L\w*S\b|5069-L\w*S\b|1769-L\w*S\b", pt):
        return "GuardLogix"
    if pt.startswith("1756-"):
        return "ControlLogix"
    if pt.startswith(("1769-", "5069-", "1768-")):
        return "CompactLogix"
    if pt:
        return "Logix 5000"
    return "ControlLogix"


def _infer_module_category(catalog: str, name: str, is_safety: bool) -> str:
    cat = catalog.upper()
    nm = name.upper()
    if "1756-L" in cat or "5069-L" in cat or "1769-L" in cat:
        return "CPU"
    if is_safety:
        return "SAFETY"
    if any(tok in cat for tok in ("2198-", "2094-", "2097-", "POWERFLEX", "25B-", "25C-")):
        return "DRIVE"
    if any(tok in cat for tok in ("EN2T", "EN3TR", "EN4TR", "EWEB", "CN2", "DHRIO", "SERCOS")):
        return "CP"
    if any(tok in cat for tok in ("IB", "OB", "IF", "OF", "IA", "OA", "OW", "IE", "OE", "IQ", "IR")):
        return "I/O"
    if "DRIVE" in nm or "KINETIX" in nm or "VFD" in nm:
        return "DRIVE"
    return "DEVICE"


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


def _parse_tag(el: ET.Element, scope: str) -> TagInfo:
    name = el.attrib.get("Name", "")
    data_type = el.attrib.get("DataType", "")
    alias_for = el.attrib.get("AliasFor", "")
    dimensions = el.attrib.get("Dimensions", "")
    external_access = el.attrib.get("ExternalAccess", "")
    cls = el.attrib.get("Class", "")
    is_safety = cls.lower() == "safety" or "safety" in el.attrib.get("Usage", "").lower()
    desc = _child_text(el, "Description")
    value = ""
    for data_el in _find_children(el, "Data"):
        fmt = data_el.attrib.get("Format", "")
        if fmt == "Decorated":
            dv = _find_descendant(data_el, "DataValue")
            if dv is not None and "Value" in dv.attrib:
                value = dv.attrib["Value"]
                break
        elif not value and (data_el.text or "").strip():
            value = (data_el.text or "").strip()
    return TagInfo(
        name=name,
        data_type=data_type,
        scope=scope,
        description=desc,
        alias_for=alias_for,
        value=value,
        dimensions=dimensions,
        is_safety=is_safety,
        external_access=external_access,
    )


def _parse_fbd_content(fbd_el: ET.Element) -> list[dict[str, Any]]:
    elements: list[dict[str, Any]] = []
    sheets = _find_children(fbd_el, "Sheet")
    target_containers = sheets if sheets else [fbd_el]
    for sheet in target_containers:
        sheet_num = sheet.attrib.get("Number", "1")
        if _strip_ns(sheet.tag) == "Sheet":
            elements.append({"kind": "SHEET", "number": sheet_num})
        for child in sheet:
            ctag = _strip_ns(child.tag)
            if ctag in ("IRef", "ORef", "ICon", "OCon"):
                elements.append(
                    {
                        "kind": ctag.upper(),
                        "sheet": sheet_num,
                        "id": child.attrib.get("ID", ""),
                        "operand": child.attrib.get("Operand", ""),
                        "name": child.attrib.get("Name", ""),
                        "x": _parse_float(child.attrib.get("X")) or 0.0,
                        "y": _parse_float(child.attrib.get("Y")) or 0.0,
                    }
                )
            elif ctag in ("Block", "AddOnInstruction", "Function", "JSR"):
                elements.append(
                    {
                        "kind": "BLOCK",
                        "sheet": sheet_num,
                        "id": child.attrib.get("ID", ""),
                        "type": child.attrib.get("Type", child.attrib.get("Name", ctag)),
                        "operand": child.attrib.get("Operand", ""),
                        "x": _parse_float(child.attrib.get("X")) or 0.0,
                        "y": _parse_float(child.attrib.get("Y")) or 0.0,
                    }
                )
            elif ctag == "Wire":
                elements.append(
                    {
                        "kind": "WIRE",
                        "sheet": sheet_num,
                        "from_id": child.attrib.get("FromID", ""),
                        "from_param": child.attrib.get("FromParam", ""),
                        "to_id": child.attrib.get("ToID", ""),
                        "to_param": child.attrib.get("ToParam", ""),
                    }
                )
    return elements


def _extract_st_content_text(parent: ET.Element | None) -> str:
    """Extract concatenated ST lines from a ``<STContent>`` element."""
    if parent is None:
        return ""
    st_el = _find_child(parent, "STContent")
    if st_el is None:
        return (parent.text or "").strip()
    indexed: list[tuple[int, str]] = []
    for idx, line_el in enumerate(_find_children(st_el, "Line")):
        lnum = _parse_int(line_el.attrib.get("Number"))
        indexed.append((idx if lnum is None else lnum, (line_el.text or "").strip("\r\n")))
    indexed.sort(key=lambda item: item[0])
    return "\n".join(text.rstrip() for _, text in indexed).strip()


def _parse_sfc_content(sfc_el: ET.Element) -> SfcChartInfo:
    """Parse Studio 5000 ``<SFCContent>`` into a structured :class:`SfcChartInfo`."""
    steps: list[SfcStepInfo] = []
    transitions: list[SfcTransitionInfo] = []
    branches: list[SfcBranchInfo] = []
    stops: list[SfcStopInfo] = []
    links: list[SfcLinkInfo] = []

    for node in sfc_el:
        ntag = _strip_ns(node.tag)
        if ntag == "Step":
            step_id = node.attrib.get("ID", "")
            step_op = node.attrib.get("Operand", node.attrib.get("Name", ""))
            init_raw = node.attrib.get("InitialStep", node.attrib.get("Initial", "false"))
            initial = init_raw.strip().lower() in ("true", "1", "yes")
            actions: list[SfcActionInfo] = []
            for act_el in _find_children(node, "Action"):
                body_el = _find_child(act_el, "Body")
                body_text = _extract_st_content_text(body_el)
                actions.append(
                    SfcActionInfo(
                        id=act_el.attrib.get("ID", ""),
                        operand=act_el.attrib.get("Operand", act_el.attrib.get("Name", "")),
                        qualifier=act_el.attrib.get("Qualifier", "N") or "N",
                        preset=act_el.attrib.get("Preset", ""),
                        body=body_text,
                    )
                )
            steps.append(
                SfcStepInfo(
                    id=step_id,
                    operand=step_op,
                    initial=initial,
                    actions=actions,
                )
            )
        elif ntag == "Transition":
            cond_el = _find_child(node, "Condition")
            cond_text = _extract_st_content_text(cond_el)
            transitions.append(
                SfcTransitionInfo(
                    id=node.attrib.get("ID", ""),
                    operand=node.attrib.get("Operand", node.attrib.get("Name", "")),
                    condition=cond_text,
                )
            )
        elif ntag == "Branch":
            legs: list[str] = []
            for leg_el in _find_children(node, "Leg"):
                leg_id = leg_el.attrib.get("ID", "")
                if leg_id:
                    legs.append(leg_id)
            branches.append(
                SfcBranchInfo(
                    id=node.attrib.get("ID", ""),
                    branch_type=node.attrib.get("BranchType", "Selection") or "Selection",
                    branch_flow=node.attrib.get("BranchFlow", "Diverge") or "Diverge",
                    legs=legs,
                )
            )
        elif ntag == "Stop":
            stops.append(SfcStopInfo(id=node.attrib.get("ID", "")))
        elif ntag == "DirectedLink":
            from_id = node.attrib.get("FromID", "")
            to_id = node.attrib.get("ToID", "")
            if from_id and to_id:
                links.append(SfcLinkInfo(from_id=from_id, to_id=to_id))

    return SfcChartInfo(
        steps=steps,
        transitions=transitions,
        branches=branches,
        stops=stops,
        links=links,
    )


def _parse_routine(el: ET.Element, program_name: str, source_name: str) -> RoutineInfo:
    name = el.attrib.get("Name", "UnnamedRoutine")
    lang = el.attrib.get("Type", "RLL").upper()
    desc = _child_text(el, "Description")
    rungs: list[RungInfo] = []
    st_lines: list[str] = []
    fbd_elements: list[dict[str, Any]] = []
    sfc: SfcChartInfo | None = None

    rll_el = _find_child(el, "RLLContent")
    if rll_el is not None:
        lang = "RLL"
        for idx, rung_el in enumerate(_find_children(rll_el, "Rung")):
            num = _parse_int(rung_el.attrib.get("Number"))
            if num is None:
                num = idx
            comment = _child_text(rung_el, "Comment")
            text = _child_text(rung_el, "Text")
            rungs.append(
                RungInfo(
                    number=num,
                    neutral_text=text,
                    comment=comment,
                    source=source_name,
                    dialect="logix",
                )
            )

    st_el = _find_child(el, "STContent")
    if st_el is not None:
        lang = "ST"
        indexed: list[tuple[int, str]] = []
        for idx, line_el in enumerate(_find_children(st_el, "Line")):
            lnum = _parse_int(line_el.attrib.get("Number"))
            if lnum is None:
                lnum = idx
            indexed.append((lnum, (line_el.text or "").strip("\r\n")))
        indexed.sort(key=lambda item: item[0])
        st_lines = [text for _, text in indexed]

    fbd_el = _find_child(el, "FBDContent")
    if fbd_el is not None:
        lang = "FBD"
        fbd_elements = _parse_fbd_content(fbd_el)

    sfc_el = _find_child(el, "SFCContent")
    if sfc_el is not None:
        lang = "SFC"
        sfc = _parse_sfc_content(sfc_el)
        for node in sfc_el:
            ntag = _strip_ns(node.tag)
            if ntag in ("Step", "Transition", "Action", "Branch", "Stop", "DirectedLink"):
                fbd_elements.append(
                    {
                        "kind": ntag.upper(),
                        "id": node.attrib.get("ID", ""),
                        "name": node.attrib.get("Name", node.attrib.get("Operand", "")),
                    }
                )

    return RoutineInfo(
        name=name,
        language=lang,
        program=program_name,
        description=desc,
        rungs=rungs,
        st_lines=st_lines,
        fbd_elements=fbd_elements,
        sfc=sfc,
    )


def _parse_aoi(el: ET.Element, source_name: str) -> AoiInfo:
    name = el.attrib.get("Name", "UnnamedAOI")
    revision = el.attrib.get("Revision", "")
    vendor = el.attrib.get("Vendor", "")
    desc = _child_text(el, "Description")

    params: list[TagInfo] = []
    params_el = _find_child(el, "Parameters")
    if params_el is not None:
        for pel in _find_children(params_el, "Parameter"):
            params.append(
                TagInfo(
                    name=pel.attrib.get("Name", ""),
                    data_type=pel.attrib.get("DataType", ""),
                    scope=name,
                    description=_child_text(pel, "Description"),
                    external_access=pel.attrib.get("ExternalAccess", ""),
                )
            )

    local_tags: list[TagInfo] = []
    locals_el = _find_child(el, "LocalTags")
    if locals_el is not None:
        for lel in _find_children(locals_el, "LocalTag"):
            local_tags.append(_parse_tag(lel, scope=name))

    routines: list[RoutineInfo] = []
    routines_el = _find_child(el, "Routines")
    if routines_el is not None:
        for rel in _find_children(routines_el, "Routine"):
            routines.append(_parse_routine(rel, program_name=name, source_name=source_name))

    return AoiInfo(
        name=name,
        revision=revision,
        vendor=vendor,
        description=desc,
        parameters=params,
        local_tags=local_tags,
        routines=routines,
    )


def _resolve_target_name(root: ET.Element, ctrl_el: ET.Element | None, source_name: str) -> str:
    tname = (root.attrib.get("TargetName") or "").strip()
    if tname:
        return tname
    aoi_el = _find_descendant(root, "AddOnInstructionDefinition")
    if aoi_el is not None and aoi_el.attrib.get("Name"):
        return aoi_el.attrib["Name"].strip()
    rout_el = _find_descendant(root, "Routine")
    if rout_el is not None and rout_el.attrib.get("Name"):
        return rout_el.attrib["Name"].strip()
    if ctrl_el is not None and ctrl_el.attrib.get("Name"):
        return ctrl_el.attrib["Name"].strip()
    if source_name:
        return Path(source_name).stem
    return "Unnamed"


def parse_l5x(data: bytes | str, source_name: str = "") -> ProjectIR:
    """Parse a Studio 5000 / RSLogix 5000 .L5X XML export into ProjectIR."""
    if isinstance(data, bytes):
        text = data.decode("utf-8-sig", errors="replace").lstrip("\ufeff \t\r\n")
    else:
        text = data.lstrip("\ufeff \t\r\n")

    root = parse_xml_safe(text)
    target_type = root.attrib.get("TargetType", "Controller") or "Controller"
    sw_rev = root.attrib.get("SoftwareRevision", "")
    ctrl_el = _find_child(root, "Controller")
    if ctrl_el is None:
        ctrl_el = _find_descendant(root, "Controller")
    resolved_name = _resolve_target_name(root, ctrl_el, source_name)

    processor_type = ""
    major_rev = ""
    minor_rev = ""
    ctrl_desc = ""
    if ctrl_el is not None:
        processor_type = ctrl_el.attrib.get("ProcessorType", "")
        major_rev = ctrl_el.attrib.get("MajorRev", "")
        minor_rev = ctrl_el.attrib.get("MinorRev", "")
        ctrl_desc = _child_text(ctrl_el, "Description")
        ctrl_name = ctrl_el.attrib.get("Name", "") or resolved_name
    else:
        ctrl_name = resolved_name

    # When exporting a single AOI/Routine/Rung, prefer the resolved TargetName for display.
    if target_type in ("AddOnInstructionDefinition", "Routine", "Rung"):
        ctrl_name = resolved_name

    tasks: list[TaskInfo] = []
    prog_to_task: dict[str, TaskInfo] = {}
    search_root = ctrl_el if ctrl_el is not None else root

    tasks_el = _find_child(search_root, "Tasks")
    if tasks_el is not None:
        for tel in tasks_el:
            ttag = _strip_ns(tel.tag)
            if ttag not in ("Task", "SafetyTask"):
                continue
            tname = tel.attrib.get("Name", "UnnamedTask")
            ttype = tel.attrib.get("Type", "CONTINUOUS").upper()
            cls = tel.attrib.get("Class", "")
            is_safety = ttag == "SafetyTask" or cls.lower() == "safety" or ttype == "SAFETY"
            sched_progs: list[str] = []
            sp_el = _find_child(tel, "ScheduledPrograms")
            if sp_el is not None:
                for sp in _find_children(sp_el, "ScheduledProgram"):
                    sp_name = sp.attrib.get("Name", "")
                    if sp_name:
                        sched_progs.append(sp_name)
            task = TaskInfo(
                name=tname,
                task_type=ttype,
                rate_ms=_parse_float(tel.attrib.get("Rate")),
                priority=_parse_int(tel.attrib.get("Priority")),
                watchdog_ms=_parse_float(tel.attrib.get("Watchdog")),
                is_safety=is_safety,
                scheduled_programs=sched_progs,
            )
            tasks.append(task)
            for sp_name in sched_progs:
                prog_to_task[sp_name] = task

    has_safety_task = any(t.is_safety for t in tasks)
    controller = ControllerInfo(
        name=ctrl_name,
        processor_type=processor_type,
        family=_infer_family(processor_type, has_safety_task=has_safety_task),
        software_version=sw_rev,
        major_rev=major_rev,
        minor_rev=minor_rev,
        target_type=target_type,
        description=ctrl_desc,
    )

    hardware: list[HardwareNode] = []
    modules_el = _find_child(search_root, "Modules")
    if modules_el is not None:
        for mel in _find_children(modules_el, "Module"):
            mname = mel.attrib.get("Name", "Module")
            cat = mel.attrib.get("CatalogNumber", "")
            parent = mel.attrib.get("ParentModule", "")
            maj = mel.attrib.get("Major", "")
            minr = mel.attrib.get("Minor", "")
            fw = f"{maj}.{minr}" if maj else ""
            addr = "-"
            ports_el = _find_child(mel, "Ports")
            if ports_el is not None:
                for port in _find_children(ports_el, "Port"):
                    paddr = port.attrib.get("Address", "")
                    if paddr:
                        addr = paddr
                        break
            has_safety_info = _find_child(mel, "SafetyInfo") is not None
            is_safety = (
                has_safety_info
                or mel.attrib.get("Class", "").lower() == "safety"
                or bool(_SAFETY_CATALOG_RE.search(cat))
                or "safety" in mname.lower()
            )
            category = _infer_module_category(cat, mname, is_safety)
            vendor = mel.attrib.get("Vendor", "Rockwell Automation")
            hardware.append(
                HardwareNode(
                    name=mname,
                    catalog_number=cat,
                    category=category,
                    vendor=vendor,
                    parent=parent,
                    rack_slot_addr=addr,
                    firmware=fw,
                    is_safety=is_safety,
                    details=_child_text(mel, "Description"),
                )
            )

    tags: list[TagInfo] = []
    tags_el = _find_child(search_root, "Tags")
    if tags_el is not None:
        for tel in _find_children(tags_el, "Tag"):
            tags.append(_parse_tag(tel, scope="Controller"))

    aois: list[AoiInfo] = []
    aois_el = _find_child(search_root, "AddOnInstructionDefinitions")
    if aois_el is not None:
        for ael in _find_children(aois_el, "AddOnInstructionDefinition"):
            aois.append(_parse_aoi(ael, source_name=source_name))
    elif target_type == "AddOnInstructionDefinition":
        standalone_aoi = _find_descendant(root, "AddOnInstructionDefinition")
        if standalone_aoi is not None:
            aois.append(_parse_aoi(standalone_aoi, source_name=source_name))

    programs: list[ProgramInfo] = []
    programs_el = _find_child(search_root, "Programs")
    if programs_el is not None:
        for pel in _find_children(programs_el, "Program"):
            pname = pel.attrib.get("Name", "UnnamedProgram")
            main_rout = pel.attrib.get("MainRoutineName", "")
            pdesc = _child_text(pel, "Description")
            task_ref = prog_to_task.get(pname)
            is_safety = (
                pel.attrib.get("Class", "").lower() == "safety"
                or (task_ref is not None and task_ref.is_safety)
            )
            ptags_el = _find_child(pel, "Tags")
            if ptags_el is not None:
                for tel in _find_children(ptags_el, "Tag"):
                    tags.append(_parse_tag(tel, scope=pname))
            prouts: list[RoutineInfo] = []
            routs_el = _find_child(pel, "Routines")
            if routs_el is not None:
                for rel in _find_children(routs_el, "Routine"):
                    prouts.append(_parse_routine(rel, program_name=pname, source_name=source_name))
            programs.append(
                ProgramInfo(
                    name=pname,
                    task=task_ref.name if task_ref is not None else "",
                    main_routine=main_rout,
                    description=pdesc,
                    is_safety=is_safety,
                    routines=prouts,
                )
            )

    # Support standalone Routine and Rung TargetType exports.
    if not programs and target_type in ("Routine", "Rung"):
        standalone_routines: list[RoutineInfo] = []
        for rel in root.iter():
            if _strip_ns(rel.tag) == "Routine":
                standalone_routines.append(
                    _parse_routine(rel, program_name="StandaloneProgram", source_name=source_name)
                )
        if not standalone_routines and target_type == "Rung":
            rungs: list[RungInfo] = []
            for idx, rung_el in enumerate(root.iter()):
                if _strip_ns(rung_el.tag) == "Rung":
                    num = _parse_int(rung_el.attrib.get("Number"))
                    rungs.append(
                        RungInfo(
                            number=idx if num is None else num,
                            neutral_text=_child_text(rung_el, "Text"),
                            comment=_child_text(rung_el, "Comment"),
                            source=source_name,
                            dialect="logix",
                        )
                    )
            if rungs:
                standalone_routines.append(
                    RoutineInfo(
                        name=resolved_name,
                        language="RLL",
                        program="StandaloneProgram",
                        rungs=rungs,
                    )
                )
        if standalone_routines:
            programs.append(
                ProgramInfo(
                    name="StandaloneProgram",
                    main_routine=standalone_routines[0].name,
                    routines=standalone_routines,
                )
            )

    # Extract MOTION_GROUP tags and MotionAxisInfo from AXIS_* tags.
    motion_groups = [t.name for t in tags if t.data_type.upper() == "MOTION_GROUP"]
    default_group = motion_groups[0] if motion_groups else ""

    motion_axes: list[MotionAxisInfo] = []
    axis_by_name: dict[str, MotionAxisInfo] = {}
    for tag in tags:
        dt = tag.data_type.upper()
        if dt in _AXIS_TYPES:
            axis = MotionAxisInfo(
                name=tag.name,
                axis_type=dt,
                motion_group=default_group,
                details=tag.description,
            )
            motion_axes.append(axis)
            axis_by_name[tag.name] = axis

    # Scan routines for motion instruction usage referencing known axes.
    if axis_by_name:
        for prog in programs:
            for rout in prog.routines:
                sources = [r.neutral_text for r in rout.rungs] + list(rout.st_lines)
                for line in sources:
                    for match in _MOTION_CALL_RE.finditer(line):
                        instr, operand = match.group(1), match.group(2)
                        axis = axis_by_name.get(operand)
                        if axis is not None and instr not in axis.instructions:
                            axis.instructions.append(instr)

    metadata: dict[str, Any] = {
        "target_type": target_type,
        "motion_groups": motion_groups,
    }
    if sw_rev:
        metadata["software_revision"] = sw_rev

    return ProjectIR(
        source_name=source_name,
        format_id="l5x",
        controller=controller,
        tasks=tasks,
        programs=programs,
        aois=aois,
        tags=tags,
        hardware=hardware,
        motion_axes=motion_axes,
        metadata=metadata,
    )
