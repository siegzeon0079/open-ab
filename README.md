English | [Español](README.es.md)

# open-ab

> **Early Development (0.x):** This project is in early development; supported formats, features, and APIs may change between releases.

[![CI](https://github.com/siegzeon0079/open-ab/actions/workflows/ci.yml/badge.svg)](https://github.com/siegzeon0079/open-ab/actions/workflows/ci.yml)
[![Pages](https://github.com/siegzeon0079/open-ab/actions/workflows/pages.yml/badge.svg)](https://github.com/siegzeon0079/open-ab/actions/workflows/pages.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python >=3.11](https://img.shields.io/badge/Python-%3E%3D3.11-blue.svg)](pyproject.toml)
[![Dependencies: Zero](https://img.shields.io/badge/Dependencies-Zero%20(stdlib)-2563EB.svg)](pyproject.toml)
[![Live Web App](https://img.shields.io/badge/Live%20Web%20App-Pyodide%20WASM-2563EB.svg)](https://siegzeon0079.github.io/open-ab/)

Zero-dependency, clean-room Python 3.11+ offline inspector for Allen-Bradley / Rockwell Automation PLC, HMI, Motion, Safety, and Drive archives — with IEC 61131-3 / ISA-101.01 SVG ladder, FBD, and HMI/P&ID rendering, PLCopen TC6 XML v2.01 export, static PLC linting (`OA001`–`OA006`), tag cross-referencing, and a 100% client-side Pyodide WebAssembly inspector.

> **Live Browser Demo (Zero Uploads):** Try **`open-ab`** instantly at **[https://siegzeon0079.github.io/open-ab/](https://siegzeon0079.github.io/open-ab/)** via the unified `v0.10.0` 3-part web shell toolbar (`DEMOS` select, centered Drop Zone, reset-on-change `Export...` select) with **5 detached clean-room synthetic demos**. All archive parsing runs 100% client-side in your browser via WebAssembly (Pyodide) — your files **never leave your device**.

![open-ab ISA-101.01 Web UI showing ControlLogix BottlingLine_PLC ladder logic in light mode](docs/assets/isa101_web_ui.png)

| FactoryTalk Optix P&ID (Light) | Hardware, Safety & CIP Motion (Dark) |
| --- | --- |
| ![FactoryTalk Optix Clarifier Overview P&ID rendered by open-ab](docs/assets/isa101_optix_pid.png) | ![open-ab dark-mode Hardware & Motion inventory for ControlLogix, GuardLogix, and Kinetix CIP Drive](docs/assets/isa101_hardware_dark.png) |

---

## Supported Formats

| Family | Extensions | Coverage |
| --- | --- | --- |
| **Studio 5000 / RSLogix 5000** | `.ACD`, `.ACD_V*`, `.L5X`, `.L5K` | `v12`–`v37` `Comps.Dat`, `SbRegion.Dat`, `Nameless.Dat` (RLL, ST, FBD), version-suffixed `.acd_v*` FairCom archives, AOIs, UDTs, `IE_VER := 2.2+`, wrapped-region guard (`OA004`) |
| **GuardLogix Safety** | `.ACD`, `.L5X`, `.L5K` | `SafetyTask` / `SafetyProgram` inventory, safety I/O modules, safety signature & routine isolation |
| **Kinetix CIP Motion** | `.ACD`, `.L5X`, `.L5K` | `MotionGroup` / `AXIS_CIP_DRIVE` attributes, motion hardware tree, axis cross-references |
| **RSLogix 500 (SLC 500 / MicroLogix)** | `.RSS`, `.SLC`, `.SY5` | OLE2 CFB `CIns` 57-opcode decoder (with timebase-split timers), neutral-text `.SLC`, `.SY5` symbol tables |
| **CCW Micro800** | `.ccwarc`, `.zip`, `.UDFB.7z` | `Project.ccwsln`, QuickLD `.stf`, ST UDFBs, `LogicalValues.csv`, pure-stdlib 7z (`Copy`/`LZMA1`/`LZMA2`), embedded drives & PV800 |
| **PowerFlex Drives** | `.iuux`, `.csf` | PowerFlex 525 OPC ZIP-in-ZIP `.iuux` parameter diff & `.dlf` English names/groups; PowerFlex 40P `.csf` overrides |
| **PanelView Plus** | `.apa`, `.mer`, `.gfx`, `.ggfx` | Chunked FTView LZSS unpacking, `Settings`/`Contents` screen dimensions, affine/RECT widgets, `ls00000409` UTF-16LE captions |
| **FactoryTalk Optix** | `.optix`, `.yaml` | 4-hop `RAEtherNetIPTag` -> `Station` -> `CommDriver` -> PLC tag cross-linking + 4-layer ISA-101 SVG P&ID |
| **PanelBuilder32** | `.PBA`, `.PVA` | OLE2 `SUMMARY`, `TAGS_AND_DEVICES`, `MSGTXT`, `SCREENVIEWS`, `OBJECTS`; `.PVA` `HWCFG` + CP850 runtime strings/alarms |
| **Studio 5000 View Designer** | `.vpd` | Cleartext `META-INF/MANIFEST.MF` version, encryption status, and embedded asset inventory (`Documents/*.pdf`, `Images/res/*.vg`) with `OA004` — no AES-GCM decryption keys |
| **PanelView 800** | `.cha`, `Library.pvc` | 80-byte plaintext header guard (`OA004`), PV800 terminal metadata inside `.ccwarc` |
| **Red Lion Crimson 3.0** | `.cd3` | Pure-Python LZF decompression, display pages, widgets, screen geometry, and PLC tag links |

### Protected & Encrypted Archives

- **No decryption or bypass:** Fully encrypted, password-protected, or source-protected archives—including Studio 5000 v24+ `.ACD` files whose binary logic payloads use Rockwell's `aa 96 aa 0a` protected envelope, and encrypted PanelView 800 `.cha` files—are **not** decrypted or bypassed.
- **Cleartext metadata fallback (`OA004`):** On those archives, `open-ab` extracts only cleartext metadata—controller info, tags and program scopes, task/program/routine/hardware skeletons, SFC chart counts, and `XRefs.Dat` cross-references—and emits an `OA004` notice.
- **Full logic inspection:** To inspect full ladder, FBD, ST, or SFC routine logic on protected or wrapped Studio 5000 projects, export the project as `.L5X` from Studio 5000.

---

## Web Shell & Interactive ISA-101.01 Dossier

- **Unified `v0.10.0` 3-Part Toolbar:**
  - **`DEMOS` dropdown:** Instant switching across all 5 detached clean-room synthetic demos.
  - **Centered Drop Zone:** Drag-and-drop any supported local archive into Pyodide WASM for zero-upload offline inspection.
  - **Reset-on-change `Export...` dropdown:** One-click download of standalone `dossier.html`, `project.json`, `plcopen.xml`, or full `export.zip` bundles (with SVGs and CSVs).
- **ISA-101.01 Display Modes:** Toggleable **Light / Dark** palettes, bilingual **`EN | ES`** UI, and **`Classic | Compact`** layouts (`220px` compact left-rail sidebar + KPI grid), synchronized via `postMessage` between the outer shell and dossier iframe.
- **Built-in Clean-Room Synthetic Demos (`web/demos/`):**
  1. `01_bottling_line_logix.L5X` — **Bottling Line** (ControlLogix `1756-L83E` + GuardLogix Safety + Kinetix CIP Motion + RLL/ST/FBD/AOI)
  2. `02_water_treatment_optix.zip` — **Water Treatment** (CompactLogix + FactoryTalk Optix 4-layer P&ID HMI)
  3. `03_kiln_furnace_slc500.zip` — **Kiln Furnace** (RSLogix 500 SLC 500 `.SLC`/`.SY5` + Red Lion Crimson 3 `.cd3` HMI)
  4. `04_grain_silo_micro850.ccwarc` — **Grain Silo** (CCW Micro850 QuickLD/ST + PowerFlex 525 `.iuux` VFDs + PanelView 800)
  5. `05_palletizer_hmi_cell.zip` — **Palletizer Cell** (PanelView Plus `.apa` + PowerFlex 40P `.csf` + ControlLogix)

---

## Installation

Requires **Python 3.11+** (standard library only — zero external runtime dependencies).

```bash
pip install -e ".[dev]"
```

## CLI Usage

```bash
# Print version (open-ab 0.7.3)
open-ab --version
python3 -m open_ab --version

# Generate all 5 clean-room synthetic demos (01 through 05)
python3 -m open_ab demos --out /tmp/open_ab_demos

# Inspect an archive or demo
python3 -m open_ab inspect /tmp/open_ab_demos/01_bottling_line_logix.L5X
python3 -m open_ab inspect /tmp/open_ab_demos/02_water_treatment_optix.zip
python3 -m open_ab inspect /tmp/open_ab_demos/05_palletizer_hmi_cell.zip

# Export standalone ISA-101.01 HTML dossier, JSON IR, CSV bundle, PLCopen TC6 XML, or export.zip
python3 -m open_ab export /tmp/open_ab_demos/01_bottling_line_logix.L5X -o out/dossier.html --format html
python3 -m open_ab export /tmp/open_ab_demos/01_bottling_line_logix.L5X -o out/project.json --format json
python3 -m open_ab export /tmp/open_ab_demos/01_bottling_line_logix.L5X -o out/csv --format csv
python3 -m open_ab export /tmp/open_ab_demos/01_bottling_line_logix.L5X -o out/plcopen.xml --format plcopen
python3 -m open_ab export /tmp/open_ab_demos/01_bottling_line_logix.L5X -o out/export.zip --format zip

# Run static lint checks (OA001-OA006) in text or JSON format
python3 -m open_ab lint /tmp/open_ab_demos/01_bottling_line_logix.L5X
python3 -m open_ab lint /tmp/open_ab_demos/01_bottling_line_logix.L5X --format json --fail-on-error

# Build deterministic web/demos/ bundle and serve the local web shell
python3 scripts/build_demos.py
python3 -m http.server -d web 8765
```

---

## Static PLC Linter (`OA001`–`OA006`)

| Rule | Severity | Description |
| --- | --- | --- |
| `OA001` | `ERROR` | Duplicate destructive coil write (`OTE`) to the same tag/address. |
| `OA002` | `WARNING` | Latch/unlatch imbalance (`OTL` without matching `OTU`, or vice versa). |
| `OA003` | `WARNING` | Unused tag defined in controller/program scope with no references. |
| `OA004` | `INFO` | Wrapped/protected `.ACD` region or `.cha` binary payload detected; graceful fallback used. |
| `OA005` | `WARNING` | Non-default drive safety or communication parameter override detected. |
| `OA006` | `WARNING` | Unresolved HMI tag reference not found in controller tag table. |

---

## Sibling Ecosystem

| Repository | Target Platform | Formats |
| :--- | :--- | :--- |
| **[open-smc2](https://github.com/siegzeon0079/open-smc2)** | Omron Sysmac Studio | `.smc2` |
| **[open-awl](https://github.com/siegzeon0079/open-awl)** | Siemens STEP 7 (Classic) | `.s7p`, `.zip` |
| **[open-zap](https://github.com/siegzeon0079/open-zap)** | Siemens TIA Portal | `.zap*`, `.ap*` |
| **[open-ab](https://github.com/siegzeon0079/open-ab)** | **Rockwell / Allen-Bradley (Studio 5000, RSLogix 500, CCW, PanelView, PowerFlex)** | **`.ACD`, `.L5X`, `.L5K`, `.RSS`, `.ccwarc`, `.apa`, `.csf`, `.iuux`** |
| **[open-loguito](https://github.com/siegzeon0079/open-loguito)** | Siemens LOGO!Soft Comfort | `.lsc`, `.lld`, `.lma`, `.lnp`, `.mnp`, `.zip` |

---

## Development & Tests

```bash
ruff check .
pytest -q
```

- Parallel local sample corpus testing: `python scripts/test_samples.py` (with `-j`/`--workers`; `Samples/` is local-only and gitignored).

- **Current release:** `v0.7.3` (strict SemVer 2.0.0, pure Python 3.11+ stdlib). See [CHANGELOG.md](CHANGELOG.md).
- [docs/architecture.md](docs/architecture.md) — pipeline architecture, binary formats, and FBD/SFC reconstruction.
- [docs/AB_FORMAT.md](docs/AB_FORMAT.md) — clean-room container, magic-byte sniffing, `limits.py`, and PLC/HMI/Drive format reference.
- [docs/AB_PROGRAMMING_GUIDE.md](docs/AB_PROGRAMMING_GUIDE.md) — instruction/language mapping, HMI tag bindings, `OA001`–`OA006` lint rules, and `xref` extraction.

---

## Disclaimers & Notices

### Trademark & Non-Affiliation Disclaimer

`open-ab` is an independent, clean-room open-source project and is **not affiliated with, endorsed by, or sponsored by Rockwell Automation, Inc., Red Lion Controls, Inc., or PLCopen**.

Allen-Bradley, Rockwell Automation, Studio 5000, RSLogix, RSLogix 500, ControlLogix, GuardLogix, CompactLogix, Micro800, MicroLogix, SLC 500, PowerFlex, Kinetix, PanelView, PanelBuilder32, FactoryTalk, FactoryTalk View, FactoryTalk Optix, and Connected Components Workbench are trademarks of Rockwell Automation, Inc. Red Lion and Crimson are trademarks of Red Lion Controls, Inc. PLCopen is a trademark of PLCopen.

### Engineering & Industrial Safety Disclaimer

`open-ab` is a read-only offline inspection, documentation, linting, and migration-assistance tool provided **"as is"** under the [MIT License](LICENSE). It is **not safety-rated**; all PLC logic, safety tasks, motion parameters, drive configurations, and tag mappings must be verified in official vendor engineering software before commissioning on live industrial machinery.

### Clean-Room & Privacy Notice

`open-ab` is MIT clean-room software with zero telemetry, zero external Python runtime dependencies, and no vendor binaries or proprietary archives committed. When using the GitHub Pages web app, all archive parsing runs 100% client-side in your browser via WebAssembly (Pyodide). All demos and test fixtures are 100% original synthetic artifacts generated programmatically in Python.

### AI-Assisted Development

`open-ab` was designed, implemented, tested, and documented with the assistance of AI-assisted software engineering tools under human direction, review, and verification.

## License

MIT — see [LICENSE](LICENSE).
