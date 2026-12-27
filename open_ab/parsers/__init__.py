"""Clean-room parsers for Allen-Bradley / Rockwell PLC, HMI, and Drive formats."""

from __future__ import annotations

from open_ab.parsers.ccw_micro800 import (
    parse_ccw_ccwarc,
    parse_ccw_udfb_7z,
    parse_ccw_udfb_zip,
)
from open_ab.parsers.detector import detect_format, parse_file
from open_ab.parsers.drive_pf40p import parse_pf40p_csf, parse_pf40p_project
from open_ab.parsers.drive_pf525 import (
    build_pf525_iuux_bytes,
    parse_pf525_iuux,
    parse_pf525_project,
)
from open_ab.parsers.hmi_crimson3 import parse_crimson3_cd3, parse_crimson3_project
from open_ab.parsers.hmi_optix import parse_optix_bundle, parse_optix_project
from open_ab.parsers.hmi_pb32 import (
    build_pb32_pba_bytes,
    build_pb32_pva_bytes,
    parse_pb32_pba,
    parse_pb32_pva,
    parse_pv800_cha,
    parse_pv800_cha_project,
)
from open_ab.parsers.hmi_pvplus import (
    build_gfx_bytes,
    build_ls00000409_bytes,
    build_pvplus_apa_bytes,
    parse_ls00000409,
    parse_pvplus_apa,
    parse_pvplus_gfx,
    parse_pvplus_project,
)
from open_ab.parsers.hmi_vpd import is_vpd_zip, parse_vpd_manifest, parse_vpd_project
from open_ab.parsers.logix_acd import parse_acd
from open_ab.parsers.logix_l5k import parse_l5k
from open_ab.parsers.logix_l5x import parse_l5x
from open_ab.parsers.slc_rss import SLC_OPCODES, parse_rss
from open_ab.parsers.slc_text import parse_crimson3_stub, parse_slc_text, parse_sy5_symbols

__all__ = [
    "SLC_OPCODES",
    "build_gfx_bytes",
    "build_ls00000409_bytes",
    "build_pb32_pba_bytes",
    "build_pb32_pva_bytes",
    "build_pf525_iuux_bytes",
    "build_pvplus_apa_bytes",
    "detect_format",
    "is_vpd_zip",
    "parse_acd",
    "parse_ccw_ccwarc",
    "parse_ccw_udfb_7z",
    "parse_ccw_udfb_zip",
    "parse_crimson3_cd3",
    "parse_crimson3_project",
    "parse_crimson3_stub",
    "parse_file",
    "parse_l5k",
    "parse_l5x",
    "parse_ls00000409",
    "parse_optix_bundle",
    "parse_optix_project",
    "parse_pb32_pba",
    "parse_pb32_pva",
    "parse_pf40p_csf",
    "parse_pf40p_project",
    "parse_pf525_iuux",
    "parse_pf525_project",
    "parse_pv800_cha",
    "parse_pv800_cha_project",
    "parse_pvplus_apa",
    "parse_pvplus_gfx",
    "parse_pvplus_project",
    "parse_rss",
    "parse_slc_text",
    "parse_sy5_symbols",
    "parse_vpd_manifest",
    "parse_vpd_project",
]
