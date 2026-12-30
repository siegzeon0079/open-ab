"""FactoryTalk Optix (.optix / Nodes/**/*.yaml + SVG P&ID) parser (pure stdlib).

Resolves the 4-hop FactoryTalk Optix tag binding chain:
    UI Widget -> RAEtherNetIPTag -> RAEtherNetIPStation -> RAEtherNetIPDriver -> PLC Tag

Also extracts structured P&ID geometry layers from bundled ``*.svg`` assets into
pure :class:`HmiWidgetInfo` dataclasses (zero raw SVG strings stored in IR).
"""

from __future__ import annotations

import io
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

from open_ab.containers.limits import parse_xml_safe, read_all_zip_members_bounded
from open_ab.ir.model import (
    ControllerInfo,
    HardwareNode,
    HmiScreenInfo,
    HmiWidgetInfo,
    ProgramInfo,
    ProjectIR,
    RoutineInfo,
    TagInfo,
)

_SCREEN_TYPES = frozenset(
    {
        "Screen",
        "ScreenType",
        "Panel",
        "PanelType",
        "MainWindow",
        "Window",
        "Dialog",
        "DialogType",
        "TabPanel",
    }
)

_LINK_PATH_RE = re.compile(r"([A-Za-z0-9_./:-]+)")
_FLOAT_PAIR_RE = re.compile(r"(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)")


def _strip_quotes(val: str) -> str:
    s = val.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in ('"', "'"):
        return s[1:-1]
    return s


def _parse_yaml_subset(text: str) -> dict[str, Any]:
    """Parse the clean indentation-based YAML subset used by Optix node files."""
    root: dict[str, Any] = {"Children": []}
    stack: list[tuple[int, dict[str, Any]]] = [(-1, root)]
    current_list_key: str | None = None

    for raw_line in text.splitlines():
        if not raw_line.strip() or raw_line.lstrip().startswith("#"):
            continue
        indent = len(raw_line) - len(raw_line.lstrip(" "))
        stripped = raw_line.strip()

        while len(stack) > 1 and indent <= stack[-1][0]:
            stack.pop()
            current_list_key = None

        parent = stack[-1][1]

        if stripped.startswith("- "):
            item_body = stripped[2:].strip()
            target_key = current_list_key or "Children"
            lst = parent.setdefault(target_key, [])
            if not isinstance(lst, list):
                lst = []
                parent[target_key] = lst
            new_node: dict[str, Any] = {"Children": []}
            if ":" in item_body:
                k, v = item_body.split(":", 1)
                new_node[k.strip()] = _strip_quotes(v)
            else:
                new_node["Name"] = _strip_quotes(item_body)
            lst.append(new_node)
            stack.append((indent, new_node))
            continue

        if ":" in stripped:
            key, rest = stripped.split(":", 1)
            key = key.strip()
            val = rest.strip()
            if val == "" or val == "[]":
                if val == "[]":
                    parent[key] = []
                else:
                    if key in ("Children", "Properties"):
                        parent.setdefault(key, [])
                        current_list_key = key
                    else:
                        child: dict[str, Any] = {}
                        parent[key] = child
                        stack.append((indent, child))
                        current_list_key = None
            else:
                parent[key] = _strip_quotes(val)
    return root


def _node_prop(node: dict[str, Any], key: str, default: str = "") -> str:
    if key in node and not isinstance(node[key], (dict, list)):
        return str(node[key]).strip()
    if node.get("Name") == key and "Value" in node:
        return str(node["Value"]).strip()
    for child in node.get("Children", []):
        if isinstance(child, dict) and child.get("Name") == key and "Value" in child:
            return str(child["Value"]).strip()
    return default


def _to_float(val: Any, default: float = 0.0) -> float:
    try:
        return float(str(val).strip())
    except (ValueError, TypeError):
        return default


_SVG_BARE_DOCTYPE_RE = re.compile(rb"<!DOCTYPE\s+svg\b[^>\[]*>", re.IGNORECASE)


def _parse_svg_pid_layers(svg_bytes: bytes, svg_name: str) -> tuple[int, int, list[HmiWidgetInfo]]:
    """Parse a 4-layer SVG P&ID into pure ``HmiWidgetInfo`` objects (no raw SVG in IR)."""
    cleaned_svg = _SVG_BARE_DOCTYPE_RE.sub(b"", svg_bytes, count=1)
    try:
        root = parse_xml_safe(cleaned_svg)
    except ET.ParseError:
        return 0, 0, []

    width = int(_to_float(root.attrib.get("width", 0), 0))
    height = int(_to_float(root.attrib.get("height", 0), 0))
    if (width == 0 or height == 0) and "viewBox" in root.attrib:
        vb = root.attrib["viewBox"].replace(",", " ").split()
        if len(vb) == 4:
            width = int(_to_float(vb[2], width))
            height = int(_to_float(vb[3], height))

    widgets: list[HmiWidgetInfo] = []
    idx = 0

    def _walk(elem: ET.Element, current_layer: str) -> None:
        nonlocal idx
        tag = elem.tag.split("}", 1)[-1]
        if tag == "g":
            layer = elem.attrib.get("data-layer") or elem.attrib.get("id") or current_layer
            for child in elem:
                _walk(child, layer)
            return

        if tag in ("defs", "style", "title", "desc"):
            return

        idx += 1
        elem_id = elem.attrib.get("id") or f"{Path(svg_name).stem}_{tag}_{idx}"
        layer_name = elem.attrib.get("data-layer") or current_layer or "Layer_01"
        tag_attr = elem.attrib.get("data-tag", "").strip()
        refs = [tag_attr] if tag_attr else []
        caption = elem.attrib.get("data-label", "").strip()

        if tag == "polyline":
            pts = [
                (float(x), float(y))
                for x, y in _FLOAT_PAIR_RE.findall(elem.attrib.get("points", ""))
            ]
            if not pts:
                return
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            widgets.append(
                HmiWidgetInfo(
                    name=elem_id,
                    widget_type="Pipe",
                    x=min(xs),
                    y=min(ys),
                    width=max(xs) - min(xs),
                    height=max(ys) - min(ys),
                    caption=caption,
                    tag_refs=refs,
                    layer=layer_name,
                    points=pts,
                )
            )
        elif tag == "line":
            x1 = _to_float(elem.attrib.get("x1"))
            y1 = _to_float(elem.attrib.get("y1"))
            x2 = _to_float(elem.attrib.get("x2"))
            y2 = _to_float(elem.attrib.get("y2"))
            widgets.append(
                HmiWidgetInfo(
                    name=elem_id,
                    widget_type="Pipe",
                    x=min(x1, x2),
                    y=min(y1, y2),
                    width=abs(x2 - x1),
                    height=abs(y2 - y1),
                    caption=caption,
                    tag_refs=refs,
                    layer=layer_name,
                    points=[(x1, y1), (x2, y2)],
                )
            )
        elif tag == "rect":
            x = _to_float(elem.attrib.get("x"))
            y = _to_float(elem.attrib.get("y"))
            w = _to_float(elem.attrib.get("width"))
            h = _to_float(elem.attrib.get("height"))
            wtype = elem.attrib.get("data-kind") or "Vessel"
            widgets.append(
                HmiWidgetInfo(
                    name=elem_id,
                    widget_type=wtype,
                    x=x,
                    y=y,
                    width=w,
                    height=h,
                    caption=caption,
                    tag_refs=refs,
                    layer=layer_name,
                )
            )
        elif tag == "polygon":
            pts = [
                (float(x), float(y))
                for x, y in _FLOAT_PAIR_RE.findall(elem.attrib.get("points", ""))
            ]
            if not pts:
                return
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            wtype = elem.attrib.get("data-kind") or "Valve"
            widgets.append(
                HmiWidgetInfo(
                    name=elem_id,
                    widget_type=wtype,
                    x=min(xs),
                    y=min(ys),
                    width=max(xs) - min(xs),
                    height=max(ys) - min(ys),
                    caption=caption,
                    tag_refs=refs,
                    layer=layer_name,
                    points=pts,
                )
            )
        elif tag == "circle":
            cx = _to_float(elem.attrib.get("cx"))
            cy = _to_float(elem.attrib.get("cy"))
            r = _to_float(elem.attrib.get("r"), 12.0)
            wtype = elem.attrib.get("data-kind") or (
                "Pump" if "instrument" not in layer_name.lower() else "Instrument"
            )
            widgets.append(
                HmiWidgetInfo(
                    name=elem_id,
                    widget_type=wtype,
                    x=cx - r,
                    y=cy - r,
                    width=r * 2.0,
                    height=r * 2.0,
                    caption=caption,
                    tag_refs=refs,
                    layer=layer_name,
                )
            )
        elif tag == "ellipse":
            cx = _to_float(elem.attrib.get("cx"))
            cy = _to_float(elem.attrib.get("cy"))
            rx = _to_float(elem.attrib.get("rx"), 12.0)
            ry = _to_float(elem.attrib.get("ry"), 12.0)
            widgets.append(
                HmiWidgetInfo(
                    name=elem_id,
                    widget_type=elem.attrib.get("data-kind") or "Ellipse",
                    x=cx - rx,
                    y=cy - ry,
                    width=rx * 2.0,
                    height=ry * 2.0,
                    caption=caption,
                    tag_refs=refs,
                    layer=layer_name,
                )
            )
        elif tag == "text":
            txt = (elem.text or "").strip()
            if not txt:
                return
            x = _to_float(elem.attrib.get("x"))
            y = _to_float(elem.attrib.get("y"))
            est_w = max(24.0, len(txt) * 6.8)
            widgets.append(
                HmiWidgetInfo(
                    name=elem_id,
                    widget_type="Annotation",
                    x=x,
                    y=max(0.0, y - 12.0),
                    width=est_w,
                    height=16.0,
                    caption=txt,
                    tag_refs=refs,
                    layer=layer_name,
                )
            )

    for child in root:
        _walk(child, "")

    return width, height, widgets


def _collect_optix_nodes(
    files: dict[str, bytes],
) -> tuple[
    str,
    dict[str, dict[str, str]],
    list[dict[str, Any]],
    list[tuple[str, bytes]],
]:
    """Walk Optix ``.optix`` / ``.yaml`` / ``.svg`` files to gather drivers, tags, and screens."""
    project_name = ""
    tag_table: dict[str, dict[str, str]] = {}
    screens_raw: list[dict[str, Any]] = []
    svg_assets: list[tuple[str, bytes]] = []

    def _walk_node(
        node: dict[str, Any],
        driver_name: str,
        station_name: str,
        station_ip: str,
        path_prefix: str,
    ) -> None:
        ntype = str(node.get("Type", "")).strip()
        nname = str(node.get("Name", "")).strip()
        cur_driver = driver_name
        cur_station = station_name
        cur_ip = station_ip
        cur_path = f"{path_prefix}/{nname}" if (path_prefix and nname) else (nname or path_prefix)

        if "RAEtherNetIPDriver" in ntype or ntype == "CommDriver":
            cur_driver = nname or cur_driver
        elif "RAEtherNetIPStation" in ntype or "Station" in ntype:
            cur_station = nname or cur_station
            cur_ip = _node_prop(node, "Route", cur_ip) or cur_ip
        elif "RAEtherNetIPTag" in ntype:
            symbol = _node_prop(node, "SymbolName") or nname
            info = {
                "tag_name": nname,
                "symbol_name": symbol,
                "driver": cur_driver or "RAEtherNetIPDriver1",
                "station": cur_station or "Station",
                "ip": cur_ip or "-",
                "path": cur_path,
            }
            if nname:
                tag_table[nname] = info
            if cur_path:
                tag_table[cur_path] = info
        elif nname and (
            ntype in _SCREEN_TYPES or str(node.get("Supertype", "")).strip() in _SCREEN_TYPES
        ):
            screens_raw.append(
                {
                    "name": nname,
                    "node": node,
                    "driver": cur_driver,
                    "station": cur_station,
                    "ip": cur_ip,
                }
            )
            return

        for child in node.get("Children", []):
            if isinstance(child, dict):
                _walk_node(child, cur_driver, cur_station, cur_ip, cur_path)

    for member_path, raw in sorted(files.items()):
        low = member_path.lower()
        if low.endswith(".svg"):
            svg_assets.append((member_path, raw))
            continue
        if not low.endswith((".optix", ".yaml", ".yml")):
            continue
        text = raw.decode("utf-8-sig", errors="replace")
        doc = _parse_yaml_subset(text)
        if low.endswith(".optix"):
            proj = doc.get("Project", {})
            if isinstance(proj, dict) and proj.get("Name"):
                project_name = str(proj["Name"]).strip()
        # Infer driver/station hints from file path: Nodes/CommDrivers/<Driver>/<Station>/...
        parts = Path(member_path).parts
        p_driver = ""
        p_station = ""
        for i, part in enumerate(parts):
            if part.lower() == "commdrivers" and i + 1 < len(parts):
                p_driver = parts[i + 1]
                if i + 2 < len(parts) and not parts[i + 2].lower().endswith((".yaml", ".yml")):
                    p_station = parts[i + 2]
        _walk_node(doc, p_driver, p_station, "", "")

    return project_name, tag_table, screens_raw, svg_assets


def _resolve_binding(
    raw_link: str,
    tag_table: dict[str, dict[str, str]],
) -> tuple[str, dict[str, str] | None]:
    clean = raw_link.strip().strip("{}")
    if clean in tag_table:
        info = tag_table[clean]
        return info["symbol_name"], info
    tail = clean.split("/")[-1].strip()
    if tail in tag_table:
        info = tag_table[tail]
        return info["symbol_name"], info
    # Also try stripping property suffix (e.g. "TagName/Value")
    for part in reversed(clean.split("/")):
        p = part.strip()
        if p in tag_table:
            info = tag_table[p]
            return info["symbol_name"], info
    m = _LINK_PATH_RE.findall(clean)
    return (m[-1] if m else clean), None


def parse_optix_bundle(
    files: dict[str, bytes],
    source_name: str = "",
) -> tuple[list[HmiScreenInfo], list[HardwareNode], dict[str, Any]]:
    """Parse FactoryTalk Optix ``.optix``/``.yaml``/``.svg`` files into IR components."""
    project_name, tag_table, screens_raw, svg_assets = _collect_optix_nodes(files)
    if not project_name:
        project_name = Path(source_name).stem if source_name else "Optix_HMI"

    svg_by_stem = {Path(p).stem.lower(): (p, raw) for p, raw in svg_assets}
    screens: list[HmiScreenInfo] = []
    bindings: list[dict[str, str]] = []
    seen_svgs: set[str] = set()

    for sraw in screens_raw:
        sname = sraw["name"]
        snode = sraw["node"]
        sw = int(_to_float(_node_prop(snode, "Width", "1280"), 1280))
        sh = int(_to_float(_node_prop(snode, "Height", "720"), 720))
        widgets: list[HmiWidgetInfo] = []
        screen_tags: list[str] = []

        # Attach matching SVG P&ID layer widgets first (rendered behind UI controls).
        if sname.lower() in svg_by_stem:
            svg_path, svg_bytes = svg_by_stem[sname.lower()]
            seen_svgs.add(svg_path)
            svg_w, svg_h, svg_widgets = _parse_svg_pid_layers(svg_bytes, svg_path)
            sw = max(sw, svg_w)
            sh = max(sh, svg_h)
            widgets.extend(svg_widgets)

        for child in snode.get("Children", []):
            if not isinstance(child, dict):
                continue
            cname = str(child.get("Name", "")).strip()
            ctype = str(child.get("Type", "")).strip()
            if not cname or ctype == "BaseDataVariableType":
                continue
            x = _to_float(_node_prop(child, "LeftMargin", _node_prop(child, "Left", _node_prop(child, "X", "0"))))
            y = _to_float(_node_prop(child, "TopMargin", _node_prop(child, "Top", _node_prop(child, "Y", "0"))))
            w = _to_float(_node_prop(child, "Width", "140"), 140)
            h = _to_float(_node_prop(child, "Height", "36"), 36)
            caption = _node_prop(child, "Text", _node_prop(child, "Caption", ""))
            raw_link = (
                _node_prop(child, "DynamicLink")
                or _node_prop(child, "Tag")
                or _node_prop(child, "ValueLink")
            )
            w_refs: list[str] = []
            if raw_link:
                plc_tag, hop = _resolve_binding(raw_link, tag_table)
                if plc_tag:
                    w_refs.append(plc_tag)
                    if plc_tag not in screen_tags:
                        screen_tags.append(plc_tag)
                    bindings.append(
                        {
                            "screen": sname,
                            "widget": cname,
                            "plc_tag": plc_tag,
                            "optix_tag": hop["tag_name"] if hop else raw_link,
                            "station": hop["station"] if hop else sraw.get("station", ""),
                            "driver": hop["driver"] if hop else sraw.get("driver", ""),
                            "ip": hop["ip"] if hop else sraw.get("ip", ""),
                        }
                    )
            widgets.append(
                HmiWidgetInfo(
                    name=cname,
                    widget_type=ctype or "Widget",
                    x=x,
                    y=y,
                    width=w,
                    height=h,
                    caption=caption or cname,
                    tag_refs=w_refs,
                    layer=_node_prop(child, "Layer", "Layer_04_Controls"),
                )
            )

        hop_count = sum(1 for b in bindings if b["screen"] == sname)
        screens.append(
            HmiScreenInfo(
                name=sname,
                hmi_family="FactoryTalk Optix",
                width=sw,
                height=sh,
                widgets=widgets,
                tag_refs=screen_tags,
                details=f"4-hop Optix screen ({hop_count} PLC binding(s))",
                display_mode="P&ID" if sname.lower() in svg_by_stem else "Replace",
            )
        )

    # Emit standalone SVG P&ID screens if not matched to a YAML screen node.
    for svg_path, svg_bytes in svg_assets:
        if svg_path in seen_svgs:
            continue
        svg_w, svg_h, svg_widgets = _parse_svg_pid_layers(svg_bytes, svg_path)
        if svg_widgets:
            screens.append(
                HmiScreenInfo(
                    name=Path(svg_path).stem,
                    hmi_family="FactoryTalk Optix",
                    width=svg_w or 1280,
                    height=svg_h or 720,
                    widgets=svg_widgets,
                    details="SVG P&ID asset",
                    display_mode="P&ID",
                )
            )

    hardware: list[HardwareNode] = [
        HardwareNode(
            name=project_name,
            catalog_number="OptixPanel",
            category="HMI",
            vendor="Rockwell Automation",
            details=f"FactoryTalk Optix ({len(screens)} screen(s), {len(bindings)} binding(s))",
        )
    ]
    seen_stations: set[str] = set()
    for info in tag_table.values():
        key = info["station"]
        if key and key not in seen_stations and info["ip"] not in ("", "-"):
            seen_stations.add(key)
            hardware.append(
                HardwareNode(
                    name=key,
                    catalog_number="RAEtherNetIPStation",
                    category="CP",
                    vendor="Rockwell Automation",
                    rack_slot_addr=info["ip"],
                    details=f"Driver: {info['driver']}",
                )
            )

    meta = {
        "optix_project": project_name,
        "optix_bindings": bindings,
        "optix_tag_count": len({v["symbol_name"] for v in tag_table.values()}),
    }
    return screens, hardware, meta


def _normalize_zip_files(files: dict[str, bytes]) -> dict[str, bytes]:
    """Strip a single common root wrapper directory (e.g. ``Repo-main/``) from ZIP paths."""
    if not files:
        return files
    norm = {k.replace("\\", "/").lstrip("/"): v for k, v in files.items()}
    tops = {p.split("/", 1)[0] for p in norm if "/" in p}
    if len(tops) == 1 and all("/" in p for p in norm):
        prefix = next(iter(tops)) + "/"
        return {p[len(prefix) :]: v for p, v in norm.items()}
    return norm


def _extract_optix_extras(
    files: dict[str, bytes],
) -> tuple[str, list[str], list[str], list[TagInfo], list[RoutineInfo], int]:
    """Extract Optix version/modules/locales, Model/Retentivity/Alarm/Comm tags, and NetLogic `.cs`."""
    optix_version = ""
    modules: list[str] = []
    locales: list[str] = []
    tags: list[TagInfo] = []
    routines: list[RoutineInfo] = []
    translation_count = 0
    seen_tags: set[tuple[str, str]] = set()

    def _add_tag(name: str, dtype: str, scope: str, val: str = "", desc: str = "") -> None:
        clean = name.strip()
        if not clean:
            return
        key = (scope.lower(), clean.lower())
        if key in seen_tags:
            return
        seen_tags.add(key)
        tags.append(TagInfo(name=clean, data_type=dtype, scope=scope, value=val, description=desc))

    def _walk_generic(node: dict[str, Any], scope: str, depth: int = 0) -> None:
        nonlocal translation_count
        if depth > 16:
            return
        ntype = str(node.get("Type", "")).strip()
        nname = str(node.get("Name", "")).strip()
        ndtype = str(node.get("DataType", "")).strip()
        nval = str(node.get("Value", "")).strip() if not isinstance(node.get("Value"), (dict, list)) else ""

        if scope == "Model" and nname and (
            ntype in ("BaseDataVariableType", "AnalogItemType") or ndtype
        ):
            _add_tag(nname, ndtype or "Variable", "Model", nval)
        elif scope == "Retentivity" and nname and (
            "Retentivity" in ntype or "NodePointer" in ntype or nval
        ):
            _add_tag(nname, ntype or "Retentivity", "Retentivity", nval)
        elif scope == "Alarms" and nname and ("Alarm" in ntype or "Alarm" in str(node.get("Supertype", ""))):
            msg = _node_prop(node, "Message", "")
            _add_tag(nname, ntype or "Alarm", "Alarms", nval, desc=msg)
        elif scope == "CommDrivers" and nname and "Tag" in ntype:
            sym = _node_prop(node, "SymbolName", "")
            _add_tag(nname, ndtype or ntype, "CommDrivers", nval, desc=sym)
        elif scope == "Translations" and nname and "LocalizationDictionary" in ntype:
            translation_count += 1

        for child in node.get("Children", []):
            if isinstance(child, dict):
                _walk_generic(child, scope, depth + 1)

    for member_path, raw in sorted(files.items()):
        low = member_path.lower()
        if low.endswith(".cs"):
            code = raw.decode("utf-8-sig", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
            lines = [ln.rstrip() for ln in code.splitlines()]
            if any(ln.strip() for ln in lines):
                routines.append(
                    RoutineInfo(
                        name=Path(member_path).stem,
                        language="ST",
                        program="NetLogic",
                        description=member_path,
                        st_lines=lines,
                    )
                )
            continue

        if low.endswith(".optix"):
            text = raw.decode("utf-8-sig", errors="replace")
            ver_m = re.search(r"(?:ProductVersion|CoreVersion|Version)\s*:\s*[\"']?([0-9][0-9A-Za-z._-]*)", text)
            if ver_m and not optix_version:
                optix_version = ver_m.group(1).strip()
            for mod_m in re.finditer(r"Module\s*:\s*[\"']?([A-Za-z0-9_.-]+)", text):
                mod = mod_m.group(1).strip()
                if mod and mod not in modules:
                    modules.append(mod)
            for loc_m in re.finditer(r"\b([a-z]{2}-[A-Z]{2})\b", text):
                loc = loc_m.group(1)
                if loc not in locales:
                    locales.append(loc)
            continue

        if not low.endswith((".yaml", ".yml")):
            continue

        if "nodes/model/" in low:
            _walk_generic(_parse_yaml_subset(raw.decode("utf-8-sig", errors="replace")), "Model")
        elif "nodes/retentivity/" in low:
            _walk_generic(_parse_yaml_subset(raw.decode("utf-8-sig", errors="replace")), "Retentivity")
        elif "nodes/alarms/" in low:
            _walk_generic(_parse_yaml_subset(raw.decode("utf-8-sig", errors="replace")), "Alarms")
        elif "nodes/commdrivers/" in low:
            _walk_generic(_parse_yaml_subset(raw.decode("utf-8-sig", errors="replace")), "CommDrivers")
        elif "nodes/translations/" in low:
            txt = raw.decode("utf-8-sig", errors="replace")
            _walk_generic(_parse_yaml_subset(txt), "Translations")
            for loc_m in re.finditer(r"\b([a-z]{2}-[A-Z]{2})\b", txt):
                loc = loc_m.group(1)
                if loc not in locales:
                    locales.append(loc)

    return optix_version, modules, locales, tags, routines, translation_count


def parse_optix_project(data: bytes, source_name: str = "") -> ProjectIR:
    """Parse a standalone ``.optix`` file or zipped Optix project into :class:`ProjectIR`."""
    if data.startswith(b"PK\x03\x04"):
        with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
            raw_files = read_all_zip_members_bounded(zf)
        files = _normalize_zip_files(raw_files)
    else:
        files = {source_name or "Project.optix": data}

    screens, hardware, meta = parse_optix_bundle(files, source_name=source_name)
    optix_version, modules, locales, tags, nl_routines, tr_count = _extract_optix_extras(files)
    programs: list[ProgramInfo] = []
    if nl_routines:
        programs.append(
            ProgramInfo(
                name="NetLogic",
                main_routine=nl_routines[0].name,
                description="FactoryTalk Optix C# NetSolution runtime/design-time logic",
                routines=nl_routines,
            )
        )
    meta.update(
        {
            "optix_version": optix_version,
            "optix_modules": modules,
            "optix_locales": locales,
            "optix_translation_count": tr_count,
            "optix_netlogic_count": len(nl_routines),
            "optix_file_count": len(files),
        }
    )
    return ProjectIR(
        source_name=source_name,
        format_id="optix",
        controller=ControllerInfo(
            name=str(meta.get("optix_project") or Path(source_name).stem or "Optix_HMI"),
            processor_type="OptixPanel",
            family="FactoryTalk Optix",
            software_version=optix_version,
            target_type="HMI",
        ),
        programs=programs,
        tags=tags,
        hardware=hardware,
        hmi_screens=screens,
        metadata=meta,
    )
