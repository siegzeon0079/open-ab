"""Container format readers and writers for open-ab (pure stdlib)."""

from open_ab.containers.faircom import (
    AcdTocEntry,
    FairComRecord,
    build_acd_bytes,
    extract_acd_stream,
    iter_fafa_records,
    pack_fafa_record,
    read_acd_streams,
    read_acd_toc,
)
from open_ab.containers.lzf import (
    compress_lzf,
    decompress_crimson3_cd3,
    decompress_lzf,
)
from open_ab.containers.lzss_ftview import (
    compress_ftview_lzss,
    decompress_ftview_lzss,
)
from open_ab.containers.ole2 import (
    Ole2Entry,
    Ole2File,
    write_ole2_bytes,
)
from open_ab.containers.sevenzip import (
    build_7z_bytes,
    read_7z_files,
)

__all__ = [
    "AcdTocEntry",
    "FairComRecord",
    "Ole2Entry",
    "Ole2File",
    "build_7z_bytes",
    "build_acd_bytes",
    "compress_ftview_lzss",
    "compress_lzf",
    "decompress_crimson3_cd3",
    "decompress_ftview_lzss",
    "decompress_lzf",
    "extract_acd_stream",
    "iter_fafa_records",
    "pack_fafa_record",
    "read_7z_files",
    "read_acd_streams",
    "read_acd_toc",
    "write_ole2_bytes",
]
