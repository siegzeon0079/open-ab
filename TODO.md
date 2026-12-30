# `open-ab` Roadmap & TODO

> Clean-room, zero-dependency Python 3.11+ offline inspector for Allen-Bradley / Rockwell Automation PLC, HMI, Motion, Safety, and Drive archives.

---

## Completed Milestones

- **v0.3.x – v0.4.x — Core Parsers, Renderers & Multi-View Web Shell:**
  - Clean-room parsers for Studio 5000 / RSLogix 5000 (`.L5X`, `.L5K`, `.ACD`), RSLogix 500 (`.RSS`, `.SLC`, `.SY5`), CCW Micro800 (`.ccwarc`, `.udfb.7z`, QuickLD), PowerFlex Drives (`.iuux`, `.csf`), PanelView Plus (`.apa`, `.mer`, `.gfx`, `.ggfx`), FactoryTalk Optix (`.optix`), PanelBuilder32 (`.PBA`, `.PVA`), and Red Lion Crimson 3.0 (`.cd3`).
  - IEC 61131-3 / ISA-101.01 SVG rendering for Ladder (`RLL`), Function Block Diagram (`FBD` with Sugiyama barycenter ordering), Sequential Function Chart (`SFC` / GRAFCET), and Optix 4-layer P&ID.
  - Clean-room PLCopen TC6 XML v2.01 / L5X export, tag cross-referencing (`xref`), static PLC linting (`OA001`–`OA006`), bilingual `EN | ES` UI, and `smoke_test.py` for CLI, Pyodide drop-zone, and live Pages.
- **v0.5.0 – v0.5.2 — FBD/SFC Hardening & Docs Parity:**
  - Per-pin literal IREFs for zero-crossing FBD, SFC branch legs/qualifiers, IRD guard, decompression caps, Pyodide resilience, `README.es.md`, `SECURITY.md`, and `CONTRIBUTING.md`.
- **v0.6.0 – v0.6.4 — Modularization, `.vpd` Metadata, Bounds & `.acd_v*`:**
  - Modularized `html_dossier.py` and `svg_fbd.py`.
  - Added `.vpd` manifest/asset metadata with `OA004`, PVPlus `ls00000409` caption tag extraction, scoped `OA001` coil checks, multi-line `.L5K` `RC` comments, `.acd_v*` support, tightened OLE2-to-`.rss` detection, and aligned nested ZIP depth (`MAX_ZIP_DEPTH = 3`) and zlib bounds (`limits.py`).
- **AB7.1 – AB7.3 — Documentation Parity:**
  - Added [docs/AB_FORMAT.md](docs/AB_FORMAT.md) and [docs/AB_PROGRAMMING_GUIDE.md](docs/AB_PROGRAMMING_GUIDE.md), linked them in `README.md` / `README.es.md`, and added this `TODO.md`.
- **AB8.1 — Generalized `.rss` `OBJECTDATA` Stream Discovery:**
  - Added exact-match priority followed by case-insensitive nested `PROGRAM FILES` / `OBJECTDATA` fallback discovery in `open_ab/parsers/slc_rss.py`, recorded deduplicated normalized stream names in `metadata["objectdata_streams"]`, preserved `OA004` fallback on empty/non-program OLE2 `.rss` archives, and added synthetic fixture tests.
- **AB8.1 (Security Hardening) — Archive, XML & CSV Guards:**
  - Added `validate_zip_member_path()` and `parse_xml_safe()` in `open_ab/containers/limits.py`, wired `parse_xml_safe()` into `open_ab/parsers/logix_l5x.py`, added `sanitize_csv_cell()` across all CSV exporters in `open_ab/exporters/csv_export.py`, verified two-job `.github/workflows/pages.yml` and `rel="noopener noreferrer"` in `web/index.html`, and added `tests/test_security_hardening.py`.
- **AB8.2 — Studio 5000 `.L5K` vs `.L5X` Parity:**
  - Added `MOTION_GROUP` (`metadata["motion_groups"]`) and `AXIS_*` motion axis extraction (`motion_axes[]`, motion instruction scan across program/AOI routines), `CONTROLLER` / `MODULE` / `TASK` (`SAFETY_TASK`, `Type := SAFETY`) / `TAG` safety metadata (`metadata["safety"]`, `_infer_family` for `GuardLogix`/`CompactLogix`/`ControlLogix`), `ADD_ON_INSTRUCTION_DEFINITION` (`aois[]` with `PARAMETERS`, `LOCAL_TAGS`, routines), and `DATATYPE` UDT extraction (`metadata["datatypes"]`) in `open_ab/parsers/logix_l5k.py`, with synthetic parity tests.
- **AB8.4 — PanelBuilder32 `.PVA` `HWCFG` + CP850 String-Pool Decoding:**
  - Upgraded `parse_pb32_pva()` in `open_ab/parsers/hmi_pb32.py` to capture the full null/newline-terminated ASCII `HWCFG` header record, deterministically decode contiguous `type=0x01` CP850 interned string-pool runs (`record_len == str_len + 6`, bounded by `limits.py`), classify alarm/fault entries as `AlarmText` widgets and UI/I/O captions as `Text` widgets (with `string_pool_count` in metadata), preserve `ALM:`/`MSG:`/`TXT:` fallback, and emit `OA004` `INFO` noting that screen/widget geometry requires `.PBA`. Documented in `docs/AB_FORMAT.md` and covered with synthetic binary fixtures.

---

## Open / Future Items

### Format & Parser Coverage (Clean-Room)
- **PanelBuilder32 `.pva` runtime binary:** `HWCFG` header and `type=0x01` CP850 interned string-pool decoding implemented in `AB8.4` (`OA004` `INFO` notes geometry requires `.PBA`); continue leaving opaque runtime tails undecoded.
- **RSLogix 500 `.rss` edge cases:** Generalized `OBJECTDATA` stream discovery implemented in `AB8.1`; continue expanding coverage if additional `CIns` binary layouts are discovered with clean-room fixtures.
- **Studio 5000 `.L5K` / `.L5X` parity:** Motion axis, safety metadata, AOI, and UDT parity added in `AB8.2`; continue expanding instruction coverage as new clean-room fixtures are added.

### Protected & Metadata-Only Formats (By Design)
- **Studio 5000 v24+ `.ACD` (`aa 96 aa 0a` wrapped regions):** Remains metadata-only + `OA004` fallback; full logic inspection requires `.L5X` export.
- **Studio 5000 View Designer `.vpd`:** Remains metadata-only (`META-INF/MANIFEST.MF` + asset inventory) + `OA004`; `ViewProject.h2.db` and encrypted assets are not decrypted.
- **PanelView 800 `.cha`:** Remains 80-byte plaintext header-only + `OA004`; encrypted payload is not decoded.

### Analysis, Export & Web Shell
- **Static Linter (`OA001`–`OA006`):** Refine edge-case tag/alias resolution across mixed PLC + HMI + Drive bundles.
- **Web Shell & Pyodide:** Keep `web/demos/` and `scripts/build_demos.py` deterministic and aligned with CLI `inspect` / `export` / `lint` output.
