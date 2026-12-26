"""Section 3g Hardware, CIP Motion, Safety & VFD Diff inventory builder."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from open_ab.ir.model import ProjectIR


def build_hardware_inventory(ir: ProjectIR) -> dict[str, Any]:
    """Build a structured inventory dict matching design_guidelines.md Section 3g."""
    devices = [asdict(node) for node in ir.hardware]
    safety_devices = [d for d in devices if d.get("is_safety")]
    safety_tasks = [t.name for t in ir.tasks if t.is_safety]

    # Map motion/drive module names to their IP/address when available
    hw_addr_by_name = {n.name: n.rack_slot_addr for n in ir.hardware if n.rack_slot_addr and n.rack_slot_addr != "-"}
    motion_axes: list[dict[str, Any]] = []
    for axis in ir.motion_axes:
        item = asdict(axis)
        item["address"] = hw_addr_by_name.get(axis.module, "-") if axis.module else "-"
        motion_axes.append(item)

    drives = [asdict(drive) for drive in ir.drives]
    drive_diffs: list[dict[str, Any]] = []
    for drive in ir.drives:
        for diff in drive.diffs:
            drive_diffs.append(
                {
                    "drive": drive.name,
                    "model": drive.model,
                    "rating": drive.rating,
                    "address": drive.address,
                    "firmware": drive.firmware,
                    "param_number": diff.param_number,
                    "name": diff.name,
                    "group": diff.group,
                    "default_value": diff.default_value,
                    "actual_value": diff.actual_value,
                    "units": diff.units,
                    "category": diff.category,
                }
            )

    hmi_screens = [
        {
            "name": screen.name,
            "hmi_family": screen.hmi_family,
            "width": screen.width,
            "height": screen.height,
            "widget_count": len(screen.widgets),
            "tag_refs": list(screen.tag_refs),
            "details": screen.details,
        }
        for screen in ir.hmi_screens
    ]

    pv800_meta = ir.metadata.get("pv800") or ir.metadata.get("library_pvc")

    return {
        "devices": devices,
        "modules": devices,
        "safety_devices": safety_devices,
        "safety_tasks": safety_tasks,
        "motion_axes": motion_axes,
        "drives": drives,
        "drive_diffs": drive_diffs,
        "hmi_screens": hmi_screens,
        "pv800": pv800_meta,
        "summary": {
            "device_count": len(devices),
            "safety_count": len(safety_devices),
            "safety_task_count": len(safety_tasks),
            "motion_axis_count": len(motion_axes),
            "drive_count": len(drives),
            "drive_diff_count": len(drive_diffs),
            "hmi_screen_count": len(hmi_screens),
        },
    }
