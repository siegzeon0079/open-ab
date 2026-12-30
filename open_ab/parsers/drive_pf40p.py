"""PowerFlex 40P .csf drive parameter file parser."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path

from open_ab.containers.limits import parse_xml_safe
from open_ab.ir.model import (
    ControllerInfo,
    DriveParamDiff,
    DriveUnitInfo,
    HardwareNode,
    ProjectIR,
)

_KV_RE = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_ ]*?)\s*[:=]\s*(.+?)\s*$")
_PARAM_PIPE_RE = re.compile(
    r"^\s*([A-Za-z]?\d{1,4})\s*[|,;\t]\s*([^|,;\t]+?)\s*[|,;\t]\s*([^|,;\t]*?)\s*[|,;\t]\s*([^|,;\t]+?)"
    r"(?:\s*[|,;\t]\s*([^|,;\t]*))?(?:\s*[|,;\t]\s*([^|,;\t]*))?\s*$"
)


def _infer_category(name: str, group: str = "") -> str:
    hay = f"{name} {group}".lower()
    if any(k in hay for k in ("safety", "sto", "fault action")):
        return "safety"
    if any(k in hay for k in ("start source", "speed ref", "comm", "ethernet")):
        return "comm"
    if any(k in hay for k in ("motor", "freq", "accel", "decel", "current", "volt")):
        return "motor"
    return "general"


def parse_pf40p_csf(data: bytes | str, source_name: str = "") -> DriveUnitInfo:
    """Parse a PowerFlex 40P .csf parameter file (XML or text) into DriveUnitInfo."""
    text = data.decode("utf-8-sig", errors="replace") if isinstance(data, bytes) else data.lstrip("\ufeff")
    stem = Path(source_name).stem if source_name else "PowerFlex40P_VFD"

    name = stem
    model = "PowerFlex 40P"
    rating = ""
    address = "-"
    firmware = ""
    diffs: list[DriveParamDiff] = []

    stripped = text.strip()
    if stripped.startswith("<"):
        try:
            root = parse_xml_safe(stripped)
            name = root.attrib.get("Name", name) or name
            model = root.attrib.get("Model", model) or model
            rating = root.attrib.get("Rating", "")
            address = root.attrib.get("Address", root.attrib.get("IPAddress", "-")) or "-"
            firmware = root.attrib.get("Firmware", "")
            for el in root.iter():
                tag = el.tag.split("}", 1)[-1]
                if tag in ("Parameter", "Param", "ParamX"):
                    pnum = el.attrib.get("Num", el.attrib.get("Number", "")).strip()
                    pname = el.attrib.get("Name", f"Param {pnum}").strip()
                    default_val = el.attrib.get("Default", "").strip()
                    actual_val = el.attrib.get("Value", el.attrib.get("Actual", "")).strip()
                    units = el.attrib.get("Units", "").strip()
                    group = el.attrib.get("Group", "").strip()
                    if pnum and actual_val != default_val:
                        diffs.append(
                            DriveParamDiff(
                                param_number=pnum,
                                name=pname,
                                default_value=default_val,
                                actual_value=actual_val,
                                category=_infer_category(pname, group),
                                group=group,
                                units=units,
                            )
                        )
            return DriveUnitInfo(
                name=name,
                model=model,
                rating=rating,
                address=address,
                firmware=firmware,
                diffs=diffs,
            )
        except ET.ParseError:
            pass

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith(("#", ";", "//")):
            continue
        pm = _PARAM_PIPE_RE.match(line)
        if pm:
            pnum, pname, dflt, act, units, group = (
                pm.group(1).strip(),
                pm.group(2).strip(),
                pm.group(3).strip(),
                pm.group(4).strip(),
                (pm.group(5) or "").strip(),
                (pm.group(6) or "").strip(),
            )
            if pnum.upper().startswith("P") and dflt != act:
                diffs.append(
                    DriveParamDiff(
                        param_number=pnum.upper(),
                        name=pname,
                        default_value=dflt,
                        actual_value=act,
                        category=_infer_category(pname, group),
                        group=group,
                        units=units,
                    )
                )
            continue
        km = _KV_RE.match(line)
        if km:
            key = km.group(1).strip().lower()
            val = km.group(2).strip().strip('"')
            if key in ("name", "drive", "drivename"):
                name = val
            elif key == "model":
                model = val
            elif key == "rating":
                rating = val
            elif key in ("address", "ip", "ipaddress"):
                address = val
            elif key == "firmware":
                firmware = val

    return DriveUnitInfo(
        name=name,
        model=model,
        rating=rating,
        address=address,
        firmware=firmware,
        diffs=diffs,
    )


def parse_pf40p_project(data: bytes | str, source_name: str = "") -> ProjectIR:
    """Parse a standalone PowerFlex 40P .csf parameter file into a ProjectIR."""
    drive = parse_pf40p_csf(data, source_name=source_name)
    hw = HardwareNode(
        name=drive.name,
        catalog_number=drive.model,
        category="DRIVE",
        vendor="Rockwell Automation",
        rack_slot_addr=drive.address,
        firmware=drive.firmware,
        details=drive.rating,
    )
    return ProjectIR(
        source_name=source_name,
        format_id="csf",
        controller=ControllerInfo(
            name=drive.name,
            processor_type=drive.model,
            family="PowerFlex 40P",
            software_version=drive.firmware,
        ),
        hardware=[hw],
        drives=[drive],
    )
