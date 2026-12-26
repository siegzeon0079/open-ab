"""Section 3g Hardware, CIP Motion, Safety & VFD Diff inventory builder."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from open_ab.ir.model import ProjectIR


def build_hardware_inventory(ir: ProjectIR) -> dict[str, Any]:
    """Build a structured inventory dict matching design_guidelines.md Section 3g."""
    devices = [asdict(node) for node in ir.hardware]
    safety_devices = [d for d in devices if d.get("is_safety")]
    motion_axes = [asdict(axis) for axis in ir.motion_axes]
    drives = [asdict(drive) for drive in ir.drives]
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
    drive_diff_count = sum(len(d.diffs) for d in ir.drives)

    return {
        "devices": devices,
        "modules": devices,
        "safety_devices": safety_devices,
        "motion_axes": motion_axes,
        "drives": drives,
        "hmi_screens": hmi_screens,
        "summary": {
            "device_count": len(devices),
            "safety_count": len(safety_devices),
            "motion_axis_count": len(motion_axes),
            "drive_count": len(drives),
            "drive_diff_count": drive_diff_count,
            "hmi_screen_count": len(hmi_screens),
        },
    }
