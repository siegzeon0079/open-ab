"""Build deterministic clean-room synthetic demos and Pyodide package into web/demos/."""

from __future__ import annotations

import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from open_ab.demos.generator import generate_all_demos
from open_ab.exporters.bundle_export import export_zip_bundle
from open_ab.exporters.html_dossier import export_html_dossier
from open_ab.exporters.json_export import export_json
from open_ab.exporters.l5x_export import export_l5x
from open_ab.exporters.plcopen_xml import export_plcopen_xml
from open_ab.parsers.detector import parse_file

_FIXED_DT = (2026, 1, 15, 0, 0, 0)

_DEMO_LABELS = {
    "01_bottling_line_logix": ("Bottling Line (ControlLogix + Safety + Motion)", "Línea de Embotellado (ControlLogix + Seguridad)"),
    "02_water_treatment_optix": ("Water Treatment (CompactLogix + Optix P&ID)", "Planta de Agua (CompactLogix + Optix P&ID)"),
    "03_kiln_furnace_slc500": ("Kiln Furnace (SLC 500 + Crimson 3)", "Horno de Cocción (SLC 500 + Crimson 3)"),
    "04_grain_silo_micro850": ("Grain Silo (Micro850 + PF525 + PV800)", "Silo de Grano (Micro850 + PF525 + PV800)"),
    "05_palletizer_hmi_cell": ("Palletizer Cell (PVPlus .apa + PF40P)", "Celda Paletizadora (PVPlus .apa + PF40P)"),
}


def _package_open_ab_zip(out_zip: Path) -> str:
    pkg_dir = REPO_ROOT / "open_ab"
    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for py_file in sorted(pkg_dir.rglob("*.py")):
            if "__pycache__" in py_file.parts:
                continue
            rel = py_file.relative_to(REPO_ROOT).as_posix()
            zi = zipfile.ZipInfo(rel, date_time=_FIXED_DT)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(zi, py_file.read_bytes())
    return hashlib.sha256(out_zip.read_bytes()).hexdigest()[:8]


def _stamp_index_html(web_dir: Path) -> tuple[str, str]:
    """Update styles.css?v=<hash> and app.js?v=<hash> in web/index.html deterministically."""
    index_path = web_dir / "index.html"
    css_hash = hashlib.sha256((web_dir / "styles.css").read_bytes()).hexdigest()[:8]
    js_hash = hashlib.sha256((web_dir / "app.js").read_bytes()).hexdigest()[:8]
    html_text = index_path.read_text(encoding="utf-8")
    updated = re.sub(
        r'href="styles\.css(?:\?v=[^"]*)?"',
        f'href="styles.css?v={css_hash}"',
        html_text,
    )
    updated = re.sub(
        r'src="app\.js(?:\?v=[^"]*)?"',
        f'src="app.js?v={js_hash}"',
        updated,
    )
    if updated != html_text:
        index_path.write_text(updated, encoding="utf-8")
    return css_hash, js_hash


def build_web_demos(out_dir: Path | None = None) -> Path:
    demos_dir = Path(out_dir) if out_dir else (REPO_ROOT / "web" / "demos")
    demos_dir.mkdir(parents=True, exist_ok=True)

    pkg_zip = demos_dir / "open_ab.zip"
    pkg_hash = _package_open_ab_zip(pkg_zip)

    raw_paths = generate_all_demos(demos_dir)
    manifest_demos: list[dict[str, str]] = []
    combined_hash = hashlib.sha256(pkg_zip.read_bytes())

    for raw_path in raw_paths:
        ir = parse_file(raw_path)
        stem = raw_path.stem
        html_path = demos_dir / f"{stem}.html"
        json_path = demos_dir / f"{stem}.json"
        l5x_path = demos_dir / f"{stem}.L5X"
        plcopen_path = demos_dir / f"{stem}.plcopen.xml"
        bundle_path = demos_dir / f"{stem}_export.zip"

        html_doc = export_html_dossier(ir, html_path)
        export_json(ir, json_path)
        if l5x_path.resolve() != raw_path.resolve():
            export_l5x(ir, l5x_path)
        export_plcopen_xml(ir, plcopen_path)
        export_zip_bundle(ir, bundle_path)
        combined_hash.update(html_doc.encode("utf-8"))

        label_en, label_es = _DEMO_LABELS.get(stem, (stem, stem))
        manifest_demos.append(
            {
                "id": stem,
                "label_en": label_en,
                "label_es": label_es,
                "archive": f"demos/{raw_path.name}",
                "html": f"demos/{html_path.name}",
                "json": f"demos/{json_path.name}",
                "l5x": f"demos/{l5x_path.name}",
                "plcopen": f"demos/{plcopen_path.name}",
                "export_zip": f"demos/{bundle_path.name}",
            }
        )

    build_hash = combined_hash.hexdigest()[:8]
    manifest = {
        "build_hash": build_hash,
        "pkg_hash": pkg_hash,
        "pkg_zip": "demos/open_ab.zip",
        "demos": manifest_demos,
    }
    (demos_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    if out_dir is None:
        css_hash, js_hash = _stamp_index_html(REPO_ROOT / "web")
        print(
            f"Built {len(manifest_demos)} demo(s) + open_ab.zip ({pkg_hash}) "
            f"[styles.css?v={css_hash}, app.js?v={js_hash}] in {demos_dir}"
        )
    else:
        print(f"Built {len(manifest_demos)} demo(s) + open_ab.zip ({pkg_hash}) in {demos_dir}")
    return demos_dir


if __name__ == "__main__":
    build_web_demos()
