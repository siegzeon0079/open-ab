"""Command-line interface for open-ab."""

from __future__ import annotations

import argparse
import json
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

try:
    import lzma
except ImportError:  # pragma: no cover - e.g. minimal Pyodide environments
    lzma = None  # type: ignore[assignment]

from open_ab import __version__
from open_ab.analysis.hardware import build_hardware_inventory
from open_ab.analysis.lint import run_lint
from open_ab.analysis.xref import build_xref
from open_ab.demos.generator import generate_all_demos
from open_ab.exporters.bundle_export import export_zip_bundle
from open_ab.exporters.csv_export import export_csv_bundle
from open_ab.exporters.html_dossier import export_html_dossier
from open_ab.exporters.json_export import export_json
from open_ab.exporters.l5x_export import export_l5x
from open_ab.exporters.plcopen_xml import export_plcopen_xml
from open_ab.parsers.detector import parse_file


def _prepare_ir(file_path: Path):
    ir = parse_file(file_path)
    if not ir.xref:
        ir.xref = build_xref(ir)
    ir.diagnostics = run_lint(ir)
    return ir


def _cmd_inspect(args: argparse.Namespace) -> int:
    ir = _prepare_ir(Path(args.file))
    hw = build_hardware_inventory(ir)
    summary = hw["summary"]
    total_routines = sum(len(p.routines) for p in ir.programs) + sum(len(a.routines) for a in ir.aois)
    err_count = sum(1 for d in ir.diagnostics if d.severity.upper() == "ERROR")
    warn_count = sum(1 for d in ir.diagnostics if d.severity.upper() == "WARNING")
    info_count = sum(1 for d in ir.diagnostics if d.severity.upper() == "INFO")

    ctrl = ir.controller
    lines = [
        f"Format:     {ir.format_id}",
        f"Source:     {ir.source_name}",
        f"Controller: {ctrl.name}" + (f" ({ctrl.processor_type})" if ctrl.processor_type else ""),
        f"Tasks:      {len(ir.tasks)} ({sum(1 for t in ir.tasks if t.is_safety)} safety)",
        f"Programs:   {len(ir.programs)} ({total_routines} routines, {len(ir.aois)} AOIs)",
        f"Tags:       {len(ir.tags)}",
        (
            f"Hardware:   {summary['device_count']} modules ({summary['safety_count']} safety), "
            f"{summary['motion_axis_count']} axes, {summary['drive_count']} drives"
        ),
        f"HMI:        {summary['hmi_screen_count']} screen(s)",
        f"CrossRef:   {len(ir.xref)} reference(s)",
        f"Lint:       {err_count} error(s), {warn_count} warning(s), {info_count} info",
    ]
    print("\n".join(lines))
    return 0


def _cmd_export(args: argparse.Namespace) -> int:
    ir = _prepare_ir(Path(args.file))
    out = Path(args.output)
    fmt = args.format.lower()
    if fmt == "html":
        export_html_dossier(ir, out)
        print(f"Wrote HTML dossier: {out}")
    elif fmt == "json":
        export_json(ir, out)
        print(f"Wrote JSON IR: {out}")
    elif fmt == "csv":
        files = export_csv_bundle(ir, out)
        for path in files:
            print(f"Wrote CSV: {path}")
    elif fmt == "plcopen":
        export_plcopen_xml(ir, out)
        print(f"Wrote PLCopen XML: {out}")
    elif fmt == "l5x":
        export_l5x(ir, out)
        print(f"Wrote L5X XML: {out}")
    elif fmt == "zip":
        export_zip_bundle(ir, out)
        print(f"Wrote export bundle: {out}")
    else:
        print(f"Unsupported export format: {fmt}", file=sys.stderr)
        return 2
    return 0


def _cmd_lint(args: argparse.Namespace) -> int:
    ir = _prepare_ir(Path(args.file))
    diags = ir.diagnostics
    if args.format == "json":
        payload = [
            {
                "code": d.code,
                "severity": d.severity,
                "message": d.message,
                "location": d.location,
                "tag": d.tag,
            }
            for d in diags
        ]
        print(json.dumps(payload, indent=2))
    else:
        if not diags:
            print("No lint diagnostics found.")
        for d in diags:
            loc = f" [{d.location}]" if d.location else ""
            print(f"{d.code} {d.severity}{loc}: {d.message}")

    has_error = any(d.severity.upper() == "ERROR" for d in diags)
    return 1 if (args.fail_on_error and has_error) else 0


def _cmd_demos(args: argparse.Namespace) -> int:
    paths = generate_all_demos(Path(args.out))
    for path in paths:
        print(f"Generated demo: {path}")
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="open-ab",
        description="Clean-room offline inspector for Allen-Bradley / Rockwell archives.",
    )
    parser.add_argument(
        "--version",
        "-V",
        action="version",
        version=f"open-ab {__version__}",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_inspect = sub.add_parser("inspect", help="Print a structured summary of an archive.")
    p_inspect.add_argument("file", help="Path to .L5X, .ACD, .L5K, .RSS, .SLC, or .zip archive.")
    p_inspect.set_defaults(func=_cmd_inspect)

    p_export = sub.add_parser("export", help="Export dossier HTML, JSON IR, L5X XML, PLCopen XML, CSV, or zip bundle.")
    p_export.add_argument("file", help="Input archive path.")
    p_export.add_argument("-o", "--output", required=True, help="Output file or directory.")
    p_export.add_argument(
        "--format",
        choices=["html", "json", "csv", "l5x", "plcopen", "zip"],
        default="html",
        help="Export format (default: html).",
    )
    p_export.set_defaults(func=_cmd_export)

    p_lint = sub.add_parser("lint", help="Run OA001-OA006 static diagnostics.")
    p_lint.add_argument("file", help="Input archive path.")
    p_lint.add_argument(
        "--format",
        choices=["text", "json"],
        default="text",
        help="Output format (default: text).",
    )
    p_lint.add_argument(
        "--fail-on-error",
        action="store_true",
        help="Return exit code 1 if any ERROR diagnostic is found.",
    )
    p_lint.set_defaults(func=_cmd_lint)

    p_demos = sub.add_parser("demos", help="Generate all 5 clean-room synthetic demo archives (Demos 1-5).")
    p_demos.add_argument("--out", required=True, help="Output directory for generated demos.")
    p_demos.set_defaults(func=_cmd_demos)

    return parser


_EXPECTED_ERRORS: tuple[type[BaseException], ...] = (
    FileNotFoundError,
    IsADirectoryError,
    PermissionError,
    ValueError,
    OSError,
    zipfile.BadZipFile,
    ET.ParseError,
) + ((lzma.LZMAError,) if lzma is not None else ())


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except _EXPECTED_ERRORS as exc:
        msg = " ".join(str(exc).splitlines()).strip() or type(exc).__name__
        print(f"open-ab: error: {msg}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
