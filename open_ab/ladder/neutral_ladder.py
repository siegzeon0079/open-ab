"""Pure-Python parser for Allen-Bradley neutral ladder dialects.

Supports:
- Logix / Studio 5000 (.L5X / .ACD): ``[ ... , ... ]`` bracket branches with ``OP(arg1,arg2)``
  and optional trailing ``;``.
- SLC 500 / MicroLogix / PLC-5 (.SLC / .RSS): ``SOR`` / ``BST`` / ``NXB`` / ``BND`` / ``EOR``
  with space-delimited operands (e.g. ``XIC I:0/0``, ``TON T4:0 0.01 500 0``).
- Connected Components Workbench (CCW) QuickLD: ``#info= QLD`` header directive.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

InstructionKind = Literal["contact", "coil", "box"]

CONTACT_MNEMONICS: frozenset[str] = frozenset(
    {
        "XIC",
        "XIO",
        "XIP",
        "XIN",
        "ONS",
        "NO",
        "NC",
    }
)

COIL_MNEMONICS: frozenset[str] = frozenset(
    {
        "OTE",
        "OTL",
        "OTU",
        "OTS",
        "OTR",
        "RES",
        "SET",
        "RST",
        "S",
        "R",
    }
)

# Common SLC 500 / MicroLogix / PLC-5 / Logix mnemonics used to delimit
# space-separated instructions in .SLC / .RSS neutral text.
KNOWN_MNEMONICS: frozenset[str] = frozenset(
    {
        "ABS",
        "ACS",
        "ADD",
        "AFI",
        "AND",
        "ASN",
        "ATN",
        "AVE",
        "BRK",
        "BSL",
        "BSR",
        "BTD",
        "CLR",
        "COP",
        "COS",
        "CPS",
        "CPT",
        "CPW",
        "CTD",
        "CTU",
        "DCD",
        "DDT",
        "DEG",
        "DIV",
        "ENC",
        "END",
        "EQU",
        "FAL",
        "FBC",
        "FFL",
        "FFU",
        "FLL",
        "FRD",
        "FSC",
        "GEQ",
        "GRT",
        "GSV",
        "HSC",
        "IOT",
        "JMP",
        "JSR",
        "LBL",
        "LEQ",
        "LES",
        "LFL",
        "LFU",
        "LIM",
        "LN",
        "LOG",
        "MAAT",
        "MAFR",
        "MAG",
        "MAH",
        "MAJ",
        "MAM",
        "MAOC",
        "MAPC",
        "MAR",
        "MAS",
        "MASD",
        "MASR",
        "MATC",
        "MAW",
        "MCD",
        "MCR",
        "MDOC",
        "MDW",
        "MEQ",
        "MGS",
        "MGSD",
        "MGSR",
        "MHD",
        "MOD",
        "MOV",
        "MRAT",
        "MRHD",
        "MRP",
        "MSF",
        "MSG",
        "MSO",
        "MUL",
        "MVM",
        "NEG",
        "NEQ",
        "NOP",
        "NOT",
        "ONS",
        "OR",
        "OSF",
        "OSR",
        "OTE",
        "OTL",
        "OTR",
        "OTS",
        "OTU",
        "PID",
        "PTO",
        "PWM",
        "RAC",
        "RAD",
        "REF",
        "RES",
        "RET",
        "RTO",
        "SBR",
        "SCL",
        "SCP",
        "SET",
        "SIN",
        "SIZE",
        "SQL",
        "SQC",
        "SQO",
        "SQR",
        "SRT",
        "SSV",
        "STD",
        "STS",
        "SUB",
        "SVC",
        "SWP",
        "TAN",
        "TND",
        "TOD",
        "TOF",
        "TON",
        "TRN",
        "XIC",
        "XIN",
        "XIO",
        "XIP",
        "XOR",
        "XPY",
        "NO",
        "NC",
        "RST",
    }
)

_SLC_BRANCH_TOKENS: frozenset[str] = frozenset({"SOR", "BST", "NXB", "BND", "EOR"})


class LadderSyntaxError(ValueError):
    """Raised when neutral ladder text has malformed or unbalanced syntax."""


@dataclass
class InstructionNode:
    mnemonic: str
    operands: tuple[str, ...] = ()
    kind: InstructionKind = "box"


@dataclass
class SeriesNode:
    elements: list[ASTNode] = field(default_factory=list)


@dataclass
class BranchNode:
    branches: list[SeriesNode] = field(default_factory=list)


ASTNode = InstructionNode | SeriesNode | BranchNode


@dataclass
class RungAST:
    root: SeriesNode
    dialect: str = "logix"
    raw_text: str = ""


def classify_instruction(mnemonic: str) -> InstructionKind:
    """Classify a ladder instruction mnemonic into contact, coil, or box."""
    upper = mnemonic.upper()
    if upper in CONTACT_MNEMONICS:
        return "contact"
    if upper in COIL_MNEMONICS:
        return "coil"
    return "box"


def _strip_quickld_header(text: str) -> tuple[bool, str]:
    """Strip CCW QuickLD ``#info= QLD`` directive lines and return ``(is_qld, body)``."""
    is_qld = False
    kept_lines: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("#"):
            upper = stripped.upper()
            if upper.startswith("#INFO") and "QLD" in upper:
                is_qld = True
            continue
        kept_lines.append(line)
    return is_qld, "\n".join(kept_lines)


def _is_slc_style(body: str) -> bool:
    """Detect whether neutral ladder text uses SLC/RSS branch or spacing syntax."""
    tokens = body.split()
    if not tokens:
        return False
    upper_tokens = {tok.upper().rstrip(";") for tok in tokens}
    if upper_tokens & _SLC_BRANCH_TOKENS:
        return True
    # If there are no parentheses or bracket branches, check for space-delimited mnemonics.
    return (
        "(" not in body
        and "[" not in body
        and "]" not in body
        and any(tok.upper().rstrip(";") in KNOWN_MNEMONICS for tok in tokens)
    )


def _split_operands(raw_args: str) -> tuple[str, ...]:
    """Split a comma-separated operand list respecting nested ``()``, ``[]``, and quotes."""
    stripped = raw_args.strip()
    if not stripped:
        return ()

    parts: list[str] = []
    buf: list[str] = []
    paren_depth = 0
    bracket_depth = 0
    in_quote: str | None = None
    escaped = False

    for ch in raw_args:
        if escaped:
            buf.append(ch)
            escaped = False
            continue
        if in_quote is not None:
            buf.append(ch)
            if ch == "\\":
                escaped = True
            elif ch == in_quote:
                in_quote = None
            continue
        if ch in ('"', "'"):
            in_quote = ch
            buf.append(ch)
        elif ch == "(":
            paren_depth += 1
            buf.append(ch)
        elif ch == ")":
            paren_depth = max(0, paren_depth - 1)
            buf.append(ch)
        elif ch == "[":
            bracket_depth += 1
            buf.append(ch)
        elif ch == "]":
            bracket_depth = max(0, bracket_depth - 1)
            buf.append(ch)
        elif ch == "," and paren_depth == 0 and bracket_depth == 0:
            part = "".join(buf).strip()
            parts.append(part)
            buf = []
        else:
            buf.append(ch)

    tail = "".join(buf).strip()
    if tail or parts:
        parts.append(tail)
    return tuple(p for p in parts if p != "")


def _flatten_branches(branches: list[SeriesNode]) -> list[SeriesNode]:
    """Flatten right-nested binary ``BST ... NXB BST ... BND BND`` branch trees."""
    flat: list[SeriesNode] = []
    for leg in branches:
        if len(leg.elements) == 1 and isinstance(leg.elements[0], BranchNode):
            flat.extend(_flatten_branches(leg.elements[0].branches))
        else:
            flat.append(leg)
    return flat


def _parse_logix(body: str) -> SeriesNode:
    """Parse Logix/L5X/ACD neutral ladder text with ``[ ... , ... ]`` branches."""
    n = len(body)
    pos = 0

    def skip_ws() -> None:
        nonlocal pos
        while pos < n and body[pos].isspace():
            pos += 1

    def parse_series(in_branch: bool) -> SeriesNode:
        nonlocal pos
        elements: list[ASTNode] = []
        while pos < n:
            skip_ws()
            if pos >= n:
                break
            ch = body[pos]
            if ch == ";":
                pos += 1
                skip_ws()
                if pos >= n:
                    break
                continue
            if ch == ",":
                if not in_branch:
                    raise LadderSyntaxError(f"Unexpected ',' outside branch at offset {pos}")
                return SeriesNode(elements=elements)
            if ch == "]":
                if not in_branch:
                    raise LadderSyntaxError(f"Unmatched ']' at offset {pos}")
                return SeriesNode(elements=elements)
            if ch == "[":
                open_pos = pos
                pos += 1
                branches: list[SeriesNode] = []
                while True:
                    branch_series = parse_series(in_branch=True)
                    branches.append(branch_series)
                    skip_ws()
                    if pos >= n:
                        raise LadderSyntaxError(f"Unmatched '[' at offset {open_pos}")
                    sep = body[pos]
                    if sep == ",":
                        pos += 1
                        continue
                    if sep == "]":
                        pos += 1
                        break
                    raise LadderSyntaxError(
                        f"Expected ',' or ']' inside branch opened at offset {open_pos}, "
                        f"got {sep!r} at offset {pos}"
                    )
                elements.append(BranchNode(branches=_flatten_branches(branches)))
                continue

            # Parse instruction mnemonic (letters, digits, underscore, dot)
            start = pos
            while pos < n and (body[pos].isalnum() or body[pos] in "._"):
                pos += 1
            mnemonic = body[start:pos]
            if not mnemonic:
                raise LadderSyntaxError(f"Unexpected character {body[pos]!r} at offset {pos}")

            skip_ws()
            operands: tuple[str, ...] = ()
            if pos < n and body[pos] == "(":
                open_paren = pos
                pos += 1
                paren_depth = 1
                in_quote: str | None = None
                escaped = False
                arg_start = pos
                while pos < n and paren_depth > 0:
                    c = body[pos]
                    if escaped:
                        escaped = False
                    elif in_quote is not None:
                        if c == "\\":
                            escaped = True
                        elif c == in_quote:
                            in_quote = None
                    elif c in ('"', "'"):
                        in_quote = c
                    elif c == "(":
                        paren_depth += 1
                    elif c == ")":
                        paren_depth -= 1
                        if paren_depth == 0:
                            break
                    pos += 1
                if paren_depth != 0:
                    raise LadderSyntaxError(
                        f"Unclosed '(' for instruction {mnemonic!r} at offset {open_paren}"
                    )
                raw_args = body[arg_start:pos]
                pos += 1  # consume ')'
                operands = _split_operands(raw_args)

            elements.append(
                InstructionNode(
                    mnemonic=mnemonic.upper(),
                    operands=operands,
                    kind=classify_instruction(mnemonic),
                )
            )

        return SeriesNode(elements=elements)

    root = parse_series(in_branch=False)
    skip_ws()
    if pos < n:
        ch = body[pos]
        if ch == "]":
            raise LadderSyntaxError(f"Unmatched ']' at offset {pos}")
        raise LadderSyntaxError(f"Unexpected trailing content {body[pos:]!r} at offset {pos}")
    return root


def _parse_slc(body: str) -> SeriesNode:
    """Parse SLC 500 / MicroLogix / PLC-5 neutral ladder text."""
    # Check for stray bracket tokens if mixed incorrectly.
    raw_tokens = body.split()
    tokens: list[str] = []
    for tok in raw_tokens:
        cleaned = tok.strip()
        if cleaned == ";":
            continue
        if cleaned.endswith(";") and len(cleaned) > 1:
            cleaned = cleaned[:-1]
        if cleaned:
            tokens.append(cleaned)

    if not tokens:
        return SeriesNode(elements=[])

    # Stack frames: each frame is (kind, branches, current_elements)
    # Bottom frame is the root series.
    branch_stack: list[list[SeriesNode]] = []
    current_stack: list[list[ASTNode]] = [[]]

    i = 0
    n = len(tokens)
    while i < n:
        tok = tokens[i]
        upper = tok.upper()

        if upper in ("SOR", "EOR"):
            i += 1
            continue
        if upper == "BST":
            branch_stack.append([])
            current_stack.append([])
            i += 1
            continue
        if upper == "NXB":
            if not branch_stack:
                raise LadderSyntaxError(f"Unmatched 'NXB' outside 'BST' branch at token {i}")
            branch_stack[-1].append(SeriesNode(elements=current_stack.pop()))
            current_stack.append([])
            i += 1
            continue
        if upper == "BND":
            if not branch_stack:
                raise LadderSyntaxError(f"Unmatched 'BND' without matching 'BST' at token {i}")
            branch_stack[-1].append(SeriesNode(elements=current_stack.pop()))
            completed_branches = branch_stack.pop()
            current_stack[-1].append(BranchNode(branches=_flatten_branches(completed_branches)))
            i += 1
            continue

        # Handle inline Logix-style OP(arg1,arg2) inside a QuickLD/mixed rung.
        if "(" in tok and tok.endswith(")"):
            paren_idx = tok.index("(")
            mnemonic = tok[:paren_idx]
            raw_args = tok[paren_idx + 1 : -1]
            operands = _split_operands(raw_args)
            current_stack[-1].append(
                InstructionNode(
                    mnemonic=mnemonic.upper(),
                    operands=operands,
                    kind=classify_instruction(mnemonic),
                )
            )
            i += 1
            continue

        # Space-delimited instruction mnemonic followed by 0+ operands.
        mnemonic = upper
        i += 1
        operands_list: list[str] = []
        while i < n:
            nxt = tokens[i]
            nxt_upper = nxt.upper()
            if nxt_upper in _SLC_BRANCH_TOKENS:
                break
            if nxt_upper in KNOWN_MNEMONICS:
                break
            if "(" in nxt and nxt.endswith(")"):
                break
            operands_list.append(nxt)
            i += 1

        current_stack[-1].append(
            InstructionNode(
                mnemonic=mnemonic,
                operands=tuple(operands_list),
                kind=classify_instruction(mnemonic),
            )
        )

    if branch_stack:
        raise LadderSyntaxError(f"Unmatched 'BST' ({len(branch_stack)} unclosed branch(es))")

    return SeriesNode(elements=current_stack[0])


def parse_neutral_ladder(text: str) -> RungAST:
    """Parse Allen-Bradley neutral ladder text into a :class:`RungAST`.

    Supports Logix/L5X/ACD bracket notation, SLC/RSS ``SOR/BST/NXB/BND/EOR``
    notation, and CCW QuickLD (``#info= QLD``). Raises :class:`LadderSyntaxError`
    on unmatched branch delimiters (``[``, ``]``, ``BST``, ``NXB``, ``BND``).
    """
    is_qld, body = _strip_quickld_header(text)
    if not body.strip():
        return RungAST(root=SeriesNode(elements=[]), dialect="qld" if is_qld else "logix", raw_text=text)

    if _is_slc_style(body):
        root = _parse_slc(body)
        dialect = "qld" if is_qld else "slc"
    else:
        root = _parse_logix(body)
        dialect = "qld" if is_qld else "logix"

    return RungAST(root=root, dialect=dialect, raw_text=text)
