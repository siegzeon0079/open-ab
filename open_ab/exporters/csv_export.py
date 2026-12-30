"""CSV bundle exporter: tags.csv, hardware.csv, xref.csv, lint.csv, and drives_diff.csv."""

from __future__ import annotations

import csv
import re
from pathlib import Path

from open_ab.analysis.xref import build_xref
from open_ab.ir.model import ProjectIR

_NUMERIC_RE = re.compile(r"^-[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?$")
_CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def sanitize_csv_cell(value: object) -> object:
    """Neutralize spreadsheet formula injection while preserving pure negative numbers."""
    if not isinstance(value, str):
        return value
    if value.startswith(_CSV_FORMULA_PREFIXES):
        if value.startswith("-") and _NUMERIC_RE.match(value):
            return value
        return "'" + value
    return value


def _write_safe_row(writer: csv.writer, row: list[object]) -> None:
    writer.writerow([sanitize_csv_cell(cell) for cell in row])


def export_csv_bundle(ir: ProjectIR, out_dir: Path) -> list[Path]:
    """Write tags.csv, hardware.csv, xref.csv, and (when present) lint.csv & drives_diff.csv."""
    target_dir = Path(out_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []

    # tags.csv
    tags_path = target_dir / "tags.csv"
    with tags_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(
            [
                "name",
                "data_type",
                "scope",
                "address",
                "alias_for",
                "dimensions",
                "value",
                "is_safety",
                "external_access",
                "description",
            ]
        )
        for tag in ir.tags:
            _write_safe_row(
                writer,
                [
                    tag.name,
                    tag.data_type,
                    tag.scope,
                    tag.address,
                    tag.alias_for,
                    tag.dimensions,
                    tag.value,
                    "true" if tag.is_safety else "false",
                    tag.external_access,
                    tag.description,
                ],
            )
    written.append(tags_path)

    # hardware.csv
    hw_path = target_dir / "hardware.csv"
    with hw_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(
            [
                "section",
                "name",
                "model_or_type",
                "category",
                "vendor",
                "parent",
                "rack_slot_addr",
                "firmware",
                "is_safety",
                "details",
            ]
        )
        for node in ir.hardware:
            _write_safe_row(
                writer,
                [
                    "DEVICE",
                    node.name,
                    node.catalog_number,
                    node.category,
                    node.vendor,
                    node.parent,
                    node.rack_slot_addr,
                    node.firmware,
                    "true" if node.is_safety else "false",
                    node.details,
                ],
            )
        for axis in ir.motion_axes:
            inst_str = ", ".join(axis.instructions)
            detail = f"Group: {axis.motion_group}; Module: {axis.module}"
            if inst_str:
                detail += f"; Instructions: {inst_str}"
            if axis.details:
                detail += f"; {axis.details}"
            _write_safe_row(
                writer,
                [
                    "MOTION_AXIS",
                    axis.name,
                    axis.axis_type,
                    "AXIS",
                    "",
                    axis.module,
                    axis.motion_group or "-",
                    "",
                    "false",
                    detail,
                ],
            )
        for drive in ir.drives:
            _write_safe_row(
                writer,
                [
                    "DRIVE",
                    drive.name,
                    drive.model,
                    "DRIVE",
                    "",
                    "",
                    drive.address,
                    drive.firmware,
                    "false",
                    f"{len(drive.diffs)} non-default parameter(s)",
                ],
            )
        for screen in ir.hmi_screens:
            _write_safe_row(
                writer,
                [
                    "HMI_SCREEN",
                    screen.name,
                    screen.hmi_family,
                    "HMI",
                    "",
                    "",
                    f"{screen.width}x{screen.height}" if screen.width or screen.height else "-",
                    "",
                    "false",
                    f"{len(screen.widgets)} widgets; {len(screen.tag_refs)} tags",
                ],
            )
    written.append(hw_path)

    # xref.csv
    xref_entries = ir.xref if ir.xref else build_xref(ir)
    xref_path = target_dir / "xref.csv"
    with xref_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["tag", "location", "access", "instruction", "source"])
        for entry in xref_entries:
            _write_safe_row(writer, [entry.tag, entry.location, entry.access, entry.instruction, entry.source])
    written.append(xref_path)

    # lint.csv (only when diagnostics present)
    if ir.diagnostics:
        lint_path = target_dir / "lint.csv"
        with lint_path.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.writer(fh)
            writer.writerow(["code", "severity", "location", "tag", "message"])
            for diag in ir.diagnostics:
                _write_safe_row(writer, [diag.code, diag.severity, diag.location, diag.tag, diag.message])
        written.append(lint_path)

    # drives_diff.csv (only when drives present)
    if ir.drives:
        diff_path = target_dir / "drives_diff.csv"
        with diff_path.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.writer(fh)
            writer.writerow(
                [
                    "drive",
                    "model",
                    "rating",
                    "address",
                    "param_number",
                    "name",
                    "group",
                    "default_value",
                    "actual_value",
                    "units",
                    "category",
                ]
            )
            for drive in ir.drives:
                for diff in drive.diffs:
                    _write_safe_row(
                        writer,
                        [
                            drive.name,
                            drive.model,
                            drive.rating,
                            drive.address,
                            diff.param_number,
                            diff.name,
                            diff.group,
                            diff.default_value,
                            diff.actual_value,
                            diff.units,
                            diff.category,
                        ],
                    )
        written.append(diff_path)

    return written
