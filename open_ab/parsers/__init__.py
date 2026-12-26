"""Clean-room parsers for Allen-Bradley / Rockwell PLC and HMI formats."""

from __future__ import annotations

from open_ab.parsers.detector import detect_format, parse_file
from open_ab.parsers.logix_acd import parse_acd
from open_ab.parsers.logix_l5k import parse_l5k
from open_ab.parsers.logix_l5x import parse_l5x
from open_ab.parsers.slc_rss import SLC_OPCODES, parse_rss
from open_ab.parsers.slc_text import parse_crimson3_stub, parse_slc_text, parse_sy5_symbols

__all__ = [
    "SLC_OPCODES",
    "detect_format",
    "parse_acd",
    "parse_crimson3_stub",
    "parse_file",
    "parse_l5k",
    "parse_l5x",
    "parse_rss",
    "parse_slc_text",
    "parse_sy5_symbols",
]
