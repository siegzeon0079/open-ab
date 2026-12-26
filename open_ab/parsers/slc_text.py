"""RSLogix 500 .SLC / .SY5 neutral-text + Crimson 3.0 (.cd3) stub parser."""

from __future__ import annotations

import re
from pathlib import Path

from open_ab.containers.lzf import decompress_crimson3_cd3
from open_ab.ir.model import (
    ControllerInfo,
    HardwareNode,
    HmiScreenInfo,
    ProgramInfo,
    ProjectIR,
    RoutineInfo,
    RungInfo,
    TagInfo,
)

_SLC_ADDR_RE = re.compile(r"\b(?:[NBFTRCISO]\d*:\d+(?:/\d+)?(?:\.\w+)?|S:\d+(?:/\d+)?)\b")
_PROJECT_RE = re.compile(r'^\s*PROJECT\s+"?([^"\r\n]+)"?', re.IGNORECASE)
_PROC_RE = re.compile(r'^\s*PROCESSOR\s+"?([^"\r\n]+)"?', re.IGNORECASE)
_LADDER_RE = re.compile(r'^\s*(?:LADDER|SUBROUTINE|PROGRAM)\s+"?([^"\r\n]+)"?', re.IGNORECASE)
_SOR_RUNG_RE = re.compile(r"\bSOR\b.*?\bEOR\b", re.DOTALL)


def parse_sy5_symbols(sy5_text: str) -> list[TagInfo]:
    """Parse an RSLogix 500 .SY5 symbol export into TagInfo entries."""
    tags: list[TagInfo] = []
    for raw_line in sy5_text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith((";", "#", "//")):
            continue
        if "," in line:
            parts = [p.strip().strip('"') for p in line.split(",")]
        elif "\t" in line:
            parts = [p.strip().strip('"') for p in line.split("\t")]
        else:
            parts = line.split()
        if len(parts) < 2:
            continue
        addr = parts[0]
        if not _SLC_ADDR_RE.fullmatch(addr):
            continue
        # Typical .SY5 layout: Address, Scope, Symbol, Desc... OR Address, Symbol, Desc...
        if len(parts) >= 3 and parts[1].isdigit():
            scope = "Controller" if parts[1] == "0" else f"Scope_{parts[1]}"
            name = parts[2]
            desc = " ".join(parts[3:]).strip()
        else:
            scope = "Controller"
            name = parts[1]
            desc = " ".join(parts[2:]).strip()
        if name:
            tags.append(
                TagInfo(
                    name=name,
                    scope=scope,
                    address=addr,
                    description=desc,
                )
            )
    return tags


def parse_crimson3_stub(data: bytes, source_name: str = "") -> HmiScreenInfo:
    """Decompress a Crimson 3.0 .cd3 file via LZF and return its primary HmiScreenInfo."""
    from open_ab.parsers.hmi_crimson3 import parse_crimson3_cd3

    screens, _tags, _meta = parse_crimson3_cd3(data, source_name=source_name)
    if screens:
        return screens[0]
    raw = decompress_crimson3_cd3(data)
    return HmiScreenInfo(
        name=Path(source_name).stem if source_name else "Crimson3_Screen",
        hmi_family="Crimson 3.0",
        details=f"Decompressed {len(raw)} bytes via LZF",
    )


def parse_slc_text(slc_text: str, sy5_text: str = "", source_name: str = "") -> ProjectIR:
    """Parse RSLogix 500 .SLC neutral-text (and optional .SY5 symbols) into ProjectIR."""
    ctrl_name = Path(source_name).stem if source_name else "SLC_Controller"
    processor_type = ""
    current_ladder = "LAD 2"
    rungs_by_ladder: dict[str, list[RungInfo]] = {}

    # Detect header metadata line by line
    for raw_line in slc_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        pm = _PROJECT_RE.match(line)
        if pm:
            ctrl_name = pm.group(1).strip()
            continue
        prm = _PROC_RE.match(line)
        if prm:
            processor_type = prm.group(1).strip()
            continue
        lm = _LADDER_RE.match(line)
        if lm:
            current_ladder = lm.group(1).strip()
            rungs_by_ladder.setdefault(current_ladder, [])
            continue
        if line.startswith("SOR"):
            rungs_by_ladder.setdefault(current_ladder, [])

    # Extract SOR...EOR blocks globally in order (preserving ladder if marked)
    ladder_sections = re.split(
        r"(?im)^(?:LADDER|SUBROUTINE|PROGRAM)\s+\"?([^\"\r\n]+)\"?.*$", slc_text
    )
    if len(ladder_sections) > 1:
        rungs_by_ladder = {}
        for i in range(1, len(ladder_sections), 2):
            lad_name = ladder_sections[i].strip()
            body = ladder_sections[i + 1] if i + 1 < len(ladder_sections) else ""
            lad_rungs: list[RungInfo] = []
            for match in _SOR_RUNG_RE.finditer(body):
                nt = " ".join(match.group(0).split())
                lad_rungs.append(
                    RungInfo(
                        number=len(lad_rungs),
                        neutral_text=nt,
                        source=source_name,
                        dialect="slc",
                    )
                )
            if lad_rungs:
                rungs_by_ladder[lad_name] = lad_rungs
    else:
        lad_rungs = []
        for match in _SOR_RUNG_RE.finditer(slc_text):
            nt = " ".join(match.group(0).split())
            lad_rungs.append(
                RungInfo(
                    number=len(lad_rungs),
                    neutral_text=nt,
                    source=source_name,
                    dialect="slc",
                )
            )
        if lad_rungs:
            rungs_by_ladder[current_ladder] = lad_rungs

    programs: list[ProgramInfo] = []
    for lad_name, lad_rungs in rungs_by_ladder.items():
        programs.append(
            ProgramInfo(
                name=lad_name,
                main_routine="MAIN",
                routines=[
                    RoutineInfo(
                        name="MAIN",
                        language="RLL",
                        program=lad_name,
                        rungs=lad_rungs,
                    )
                ],
            )
        )

    tags = parse_sy5_symbols(sy5_text) if sy5_text else []

    hardware: list[HardwareNode] = []
    if processor_type:
        hardware.append(
            HardwareNode(
                name=ctrl_name,
                catalog_number=processor_type,
                category="CPU",
                vendor="Rockwell Automation",
                rack_slot_addr="0",
            )
        )

    controller = ControllerInfo(
        name=ctrl_name,
        processor_type=processor_type,
        family="SLC 500",
    )

    return ProjectIR(
        source_name=source_name,
        format_id="slc",
        controller=controller,
        programs=programs,
        tags=tags,
        hardware=hardware,
    )
