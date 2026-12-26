# `open-ab` (`v0.1.0`) — Clean-Room Architecture, Module Boundaries & Parity Plan

**Target Parity:** `open-awl` (`v0.11.3`), `open-zap` (`v0.11.0`), `open-smc2` (`v0.11.2`)
**Runtime:** Pure Python `>=3.11` stdlib only (`zero` third-party runtime dependencies)
**License & Clean-Room Rule:** MIT. Zero Rockwell / Allen-Bradley vendor files are ever committed; all demos, filenames, controller/drive/screen names, and test fixtures are 100% original synthetic Python-generated artifacts completely detached from any uploaded reference project.

## 1. Repository Structure

```
open-ab/
├── pyproject.toml                  # PEP 621, requires-python=">=3.11", 0 runtime deps, CLI entry point
├── LICENSE                         # MIT
├── README.md                       # Bilingual-ready overview + standardized ## Disclaimers & Notices
├── CHANGELOG.md                    # Strict SemVer 2.0.0
├── docs/
│   ├── design_guidelines.md        # Byte-for-byte sync (cmp -s) with open-awl / open-zap / open-smc2
│   └── format_matrix.md            # Clean-room format notes (Studio 5000, RSLogix 500, CCW, HMI, Drives)
├── open_ab/
│   ├── __init__.py                 # __version__ = "0.1.0"
│   ├── __main__.py                 # python3 -m open_ab
│   ├── cli.py                      # --version, inspect, export, lint, demos, serve
│   ├── ir/
│   │   ├── __init__.py
│   │   └── model.py                # Unified ProjectIR dataclasses (PLC, HMI, Motion, Safety, Drives)
│   ├── containers/                 # Reusable pure-stdlib binary/compression primitives
│   │   ├── ole2.py                 # Full OLE2 CFB (DIFAT/FAT/MiniFAT) for .RSS, .PBA, .apa, .gfx, .dnt
│   │   ├── faircom.py              # .ACD footer TOC (528 B stride) + FairCom 0xFAFA record walker
│   │   ├── lzf.py                  # 14-line pure-Python LZF decompressor (Crimson 3 .cd3)
│   │   ├── lzss_ftview.py          # 20-line chunked LZSS decompressor (PanelView Plus .apa)
│   │   └── sevenzip.py             # Pure-stdlib lzma 7z solid-block reader (CCW .UDFB.7z)
│   ├── parsers/                    # One isolated parser per Rockwell format family
│   │   ├── detector.py             # Magic-byte + extension dispatcher (incl. nested .zip/.ccwarc)
│   │   ├── logix_acd.py            # Studio 5000 .ACD v12–v37 (Comps, SbRegion, Nameless ST/FBD, GuardLogix)
│   │   ├── logix_l5x.py            # Studio 5000 .L5X (Controller, AOI, Routine, Rung TargetTypes)
│   │   ├── logix_l5k.py            # RSLogix 5000 .L5K plain-text (IE_VER := 2.2+)
│   │   ├── slc_rss.py              # RSLogix 500 .RSS (57/57 CIns opcodes, timebase-split timers)
│   │   ├── slc_text.py             # RSLogix 500 .SLC / .SY5 neutral-text + symbols
│   │   ├── ccw_micro800.py         # CCW .ccwarc / .zip / .UDFB.7z (.stf, .isaxml, .annex, Micro810–850)
│   │   ├── hmi_pvplus.py           # PanelView Plus .apa/.gfx (RECTs, EOF-66/90 dims, ls00000409 captions)
│   │   ├── hmi_optix.py            # FactoryTalk Optix .optix/.yaml + 4-hop .ACD/.L5X cross-link
│   │   ├── hmi_pb32.py             # PanelBuilder32 .PBA (OLE2) + .PVA runtime + PV800 .cha guard
│   │   ├── hmi_crimson3.py         # Red Lion Crimson 3.0 .cd3 (LZF + tag/display tree)
│   │   ├── drive_pf525.py          # PowerFlex 525 .iuux (OPC ZIP-in-ZIP .iudx/.iucx/.dlf)
│   │   └── drive_pf40p.py          # PowerFlex 40P .csf parameter files
│   ├── ladder/
│   │   ├── neutral_ladder.py       # Unified AST for .L5X, .ACD, .SLC/.RSS, and CCW QuickLD
│   │   ├── svg_ladder.py           # ISA-101.01 / IEC 61131-3:2013 RLL SVG renderer (0 overlaps)
│   │   ├── svg_fbd.py              # FBD sheet/block/wire SVG renderer (.L5K/.L5X/.ACD Nameless.Dat)
│   │   └── svg_hmi.py              # PanelView Plus / Optix P&ID SVG wireframe renderer
│   ├── analysis/
│   │   ├── xref.py                 # Cross-reference engine (Tag ↔ Rung/ST/FBD ↔ HMI ↔ Drive)
│   │   ├── lint.py                 # Clean-room static diagnostics (OA001–OA006)
│   │   └── hardware.py             # Section 3g Hardware, CIP Motion, Safety & VFD Diff Inventory
│   ├── exporters/
│   │   ├── html_dossier.py         # Self-contained ISA-101.01 HTML dossier (Light/Dark/ES/Classic/Compact)
│   │   ├── plcopen_xml.py          # IEC 61131-3 PLCopen XML export
│   │   ├── csv_export.py           # tags.csv, hardware.csv, drives_diff.csv, xref.csv
│   │   └── json_export.py          # Structured ProjectIR JSON export
│   └── demos/
│       └── generator.py            # Deterministic 100% synthetic generator for all 5 English demos
├── web/                            # GitHub Pages Pyodide shell (Section 2 v0.10.0 3-part toolbar)
│   ├── index.html
│   ├── app.js
│   └── styles.css
├── scripts/
│   ├── build_demos.py              # Regenerates web/demos/* from open_ab.demos.generator
│   └── visual_verify.py            # Headless Chromium 1368×768 gate (Light/Dark/ES/Classic/Compact)
└── tests/
    ├── test_containers.py          # OLE2, FairCom 0xFAFA, LZF, FTView LZSS, stdlib 7z
    ├── test_parsers.py             # Synthetic round-trip tests for all 12 parser modules
    ├── test_neutral_ladder.py      # 4-dialect branch nesting + 0-overlap SVG geometry assertions
    ├── test_analysis.py            # XRef, Lint OA001–OA006, Section 3g Hardware/Motion/VFD diff
    ├── test_cli.py                 # --version, inspect, export, lint, demos
    └── test_demos.py               # Verifies all 5 synthetic demos parse cleanly with 0 errors

```

## 2. Clean Module Boundaries & Data Flow

```
Input Archive (.ACD / .L5X / .L5K / .RSS / .SLC / .ccwarc / .UDFB.7z / .apa / .optix / .PBA / .cd3 / .iuux / .csf)
   │
   ▼
[containers/]  ── pure-stdlib binary unpack (OLE2, FairCom 0xFAFA, LZF, FTView LZSS, 7z LZMA)
   │
   ▼
[parsers/]     ── format-specific decoders emit normalized ProjectIR (never touch HTML/SVG)
   │
   ▼
[ir/model.py]  ── single source of truth: Controllers, Tasks (incl. SafetyTask), Programs, Routines,
                  Tags, AOIs/UDFBs, HardwareNodes, MotionAxes, DriveUnits, HmiScreens, Diagnostics
   │
   ├──▶ [ladder/]    ── neutral_ladder.py AST → ISA-101 SVG (RLL, FBD, HMI Wireframes)
   ├──▶ [analysis/]  ── Cross-Reference, Lint (OA001–OA006), Section 3g Hardware/Motion/VFD Diff
   └──▶ [exporters/] ── HTML Dossier, PLCopen XML, JSON, CSV (tags.csv, hardware.csv, export.zip)

```

### Key Architectural Guardrails (Lessons Learned from Phase A)

1. **Strict Parser/Renderer Separation:** Parsers emit pure `ProjectIR` dataclasses—zero SVG or HTML strings inside `parsers/`.

2. **Envelope & Encryption Resilience:**

   * `.ACD` `aa 96 aa 0a ... UiU` wrapped regions emit a structured `OA004` info/warning diagnostic and fall back gracefully to `Comps.Dat` + `TagInfo.XML` without crashing.

   * `.ACD v18.00` `SbRegion.Dat` scans `0xFAFA` records for `;`-terminated UTF-16LE neutral-text rungs even when `"Rung NT"` is absent.

   * `.L5X` treats `TargetName` as optional on `TargetType="Rung"` and `v16` `AddOnInstructionDefinition`.

   * PanelView Component / 800 `.cha` parses the 80-byte plaintext header + `Library.pvc` model metadata and stops cleanly at the encrypted payload (`H ≈ 7.99`).

3. **Unified Neutral-Text Ladder Engine:** One `neutral_ladder.py` AST handles all four ladder dialects (`.L5X`, `.ACD`, `.SLC`/`.RSS`, CCW QuickLD `.stf`/`.isaxml`), guaranteeing consistent ISA-101.01 SVG layout and `0` text/box overlaps.

## 3. CLI & ISA-101.01 Web Parity Plan

### CLI Parity (`open-ab` / `python3 -m open_ab`)

Matches `open-awl`, `open-zap`, and `open-smc2` flags and exit codes:

| Command | Behavior |
| ----- | ----- |
| `open-ab --version` | Prints `open-ab 0.1.0` (exact parity with `python3 -m open_ab --version`) |
| `open-ab inspect <file>` | Prints structured summary (family, version, tasks/routines, tags, hardware/motion/drives, HMI screens, lint counts) |
| `open-ab export <file> -o <out>` | Writes self-contained ISA-101.01 HTML dossier (`--format html|json|plcopen|csv|zip`) |
| `open-ab lint <file>` | Runs `OA001`–`OA006` static checks (unused tags, duplicate coils, wrapped/protected regions, non-default VFD safety/comm overrides, unresolved HMI tags) |
| `open-ab demos --out <dir>` | Generates all 5 synthetic English clean-room demo archives locally |
| `open-ab serve <file>` | Launches local stdlib `http.server` preview of the interactive dossier |

### Web UI Parity (`docs/design_guidelines.md` Locked Byte-for-Byte)

* **Outer GitHub Pages Shell (Section 2, `v0.10.0`):** 3-part toolbar — left `DEMOS` label + `<select id="demo-select" class="shell-select">`, centered `flex: 1` Drop Zone, right reset-on-change `<select id="export-select" class="shell-select shell-select-export">` (`Export...` / `Exportar...`).

* **Dossier Tabs & Sections:**

  * **Block Explorer (Section 2):** Grouped by Controller → Tasks (with **Safety** badge on `SafetyTask`) → Programs → Routines (`RLL` / `ST` / `FBD` / `SFC`), AOIs/UDFBs, HMI Screens, and Drives.

  * **Graphical Visualizers (Section 3 & 3d):** ISA-101.01 Ladder SVG, FBD Wire/Block SVG, and HMI Wireframe SVG with **Copy PNG** + `export.zip`.

  * **Text Code Visualizer (Section 3b):** Syntax-highlighted ST, `.L5K`, and Neutral-Text Ladder with clickable `@Tag` cross-ref jumps.

  * **Data Tables & Priority Badges (Section 3e):** Tags, Cross-Reference, and Lint Findings (`OA001`–`OA006`) with Priority 1/2/3/Neutral badges.

  * **Export & Migration Panel (Section 3f):** PLCopen XML, JSON IR, and CSV bundles.

  * **Hardware, Motion & Drive Inventory (Section 3g):** Logix chassis/Ethernet modules, Kinetix `AXIS_CIP_DRIVE` + `MOTION_GROUP`, GuardLogix `1791DS` Safety I/O, and PowerFlex 525/40P changed-from-default parameter diff table + `hardware.csv`.

* **Visual Verification Gate:** Mandatory headless Chromium check at `1368×768` across **Light**, **Dark**, **Spanish (`ES`)**, **Classic**, and **Compact** modes (`0` SVG overlaps/overflows).

## 4. Five Clean-Room Synthetic English Demos

All 5 demos are generated programmatically by `open_ab/demos/generator.py` using **100% original domain scenarios, filenames, tags, drive names, and screen names** completely detached from any uploaded reference files:

| \# | Demo Filename | Families Exercised | Key Features Demonstrated |
| ----- | ----- | ----- | ----- |
| **1** | `01_bottling_line_logix.L5X` | Studio 5000 ControlLogix + GuardLogix + Kinetix CIP Motion | Multi-task `1756-L83E` controller with `MainTask` (RLL + ST + FBD), `SafetyTask` (E-Stop & Light Curtain CAT4), custom `AOI_ValveInterlock`, and `AXIS_CIP_DRIVE` (`Axis_RotaryFiller` with `MSO`, `MAM`, `MAJ`) for Section 3g Motion |
| **2** | `02_water_treatment_optix.zip` | Studio 5000 `.L5X` + FactoryTalk Optix (`.optix`/`.yaml`) | Paired PLC controller + Optix HMI project with 4-hop `RAEtherNetIPTag` cross-linking and a synthetic 4-layer SVG P&ID screen (`Clarifier_Overview.svg`) |
| **3** | `03_kiln_furnace_slc500.zip` | RSLogix 500 `.SLC`/`.SY5` + Red Lion Crimson 3 (`.cd3`) | Classic SLC 5/05 `SOR/BST/NXB/BND/EOR` ladder with split-timebase timers (`TON`/`TOF`/`RTO`), `SCP`, and `SQO`, cross-linked to an LZF-compressed `.cd3` HMI (`N7:0`, `B3:0/0`, `C5:0`) |
| **4** | `04_grain_silo_micro850.ccwarc` | CCW Micro850 + PowerFlex 525 (`.iuux`) + PV800 (`Library.pvc`) | Complete 3-device CCW cell: QuickLD `.stf` + ST UDFB `.isaxml`, two OPC ZIP-in-ZIP PowerFlex 525 drives (`Auger_VFD.iuux`, `Elevator_VFD.iuux`) with non-default `.iucx` parameter diffs, and PV800 `2711R-T7T` metadata |
| **5** | `05_palletizer_hmi_cell.zip` | PanelView Plus (`.apa`/`.gfx`) + PowerFlex 40P (`.csf`) | Synthetic chunked-LZSS `.apa` containing 2 `.gfx` screens (`Overview.gfx`, `Faults.gfx`) with affine+RECT widgets and `ls00000409` UTF-16LE captions rendered to SVG, paired with a PowerFlex 40P `.csf` parameter file (`Infeed_VFD.csf`) |

## 5. Phased Release Plan (SemVer 2.0.0)

* **`v0.1.0` (Core Bootstrap + Studio 5000 & SLC):** `containers/`, `ir/`, `logix_l5x.py`, `logix_acd.py`, `logix_l5k.py`, `slc_rss.py`, `slc_text.py`, `neutral_ladder.py` + `svg_ladder.py`, `cli.py`, Demos 1 & 3, `ruff` 0 errors, `pytest` green.

* **`v0.2.0` (CCW, Motion, Safety & Drives):** `ccw_micro800.py` (`.ccwarc`/`.zip`/`.UDFB.7z`), `drive_pf525.py` (`.iuux` diff), `drive_pf40p.py` (`.csf`), `svg_fbd.py`, Section 3g Hardware/Motion/Safety/VFD Inventory + `hardware.csv`, Demo 4.

* **`v0.3.0` (All 5 HMI Families + GitHub Pages Parity):** `hmi_pvplus.py` (`.apa` LZSS + `ls00000409`), `hmi_optix.py` (4-hop + P&ID SVG), `hmi_pb32.py`, `hmi_crimson3.py` (LZF), `svg_hmi.py`, `xref.py`, `lint.py` (`OA001`–`OA006`), Demos 2 & 5, full `web/` Pyodide shell + headless Chromium visual gate across Light/Dark/ES/Classic/Compact.