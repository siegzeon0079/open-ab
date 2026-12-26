"""Deterministic ``export.zip`` bundle exporter (HTML, JSON, PLCopen XML, CSVs, SVGs)."""

from __future__ import annotations

import re
import tempfile
import zipfile
from pathlib import Path

from open_ab.exporters.csv_export import export_csv_bundle
from open_ab.exporters.html_dossier import export_html_dossier
from open_ab.exporters.json_export import export_json
from open_ab.exporters.l5x_export import export_l5x
from open_ab.exporters.plcopen_xml import export_plcopen_xml
from open_ab.ir.model import ProjectIR
from open_ab.ladder.svg_fbd import render_fbd_svg
from open_ab.ladder.svg_hmi import render_hmi_svg
from open_ab.ladder.svg_ladder import render_rung_svg

_FIXED_DT = (2026, 1, 15, 0, 0, 0)
_SLUG_RE = re.compile(r"[^A-Za-z0-9_.-]+")


def _slug(text: str) -> str:
    return _SLUG_RE.sub("_", text.strip()).strip("_") or "item"


def _write_entry(zf: zipfile.ZipFile, arcname: str, data: bytes) -> None:
    zi = zipfile.ZipInfo(arcname, date_time=_FIXED_DT)
    zi.compress_type = zipfile.ZIP_DEFLATED
    zf.writestr(zi, data)


def export_zip_bundle(ir: ProjectIR, out_path: Path) -> Path:
    """Write a complete offline ``export.zip`` bundle for ``ir``."""
    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)

    html_doc = export_html_dossier(ir)
    json_doc = export_json(ir)
    plcopen_doc = export_plcopen_xml(ir)
    l5x_doc = export_l5x(ir)

    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        _write_entry(zf, "dossier.html", html_doc.encode("utf-8"))
        _write_entry(zf, "project.json", (json_doc + "\n").encode("utf-8"))
        _write_entry(zf, "plcopen.xml", plcopen_doc.encode("utf-8"))
        _write_entry(zf, "project.L5X", l5x_doc.encode("utf-8"))

        with tempfile.TemporaryDirectory() as tmpdir:
            csv_files = export_csv_bundle(ir, Path(tmpdir))
            for csv_path in sorted(csv_files, key=lambda p: p.name):
                _write_entry(zf, f"csv/{csv_path.name}", csv_path.read_bytes())

        for prog in ir.programs:
            for routine in prog.routines:
                base = f"{_slug(prog.name)}_{_slug(routine.name)}"
                for rung in routine.rungs:
                    try:
                        svg = render_rung_svg(
                            rung.neutral_text, rung_number=rung.number, comment=rung.comment
                        )
                        _write_entry(
                            zf,
                            f"svg/lad/{base}_rung{rung.number:03d}.svg",
                            svg.encode("utf-8"),
                        )
                    except (ValueError, RuntimeError):
                        continue
                if routine.fbd_elements or routine.language.upper() == "FBD":
                    try:
                        svg = render_fbd_svg(routine)
                        _write_entry(zf, f"svg/fbd/{base}.svg", svg.encode("utf-8"))
                    except (ValueError, RuntimeError):
                        continue

        for aoi in ir.aois:
            for routine in aoi.routines:
                base = f"AOI_{_slug(aoi.name)}_{_slug(routine.name)}"
                for rung in routine.rungs:
                    try:
                        svg = render_rung_svg(
                            rung.neutral_text, rung_number=rung.number, comment=rung.comment
                        )
                        _write_entry(
                            zf,
                            f"svg/lad/{base}_rung{rung.number:03d}.svg",
                            svg.encode("utf-8"),
                        )
                    except (ValueError, RuntimeError):
                        continue

        for idx, screen in enumerate(ir.hmi_screens):
            try:
                svg = render_hmi_svg(screen)
                _write_entry(
                    zf,
                    f"svg/hmi/{idx:02d}_{_slug(screen.name)}.svg",
                    svg.encode("utf-8"),
                )
            except (ValueError, RuntimeError):
                continue

    return target
