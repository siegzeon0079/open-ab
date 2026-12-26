"""Format detection and top-level parser dispatch for open-ab."""

from __future__ import annotations

import io
import logging
import zipfile
from pathlib import Path

from open_ab.ir.model import ControllerInfo, ProjectIR
from open_ab.parsers.ccw_micro800 import (
    parse_ccw_ccwarc,
    parse_ccw_udfb_7z,
    parse_ccw_udfb_zip,
)
from open_ab.parsers.drive_pf40p import parse_pf40p_csf, parse_pf40p_project
from open_ab.parsers.drive_pf525 import parse_pf525_iuux, parse_pf525_project
from open_ab.parsers.logix_acd import parse_acd
from open_ab.parsers.logix_l5k import parse_l5k
from open_ab.parsers.logix_l5x import parse_l5x
from open_ab.parsers.slc_rss import parse_rss
from open_ab.parsers.slc_text import parse_crimson3_stub, parse_slc_text, parse_sy5_symbols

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
}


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
            return "rss"
        if data.startswith(_SEVENZ_MAGIC):
            return "udfb_7z"
        if data.startswith(_ZIP_MAGIC):
            if ext == ".ccwarc":
                return "ccwarc"
            if ext == ".iuux":
                return "iuux"
            return "zip"
        if b"<RSLogix5000Content" in head:
            return "l5x"
        if b"IE_VER" in head:
            return "l5k"
        if ext == ".acd":
            return "acd"
        if b"SOR " in head and b"EOR" in data[:8192]:
            return "slc"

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
    other_member: tuple[str, str, bytes] | None = None
    has_ccwsln = False
    has_summary = False
    has_isaxml = False

    with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            member_path = Path(info.filename)
            ext = member_path.suffix.lower()
            low = member_path.name.lower()
            raw = zf.read(info.filename)
            if low.endswith(".ccwsln"):
                has_ccwsln = True
            elif low == "summary.xml":
                has_summary = True
            elif ext == ".isaxml":
                has_isaxml = True

            if ext == ".slc":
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
            elif ext in (".l5x", ".l5k", ".acd", ".rss") and other_member is None:
                other_member = (ext[1:], info.filename, raw)

    if has_ccwsln:
        return parse_ccw_ccwarc(data, source_name=source_name)
    if has_summary and has_isaxml and not slc_text and other_member is None:
        return parse_ccw_udfb_zip(data, source_name=source_name)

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
    elif iuux_entries:
        ir = parse_pf525_project(iuux_entries[0][1], source_name=iuux_entries[0][0])
        iuux_entries = iuux_entries[1:]
    elif csf_entries:
        ir = parse_pf40p_project(csf_entries[0][1], source_name=csf_entries[0][0])
        csf_entries = csf_entries[1:]
    else:
        raise ValueError(f"Unsupported .zip bundle with no recognized PLC payload: {source_name}")

    for cd3_name, cd3_raw in cd3_entries:
        try:
            screen = parse_crimson3_stub(cd3_raw, source_name=cd3_name)
            ir.hmi_screens.append(screen)
        except (ValueError, OSError) as exc:
            _LOG.debug("Skipping unreadable .cd3 entry %s: %s", cd3_name, exc)

    for iuux_name, iuux_raw in iuux_entries:
        try:
            ir.drives.append(parse_pf525_iuux(iuux_raw, source_name=iuux_name))
        except (zipfile.BadZipFile, ValueError) as exc:
            _LOG.debug("Skipping unreadable .iuux entry %s: %s", iuux_name, exc)

    for csf_name, csf_raw in csf_entries:
        try:
            ir.drives.append(parse_pf40p_csf(csf_raw, source_name=csf_name))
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
    """Read, detect, and parse a supported PLC/HMI file or .zip bundle into ProjectIR."""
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
    elif fmt == "zip":
        ir = _parse_zip_bundle(data, source_name=source_name)
    else:
        raise ValueError(f"Unsupported format '{fmt}' for file: {file_path}")

    _run_optional_analysis(ir)
    return ir
