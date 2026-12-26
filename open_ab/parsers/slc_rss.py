"""RSLogix 500 .RSS (OLE2 CFB) parser with complete 57-opcode CIns table."""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any

from open_ab.containers.ole2 import Ole2File
from open_ab.ir.model import (
    ControllerInfo,
    ProgramInfo,
    ProjectIR,
    RoutineInfo,
    RungInfo,
    TagInfo,
)

_LOG = logging.getLogger(__name__)

# All 57 mapped RSLogix 500 CIns opcodes (incl. timebase-split timers & MicroLogix).
SLC_OPCODES: dict[int, str] = {
    0x01: "XIC",
    0x02: "XIO",
    0x03: "OTE",
    0x04: "OTL",
    0x05: "OTU",
    0x06: "OSR",
    0x07: "JSR",
    0x08: "SBR",
    0x09: "RET/AFI/NOP",
    0x0A: "JMP",
    0x0B: "LBL",
    0x0C: "CTU",
    0x0D: "CTD",
    0x0E: "TOF",       # 0.01s timebase
    0x0F: "TON",       # 0.01s timebase
    0x10: "RTO",       # 0.01s timebase
    0x11: "RES",
    0x12: "EQU",
    0x13: "NEQ",
    0x14: "LES",
    0x15: "LEQ",
    0x16: "GRT",
    0x17: "GEQ",
    0x18: "LIM",
    0x19: "MEQ",
    0x1A: "ADD",
    0x1B: "SUB",
    0x1C: "MUL",
    0x1D: "DIV",
    0x1E: "CLR",
    0x1F: "SQR",
    0x20: "NEG",
    0x21: "NOT",
    0x22: "OR",
    0x23: "AND",
    0x24: "XOR",
    0x25: "MOV",
    0x26: "MVM",
    0x27: "COP",
    0x28: "FLL",
    0x29: "SQO",
    0x2A: "SQC",
    0x2C: "BSL",
    0x2D: "BSR",
    0x2E: "FFL",
    0x2F: "FFU",
    0x30: "TOD",
    0x31: "FRD",
    0x32: "PID",
    0x33: "SCP",
    0x54: "RTO/TOF",   # 1.0s timebase
    0x56: "TON",       # 1.0s timebase
    0x9C: "MSG",       # MicroLogix MSG
    0xA7: "TON",       # 0.001s timebase
    0xAE: "CPW",       # Copy Word
    0xB0: "RCP",       # MicroLogix Recipe
    0xB2: "LCD",       # MicroLogix LCD
}

_SOR_RUNG_RE = re.compile(r"\bSOR\b.*?\bEOR\b", re.DOTALL)
_PROC_RE = re.compile(r"\b(1747-[A-Z0-9]+|1761-[A-Z0-9]+|1762-[A-Z0-9]+|1763-[A-Z0-9]+|1764-[A-Z0-9]+|1766-[A-Z0-9]+)\b")
_SYMBOL_LINE_RE = re.compile(
    r"^([A-Z]{1,2}\d*:\d+(?:/\d+)?)\s*[,;\t]\s*([A-Za-z_][A-Za-z0-9_]*)(?:\s*[,;\t]\s*(.*))?$"
)


def parse_rss(data: bytes, source_name: str = "") -> ProjectIR:
    """Parse an RSLogix 500 .RSS (OLE2 CFB) binary archive into ProjectIR."""
    ole = Ole2File(data)
    streams = ole.list_streams()

    ctrl_name = Path(source_name).stem if source_name else "SLC_Controller"
    processor_type = ""
    rungs: list[RungInfo] = []
    tags: list[TagInfo] = []
    opcodes_seen: list[str] = []

    for sname in streams:
        try:
            blob = ole.read_stream(sname)
        except (KeyError, ValueError, OSError) as exc:
            _LOG.debug("Skipping unreadable OLE2 stream %s: %s", sname, exc)
            continue
        text = blob.decode("latin-1", errors="ignore")

        if not processor_type:
            pm = _PROC_RE.search(text)
            if pm:
                processor_type = pm.group(1)

        # Extract any embedded neutral-text SOR...EOR rungs
        for match in _SOR_RUNG_RE.finditer(text):
            nt = " ".join(match.group(0).split())
            rungs.append(
                RungInfo(
                    number=len(rungs),
                    neutral_text=nt,
                    source=sname,
                    dialect="slc",
                )
            )

        # Extract simple symbol records if present
        if "sym" in sname.lower() or "db" in sname.lower():
            for line in text.splitlines():
                sm = _SYMBOL_LINE_RE.match(line.strip())
                if sm:
                    tags.append(
                        TagInfo(
                            name=sm.group(2),
                            scope="Controller",
                            address=sm.group(1),
                            description=(sm.group(3) or "").strip(),
                        )
                    )

        # Decode CIns opcode bytes from instruction streams
        if "cins" in sname.lower() or "prog" in sname.lower() or "lad" in sname.lower():
            for b in blob:
                op = SLC_OPCODES.get(b)
                if op and op not in opcodes_seen:
                    opcodes_seen.append(op)

    programs: list[ProgramInfo] = []
    if rungs:
        programs.append(
            ProgramInfo(
                name="LAD 2",
                main_routine="MAIN",
                routines=[
                    RoutineInfo(
                        name="MAIN",
                        language="RLL",
                        program="LAD 2",
                        rungs=rungs,
                    )
                ],
            )
        )

    controller = ControllerInfo(
        name=ctrl_name,
        processor_type=processor_type,
        family="SLC 500" if not processor_type.startswith(("1761-", "1762-", "1763-", "1764-", "1766-")) else "MicroLogix",
    )

    metadata: dict[str, Any] = {
        "streams": streams,
        "opcode_table_size": len(SLC_OPCODES),
        "opcodes_seen": opcodes_seen,
    }

    return ProjectIR(
        source_name=source_name,
        format_id="rss",
        controller=controller,
        programs=programs,
        tags=tags,
        metadata=metadata,
    )
