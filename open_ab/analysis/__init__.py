"""Static analysis engines: cross-reference, lint (OA001-OA006), and hardware inventory."""

from open_ab.analysis.hardware import build_hardware_inventory
from open_ab.analysis.lint import run_lint
from open_ab.analysis.xref import build_xref

__all__ = ["build_hardware_inventory", "build_xref", "run_lint"]
