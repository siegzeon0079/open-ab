"""Structured ProjectIR JSON exporter."""

from __future__ import annotations

import json
from pathlib import Path

from open_ab.ir.model import ProjectIR


def export_json(ir: ProjectIR, out_path: Path | None = None) -> str:
    """Serialize a ProjectIR instance to formatted JSON, optionally writing to out_path."""
    payload = json.dumps(ir.to_dict(), indent=2, ensure_ascii=False)
    if out_path is not None:
        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(payload + "\n", encoding="utf-8")
    return payload
