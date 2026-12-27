"""Clean-room tests for v0.6.3: strict OLE2 -> rss detection, ACD_V*, and MER resilience."""

from __future__ import annotations

from pathlib import Path

from open_ab.containers.ole2 import write_ole2_bytes
from open_ab.parsers.detector import detect_format
from open_ab.parsers.hmi_pvplus import build_gfx_bytes, build_ls00000409_bytes, parse_pvplus_apa


def test_ole2_non_rockwell_office_rejected(tmp_path: Path) -> None:
    office_ole2 = write_ole2_bytes(
        {
            "Workbook": b"\x00" * 64,
            "WordDocument": b"\x00" * 64,
            "SummaryInformation": b"\x00" * 32,
        }
    )
    for ext in (".xls", ".doc", ".ats", ".ces", ".bin"):
        target = tmp_path / f"sample{ext}"
        target.write_bytes(office_ole2)
        assert detect_format(target) == "unknown"


def test_ole2_genuine_rss_still_detected(tmp_path: Path) -> None:
    rss_ole2 = write_ole2_bytes(
        {
            "PROGRAM FILES/ObjectData": b"\x00" * 64,
            "DATA FILES/ObjectData": b"\x00" * 32,
        }
    )
    no_ext = tmp_path / "plc_backup"
    no_ext.write_bytes(rss_ole2)
    assert detect_format(no_ext) == "rss"

    with_ext = tmp_path / "plc_backup.rss"
    with_ext.write_bytes(rss_ole2)
    assert detect_format(with_ext) == "rss"


def test_acd_version_suffixed_detected_as_acd(tmp_path: Path) -> None:
    fake_acd = b"FAIRCOM_HEADER" + b"\x00" * 256
    for name in ("LineCtrl.ACD_V19", "LineCtrl.acd_v28"):
        target = tmp_path / name
        target.write_bytes(fake_acd)
        assert detect_format(target) == "acd"


def test_pvplus_apa_skips_unreadable_gfx_member() -> None:
    good_gfx = build_gfx_bytes(
        "GoodScreen.gfx",
        640,
        480,
        [{"name": "Btn1", "widget_type": "Button", "x": 10, "y": 10, "width": 80, "height": 30, "sid": 1}],
        compress_lzss=False,
    )
    apa_bytes = write_ole2_bytes(
        {
            "TAG/ls00000409": build_ls00000409_bytes({1: "Start"}),
            "Gfx/GoodScreen.gfx": good_gfx,
            "Gfx/CorruptScreen.gfx": b"\x00\x01\x02\x03NOT_OLE2_OR_LZSS",
        }
    )
    screens, _tags, _hw = parse_pvplus_apa(apa_bytes, source_name="Synth.mer")
    assert len(screens) == 1
    assert screens[0].name == "GoodScreen"
