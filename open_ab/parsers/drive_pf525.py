"""PowerFlex 525 .iuux (OPC ZIP-in-ZIP) drive parameter parser and builder."""

from __future__ import annotations

import io
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

from open_ab.containers.limits import (
    MAX_ZIP_TOTAL_BYTES,
    check_zip_limits,
    parse_xml_safe,
    read_zip_member_bounded,
)
from open_ab.ir.model import (
    ControllerInfo,
    DriveParamDiff,
    DriveUnitInfo,
    HardwareNode,
    ProjectIR,
)


def _strip_ns(tag: str) -> str:
    return tag.split("}", 1)[1] if "}" in tag else tag


def _parse_hex_int(val: str) -> int | None:
    s = val.strip()
    if not s:
        return None
    try:
        return int(s, 16)
    except ValueError:
        try:
            return int(s)
        except ValueError:
            return None


def _parse_float(val: str, default: float = 1.0) -> float:
    try:
        f = float(val.strip())
        return f if f != 0.0 else default
    except (ValueError, AttributeError):
        return default


def _format_scaled(raw: int | None, scale: float) -> str:
    if raw is None:
        return ""
    scaled = raw * scale
    if abs(scaled - round(scaled)) < 1e-9:
        return str(round(scaled))
    return f"{scaled:.4f}".rstrip("0").rstrip(".")


def _infer_category(name: str, group: str) -> str:
    hay = f"{name} {group}".lower()
    if any(k in hay for k in ("safety", "sto", "safe torque", "fault action")):
        return "safety"
    if any(k in hay for k in ("start source", "speed reference", "comm", "ethernet", "ip ", "dlr")):
        return "comm"
    if any(k in hay for k in ("motor", "current", "voltage", "rpm", "freq", "accel", "decel")):
        return "motor"
    return "general"


def _read_xml_from_zip_bytes(raw_zip: bytes, predicate: Any = None) -> list[tuple[str, ET.Element]]:
    results: list[tuple[str, ET.Element]] = []
    try:
        with zipfile.ZipFile(io.BytesIO(raw_zip), "r") as inner:
            check_zip_limits(inner)
            total_read = 0
            for name in inner.namelist():
                if not name.lower().endswith(".xml"):
                    continue
                if predicate is not None and not predicate(name):
                    continue
                blob = read_zip_member_bounded(inner, name)
                total_read += len(blob)
                if total_read > MAX_ZIP_TOTAL_BYTES:
                    raise ValueError(
                        f"ZIP archive exceeds maximum total decompressed size ({MAX_ZIP_TOTAL_BYTES} bytes)"
                    )
                text = blob.decode("utf-8-sig", errors="replace").strip("\x00")
                try:
                    results.append((name, parse_xml_safe(text)))
                except ET.ParseError:
                    continue
    except zipfile.BadZipFile:
        return results
    return results


def _parse_header_xml(zf: zipfile.ZipFile) -> dict[str, str]:
    info: dict[str, str] = {}
    for name in zf.namelist():
        if Path(name).name.lower() == "_header.xml":
            text = read_zip_member_bounded(zf, name).decode("utf-8-sig", errors="replace").strip("\x00")
            try:
                root = parse_xml_safe(text)
            except ET.ParseError:
                break
            for k, v in root.attrib.items():
                info[k.lower()] = v.strip()
            for el in root.iter():
                tag = _strip_ns(el.tag).lower()
                if tag in ("name", "drivename", "guid", "ipaddress", "address", "firmware") and (el.text or "").strip():
                    info.setdefault(tag, el.text.strip())
                for k, v in el.attrib.items():
                    info.setdefault(k.lower(), v.strip())
            break
    return info


def _parse_iudx(zf: zipfile.ZipFile) -> tuple[dict[str, str], dict[int, dict[str, Any]]]:
    dev_info: dict[str, str] = {}
    params: dict[int, dict[str, Any]] = {}
    for name in zf.namelist():
        low = name.lower()
        if not (low.endswith(".iudx") and "databasedata/" in low):
            continue
        for _, root in _read_xml_from_zip_bytes(read_zip_member_bounded(zf, name)):
            for el in root.iter():
                tag = _strip_ns(el.tag)
                if tag == "DsiDeviceInfo":
                    for k, v in el.attrib.items():
                        dev_info[k] = v.strip()
                elif tag == "ParamX" or tag.startswith("Param"):
                    num_str = el.attrib.get("Num", "")
                    num = _parse_hex_int(num_str)
                    if num is None:
                        continue
                    mmd = el.attrib.get("MinMaxDflt", "")
                    parts = [p for p in mmd.replace(",", " ").split() if p]
                    dflt_raw: int | None = None
                    if len(parts) >= 3:
                        dflt_raw = _parse_hex_int(parts[2])
                    elif len(parts) == 1:
                        dflt_raw = _parse_hex_int(parts[0])
                    params[num] = {
                        "num": num,
                        "default_raw": dflt_raw,
                        "scale": _parse_float(el.attrib.get("Scale", "1"), default=1.0),
                        "units": el.attrib.get("Units", "").strip(),
                        "read_only": el.attrib.get("ReadOnly", "0").strip() in ("1", "true", "True"),
                        "group_id": el.attrib.get("Group", "").strip(),
                    }
    return dev_info, params


def _parse_dlf(zf: zipfile.ZipFile) -> tuple[dict[int, str], dict[int, str], dict[str, str]]:
    param_names: dict[int, str] = {}
    param_groups: dict[int, str] = {}
    group_names: dict[str, str] = {}
    for name in zf.namelist():
        low = name.lower()
        if not (low.endswith("l_0.dlf") and "databasedata/" in low):
            continue
        for _, root in _read_xml_from_zip_bytes(read_zip_member_bounded(zf, name)):
            for el in root.iter():
                tag = _strip_ns(el.tag)
                if tag == "Group":
                    gid = el.attrib.get("Id", el.attrib.get("ID", "")).strip()
                    gname = el.attrib.get("Name", el.attrib.get("Text", "")).strip()
                    if gid and gname:
                        group_names[gid] = gname
                elif tag == "ParamX" or tag.startswith("Param"):
                    num = _parse_hex_int(el.attrib.get("Num", ""))
                    if num is None:
                        continue
                    pname = el.attrib.get("Name", el.attrib.get("Text", "")).strip()
                    gid = el.attrib.get("Group", "").strip()
                    if pname:
                        param_names[num] = pname
                    if gid:
                        param_groups[num] = gid
    return param_names, param_groups, group_names


def _parse_iucx(zf: zipfile.ZipFile) -> dict[int, int]:
    values: dict[int, int] = {}
    for name in zf.namelist():
        low = name.lower()
        if not (low.endswith(".iucx") and "moduleconfig/" in low):
            continue
        for _, root in _read_xml_from_zip_bytes(read_zip_member_bounded(zf, name)):
            for el in root.iter():
                tag = _strip_ns(el.tag)
                if tag == "ParamX" or tag.startswith("Param"):
                    num = _parse_hex_int(el.attrib.get("Num", ""))
                    val = _parse_hex_int(el.attrib.get("Value", ""))
                    if num is not None and val is not None:
                        values[num] = val
    return values


def parse_pf525_iuux(data: bytes, source_name: str = "") -> DriveUnitInfo:
    """Parse a PowerFlex 525 OPC ZIP-in-ZIP .iuux archive into DriveUnitInfo."""
    stem = Path(source_name).stem if source_name else "PowerFlex525_VFD"
    with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
        check_zip_limits(zf)
        header = _parse_header_xml(zf)
        dev_info, param_defs = _parse_iudx(zf)
        param_names, param_groups, group_names = _parse_dlf(zf)
        config_vals = _parse_iucx(zf)

    drive_name = header.get("name") or header.get("drivename") or stem
    address = header.get("ipaddress") or header.get("address") or "-"
    firmware = header.get("firmware") or dev_info.get("FirmwareRevision", "")
    model = dev_info.get("FamilyText", "PowerFlex 525")
    rating = dev_info.get("ConfigText", "")

    diffs: list[DriveParamDiff] = []
    for num in sorted(config_vals.keys()):
        actual_raw = config_vals[num]
        pdef = param_defs.get(num, {})
        default_raw = pdef.get("default_raw")
        scale = float(pdef.get("scale", 1.0))
        units = str(pdef.get("units", ""))
        gid = str(param_groups.get(num) or pdef.get("group_id") or "")
        group = group_names.get(gid, gid)
        pname = param_names.get(num, f"Param {num}")

        if default_raw is not None and actual_raw == default_raw:
            continue

        diffs.append(
            DriveParamDiff(
                param_number=f"P{num:03d}" if num < 1000 else f"P{num}",
                name=pname,
                default_value=_format_scaled(default_raw, scale) if default_raw is not None else "",
                actual_value=_format_scaled(actual_raw, scale),
                category=_infer_category(pname, group),
                group=group,
                units=units,
            )
        )

    return DriveUnitInfo(
        name=drive_name,
        model=model,
        rating=rating,
        address=address,
        firmware=firmware,
        diffs=diffs,
    )


def parse_pf525_project(data: bytes, source_name: str = "") -> ProjectIR:
    """Parse a standalone PowerFlex 525 .iuux file into a ProjectIR."""
    drive = parse_pf525_iuux(data, source_name=source_name)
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
        format_id="iuux",
        controller=ControllerInfo(
            name=drive.name,
            processor_type=drive.model,
            family="PowerFlex 525",
            software_version=drive.firmware,
        ),
        hardware=[hw],
        drives=[drive],
    )


def _zip_single_xml(entry_name: str, xml_text: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(entry_name, xml_text.encode("utf-8"))
    return buf.getvalue()


def build_pf525_iuux_bytes(
    name: str = "Drive_VFD",
    address: str = "192.168.10.21",
    family_text: str = "PowerFlex 525",
    config_text: str = "1P 240V 1.0HP",
    series_number: str = "A",
    params: list[dict[str, Any]] | None = None,
    overrides: dict[int, int | float] | None = None,
    guid: str = "00000000-0000-0000-0000-000000000001",
    firmware: str = "7.001",
) -> bytes:
    """Build a synthetic clean-room OPC ZIP-in-ZIP PowerFlex 525 .iuux archive."""
    param_list = params or []
    ov_map = overrides or {}

    groups_seen: dict[str, str] = {}
    iudx_lines: list[str] = []
    dlf_param_lines: list[str] = []
    iucx_lines: list[str] = []

    for item in param_list:
        num = int(item["num"])
        hex_num = f"{num:X}"
        pname = str(item.get("name", f"Param {num}"))
        group = str(item.get("group", "Basic Program"))
        if group not in groups_seen:
            groups_seen[group] = str(len(groups_seen) + 1)
        gid = groups_seen[group]

        scale = float(item.get("scale", 1.0))
        units = str(item.get("units", ""))
        ro = "1" if item.get("read_only", False) else "0"
        dflt_val = item.get("default", 0)
        raw_min = round(float(item.get("min", 0)) / scale)
        raw_max = round(float(item.get("max", 65535)) / scale)
        raw_dflt = round(float(dflt_val) / scale)

        iudx_lines.append(
            f'    <ParamX Num="{hex_num}" MinMaxDflt="{raw_min:X},{raw_max:X},{raw_dflt:X}" '
            f'Units="{units}" ReadOnly="{ro}" Scale="{scale:g}" Group="{gid}" />'
        )
        dlf_param_lines.append(f'    <ParamX Num="{hex_num}" Name="{pname}" Group="{gid}" />')

        actual_val = ov_map.get(num, item.get("actual", None))
        if actual_val is not None:
            raw_act = round(float(actual_val) / scale)
            if raw_act != raw_dflt:
                iucx_lines.append(f'    <ParamX Num="{hex_num}" Value="{raw_act:X}" />')

    header_xml = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        f'<Header Name="{name}" Guid="{guid}" IPAddress="{address}" Firmware="{firmware}" />\n'
    )
    iudx_xml = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        "<DsiDatabase>\n"
        f'  <DsiDeviceInfo FamilyText="{family_text}" ConfigText="{config_text}" '
        f'SeriesNumber="{series_number}" FirmwareRevision="{firmware}" />\n'
        "  <DsiParameters>\n"
        + "\n".join(iudx_lines)
        + "\n  </DsiParameters>\n</DsiDatabase>\n"
    )
    group_lines = [f'    <Group Id="{gid}" Name="{gname}" />' for gname, gid in groups_seen.items()]
    dlf_xml = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        "<DsiLanguageFile>\n"
        "  <DsiFileGroups>\n"
        + "\n".join(group_lines)
        + "\n  </DsiFileGroups>\n"
        "  <DsiParameters>\n"
        + "\n".join(dlf_param_lines)
        + "\n  </DsiParameters>\n</DsiLanguageFile>\n"
    )
    iucx_xml = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        "<DsiModuleConfig>\n"
        "  <DsiParameters>\n"
        + "\n".join(iucx_lines)
        + "\n  </DsiParameters>\n</DsiModuleConfig>\n"
    )

    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as outer:
        outer.writestr("_Header.xml", header_xml.encode("utf-8"))
        outer.writestr(
            "DatabaseData/Database_0/D_PF525.iudx",
            _zip_single_xml("D_PF525.xml", iudx_xml),
        )
        outer.writestr(
            "DatabaseData/Database_0/E_0/L_0.dlf",
            _zip_single_xml("L_0.xml", dlf_xml),
        )
        outer.writestr(
            "ModuleConfig/Module_0/D_PF525.iucx",
            _zip_single_xml("D_PF525.xml", iucx_xml),
        )
    return out.getvalue()
