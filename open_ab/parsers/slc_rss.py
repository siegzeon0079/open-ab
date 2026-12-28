"""RSLogix 500 .RSS (OLE2 CFB) parser with complete 57-opcode CIns table."""

from __future__ import annotations

import logging
import re
import struct
import zlib
from pathlib import Path
from typing import Any

from open_ab.containers.limits import decompress_zlib_bounded
from open_ab.containers.ole2 import Ole2File
from open_ab.ir.model import (
    ControllerInfo,
    LintDiagnostic,
    ProgramInfo,
    ProjectIR,
    RoutineInfo,
    RungInfo,
    TagInfo,
)

_LOG = logging.getLogger(__name__)
DEFAULT_MAX_OBJECTDATA_BYTES = 64 * 1024 * 1024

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

# RSLogix 500 MFC CArchive CIns instruction opcode IDs inside PROGRAM FILES/ObjectData.
RSS_CINS_OPCODES: dict[int, str] = {
    0x0F: "TON",       # 0.01s timebase
    0x10: "RTO",       # 0.01s timebase
    0x11: "CTU",
    0x12: "CTD",
    0x13: "RES",
    0x14: "CLR",
    0x15: "JSR",
    0x16: "JMP",
    0x1B: "ABS",
    0x1C: "MOV",
    0x20: "NOT",
    0x21: "FLL",
    0x22: "COP",
    0x25: "MVM",
    0x26: "MEQ",
    0x27: "ADD",
    0x28: "SUB",
    0x29: "MUL",
    0x2A: "DIV",
    0x2D: "SQO",
    0x2E: "SQC",
    0x2F: "OTE",
    0x30: "OTL",
    0x31: "OTU",
    0x32: "EQU",
    0x33: "NEQ",
    0x34: "LES",
    0x35: "LEQ",
    0x36: "GRT",
    0x39: "XIC",
    0x3A: "XIO",
    0x3B: "LBL",
    0x3C: "OSR",
    0x3F: "LIM",
    0x41: "FFL",
    0x42: "FFU",
    0x54: "RTO/TOF",   # 1.0s timebase
    0x56: "TON",       # 1.0s timebase
    0xA7: "TON",       # 0.001s timebase
    0xAB: "ONS",
}

_SOR_RUNG_RE = re.compile(r"\bSOR\b.*?\bEOR\b", re.DOTALL)
_PROC_RE = re.compile(
    r"\b(1747-[A-Z0-9]+|1761-[A-Z0-9]+|1762-[A-Z0-9]+|1763-[A-Z0-9]+|1764-[A-Z0-9]+|1766-[A-Z0-9]+)\b"
)
_SYMBOL_LINE_RE = re.compile(
    r"^([A-Z]{1,2}\d*:\d+(?:/\d+)?)\s*[,;\t]\s*([A-Za-z_][A-Za-z0-9_]*)(?:\s*[,;\t]\s*(.*))?$"
)
_SLC_ADDR_RE = re.compile(r"^[IONBTSCFRLU]\d*:\d+(?:\.\d+)?(?:/[A-Za-z0-9]+)?$")
_SAFE_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,31}$")
_MFC_CLASS_RE = re.compile(rb"\xff\xff\x80\x00(..)", re.DOTALL)


def _read_rss_object_data(blob: bytes, max_bytes: int = DEFAULT_MAX_OBJECTDATA_BYTES) -> bytes:
    """Unwrap an RSLogix 500 OLE2 ``ObjectData`` stream (flags 0=raw, 2=zlib)."""
    if len(blob) >= 16:
        flags, hdr_len, _pay_len, _orig_len = struct.unpack_from("<4I", blob, 0)
        if hdr_len == 16 and flags == 2:
            return decompress_zlib_bounded(blob[16:], max_bytes=max_bytes)
        if hdr_len == 16 and flags == 0:
            return blob[16:]
    return blob


def _find_mfc_cins_pid(prog: bytes) -> tuple[bytes | None, int]:
    """Locate the dominant MFC CArchive PID tag preceding CIns records."""
    counts: dict[bytes, int] = {}
    first_pos: dict[bytes, int] = {}
    n = len(prog)
    pos = 0
    while pos < n - 8:
        idx = prog.find(b"\x80", pos)
        if idx < 1 or idx + 4 > n:
            break
        pid = prog[idx - 1 : idx + 1]
        n_ops = struct.unpack_from("<H", prog, idx + 1)[0]
        if 1 <= n_ops <= 12:
            cur = idx + 3
            ok = True
            for _ in range(n_ops):
                if cur >= n:
                    ok = False
                    break
                slen = prog[cur]
                cur += 1
                if slen == 0 or slen > 40 or cur + slen > n:
                    ok = False
                    break
                raw_op = prog[cur : cur + slen]
                cur += slen
                if not all(32 <= c < 127 for c in raw_op):
                    ok = False
                    break
            if ok and cur + 8 <= n:
                f1, op, z0 = struct.unpack_from("<HHI", prog, cur)
                if f1 == 1 and 0 < op < 0x100 and z0 == 0:
                    counts[pid] = counts.get(pid, 0) + 1
                    first_pos.setdefault(pid, idx - 1)
                    pos = cur + 4
                    continue
        pos = idx + 1
    if not counts:
        return None, 0
    best_pid = max(counts, key=lambda k: counts[k])
    return best_pid, first_pos[best_pid]


def _extract_clad_name(seg: bytes) -> str:
    """Extract an ASCII program file name following a ``CLadFile`` marker."""
    if len(seg) < 6:
        return ""
    nul = seg.find(b"\x00", 4, min(len(seg), 40))
    if nul <= 4:
        return ""
    raw_name = seg[4:nul]
    try:
        name = raw_name.decode("ascii")
    except UnicodeDecodeError:
        return ""
    if _SAFE_NAME_RE.match(name):
        return name
    return ""


def _parse_cins_operands(prog: bytes, start: int, n_ops: int) -> tuple[list[str], int, int] | None:
    """Read ``n_ops`` length-prefixed ASCII operands + opcode u16 at ``start``."""
    n = len(prog)
    cur = start
    ops: list[str] = []
    for _ in range(n_ops):
        if cur >= n:
            return None
        slen = prog[cur]
        cur += 1
        if slen == 0 or slen > 48 or cur + slen > n:
            return None
        raw = prog[cur : cur + slen]
        cur += slen
        if not all(32 <= c < 127 for c in raw):
            return None
        ops.append(raw.decode("ascii"))
    if cur + 4 > n:
        return None
    f1, op_code = struct.unpack_from("<HH", prog, cur)
    if f1 != 1 or not (0 < op_code < 0x200):
        return None
    return ops, op_code, cur + 4


_PRIMARY_OBJECTDATA_STREAMS: tuple[str, ...] = (
    "PROGRAM FILES/OBJECTDATA",
    "ONLINEIMAGE/PROGRAM FILES/OBJECTDATA",
)


def _normalize_stream_path(name: str) -> str:
    """Normalize an OLE2 stream path for case-insensitive lookup and metadata."""
    return name.replace("\\", "/").strip("/").upper()


def _is_objectdata_stream(norm_name: str) -> bool:
    """Return True when a normalized OLE2 stream path refers to ObjectData."""
    return norm_name == "OBJECTDATA" or norm_name.endswith("/OBJECTDATA")


def _ordered_objectdata_candidates(obj_streams: dict[str, bytes]) -> list[str]:
    """Order ObjectData stream candidates with exact-match priority before fallback."""
    ordered: list[str] = []
    seen: set[str] = set()

    for key in _PRIMARY_OBJECTDATA_STREAMS:
        if key in obj_streams and key not in seen:
            ordered.append(key)
            seen.add(key)

    nested_program_files = sorted(
        k
        for k in obj_streams
        if k not in seen
        and (k.endswith("/PROGRAM FILES/OBJECTDATA") or "PROGRAM FILES/" in k)
    )
    for key in nested_program_files:
        ordered.append(key)
        seen.add(key)

    other_objectdata = sorted(k for k in obj_streams if k not in seen)
    ordered.extend(other_objectdata)
    return ordered


def _decode_program_files_objectdata(
    prog: bytes, source_name: str
) -> tuple[list[ProgramInfo], list[str], list[str]]:
    """Decode RSLogix 500 ``PROGRAM FILES/ObjectData`` MFC CArchive payload."""
    if b"CProgHolder" not in prog and b"CIns" not in prog:
        return [], [], []

    cins_pid, _ = _find_mfc_cins_pid(prog)
    if cins_pid is None:
        return [], [], []

    events: list[tuple[int, str, str]] = []
    for m in _MFC_CLASS_RE.finditer(prog):
        clen = struct.unpack("<H", m.group(1))[0]
        if 3 <= clen <= 32 and m.end() + clen <= len(prog):
            cname = prog[m.end() : m.end() + clen].decode("ascii", errors="ignore")
            if cname == "CLadFile":
                events.append((m.start(), "LAD", ""))
            elif cname == "CRung":
                events.append((m.start(), "RUNG", ""))

    clad_marker = b"\x03\x80"
    rung_marker = b"\x07\x80"

    for m in re.finditer(re.escape(clad_marker), prog):
        cname = _extract_clad_name(prog[m.end() : m.end() + 44])
        if cname:
            events.append((m.start(), "LAD", cname))
    for m in re.finditer(re.escape(rung_marker), prog):
        events.append((m.start(), "RUNG", ""))

    inst_events: list[tuple[int, str, list[str]]] = []
    opcodes_seen: list[str] = []
    addrs_seen: list[str] = []
    addr_set: set[str] = set()
    n = len(prog)
    pos = 0
    while pos < n - 6:
        idx = prog.find(cins_pid, pos)
        if idx < 0 or idx + 4 > n:
            break
        n_ops = struct.unpack_from("<H", prog, idx + 2)[0]
        if 1 <= n_ops <= 12:
            parsed = _parse_cins_operands(prog, idx + 4, n_ops)
            if parsed is not None:
                ops, op_code, next_pos = parsed
                mnemonic = RSS_CINS_OPCODES.get(op_code, f"OP_{op_code:02X}")
                if mnemonic not in opcodes_seen:
                    opcodes_seen.append(mnemonic)
                for operand in ops:
                    if _SLC_ADDR_RE.match(operand) and operand not in addr_set:
                        addr_set.add(operand)
                        addrs_seen.append(operand)
                inst_events.append((idx, mnemonic, ops))
                pos = next_pos
                continue
        pos = idx + 2

    if not inst_events:
        return [], opcodes_seen, addrs_seen

    timeline: list[tuple[int, str, Any]] = [(off, kind, val) for off, kind, val in events]
    for off, mnem, ops in inst_events:
        timeline.append((off, "INS", (mnem, ops)))
    timeline.sort(key=lambda item: item[0])

    programs: list[ProgramInfo] = []
    cur_prog_name = "LAD 2"
    cur_rungs: list[RungInfo] = []
    cur_tokens: list[str] = []
    file_index = 2

    def flush_rung() -> None:
        nonlocal cur_tokens
        if cur_tokens:
            nt = "SOR " + " ".join(cur_tokens) + " EOR"
            cur_rungs.append(
                RungInfo(
                    number=len(cur_rungs),
                    neutral_text=nt,
                    source=source_name,
                    dialect="slc",
                )
            )
            cur_tokens = []

    def flush_program() -> None:
        nonlocal cur_rungs, file_index
        flush_rung()
        if cur_rungs:
            programs.append(
                ProgramInfo(
                    name=cur_prog_name,
                    main_routine="MAIN",
                    routines=[
                        RoutineInfo(
                            name="MAIN",
                            language="RLL",
                            program=cur_prog_name,
                            rungs=cur_rungs,
                        )
                    ],
                )
            )
            cur_rungs = []
            file_index += 1

    for _off, kind, val in timeline:
        if kind == "LAD":
            flush_program()
            cur_prog_name = str(val) if val else f"LAD {file_index}"
        elif kind == "RUNG":
            flush_rung()
        elif kind == "INS":
            mnem, ops = val
            tok = mnem if not ops else f"{mnem} " + " ".join(ops)
            cur_tokens.append(tok)

    flush_program()
    return programs, opcodes_seen, addrs_seen


def parse_rss(data: bytes, source_name: str = "") -> ProjectIR:
    """Parse an RSLogix 500 .RSS (OLE2 CFB) binary archive into ProjectIR."""
    ole = Ole2File(data)
    streams = ole.list_streams()

    ctrl_name = Path(source_name).stem if source_name else "SLC_Controller"
    processor_type = ""
    rungs: list[RungInfo] = []
    tags: list[TagInfo] = []
    tag_keys: set[str] = set()
    opcodes_seen: list[str] = []
    programs: list[ProgramInfo] = []
    diagnostics: list[LintDiagnostic] = []

    def add_tag(tag: TagInfo) -> None:
        key = f"{tag.scope}:{tag.address or tag.name}"
        if key not in tag_keys:
            tag_keys.add(key)
            tags.append(tag)

    obj_streams: dict[str, bytes] = {}
    objectdata_streams: list[str] = []
    objectdata_seen: set[str] = set()
    for sname in streams:
        try:
            blob = ole.read_stream(sname)
        except (KeyError, ValueError, OSError) as exc:
            _LOG.debug("Skipping unreadable OLE2 stream %s: %s", sname, exc)
            continue

        decoded_blob = blob
        norm_name = _normalize_stream_path(sname)
        if _is_objectdata_stream(norm_name):
            try:
                decoded_blob = _read_rss_object_data(blob)
            except (zlib.error, ValueError) as exc:
                _LOG.debug("Could not decompress RSS ObjectData stream %s: %s", sname, exc)
                decoded_blob = blob
            obj_streams[norm_name] = decoded_blob
            if norm_name not in objectdata_seen:
                objectdata_seen.add(norm_name)
                objectdata_streams.append(norm_name)

        text = decoded_blob.decode("latin-1", errors="ignore")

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
                    add_tag(
                        TagInfo(
                            name=sm.group(2),
                            scope="Controller",
                            address=sm.group(1),
                            description=(sm.group(3) or "").strip(),
                        )
                    )

        # Decode literal CIns opcode bytes from raw CIns/prog/lad streams
        low = sname.lower()
        if "cins" in low or ("prog" in low and not low.endswith("/objectdata")) or "lad" in low:
            for b in decoded_blob:
                op = SLC_OPCODES.get(b)
                if op and op not in opcodes_seen:
                    opcodes_seen.append(op)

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
    else:
        for pf_key in _ordered_objectdata_candidates(obj_streams):
            prog_blob = obj_streams.get(pf_key)
            if not prog_blob:
                continue
            decoded_progs, mfc_ops, mfc_addrs = _decode_program_files_objectdata(
                prog_blob, source_name=pf_key
            )
            if decoded_progs:
                programs.extend(decoded_progs)
                for op in mfc_ops:
                    if op not in opcodes_seen:
                        opcodes_seen.append(op)
                for addr in mfc_addrs:
                    add_tag(TagInfo(name=addr, scope="Controller", address=addr))
                break

    if not programs and not tags:
        diagnostics.append(
            LintDiagnostic(
                code="OA004",
                severity="INFO",
                message=(
                    "Valid OLE2 .RSS archive contains no decodable program or instruction "
                    "stream; metadata only."
                ),
                location=source_name,
            )
        )

    controller = ControllerInfo(
        name=ctrl_name,
        processor_type=processor_type,
        family=(
            "SLC 500"
            if not processor_type.startswith(("1761-", "1762-", "1763-", "1764-", "1766-"))
            else "MicroLogix"
        ),
    )

    metadata: dict[str, Any] = {
        "streams": streams,
        "opcode_table_size": len(SLC_OPCODES),
        "opcodes_seen": opcodes_seen,
    }
    if objectdata_streams:
        metadata["objectdata_streams"] = objectdata_streams

    return ProjectIR(
        source_name=source_name,
        format_id="rss",
        controller=controller,
        programs=programs,
        tags=tags,
        diagnostics=diagnostics,
        metadata=metadata,
    )
