"""Red Lion Crimson 3.0 (.cd3) parser using pure-Python LZF decompression."""

from __future__ import annotations

import logging
import re
import xml.etree.ElementTree as ET
from pathlib import Path

from open_ab.containers.limits import parse_xml_safe
from open_ab.containers.lzf import decompress_crimson3_cd3
from open_ab.ir.model import (
    ControllerInfo,
    HardwareNode,
    HmiScreenInfo,
    HmiWidgetInfo,
    ProjectIR,
    TagInfo,
)

_LOG = logging.getLogger(__name__)
_SLC_ADDR_RE = re.compile(r"\b(?:[NBFTRCISO]\d*:\d+(?:/\d+)?(?:\.\w+)?|S:\d+(?:/\d+)?)\b")


def _attr(elem: ET.Element, *names: str, default: str = "") -> str:
    lower_map = {k.lower(): v for k, v in elem.attrib.items()}
    for name in names:
        if name.lower() in lower_map:
            return str(lower_map[name.lower()]).strip()
    return default


def _attr_float(elem: ET.Element, *names: str, default: float = 0.0) -> float:
    raw = _attr(elem, *names, default="")
    try:
        return float(raw) if raw else default
    except ValueError:
        return default


def parse_crimson3_cd3(
    data: bytes,
    source_name: str = "",
) -> tuple[list[HmiScreenInfo], list[TagInfo], dict[str, str]]:
    """Decompress a Crimson 3.0 ``.cd3`` file and extract pages, widgets, and tags."""
    raw = decompress_crimson3_cd3(data)
    text = raw.decode("utf-8", errors="replace")

    default_name = Path(source_name).stem if source_name else "Crimson3_HMI"
    meta: dict[str, str] = {"project_name": default_name, "model": "Crimson 3.0"}
    tags: list[TagInfo] = []
    tag_source_map: dict[str, str] = {}
    screens: list[HmiScreenInfo] = []

    xml_start = text.find("<")
    if xml_start != -1 and not text.lstrip().startswith("TreeFile"):
        try:
            root = parse_xml_safe(text[xml_start:])
            meta["project_name"] = _attr(root, "name", default=default_name) or default_name
            meta["model"] = _attr(root, "model", default="Crimson 3.0") or "Crimson 3.0"

            for el in root.iter():
                etag = el.tag.split("}", 1)[-1]
                if etag.lower() == "tag":
                    tname = _attr(el, "name")
                    tsrc = _attr(el, "source", "address", "plc_tag")
                    ttype = _attr(el, "type", "datatype")
                    if tname:
                        if tsrc:
                            tag_source_map[tname] = tsrc
                        tags.append(
                            TagInfo(
                                name=tname,
                                data_type=ttype,
                                scope="HMI_TagDB",
                                address=tsrc,
                                description=f"Crimson 3 tag ({meta['model']})",
                            )
                        )

            page_elems = [
                el for el in root.iter() if el.tag.split("}", 1)[-1].lower() in ("page", "display")
            ]
            if page_elems:
                for page_el in page_elems:
                    pname = _attr(page_el, "name", default=default_name) or default_name
                    pw = int(_attr_float(page_el, "width", "w", default=800))
                    ph = int(_attr_float(page_el, "height", "h", default=480))
                    widgets: list[HmiWidgetInfo] = []
                    screen_tags: list[str] = []

                    for child in page_el.iter():
                        ctag = child.tag.split("}", 1)[-1]
                        if ctag.lower() in (
                            "widget",
                            "primitive",
                            "button",
                            "indicator",
                            "numericdisplay",
                        ):
                            wname = _attr(child, "name", default=ctag)
                            wtype = _attr(child, "type", default=ctag)
                            wx = _attr_float(child, "x", "left", default=0.0)
                            wy = _attr_float(child, "y", "top", default=0.0)
                            ww = _attr_float(child, "w", "width", default=120.0)
                            wh = _attr_float(child, "h", "height", default=40.0)
                            wcap = _attr(child, "caption", "text", "label", default="")
                            raw_tag = _attr(child, "tag", "source", "binding", default="")
                            refs: list[str] = []
                            if raw_tag:
                                mapped = tag_source_map.get(raw_tag, raw_tag)
                                refs.append(mapped)
                            for addr in _SLC_ADDR_RE.findall(
                                " ".join(child.attrib.values()) + (child.text or "")
                            ):
                                if addr not in refs:
                                    refs.append(addr)
                            for r in refs:
                                if r not in screen_tags:
                                    screen_tags.append(r)

                            widgets.append(
                                HmiWidgetInfo(
                                    name=wname,
                                    widget_type=wtype,
                                    x=wx,
                                    y=wy,
                                    width=ww,
                                    height=wh,
                                    caption=wcap,
                                    tag_refs=refs,
                                )
                            )

                    screens.append(
                        HmiScreenInfo(
                            name=pname,
                            hmi_family="Crimson 3.0",
                            width=pw,
                            height=ph,
                            widgets=widgets,
                            tag_refs=screen_tags,
                            details=f"{meta['model']} · Decompressed {len(raw)} bytes via LZF",
                        )
                    )
        except (ET.ParseError, ValueError) as exc:
            _LOG.debug("Crimson 3 XML parse skipped: %s", exc)

    if not screens:
        # Fallback scanner for non-XML decompressed Crimson 3 streams
        tag_refs = list(dict.fromkeys(_SLC_ADDR_RE.findall(text)))
        screens.append(
            HmiScreenInfo(
                name=meta["project_name"],
                hmi_family="Crimson 3.0",
                width=800,
                height=480,
                tag_refs=tag_refs,
                details=f"Decompressed {len(raw)} bytes via LZF (raw scan)",
            )
        )

    return screens, tags, meta


def parse_crimson3_project(data: bytes, source_name: str = "") -> ProjectIR:
    """Parse a standalone Crimson 3.0 ``.cd3`` file into a :class:`ProjectIR`."""
    screens, tags, meta = parse_crimson3_cd3(data, source_name=source_name)
    name = meta.get("project_name") or Path(source_name).stem or "Crimson3_HMI"
    model = meta.get("model") or "Crimson 3.0"
    return ProjectIR(
        source_name=source_name,
        format_id="cd3",
        controller=ControllerInfo(
            name=name,
            processor_type=model,
            family="Crimson 3.0",
            target_type="HMI",
        ),
        tags=tags,
        hardware=[
            HardwareNode(
                name=name,
                catalog_number=model,
                category="HMI",
                vendor="Red Lion Controls",
                details=f"Crimson 3.0 ({len(screens)} page(s))",
            )
        ],
        hmi_screens=screens,
    )
