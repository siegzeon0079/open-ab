"""Format detection and top-level parser dispatch for open-ab."""

from __future__ import annotations

import io
import logging
import zipfile
from pathlib import Path

from open_ab.containers.limits import (
    MAX_ZIP_MEMBERS,
    MAX_ZIP_TOTAL_BYTES,
    read_zip_member_bounded,
)
from open_ab.containers.ole2 import Ole2File
from open_ab.ir.model import ControllerInfo, HardwareNode, ProjectIR
from open_ab.parsers.ccw_micro800 import (
    parse_ccw_ccwarc,
    parse_ccw_udfb_7z,
    parse_ccw_udfb_zip,
)
from open_ab.parsers.drive_pf40p import parse_pf40p_csf, parse_pf40p_project
from open_ab.parsers.drive_pf525 import parse_pf525_iuux, parse_pf525_project
from open_ab.parsers.hmi_crimson3 import parse_crimson3_cd3, parse_crimson3_project
from open_ab.parsers.hmi_optix import parse_optix_bundle, parse_optix_project
from open_ab.parsers.hmi_pb32 import (
    parse_pb32_pba,
    parse_pb32_pva,
    parse_pv800_cha,
    parse_pv800_cha_project,
)
from open_ab.parsers.hmi_pvplus import parse_pvplus_apa, parse_pvplus_gfx, parse_pvplus_project
from open_ab.parsers.hmi_vpd import is_vpd_path, is_vpd_zip, parse_vpd_project
from open_ab.parsers.logix_acd import parse_acd
from open_ab.parsers.logix_l5k import parse_l5k
from open_ab.parsers.logix_l5x import parse_l5x
from open_ab.parsers.slc_rss import parse_rss
from open_ab.parsers.slc_text import parse_slc_text, parse_sy5_symbols

_LOG = logging.getLogger(__name__)

_OLE2_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_ZIP_MAGIC = b"PK\x03\x04"
_SEVENZ_MAGIC = b"7z\xbc\xaf\x27\x1c"

_EXT_MAP = {
    ".l5x": "l5x",
    ".acd": "acd",
    ".l5k": "l5k",
    ".rss": "rss",
    ".slc": "slc",
    ".sy5": "sy5",
    ".zip": "zip",
    ".cd3": "cd3",
    ".ccwarc": "ccwarc",
    ".7z": "udfb_7z",
    ".iuux": "iuux",
    ".csf": "csf",
    ".apa": "apa",
    ".mer": "apa",
    ".gfx": "gfx",
    ".ggfx": "gfx",
    ".optix": "optix",
    ".pba": "pba",
    ".pva": "pva",
    ".cha": "cha",
    ".vpd": "vpd",
}


def _sniff_ole2_format(data: bytes) -> str:
    try:
        full_streams = [s.replace("\\", "/").lower() for s in Ole2File(data).list_streams()]
    except (ValueError, KeyError, OSError):
        return "unknown"
    streams = {Path(s).name for s in full_streams}
    if "summary" in streams and "screenviews" in streams:
        return "pba"
    if "contents" in streams:
        return "gfx"
    if "ls00000409" in streams or any(s.endswith((".gfx", ".ggfx")) for s in streams):
        return "apa"
    if any(
        "program files" in s
        or "data files" in s
        or "controller" in s
        or s.startswith("lad ")
        or "/lad " in s
        for s in full_streams
    ):
        return "rss"
    return "unknown"


def detect_format(path: Path, data: bytes | None = None) -> str:
    """Detect the Allen-Bradley format ID from magic bytes and file extension."""
    ext = path.suffix.lower()
    name_low = path.name.lower()
    if data is None and path.exists() and path.is_file():
        with path.open("rb") as fh:
            data = fh.read(4096)

    if data:
        head = data[:1024]
        if data.startswith(_OLE2_MAGIC):
            if ext in (".apa", ".gfx", ".pba", ".rss"):
                return ext[1:]
            if ext == ".mer":
                return "apa"
            if ext == ".ggfx":
                return "gfx"
            if len(data) > 512:
                return _sniff_ole2_format(data)
            return "unknown"
        if data.startswith(_SEVENZ_MAGIC):
            return "udfb_7z"
        if data.startswith(_ZIP_MAGIC):
            if ext == ".ccwarc":
                return "ccwarc"
            if ext == ".iuux":
                return "iuux"
            if ext in (".apa", ".mer"):
                return "apa"
            if ext == ".vpd":
                return "vpd"
            if is_vpd_zip(data) or is_vpd_path(path):
                return "vpd"
            return "zip"
        if b"<RSLogix5000Content" in head:
            return "l5x"
        if b"IE_VER" in head:
            return "l5k"
        if ext == ".acd" or ext.startswith(".acd_v"):
            return "acd"
        if b"SOR " in head and b"EOR" in data[:8192]:
            return "slc"
        if ext == ".gfx" and len(data) >= 8 and data[4:8] == b"\x00\x00\x42\x00":
            return "gfx"

    if name_low.endswith(".udfb.7z"):
        return "udfb_7z"
    return _EXT_MAP.get(ext, "unknown")


def _parse_zip_bundle(data: bytes, source_name: str) -> ProjectIR:
    slc_text = ""
    slc_name = ""
    sy5_text = ""
    cd3_entries: list[tuple[str, bytes]] = []
    iuux_entries: list[tuple[str, bytes]] = []
    csf_entries: list[tuple[str, bytes]] = []
    apa_entries: list[tuple[str, bytes]] = []
    gfx_entries: list[tuple[str, bytes]] = []
    pba_entries: list[tuple[str, bytes]] = []
    pva_entries: list[tuple[str, bytes]] = []
    cha_entries: list[tuple[str, bytes]] = []
    optix_files: dict[str, bytes] = {}
    has_optix = False
    other_member: tuple[str, str, bytes] | None = None
    has_ccwsln = False
    has_acfproj = False
    stf_count = 0
    has_summary = False
    has_isaxml = False
    nested_ccwarc_entries: list[tuple[str, bytes]] = []

    with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
        infos = [i for i in zf.infolist() if not i.is_dir()]
        if len(infos) > MAX_ZIP_MEMBERS:
            raise ValueError(
                f"ZIP archive contains {len(infos)} members, exceeding limit ({MAX_ZIP_MEMBERS})"
            )
        total_read = 0
        for info in infos:
            member_path = Path(info.filename)
            ext = member_path.suffix.lower()
            low = member_path.name.lower()
            raw = read_zip_member_bounded(zf, info)
            total_read += len(raw)
            if total_read > MAX_ZIP_TOTAL_BYTES:
                raise ValueError(
                    f"ZIP archive exceeds maximum total decompressed size ({MAX_ZIP_TOTAL_BYTES} bytes)"
                )
            if low.endswith(".ccwsln"):
                has_ccwsln = True
            elif ext == ".ccwarc":
                nested_ccwarc_entries.append((info.filename, raw))
            elif ext == ".acfproj":
                has_acfproj = True
            elif ext == ".stf":
                stf_count += 1
            elif low == "summary.xml":
                has_summary = True
            elif ext == ".isaxml":
                has_isaxml = True

            if ext == ".optix":
                has_optix = True
                optix_files[info.filename] = raw
            elif ext in (".yaml", ".yml", ".svg"):
                optix_files[info.filename] = raw
            elif ext == ".slc":
                slc_text = raw.decode("utf-8-sig", errors="replace")
                slc_name = info.filename
            elif ext == ".sy5":
                sy5_text = raw.decode("utf-8-sig", errors="replace")
            elif ext == ".cd3":
                cd3_entries.append((info.filename, raw))
            elif ext == ".iuux":
                iuux_entries.append((info.filename, raw))
            elif ext == ".csf":
                csf_entries.append((info.filename, raw))
            elif ext in (".apa", ".mer"):
                apa_entries.append((info.filename, raw))
            elif ext in (".gfx", ".ggfx"):
                gfx_entries.append((info.filename, raw))
            elif ext == ".pba":
                pba_entries.append((info.filename, raw))
            elif ext == ".pva":
                pva_entries.append((info.filename, raw))
            elif ext == ".cha":
                cha_entries.append((info.filename, raw))
            elif ext in (".l5x", ".l5k", ".acd", ".rss") and other_member is None:
                other_member = (ext[1:], info.filename, raw)

    if has_ccwsln:
        return parse_ccw_ccwarc(data, source_name=source_name)
    if has_summary and has_isaxml and not slc_text and other_member is None:
        return parse_ccw_udfb_zip(data, source_name=source_name)

    ir: ProjectIR | None = None
    if slc_text:
        ir = parse_slc_text(slc_text, sy5_text=sy5_text, source_name=source_name or slc_name)
    elif other_member is not None:
        fmt, mname, raw = other_member
        if fmt == "l5x":
            ir = parse_l5x(raw, source_name=mname)
        elif fmt == "l5k":
            ir = parse_l5k(raw, source_name=mname)
        elif fmt == "acd":
            ir = parse_acd(raw, source_name=mname)
        else:
            ir = parse_rss(raw, source_name=mname)
    elif nested_ccwarc_entries:
        ir = parse_ccw_ccwarc(nested_ccwarc_entries[0][1], source_name=nested_ccwarc_entries[0][0])
        for ccw_name, ccw_raw in nested_ccwarc_entries[1:]:
            try:
                sub = parse_ccw_ccwarc(ccw_raw, source_name=ccw_name)
                ir.programs.extend(sub.programs)
                ir.aois.extend(sub.aois)
                ir.tags.extend(sub.tags)
                ir.hardware.extend(sub.hardware)
                ir.drives.extend(sub.drives)
                ir.hmi_screens.extend(sub.hmi_screens)
                ir.diagnostics.extend(sub.diagnostics)
            except (zipfile.BadZipFile, ValueError, OSError) as exc:
                _LOG.debug("Skipping unreadable nested .ccwarc entry %s: %s", ccw_name, exc)
    elif apa_entries:
        ir = parse_pvplus_project(apa_entries[0][1], source_name=apa_entries[0][0])
        apa_entries = apa_entries[1:]
    elif pba_entries:
        ir = parse_pb32_pba(pba_entries[0][1], source_name=pba_entries[0][0])
        pba_entries = pba_entries[1:]
    elif pva_entries:
        ir = parse_pb32_pva(pva_entries[0][1], source_name=pva_entries[0][0])
        pva_entries = pva_entries[1:]
    elif has_optix:
        ir = parse_optix_project(data, source_name=source_name)
        has_optix = False
    elif cd3_entries:
        ir = parse_crimson3_project(cd3_entries[0][1], source_name=cd3_entries[0][0])
        cd3_entries = cd3_entries[1:]
    elif gfx_entries:
        ir = parse_pvplus_project(gfx_entries[0][1], source_name=gfx_entries[0][0])
        gfx_entries = gfx_entries[1:]
    elif cha_entries:
        ir = parse_pv800_cha_project(cha_entries[0][1], source_name=cha_entries[0][0])
        cha_entries = cha_entries[1:]
    elif iuux_entries:
        ir = parse_pf525_project(iuux_entries[0][1], source_name=iuux_entries[0][0])
        iuux_entries = iuux_entries[1:]
    elif csf_entries:
        ir = parse_pf40p_project(csf_entries[0][1], source_name=csf_entries[0][0])
        csf_entries = csf_entries[1:]
    elif has_acfproj or stf_count > 0 or has_isaxml:
        ir = parse_ccw_ccwarc(data, source_name=source_name)
    else:
        raise ValueError(f"Unsupported .zip bundle with no recognized PLC/HMI payload: {source_name}")

    # Attach companion Optix HMI project if present
    if has_optix and optix_files:
        screens, hw_nodes, optix_meta = parse_optix_bundle(optix_files, source_name=source_name)
        ir.hmi_screens.extend(screens)
        ir.hardware.extend(hw_nodes)
        ir.metadata.update(optix_meta)

    for apa_name, apa_raw in apa_entries:
        try:
            screens, hmi_tags, hw_nodes = parse_pvplus_apa(apa_raw, source_name=apa_name)
            ir.hmi_screens.extend(screens)
            ir.tags.extend(hmi_tags)
            ir.hardware.extend(hw_nodes)
        except (ValueError, OSError) as exc:
            _LOG.debug("Skipping unreadable .apa entry %s: %s", apa_name, exc)

    for gfx_name, gfx_raw in gfx_entries:
        try:
            ir.hmi_screens.append(parse_pvplus_gfx(gfx_raw, screen_name=gfx_name))
        except (ValueError, OSError) as exc:
            _LOG.debug("Skipping unreadable .gfx entry %s: %s", gfx_name, exc)

    for pba_name, pba_raw in pba_entries:
        try:
            sub = parse_pb32_pba(pba_raw, source_name=pba_name)
            ir.hmi_screens.extend(sub.hmi_screens)
            ir.tags.extend(sub.tags)
            ir.hardware.extend(sub.hardware)
        except (ValueError, OSError) as exc:
            _LOG.debug("Skipping unreadable .pba entry %s: %s", pba_name, exc)

    for pva_name, pva_raw in pva_entries:
        try:
            sub = parse_pb32_pva(pva_raw, source_name=pva_name)
            ir.hmi_screens.extend(sub.hmi_screens)
            ir.tags.extend(sub.tags)
            ir.hardware.extend(sub.hardware)
        except (ValueError, OSError) as exc:
            _LOG.debug("Skipping unreadable .pva entry %s: %s", pva_name, exc)

    for cha_name, cha_raw in cha_entries:
        screen, diag = parse_pv800_cha(cha_raw, source_name=cha_name)
        ir.hmi_screens.append(screen)
        ir.diagnostics.append(diag)

    for cd3_name, cd3_raw in cd3_entries:
        try:
            screens, _cd3_tags, _meta = parse_crimson3_cd3(cd3_raw, source_name=cd3_name)
            ir.hmi_screens.extend(screens)
        except (ValueError, OSError) as exc:
            _LOG.debug("Skipping unreadable .cd3 entry %s: %s", cd3_name, exc)

    for iuux_name, iuux_raw in iuux_entries:
        try:
            drive = parse_pf525_iuux(iuux_raw, source_name=iuux_name)
            ir.drives.append(drive)
            ir.hardware.append(
                HardwareNode(
                    name=drive.name,
                    catalog_number=drive.model,
                    category="DRIVE",
                    vendor="Rockwell Automation",
                    rack_slot_addr=drive.address,
                    firmware=drive.firmware,
                    details=drive.rating,
                )
            )
        except (zipfile.BadZipFile, ValueError) as exc:
            _LOG.debug("Skipping unreadable .iuux entry %s: %s", iuux_name, exc)

    for csf_name, csf_raw in csf_entries:
        try:
            drive = parse_pf40p_csf(csf_raw, source_name=csf_name)
            ir.drives.append(drive)
            ir.hardware.append(
                HardwareNode(
                    name=drive.name,
                    catalog_number=drive.model,
                    category="DRIVE",
                    vendor="Rockwell Automation",
                    rack_slot_addr=drive.address,
                    firmware=drive.firmware,
                    details=drive.rating,
                )
            )
        except ValueError as exc:
            _LOG.debug("Skipping unreadable .csf entry %s: %s", csf_name, exc)

    ir.metadata["bundle_source"] = source_name
    return ir


def _run_optional_analysis(ir: ProjectIR) -> None:
    try:
        from open_ab.analysis.xref import build_xref

        ir.xref = build_xref(ir)
    except ImportError:
        pass

    try:
        from open_ab.analysis.lint import run_lint

        existing = {(d.code, d.location, d.message) for d in ir.diagnostics}
        for diag in run_lint(ir):
            key = (diag.code, diag.location, diag.message)
            if key not in existing:
                ir.diagnostics.append(diag)
                existing.add(key)
    except ImportError:
        pass


def parse_file(path: str | Path) -> ProjectIR:
    """Read, detect, and parse a supported PLC/HMI/Drive file or .zip bundle into ProjectIR."""
    file_path = Path(path)
    data = file_path.read_bytes()
    fmt = detect_format(file_path, data)
    source_name = file_path.name

    if fmt == "l5x":
        ir = parse_l5x(data, source_name=source_name)
    elif fmt == "acd":
        ir = parse_acd(data, source_name=source_name)
    elif fmt == "l5k":
        ir = parse_l5k(data, source_name=source_name)
    elif fmt == "rss":
        ir = parse_rss(data, source_name=source_name)
    elif fmt == "slc":
        sy5_path = file_path.with_suffix(".SY5")
        if not sy5_path.exists():
            sy5_path = file_path.with_suffix(".sy5")
        sy5_text = sy5_path.read_text(encoding="utf-8-sig", errors="replace") if sy5_path.exists() else ""
        ir = parse_slc_text(
            data.decode("utf-8-sig", errors="replace"),
            sy5_text=sy5_text,
            source_name=source_name,
        )
    elif fmt == "sy5":
        tags = parse_sy5_symbols(data.decode("utf-8-sig", errors="replace"))
        ir = ProjectIR(
            source_name=source_name,
            format_id="sy5",
            controller=ControllerInfo(name=file_path.stem, family="SLC 500"),
            tags=tags,
        )
    elif fmt == "ccwarc":
        ir = parse_ccw_ccwarc(data, source_name=source_name)
    elif fmt == "udfb_zip":
        ir = parse_ccw_udfb_zip(data, source_name=source_name)
    elif fmt == "udfb_7z":
        ir = parse_ccw_udfb_7z(data, source_name=source_name)
    elif fmt == "iuux":
        ir = parse_pf525_project(data, source_name=source_name)
    elif fmt == "csf":
        ir = parse_pf40p_project(data, source_name=source_name)
    elif fmt in ("apa", "gfx"):
        ir = parse_pvplus_project(data, source_name=source_name)
    elif fmt == "optix":
        ir = parse_optix_project(data, source_name=source_name)
    elif fmt == "pba":
        ir = parse_pb32_pba(data, source_name=source_name)
    elif fmt == "pva":
        ir = parse_pb32_pva(data, source_name=source_name)
    elif fmt == "cha":
        ir = parse_pv800_cha_project(data, source_name=source_name)
    elif fmt == "cd3":
        ir = parse_crimson3_project(data, source_name=source_name)
    elif fmt == "vpd":
        ir = parse_vpd_project(data, source_name=source_name)
    elif fmt == "zip":
        ir = _parse_zip_bundle(data, source_name=source_name)
    else:
        raise ValueError(f"Unsupported format '{fmt}' for file: {file_path}")

    _run_optional_analysis(ir)
    return ir
