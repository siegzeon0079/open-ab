"""Clean-room pure-stdlib Studio 5000 / RSLogix 5000 .L5X XML exporter."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any
from xml.sax.saxutils import quoteattr

from open_ab.ir.model import (
    HardwareNode,
    ProjectIR,
    RoutineInfo,
    TagInfo,
)

_XML_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_REV_NUM_RE = re.compile(r"(\d+)(?:\.(\d+))?")
_CIP_VENDOR_RE = re.compile(r"VendorID=(\d+)")
_CIP_PTYPE_RE = re.compile(r"ProductType=(\d+)")
_CIP_PCODE_RE = re.compile(r"ProductCode=(\d+)")
_CIP_SLOT_RE = re.compile(r"Slot=(\d+)")


def _clean(text: str) -> str:
    """Strip illegal XML 1.0 control characters."""
    if not text:
        return ""
    return _XML_CTRL_RE.sub("", str(text))


def _cdata(text: str) -> str:
    """Wrap sanitized text inside a strictly well-formed CDATA section."""
    safe = _clean(text).replace("]]>", "]]]]><![CDATA[>")
    return f"<![CDATA[{safe}]]>"


def _attr(name: str, value: Any) -> str:
    return f" {name}={quoteattr(_clean(str(value)))}"


def _software_rev(ir: ProjectIR) -> tuple[str, str, str]:
    ctrl = ir.controller
    raw_sw = str(ctrl.software_version or ctrl.major_rev or "33.00")
    m = _REV_NUM_RE.search(raw_sw)
    if m:
        maj = m.group(1)
        min_r = m.group(2) if m.group(2) is not None else (str(ctrl.minor_rev) if ctrl.minor_rev else "00")
        sw = f"{maj}.{min_r.zfill(2) if len(min_r) == 1 else min_r}"
        return sw, str(ctrl.major_rev or maj), str(ctrl.minor_rev or min_r)
    return "33.00", str(ctrl.major_rev or "33"), str(ctrl.minor_rev or "00")


def _emit_tag(tag: TagInfo, indent: str) -> list[str]:
    attrs = [
        _attr("Name", tag.name or "UnnamedTag"),
        _attr("TagType", "Alias" if tag.alias_for else "Base"),
    ]
    if tag.data_type:
        attrs.append(_attr("DataType", tag.data_type))
    if tag.dimensions:
        attrs.append(_attr("Dimensions", tag.dimensions))
    if tag.alias_for:
        attrs.append(_attr("AliasFor", tag.alias_for))
    if tag.external_access:
        attrs.append(_attr("ExternalAccess", tag.external_access))
    if tag.is_safety:
        attrs.append(_attr("Class", "Safety"))

    if not tag.description:
        return [f"{indent}<Tag{''.join(attrs)}/>"]
    return [
        f"{indent}<Tag{''.join(attrs)}>",
        f"{indent}  <Description>{_cdata(tag.description)}</Description>",
        f"{indent}</Tag>",
    ]


def _emit_module(node: HardwareNode, indent: str) -> list[str]:
    attrs = [
        _attr("Name", node.name or "Module"),
        _attr("CatalogNumber", node.catalog_number or ""),
    ]
    details = node.details or ""
    vm = _CIP_VENDOR_RE.search(details)
    ptm = _CIP_PTYPE_RE.search(details)
    pcm = _CIP_PCODE_RE.search(details)
    slm = _CIP_SLOT_RE.search(details)

    if vm:
        attrs.append(_attr("Vendor", vm.group(1)))
    elif node.vendor:
        attrs.append(_attr("Vendor", node.vendor))
    if ptm:
        attrs.append(_attr("ProductType", ptm.group(1)))
    if pcm:
        attrs.append(_attr("ProductCode", pcm.group(1)))

    inner: list[str] = []
    if details:
        inner.append(f"{indent}  <Description>{_cdata(details)}</Description>")
    addr = slm.group(1) if slm else (node.rack_slot_addr if node.rack_slot_addr != "-" else "")
    if addr:
        ptype = "Ethernet" if "." in addr else "ICP"
        inner.append(f"{indent}  <Ports>")
        inner.append(
            f"{indent}    <Port"
            f"{_attr('Id', '1')}"
            f"{_attr('Address', addr)}"
            f"{_attr('Type', ptype)}"
            f"{_attr('Upstream', 'false')}/>"
        )
        inner.append(f"{indent}  </Ports>")

    if not inner:
        return [f"{indent}<Module{''.join(attrs)}/>"]
    return [f"{indent}<Module{''.join(attrs)}>", *inner, f"{indent}</Module>"]


def _emit_fbd_sheet(routine: RoutineInfo, indent: str) -> list[str]:
    lines = [f"{indent}<FBDContent>", f"{indent}  <Sheet{_attr('Number', '1')}>"]
    for idx, elem in enumerate(routine.fbd_elements):
        kind = str(elem.get("kind", "")).upper()
        if kind == "SHEET":
            continue
        x = elem.get("x", 0)
        y = elem.get("y", 0)
        if kind in ("IREF", "OREF", "ICON", "OCON"):
            tag = {"IREF": "IRef", "OREF": "ORef", "ICON": "ICon", "OCON": "OCon"}[kind]
            eid = str(elem.get("id") or f"{kind.lower()}_{idx}")
            operand = str(elem.get("operand") or elem.get("name") or "")
            lines.append(
                f"{indent}    <{tag}"
                f"{_attr('ID', eid)}"
                f"{_attr('X', x)}"
                f"{_attr('Y', y)}"
                f"{_attr('Operand', operand)}/>"
            )
        elif kind == "WIRE":
            fid = str(elem.get("from_id", ""))
            tid = str(elem.get("to_id", ""))
            if not fid or not tid:
                continue
            attrs = [
                _attr("FromID", fid),
                _attr("ToID", tid),
            ]
            fp = str(elem.get("from_param", ""))
            tp = str(elem.get("to_param", ""))
            if fp:
                attrs.append(_attr("FromParam", fp))
            if tp:
                attrs.append(_attr("ToParam", tp))
            lines.append(f"{indent}    <Wire{''.join(attrs)}/>")
        elif kind in ("BLOCK", "SHEET_BLOCK") or kind.endswith("_BLOCK"):
            eid = str(elem.get("id") or f"blk_{idx}")
            btype = str(elem.get("type") or kind.replace("_BLOCK", "") or "BLOCK")
            operand = str(elem.get("operand") or elem.get("name") or "")
            attrs = [
                _attr("Type", btype),
                _attr("ID", eid),
                _attr("X", x),
                _attr("Y", y),
            ]
            if operand:
                attrs.append(_attr("Operand", operand))
            lines.append(f"{indent}    <Block{''.join(attrs)}/>")
    lines.append(f"{indent}  </Sheet>")
    lines.append(f"{indent}</FBDContent>")
    return lines


def _emit_sfc_content(routine: RoutineInfo, indent: str) -> list[str]:
    sfc = routine.sfc
    if sfc is None or sfc.is_empty:
        return [f"{indent}<SFCContent/>"]
    lines = [f"{indent}<SFCContent>"]
    for step in sfc.steps:
        s_attrs = [
            _attr("ID", step.id),
            _attr("Operand", step.operand),
            _attr("InitialStep", "true" if step.initial else "false"),
        ]
        if not step.actions:
            lines.append(f"{indent}  <Step{''.join(s_attrs)}/>")
        else:
            lines.append(f"{indent}  <Step{''.join(s_attrs)}>")
            for act in step.actions:
                a_attrs = [
                    _attr("ID", act.id),
                    _attr("Operand", act.operand),
                    _attr("Qualifier", act.qualifier or "N"),
                ]
                if act.preset:
                    a_attrs.append(_attr("Preset", act.preset))
                if not act.body:
                    lines.append(f"{indent}    <Action{''.join(a_attrs)}/>")
                else:
                    lines.append(f"{indent}    <Action{''.join(a_attrs)}>")
                    lines.append(f"{indent}      <Body>")
                    lines.append(f"{indent}        <STContent>")
                    for lidx, bline in enumerate(act.body.splitlines()):
                        lines.append(
                            f"{indent}          <Line{_attr('Number', lidx)}>{_cdata(bline)}</Line>"
                        )
                    lines.append(f"{indent}        </STContent>")
                    lines.append(f"{indent}      </Body>")
                    lines.append(f"{indent}    </Action>")
            lines.append(f"{indent}  </Step>")
    for tr in sfc.transitions:
        t_attrs = [
            _attr("ID", tr.id),
            _attr("Operand", tr.operand),
        ]
        if not tr.condition:
            lines.append(f"{indent}  <Transition{''.join(t_attrs)}/>")
        else:
            lines.append(f"{indent}  <Transition{''.join(t_attrs)}>")
            lines.append(f"{indent}    <Condition>")
            lines.append(f"{indent}      <STContent>")
            for lidx, cline in enumerate(tr.condition.splitlines()):
                lines.append(
                    f"{indent}        <Line{_attr('Number', lidx)}>{_cdata(cline)}</Line>"
                )
            lines.append(f"{indent}      </STContent>")
            lines.append(f"{indent}    </Condition>")
            lines.append(f"{indent}  </Transition>")
    for br in sfc.branches:
        b_attrs = [
            _attr("ID", br.id),
            _attr("BranchType", br.branch_type or "Selection"),
            _attr("BranchFlow", br.branch_flow or "Diverge"),
        ]
        if not br.legs:
            lines.append(f"{indent}  <Branch{''.join(b_attrs)}/>")
        else:
            lines.append(f"{indent}  <Branch{''.join(b_attrs)}>")
            for leg_id in br.legs:
                lines.append(f"{indent}    <Leg{_attr('ID', leg_id)}/>")
            lines.append(f"{indent}  </Branch>")
    for st in sfc.stops:
        lines.append(f"{indent}  <Stop{_attr('ID', st.id)}/>")
    for lnk in sfc.links:
        lines.append(
            f"{indent}  <DirectedLink{_attr('FromID', lnk.from_id)}{_attr('ToID', lnk.to_id)}/>"
        )
    lines.append(f"{indent}</SFCContent>")
    return lines


def _emit_routine(routine: RoutineInfo, indent: str) -> list[str]:
    lang = (routine.language or "RLL").upper()
    if lang not in ("RLL", "ST", "FBD", "SFC"):
        lang = "RLL"
    lines = [
        f"{indent}<Routine{_attr('Name', routine.name)}{_attr('Type', lang)}>",
    ]
    if routine.description:
        lines.append(f"{indent}  <Description>{_cdata(routine.description)}</Description>")

    if lang == "RLL" and routine.rungs:
        lines.append(f"{indent}  <RLLContent>")
        for idx, rung in enumerate(routine.rungs):
            num = rung.number if rung.number is not None else idx
            lines.append(f"{indent}    <Rung{_attr('Number', num)}{_attr('Type', 'N')}>")
            if rung.comment:
                lines.append(f"{indent}      <Comment>{_cdata(rung.comment)}</Comment>")
            lines.append(f"{indent}      <Text>{_cdata(rung.neutral_text)}</Text>")
            lines.append(f"{indent}    </Rung>")
        lines.append(f"{indent}  </RLLContent>")
    elif lang == "ST" and routine.st_lines:
        lines.append(f"{indent}  <STContent>")
        for idx, st_line in enumerate(routine.st_lines):
            lines.append(
                f"{indent}    <Line{_attr('Number', idx)}>{_cdata(st_line)}</Line>"
            )
        lines.append(f"{indent}  </STContent>")
    elif lang == "SFC" and routine.sfc is not None:
        lines.extend(_emit_sfc_content(routine, f"{indent}  "))
    elif lang == "FBD" or routine.fbd_elements:
        lines.extend(_emit_fbd_sheet(routine, f"{indent}  "))

    lines.append(f"{indent}</Routine>")
    return lines


def export_l5x(project: ProjectIR, out_path: Path | None = None) -> str:
    """Export a ``ProjectIR`` to a clean-room Studio 5000 ``.L5X`` XML string.

    Always strips illegal XML 1.0 control characters and escapes CDATA terminators
    so ``xml.etree.ElementTree.fromstring(export_l5x(project))`` succeeds cleanly.
    """
    ctrl = project.controller
    ctrl_name = ctrl.name or "OpenAB_Controller"
    sw_rev, major_rev, minor_rev = _software_rev(project)

    lines: list[str] = [
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
        (
            "<RSLogix5000Content"
            f"{_attr('SchemaRevision', '1.0')}"
            f"{_attr('SoftwareRevision', sw_rev)}"
            f"{_attr('TargetName', ctrl_name)}"
            f"{_attr('TargetType', 'Controller')}"
            f"{_attr('ContainsContext', 'false')}>"
        ),
        (
            "  <Controller"
            f"{_attr('Name', ctrl_name)}"
            f"{_attr('ProcessorType', ctrl.processor_type or '')}"
            f"{_attr('MajorRev', major_rev)}"
            f"{_attr('MinorRev', minor_rev)}>"
        ),
    ]
    if ctrl.description:
        lines.append(f"    <Description>{_cdata(ctrl.description)}</Description>")

    # DataTypes (optional UDT list from metadata)
    data_types = project.metadata.get("data_types") if isinstance(project.metadata, dict) else None
    if data_types:
        lines.append("    <DataTypes>")
        for dt in data_types:
            dt_name = dt.get("name", "") if isinstance(dt, dict) else ""
            if not dt_name:
                continue
            lines.append(f"      <DataType{_attr('Name', dt_name)}>")
            members = dt.get("members", [])
            if members:
                lines.append("        <Members>")
                for mem in members:
                    if isinstance(mem, dict) and mem.get("name"):
                        lines.append(
                            "          <Member"
                            f"{_attr('Name', mem['name'])}"
                            f"{_attr('DataType', mem.get('data_type', 'DINT'))}/>"
                        )
                lines.append("        </Members>")
            lines.append("      </DataType>")
        lines.append("    </DataTypes>")
    else:
        lines.append("    <DataTypes/>")

    # Modules
    if project.hardware:
        lines.append("    <Modules>")
        for node in project.hardware:
            lines.extend(_emit_module(node, "      "))
        lines.append("    </Modules>")
    else:
        lines.append("    <Modules/>")

    # Partition tags by scope
    ctrl_tags: list[TagInfo] = []
    prog_tags_map: dict[str, list[TagInfo]] = {}
    prog_names_low = {p.name.lower(): p.name for p in project.programs}
    for tag in project.tags:
        scope = (tag.scope or "Controller").strip()
        if scope.lower() in ("", "controller", "global"):
            ctrl_tags.append(tag)
        else:
            canonical = prog_names_low.get(scope.lower(), scope)
            prog_tags_map.setdefault(canonical, []).append(tag)

    # Controller-scoped Tags
    if ctrl_tags:
        lines.append("    <Tags>")
        for tag in ctrl_tags:
            lines.extend(_emit_tag(tag, "      "))
        lines.append("    </Tags>")
    else:
        lines.append("    <Tags/>")

    # Programs (with program-scoped tags & routines)
    if project.programs:
        lines.append("    <Programs>")
        for prog in project.programs:
            p_attrs = [
                _attr("Name", prog.name or "MainProgram"),
                _attr("Class", "Safety" if prog.is_safety else "Standard"),
            ]
            if prog.main_routine:
                p_attrs.append(_attr("MainRoutineName", prog.main_routine))
            lines.append(f"      <Program{''.join(p_attrs)}>")
            if prog.description:
                lines.append(f"        <Description>{_cdata(prog.description)}</Description>")
            ptags = prog_tags_map.get(prog.name, [])
            if ptags:
                lines.append("        <Tags>")
                for tag in ptags:
                    lines.extend(_emit_tag(tag, "          "))
                lines.append("        </Tags>")
            else:
                lines.append("        <Tags/>")
            if prog.routines:
                lines.append("        <Routines>")
                for rtn in prog.routines:
                    lines.extend(_emit_routine(rtn, "          "))
                lines.append("        </Routines>")
            else:
                lines.append("        <Routines/>")
            lines.append("      </Program>")
        lines.append("    </Programs>")
    else:
        lines.append("    <Programs/>")

    # Tasks
    if project.tasks:
        lines.append("    <Tasks>")
        for task in project.tasks:
            t_attrs = [
                _attr("Name", task.name or "MainTask"),
                _attr("Type", task.task_type or "CONTINUOUS"),
                _attr("Class", "Safety" if task.is_safety else "Standard"),
            ]
            if task.rate_ms is not None:
                t_attrs.append(_attr("Rate", task.rate_ms))
            if task.priority is not None:
                t_attrs.append(_attr("Priority", task.priority))
            if task.watchdog_ms is not None:
                t_attrs.append(_attr("Watchdog", task.watchdog_ms))
            lines.append(f"      <Task{''.join(t_attrs)}>")
            if task.scheduled_programs:
                lines.append("        <ScheduledPrograms>")
                for pname in task.scheduled_programs:
                    lines.append(f"          <ScheduledProgram{_attr('Name', pname)}/>")
                lines.append("        </ScheduledPrograms>")
            lines.append("      </Task>")
        lines.append("    </Tasks>")
    else:
        lines.append("    <Tasks/>")

    lines.append("  </Controller>")
    lines.append("</RSLogix5000Content>")
    xml_text = "\n".join(lines) + "\n"

    if out_path is not None:
        target = Path(out_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(xml_text, encoding="utf-8")

    return xml_text
