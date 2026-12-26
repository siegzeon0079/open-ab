"""OLE2 / Compound File Binary (CFB) reader and writer (pure stdlib)."""

from __future__ import annotations

import struct
from dataclasses import dataclass

OLE2_SIGNATURE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"

MAXREGSECT = 0xFFFFFFFA
DIFSECT = 0xFFFFFFFC
FATSECT = 0xFFFFFFFD
ENDOFCHAIN = 0xFFFFFFFE
FREESECT = 0xFFFFFFFF
NOSTREAM = 0xFFFFFFFF

ENTRY_UNKNOWN = 0
ENTRY_STORAGE = 1
ENTRY_STREAM = 2
ENTRY_ROOT = 5

MINI_STREAM_CUTOFF = 4096
MINI_SECTOR_SIZE = 64
SECTOR_SIZE_V3 = 512
HEADER_DIFAT_COUNT = 109


@dataclass(frozen=True)
class Ole2Entry:
    """Single directory entry inside an OLE2 compound file."""

    index: int
    name: str
    entry_type: int
    start_sector: int
    size: int
    left_sibling: int = NOSTREAM
    right_sibling: int = NOSTREAM
    child: int = NOSTREAM


class Ole2File:
    """Pure-Python reader for OLE2 / Compound File Binary archives."""

    def __init__(self, data: bytes) -> None:
        if len(data) < 512 or data[:8] != OLE2_SIGNATURE:
            raise ValueError("Invalid OLE2 signature or truncated header")
        self._data = data

        self._major_ver = struct.unpack_from("<H", data, 26)[0]
        sector_shift = struct.unpack_from("<H", data, 30)[0]
        mini_shift = struct.unpack_from("<H", data, 32)[0]
        if sector_shift not in (9, 12):
            raise ValueError(f"Unsupported OLE2 sector shift: {sector_shift}")

        self._sector_size = 1 << sector_shift
        self._mini_sector_size = 1 << mini_shift
        self._entries_per_sector = self._sector_size // 4

        self._num_fat = struct.unpack_from("<I", data, 44)[0]
        self._first_dir = struct.unpack_from("<I", data, 48)[0]
        self._mini_cutoff = struct.unpack_from("<I", data, 56)[0]
        self._first_minifat = struct.unpack_from("<I", data, 60)[0]
        self._num_minifat = struct.unpack_from("<I", data, 64)[0]
        self._first_difat = struct.unpack_from("<I", data, 68)[0]
        self._num_difat = struct.unpack_from("<I", data, 72)[0]

        self._fat = self._load_fat()
        self._dir_entries = self._load_directory()
        self._minifat = self._load_minifat()
        self._ministream = self._load_ministream()
        self._stream_map: dict[str, Ole2Entry] = {}
        self._build_stream_map()

    def _sector_offset(self, sector_id: int) -> int:
        return (sector_id + 1) * self._sector_size

    def _read_sector(self, sector_id: int) -> bytes:
        off = self._sector_offset(sector_id)
        end = off + self._sector_size
        if off < 0 or end > len(self._data):
            raise ValueError(f"OLE2 sector {sector_id} out of range")
        return self._data[off:end]

    def _load_fat(self) -> list[int]:
        difat: list[int] = list(struct.unpack_from(f"<{HEADER_DIFAT_COUNT}I", self._data, 76))
        sec = self._first_difat
        seen: set[int] = set()
        for _ in range(self._num_difat):
            if sec >= MAXREGSECT or sec in seen:
                break
            seen.add(sec)
            raw = self._read_sector(sec)
            vals = struct.unpack(f"<{self._entries_per_sector}I", raw)
            difat.extend(vals[:-1])
            sec = vals[-1]

        fat: list[int] = []
        for fat_sec in difat:
            if fat_sec == FREESECT:
                continue
            if len(fat) // self._entries_per_sector >= self._num_fat:
                break
            if fat_sec >= MAXREGSECT:
                continue
            raw = self._read_sector(fat_sec)
            fat.extend(struct.unpack(f"<{self._entries_per_sector}I", raw))
        return fat

    def _follow_chain(self, start: int, table: list[int], max_bytes: int | None = None) -> list[int]:
        if start >= MAXREGSECT:
            return []
        chain: list[int] = []
        seen: set[int] = set()
        sec = start
        while sec < MAXREGSECT and sec < len(table):
            if sec in seen:
                break
            seen.add(sec)
            chain.append(sec)
            if max_bytes is not None and len(chain) * self._sector_size >= max_bytes:
                break
            sec = table[sec]
        return chain

    def _read_chain_bytes(self, start: int, size: int | None = None) -> bytes:
        chain = self._follow_chain(start, self._fat, max_bytes=size)
        buf = bytearray()
        for sec in chain:
            buf.extend(self._read_sector(sec))
        if size is not None:
            return bytes(buf[:size])
        return bytes(buf)

    def _load_directory(self) -> list[Ole2Entry]:
        raw = self._read_chain_bytes(self._first_dir)
        entries: list[Ole2Entry] = []
        for idx in range(len(raw) // 128):
            off = idx * 128
            name_len = struct.unpack_from("<H", raw, off + 64)[0]
            entry_type = raw[off + 66]
            left = struct.unpack_from("<I", raw, off + 68)[0]
            right = struct.unpack_from("<I", raw, off + 72)[0]
            child = struct.unpack_from("<I", raw, off + 76)[0]
            start_sec = struct.unpack_from("<I", raw, off + 116)[0]
            size = struct.unpack_from("<Q", raw, off + 120)[0]
            if self._major_ver == 3:
                size &= 0xFFFFFFFF

            if name_len >= 2:
                name_bytes = raw[off : off + min(name_len - 2, 62)]
                name = name_bytes.decode("utf-16-le", errors="replace")
            else:
                name = ""

            entries.append(
                Ole2Entry(
                    index=idx,
                    name=name,
                    entry_type=entry_type,
                    start_sector=start_sec,
                    size=size,
                    left_sibling=left,
                    right_sibling=right,
                    child=child,
                )
            )
        return entries

    def _load_minifat(self) -> list[int]:
        if self._first_minifat >= MAXREGSECT or self._num_minifat == 0:
            return []
        raw = self._read_chain_bytes(self._first_minifat)
        count = len(raw) // 4
        return list(struct.unpack_from(f"<{count}I", raw, 0))

    def _load_ministream(self) -> bytes:
        if not self._dir_entries:
            return b""
        root = self._dir_entries[0]
        if root.entry_type != ENTRY_ROOT or root.size == 0 or root.start_sector >= MAXREGSECT:
            return b""
        return self._read_chain_bytes(root.start_sector, root.size)

    def _build_stream_map(self) -> None:
        if not self._dir_entries:
            return
        root = self._dir_entries[0]
        if root.child >= len(self._dir_entries):
            return

        visited: set[int] = set()

        def walk(node_id: int, prefix: str) -> None:
            if node_id == NOSTREAM or node_id >= len(self._dir_entries) or node_id in visited:
                return
            visited.add(node_id)
            entry = self._dir_entries[node_id]
            walk(entry.left_sibling, prefix)
            if entry.entry_type == ENTRY_STREAM:
                path = f"{prefix}/{entry.name}" if prefix else entry.name
                self._stream_map[path] = entry
            elif entry.entry_type == ENTRY_STORAGE:
                sub_prefix = f"{prefix}/{entry.name}" if prefix else entry.name
                if entry.child < len(self._dir_entries):
                    walk(entry.child, sub_prefix)
            walk(entry.right_sibling, prefix)

        walk(root.child, "")

    def entries(self) -> list[Ole2Entry]:
        """Return all allocated directory entries."""
        return [e for e in self._dir_entries if e.entry_type != ENTRY_UNKNOWN]

    def list_streams(self) -> list[str]:
        """Return all stream paths contained in this archive."""
        return list(self._stream_map.keys())

    def _resolve(self, name: str) -> Ole2Entry:
        if name in self._stream_map:
            return self._stream_map[name]
        norm = name.replace("\\", "/").strip("/")
        if norm in self._stream_map:
            return self._stream_map[norm]
        lower = norm.lower()
        for key, entry in self._stream_map.items():
            if key.lower() == lower:
                return entry
        raise KeyError(f"OLE2 stream not found: {name!r}")

    def has_stream(self, name: str) -> bool:
        """Return True if a stream with the given name exists."""
        try:
            self._resolve(name)
            return True
        except KeyError:
            return False

    def read_stream(self, name: str) -> bytes:
        """Read and return the raw bytes of the named stream."""
        entry = self._resolve(name)
        if entry.size == 0 or entry.start_sector >= MAXREGSECT:
            return b""
        if entry.size < self._mini_cutoff:
            buf = bytearray()
            sec = entry.start_sector
            seen: set[int] = set()
            while sec < MAXREGSECT and sec < len(self._minifat) and len(buf) < entry.size:
                if sec in seen:
                    break
                seen.add(sec)
                off = sec * self._mini_sector_size
                buf.extend(self._ministream[off : off + self._mini_sector_size])
                sec = self._minifat[sec]
            return bytes(buf[: entry.size])
        return self._read_chain_bytes(entry.start_sector, entry.size)


def _pad_to(data: bytes, alignment: int) -> bytes:
    rem = len(data) % alignment
    if rem == 0:
        return data
    return data + b"\x00" * (alignment - rem)


def _entry_sort_key(name: str) -> tuple[int, str]:
    return (len(name), name.upper())


def _pack_dir_entry(entry: Ole2Entry) -> bytes:
    name_utf16 = (entry.name + "\x00").encode("utf-16-le")
    if len(name_utf16) > 64:
        name_utf16 = name_utf16[:62] + b"\x00\x00"
    name_field = name_utf16.ljust(64, b"\x00")
    buf = bytearray(128)
    buf[0:64] = name_field
    struct.pack_into("<H", buf, 64, len(name_utf16))
    buf[66] = entry.entry_type
    buf[67] = 1  # black node
    struct.pack_into("<III", buf, 68, entry.left_sibling, entry.right_sibling, entry.child)
    struct.pack_into("<IQ", buf, 116, entry.start_sector, entry.size)
    return bytes(buf)


def write_ole2_bytes(streams: dict[str, bytes]) -> bytes:
    """Write a dictionary of stream paths to a valid OLE2 v3 compound file.

    Automatically handles MiniStream / MiniFAT for streams < 4096 bytes,
    regular FAT chains for streams >= 4096 bytes, nested storages (via '/'),
    and DIFAT sector chains when FAT exceeds 109 sectors.
    """
    sector_size = SECTOR_SIZE_V3
    entries_per_sector = sector_size // 4  # 128

    # Build hierarchical tree of storages and streams.
    root_children: dict[str, dict | bytes] = {}
    for raw_path, payload in streams.items():
        parts = [p for p in raw_path.replace("\\", "/").split("/") if p]
        if not parts:
            continue
        cur = root_children
        for part in parts[:-1]:
            nxt = cur.get(part)
            if not isinstance(nxt, dict):
                nxt = {}
                cur[part] = nxt
            cur = nxt
        cur[parts[-1]] = payload

    # Allocate MiniStream and regular stream payloads.
    ministream_buf = bytearray()
    minifat: list[int] = []
    regular_blobs: list[tuple[int, bytes]] = []  # (dir_index, data)

    # First reserve entry 0 as Root Entry.
    raw_entries: list[dict] = [
        {
            "name": "Root Entry",
            "type": ENTRY_ROOT,
            "start": ENDOFCHAIN,
            "size": 0,
            "left": NOSTREAM,
            "right": NOSTREAM,
            "child": NOSTREAM,
        }
    ]

    def build_bst(child_ids: list[int]) -> int:
        if not child_ids:
            return NOSTREAM
        ordered = sorted(child_ids, key=lambda idx: _entry_sort_key(raw_entries[idx]["name"]))

        def _rec(lo: int, hi: int) -> int:
            if lo > hi:
                return NOSTREAM
            mid = (lo + hi) // 2
            node = ordered[mid]
            raw_entries[node]["left"] = _rec(lo, mid - 1)
            raw_entries[node]["right"] = _rec(mid + 1, hi)
            return node

        return _rec(0, len(ordered) - 1)

    def add_children(node_dict: dict[str, dict | bytes]) -> int:
        ids: list[int] = []
        for name, value in node_dict.items():
            idx = len(raw_entries)
            if isinstance(value, dict):
                raw_entries.append(
                    {
                        "name": name,
                        "type": ENTRY_STORAGE,
                        "start": ENDOFCHAIN,
                        "size": 0,
                        "left": NOSTREAM,
                        "right": NOSTREAM,
                        "child": NOSTREAM,
                    }
                )
                raw_entries[idx]["child"] = add_children(value)
            else:
                size = len(value)
                start_sec = ENDOFCHAIN
                if 0 < size < MINI_STREAM_CUTOFF:
                    start_sec = len(minifat)
                    n_mini = (size + MINI_SECTOR_SIZE - 1) // MINI_SECTOR_SIZE
                    for i in range(n_mini):
                        minifat.append(start_sec + i + 1 if i + 1 < n_mini else ENDOFCHAIN)
                    ministream_buf.extend(_pad_to(value, MINI_SECTOR_SIZE))
                elif size >= MINI_STREAM_CUTOFF:
                    regular_blobs.append((idx, value))
                raw_entries.append(
                    {
                        "name": name,
                        "type": ENTRY_STREAM,
                        "start": start_sec,
                        "size": size,
                        "left": NOSTREAM,
                        "right": NOSTREAM,
                        "child": NOSTREAM,
                    }
                )
            ids.append(idx)
        return build_bst(ids)

    raw_entries[0]["child"] = add_children(root_children)
    raw_entries[0]["size"] = len(ministream_buf)

    # Calculate sector counts for all non-FAT/non-DIFAT sections.
    data_sectors: list[bytes] = []
    fat_entries: list[int] = []

    def append_chain(blob: bytes) -> int:
        if not blob:
            return ENDOFCHAIN
        start = len(data_sectors)
        padded = _pad_to(blob, sector_size)
        n_sec = len(padded) // sector_size
        for i in range(n_sec):
            data_sectors.append(padded[i * sector_size : (i + 1) * sector_size])
            fat_entries.append(start + i + 1 if i + 1 < n_sec else ENDOFCHAIN)
        return start

    # Regular streams first
    for idx, blob in regular_blobs:
        raw_entries[idx]["start"] = append_chain(blob)

    # MiniStream
    if ministream_buf:
        raw_entries[0]["start"] = append_chain(bytes(ministream_buf))

    # MiniFAT
    first_minifat = ENDOFCHAIN
    num_minifat = 0
    if minifat:
        while len(minifat) % entries_per_sector != 0:
            minifat.append(FREESECT)
        minifat_bytes = struct.pack(f"<{len(minifat)}I", *minifat)
        first_minifat = append_chain(minifat_bytes)
        num_minifat = len(minifat_bytes) // sector_size

    # Directory (4 entries per 512-byte sector)
    dir_entries_padded = list(raw_entries)
    while len(dir_entries_padded) % 4 != 0:
        dir_entries_padded.append(
            {
                "name": "",
                "type": ENTRY_UNKNOWN,
                "start": 0,
                "size": 0,
                "left": NOSTREAM,
                "right": NOSTREAM,
                "child": NOSTREAM,
            }
        )
    dir_bytes = bytearray()
    for i, item in enumerate(dir_entries_padded):
        dir_bytes.extend(
            _pack_dir_entry(
                Ole2Entry(
                    index=i,
                    name=item["name"],
                    entry_type=item["type"],
                    start_sector=item["start"],
                    size=item["size"],
                    left_sibling=item["left"],
                    right_sibling=item["right"],
                    child=item["child"],
                )
            )
        )
    first_dir = append_chain(bytes(dir_bytes))

    # Fixed-point solve for FAT and DIFAT sector counts.
    n_data = len(data_sectors)
    n_fat = 0
    n_difat = 0
    while True:
        total = n_data + n_fat + n_difat
        new_fat = max(1, (total + entries_per_sector - 1) // entries_per_sector)
        extra_fat = max(0, new_fat - HEADER_DIFAT_COUNT)
        new_difat = (extra_fat + (entries_per_sector - 2)) // (entries_per_sector - 1)
        if new_fat == n_fat and new_difat == n_difat:
            break
        n_fat = new_fat
        n_difat = new_difat

    fat_sector_ids = list(range(n_data, n_data + n_fat))
    difat_sector_ids = list(range(n_data + n_fat, n_data + n_fat + n_difat))

    fat_entries.extend([FATSECT] * n_fat)
    fat_entries.extend([DIFSECT] * n_difat)
    while len(fat_entries) < n_fat * entries_per_sector:
        fat_entries.append(FREESECT)

    fat_bytes = struct.pack(f"<{len(fat_entries)}I", *fat_entries)
    fat_sectors = [
        fat_bytes[i * sector_size : (i + 1) * sector_size] for i in range(n_fat)
    ]

    # Build DIFAT sectors if needed.
    difat_sectors: list[bytes] = []
    header_difat = fat_sector_ids[:HEADER_DIFAT_COUNT]
    header_difat.extend([FREESECT] * (HEADER_DIFAT_COUNT - len(header_difat)))
    remaining = fat_sector_ids[HEADER_DIFAT_COUNT:]
    for i in range(n_difat):
        chunk = remaining[i * (entries_per_sector - 1) : (i + 1) * (entries_per_sector - 1)]
        chunk.extend([FREESECT] * ((entries_per_sector - 1) - len(chunk)))
        nxt = difat_sector_ids[i + 1] if i + 1 < n_difat else ENDOFCHAIN
        chunk.append(nxt)
        difat_sectors.append(struct.pack(f"<{entries_per_sector}I", *chunk))

    first_difat = difat_sector_ids[0] if difat_sector_ids else ENDOFCHAIN

    # Build 512-byte header.
    header = bytearray(sector_size)
    header[0:8] = OLE2_SIGNATURE
    struct.pack_into("<HH", header, 24, 0x003E, 0x0003)  # minor, major (v3)
    struct.pack_into("<H", header, 28, 0xFFFE)  # little-endian
    struct.pack_into("<HH", header, 30, 9, 6)  # sector shift 512, mini shift 64
    struct.pack_into("<I", header, 44, n_fat)
    struct.pack_into("<I", header, 48, first_dir)
    struct.pack_into("<I", header, 56, MINI_STREAM_CUTOFF)
    struct.pack_into("<I", header, 60, first_minifat)
    struct.pack_into("<I", header, 64, num_minifat)
    struct.pack_into("<I", header, 68, first_difat)
    struct.pack_into("<I", header, 72, n_difat)
    struct.pack_into(f"<{HEADER_DIFAT_COUNT}I", header, 76, *header_difat)

    out = bytearray(header)
    for sec in data_sectors:
        out.extend(sec)
    for sec in fat_sectors:
        out.extend(sec)
    for sec in difat_sectors:
        out.extend(sec)
    return bytes(out)
