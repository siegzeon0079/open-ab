"""Clean-room tests for bounded ZIP, zlib, and inner-ZIP caps (v0.6.4 parity)."""

from __future__ import annotations

import io
import zipfile
import zlib

import pytest

from open_ab.containers import limits
from open_ab.parsers import drive_pf525


def _make_zip(entries: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return buf.getvalue()


def test_max_zip_depth_constant() -> None:
    assert limits.MAX_ZIP_DEPTH == 3


def test_check_zip_limits_member_count() -> None:
    raw = _make_zip({f"f{i}.bin": b"x" for i in range(6)})
    with (
        zipfile.ZipFile(io.BytesIO(raw), "r") as zf,
        pytest.raises(ValueError, match="exceeding limit"),
    ):
        limits.check_zip_limits(zf, max_members=5)


def test_check_zip_limits_declared_size() -> None:
    raw = _make_zip({"a.bin": b"A" * 600, "b.bin": b"B" * 600})
    with (
        zipfile.ZipFile(io.BytesIO(raw), "r") as zf,
        pytest.raises(ValueError, match="declared uncompressed size"),
    ):
        limits.check_zip_limits(zf, max_total_bytes=1024)


def test_decompress_zlib_bounded_rejects_bomb() -> None:
    payload = zlib.compress(b"Z" * 4096)
    with pytest.raises(ValueError, match="exceeds maximum decompressed size"):
        limits.decompress_zlib_bounded(payload, max_bytes=1024)


def test_drive_pf525_rejects_oversized_inner_zip(monkeypatch: pytest.MonkeyPatch) -> None:
    raw = _make_zip({"a.xml": b"<r/>", "b.xml": b"<r/>", "c.xml": b"<r/>"})

    def _tiny_check(zf: zipfile.ZipFile) -> None:
        limits.check_zip_limits(zf, max_members=2)

    monkeypatch.setattr(drive_pf525, "check_zip_limits", _tiny_check)
    with pytest.raises(ValueError, match="exceeding limit"):
        drive_pf525._read_xml_from_zip_bytes(raw)
