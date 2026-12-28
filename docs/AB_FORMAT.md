# Allen-Bradley / Rockwell Offline Format Reference (`open-ab`)

> **Clean-room notice:** Every magic byte, offset, stream name, constant, and decoding rule in this document is derived strictly from `open_ab/` source modules (`open_ab/containers/` and `open_ab/parsers/`). `open-ab` is a read-only, pure-stdlib Python `>=3.11` offline inspector; it does **not** embed vendor decryption keys or bypass protected payloads.

---

## 1. Format Detection & Sniffing (`open_ab/parsers/detector.py`)

`detect_format(path, data)` inspects up to the first 4,096 bytes (`head = data[:1024]`) and the lowercase extension (`ext = path.suffix.lower()`):

| Priority | Condition / Magic Bytes | Resolved Format ID |
| :-: | :--- | :--- |
| 1 | Starts with OLE2 signature `D0 CF 11 E0 A1 B1 1A E1` (`_OLE2_MAGIC`) | Extension override for `.apa` / `.mer` → `"apa"`, `.gfx` / `.ggfx` → `"gfx"`, `.pba` → `"pba"`, `.rss` → `"rss"`. Otherwise, if `len(data) > 512`, calls `_sniff_ole2_format(data)`. |
| 2 | Starts with 7-Zip signature `7z BC AF 27 1C` (`_SEVENZ_MAGIC`) | `"udfb_7z"` |
| 3 | Starts with ZIP local header `PK\x03\x04` (`_ZIP_MAGIC`) | `.ccwarc` → `"ccwarc"`, `.iuux` → `"iuux"`, `.apa` / `.mer` → `"apa"`, `.vpd` → `"vpd"`. Otherwise checks `is_vpd_zip(data)` / `is_vpd_path(path)` (contains both `viewproject.h2.db` and `meta-inf/manifest.mf`) → `"vpd"`, else `"zip"`. |
| 4 | `b"<RSLogix5000Content"` in `head` | `"l5x"` |
| 5 | `b"IE_VER"` in `head` | `"l5k"` |
| 6 | `ext == ".acd"` or `ext.startswith(".acd_v")` | `"acd"` |
| 7 | `b"SOR "` in `head` and `b"EOR"` in `data[:8192]` | `"slc"` |
| 8 | `ext == ".gfx"` and `data[4:8] == b"\x00\x00\x42\x00"` | `"gfx"` |
| 9 | Fallback extension map (`_EXT_MAP`) | `.l5x`, `.acd`, `.l5k`, `.rss`, `.slc`, `.sy5`, `.zip`, `.cd3`, `.ccwarc`, `.7z` (and `.udfb.7z`), `.iuux`, `.csf`, `.apa`, `.mer`, `.gfx`, `.ggfx`, `.optix`, `.pba`, `.pva`, `.cha`, `.vpd`. |

### Strict OLE2 Stream Sniffing (`_sniff_ole2_format`)

When an OLE2 file does not match one of the explicit extension overrides, `Ole2File(data).list_streams()` is lowercased and normalized (`\` → `/`):

- `"summary"` and `"screenviews"` in basenames → `"pba"`
- `"contents"` in basenames → `"gfx"`
- `"ls00000409"` in basenames, or any stream ending in `.gfx` / `.ggfx` → `"apa"`
- Any full stream path containing `"program files"`, `"data files"`, `"controller"`, starting with `"lad "`, or containing `"/lad "` → `"rss"`
- Otherwise → `"unknown"` (arbitrary OLE2 containers are **not** assumed to be `.rss`).

### Generic `.zip` Bundles (`_parse_zip_bundle`)

Generic `.zip` archives are unpacked with member-count and cumulative-byte guards. Dispatch priority inside a bundle:

1. Contains `.ccwsln` → `parse_ccw_ccwarc()`
2. Contains `summary.xml` + `.isaxml` (without `.slc` or Logix/SLC archive) → `parse_ccw_udfb_zip()`
3. Contains `.slc` (plus optional `.sy5`) → `parse_slc_text()`
4. First `.l5x`, `.l5k`, `.acd`, or `.rss` → matching parser
5. Nested `.ccwarc`, `.apa`/`.mer`, `.pba`, `.pva`, `.optix`, `.cd3`, `.gfx`/`.ggfx`, `.cha`, `.iuux`, `.csf`, or `.acfproj`/`.stf`/`.isaxml` → matching parser; companion HMI and drive files found alongside a primary PLC project are attached to `ProjectIR` (unreadable `.gfx` entries are skipped cleanly with debug logging).

---

## 2. Decompression & Archive Safety Bounds (`open_ab/containers/limits.py`)

All archive and stream extraction helpers enforce pure-stdlib upper bounds to prevent decompression bombs:

| Symbol | Value / Behavior |
| :--- | :--- |
| `MAX_DECOMPRESSED_BYTES` | `128 * 1024 * 1024` (128 MiB per member / gzip / zlib stream) |
| `MAX_ZIP_TOTAL_BYTES` | `256 * 1024 * 1024` (256 MiB cumulative uncompressed bytes per archive) |
| `MAX_ZIP_MEMBERS` | `10_000` (non-directory members) |
| `MAX_ZIP_DEPTH` | `3` (maximum nested ZIP recursion depth) |
| `read_gzip_bounded(raw, *, max_bytes=MAX_DECOMPRESSED_BYTES)` | Reads `max_bytes + 1` bytes from `gzip.GzipFile`; raises `ValueError` on overflow. |
| `read_zip_member_bounded(zf, info, *, max_bytes=MAX_DECOMPRESSED_BYTES)` | Reads `max_bytes + 1` bytes from `zf.open(info, "r")`; raises `ValueError` on overflow. |
| `read_all_zip_members_bounded(zf, ...)` | Checks non-directory member count against `max_members`, reads each member capped by `min(max_member_bytes, remaining)`, raises `ValueError` if cumulative size exceeds `max_total_bytes`. |
| `check_zip_limits(zf, *, max_members=MAX_ZIP_MEMBERS, max_total_bytes=MAX_ZIP_TOTAL_BYTES)` | Validates non-directory member count and sum of declared `info.file_size` values before inner XML reads (used by `drive_pf525._read_xml_from_zip_bytes()`). |
| `decompress_zlib_bounded(data, *, max_bytes=MAX_DECOMPRESSED_BYTES)` | Uses `zlib.decompressobj().decompress(data, max_length=max_bytes + 1)`; raises `ValueError` if `len(out) > max_bytes` or `decomp.unconsumed_tail` is non-empty (used by `slc_rss._read_rss_object_data()`). |

Module-specific default caps also exist in:
- `open_ab/containers/lzf.py`: `DEFAULT_MAX_OUTPUT_BYTES = 64 MiB`
- `open_ab/containers/lzss_ftview.py`: `DEFAULT_MAX_OUTPUT_BYTES = 64 MiB`
- `open_ab/containers/sevenzip.py`: `DEFAULT_MAX_OUTPUT_BYTES = 64 MiB` (imports `lzma` lazily for minimal Pyodide environments)
- `open_ab/parsers/slc_rss.py`: `DEFAULT_MAX_OBJECTDATA_BYTES = 64 MiB`

---

## 3. Shared Container Decoders (`open_ab/containers/`)

### FairCom / ACD (`faircom.py`)
- Trailing 8-byte footer at `len(data) - 8`: `<II (n_entries, build_ver)`.
- Table of contents walks backward `n_entries * 528` bytes (`ACD_TOC_ENTRY_SIZE = 528`):
  - `512` bytes (`+0..+511`): UTF-16LE NUL-terminated stream name (`ACD_NAME_FIELD_SIZE = 512`).
  - `8` bytes (`+520..+527`): `<II (disk_len, file_off)` (`ACD_META_OFFSET = 520`).
- Streams starting with `1F 8B` are gzip-decompressed via `read_gzip_bounded()`.
- Variable-length records use `0xFAFA` framing (`FAFA_HEADER_SIZE = 10`): `b"\xfa\xfa"` + `<I tot_len` + `<I used_len`. `tot_len` **includes** the 10-byte header itself; next record begins at `pos + tot_len`.

### OLE2 / Compound File Binary (`ole2.py`)
- Signature: `D0 CF 11 E0 A1 B1 1A E1`.
- Reads v3 (512-byte sectors, `sector_shift = 9`) and v4 (4,096-byte sectors, `sector_shift = 12`), DIFAT chains beyond the 109 header entries, FAT chains, directory entries (128 bytes each), MiniFAT, and MiniStream (cutoff `4096` bytes, 64-byte mini-sectors).
- Also provides `write_ole2_bytes()` for clean-room synthetic tests and demos.

### FactoryTalk View LZSS (`lzss_ftview.py` and `hmi_pvplus.py`)
- Standard header: `<u32 comp_sz> + 00 00 42 00` (`FTVIEW_LZSS_MAGIC`).
- 16-bit LE flag words (LSB-first): bit `1` = literal byte, bit `0` = 2-byte match `(b0, b1)` with `length = (b0 & 0x0F) + 1`, `dist = ((b0 & 0xF0) << 4) | b1` (`dist == 0` terminates chunk).
- `hmi_pvplus._decompress_ftview_lzss_inverted_chunked()` also handles real ME chunked streams with subheaders matching `data[pos+4] == 0x00 and data[pos+7] == 0x00` and inverted flag polarity (bit `0` = literal, bit `1` = match).

### Crimson 3 LZF (`lzf.py`)
- Standard LZF decoder (`ctrl < 32` literal run of `ctrl + 1` bytes; `ctrl >= 32` back-reference match).
- `decompress_crimson3_cd3()`: real `.cd3` payloads start with 3-byte magic `b"LZ2"` followed by 19 uncompressed literal prefix bytes (`CRIMSON3_PREFIX_LEN = 22`) that seed the sliding window before the compressed stream at offset `22`.

### 7-Zip (`sevenzip.py`)
- Signature: `7z BC AF 27 1C`, header size `32` bytes.
- Supports `kHeader` (`0x01`), `kEncodedHeader` (`0x17`), solid blocks, and codecs Copy (`00`), LZMA1 (`03 01 01`), and LZMA2 (`21`).

---

## 4. PLC Formats (`open_ab/parsers/`)

| Platform / Extension | Module | Decoding Status | Key Details |
| :--- | :--- | :--- | :--- |
| Studio 5000 / RSLogix 5000 `.L5X` | `logix_l5x.py` | Full | XML export (`<RSLogix5000Content>`): controller, hardware/modules, data types, tags/aliases, AOIs, tasks, programs, routines (`RLL`, `ST`, `FBD`, `SFC`), motion axes, drives. |
| Studio 5000 / RSLogix 5000 `.L5K` | `logix_l5k.py` | Full | Plain-text export (`IE_VER := 2.2+`): controller, family inference (`_infer_family`), safety metadata (`SafetySignature`, `SafetyLevel`, `SafetyLocked`, `SafetyLockPassword`, `SafetyConfigure`, `SafetyInfo`, `SAFETY_TASK` / `TASK Type := SAFETY`, module `SafetyInfo` & catalog detection), modules, tags (`is_safety`), `ADD_ON_INSTRUCTION_DEFINITION` (`aois[]` with `PARAMETERS`, `LOCAL_TAGS`, and routines), `DATATYPE` UDTs (`metadata["datatypes"]`), `MOTION_GROUP` (`metadata["motion_groups"]`) & `AXIS_*` tags (`motion_axes[]` with motion instruction scan), programs, and routines. |
| Studio 5000 / RSLogix 5000 `.ACD` / `.ACD_V*` | `logix_acd.py` | Full (v12–v21) / Metadata + `OA004` on protected v24+ regions | FairCom container; structural `Comps.Dat` schema auto-detection (`'v12-v20'`, `'v21'`, `'v24-v37'` — never relies on footer `build_ver` alone). Extracts `TagInfo.XML`, `QuickInfo.XML`, `Comps.Dat`, `SbRegion.Dat`, `RegnLink.Dat`, `Nameless.Dat`, `XRefs.Dat`, v21 `<Port>` XML. Streams containing `_WRAPPED_MARKER = b"\xaa\x96\xaa\x0a"` emit `OA004` (`WARNING`) and recommend exporting `.L5X`. |
| RSLogix 500 `.RSS` | `slc_rss.py` | Full (with `OA004` fallback if no decodable stream) | OLE2 CFB container. Discovers `OBJECTDATA` streams in priority order: exact `PROGRAM FILES/OBJECTDATA` and `ONLINEIMAGE/PROGRAM FILES/OBJECTDATA` first, then case-insensitive nested `*/PROGRAM FILES/OBJECTDATA` (or `PROGRAM FILES/` + `OBJECTDATA`), then any remaining `*/OBJECTDATA` / `OBJECTDATA` streams (normalized and recorded in `metadata["objectdata_streams"]`). Streams are unwrapped via 16-byte header `<4I (flags, hdr_len, pay_len, orig_len)`: `flags == 0` raw, `flags == 2` zlib via `decompress_zlib_bounded()`. Uses 57-opcode `SLC_OPCODES` and MFC `CArchive` `RSS_CINS_OPCODES`. Emits `OA004` (`INFO`) when a valid OLE2 `.rss` has no decodable program or instruction stream. |
| RSLogix 500 `.SLC` / `.SY5` | `slc_text.py` | Full | Neutral-text `SOR ... EOR` rungs paired with optional `.SY5` symbol table (companion file loaded automatically by `detector.py` if present). |
| CCW Micro800 `.ccwarc` / `.udfb.7z` / UDFB `.zip` | `ccw_micro800.py` | Full (embedded `.cha` is header-only `OA004`) | ZIP/7z archives containing `.ccwsln`, `.acfproj`, `.stf`, `.isaxml`, `Summary.xml`, Quick Ladder (`QLD`), and optional embedded `Library.pvc` (PanelView 800 metadata), `.iuux` (PowerFlex 525), or `.cha` (stopped at 80-byte plaintext header with `OA004`). |

---

## 5. HMI Formats (`open_ab/parsers/`)

| Platform / Extension | Module | Decoding Status | Key Details |
| :--- | :--- | :--- | :--- |
| FactoryTalk View ME / PanelView Plus `.apa`, `.mer`, `.gfx`, `.ggfx` | `hmi_pvplus.py` | Full | OLE2 or ZIP-wrapped archives containing FTView LZSS-compressed `.gfx` streams and `ls00000409` UTF-16LE caption tables (`10 B` header + `12 B` records + UTF-16LE pool). Reads `Settings` (`0x57` Replace/On-Top, `0x67` update rate ms, `0x6F` display number, or short TLV fallback), `Contents` screen dimensions (`EOF-90` `*NI` newer ME, `EOF-66` `*KI` older ME), affine + `RECT` widgets (`<6f affine> + 01000000 01000000 + <4H RECT>`), and `{[Shortcut]Tag}` / `/*S:...*/` / `/*N:...*/` tag bindings. |
| Studio 5000 View Designer `.vpd` | `hmi_vpd.py` | **Metadata-only (`OA004`)** | ZIP container with `ViewProject.h2.db` and `META-INF/MANIFEST.MF` (plus optional `META-INF/DIGEST.DF`). Extracts RFC-unfolded manifest headers (`Release-Version`, `Encryption`, `Schema-Version`), asset inventory (`documents/`, `images/res/*.vg`, `images/`). Does **not** decrypt `ViewProject.h2.db` or encrypted assets; emits `OA004` (`WARNING`) when `Encryption` is present. |
| PanelBuilder32 `.pba`, `.pva` | `hmi_pb32.py` | Full / Best-effort (`OA004` for binary `.pva`) | `.pba` is OLE2 (`Summary` + `ScreenViews`). `.pva` is a flat runtime binary with 4 logical regions: (1) runtime header containing a null- or newline-terminated ASCII `HWCFG ...` config record (plus optional `2711-[A-Z0-9]+` catalog and `WxH` dimensions), (2) SLC/PLC-5 I/O reference tables, (3) contiguous `type=0x01` CP850 interned string pool records (`<uint16 LE record_len><uint16 LE string_id><uint8 0x01><uint8 str_len><CP850 bytes>` with invariant `record_len == str_len + 6`), and (4) opaque high-entropy runtime tail (not decoded). Text-prefixed `ALM:`/`MSG:`/`TXT:` fallback is retained for legacy fixtures. Screen/widget `(x, y, w, h)` geometry is not decoded from `.pva` and requires the `.pba` source archive (`OA004` `INFO`). |
| PanelView 800 `.cha` | `hmi_pb32.py` | **Metadata-only (`OA004`)** | Reads **only** the first 80 bytes (`_PV800_HEADER_LEN`) to inspect model strings (`2711R-[A-Z0-9]+`); stops cleanly before encrypted payload and emits `OA004` (`INFO`). |
| Red Lion Crimson 3.0 `.cd3` | `hmi_crimson3.py` | Full (LZF) | Decompresses `LZ2`-prefixed LZF stream via `decompress_crimson3_cd3()`. |
| FactoryTalk Optix `.optix` | `hmi_optix.py` | Full (YAML/SVG) | Reads `.optix` and companion `Nodes/**/*.yaml` / `.yml` / `.svg` P&ID files from directory or ZIP bundle. |

---

## 6. Drive Formats (`open_ab/parsers/`)

| Platform / Extension | Module | Decoding Status | Key Details |
| :--- | :--- | :--- | :--- |
| PowerFlex 525 `.iuux` | `drive_pf525.py` | Full | OPC ZIP-in-ZIP: `_Header.xml` (name, IP, firmware), `DatabaseData/*.iudx` (`DsiDeviceInfo`, `ParamX` defaults/scale/units/group), `DatabaseData/*L_0.dlf` (group and parameter names), `ModuleConfig/*.iucx` (actual override values). Inner ZIPs validated with `check_zip_limits()` and running `MAX_ZIP_TOTAL_BYTES` check. |
| PowerFlex 40P `.csf` | `drive_pf40p.py` | Full | XML or delimited text parameter files mapped into `DriveUnitInfo` and `DriveParamDiff`. |
