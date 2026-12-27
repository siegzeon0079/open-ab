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

## 6. Verified Architecture & Binary-Format Findings (`v0.3.12` – `v0.4.5`)

### 6.1 Studio 5000 `.ACD` (`v12–v20` Cleartext vs. `v24–v37+` Wrapped)

* **Schema Detection & Software Version:**
  * Structural `Comps.Dat` voting detects legacy `v12–v20` vs. modern `v24–v37+` record layouts directly from binary structure rather than relying on naive footer `build_ver >= 24` heuristics.
  * Controller revision prefers `QuickInfo.XML` `<SWVersion String="..."/>` (and `<DeviceIdentity>` fallback) over the raw footer `build_ver`.
* **Cleartext Rung & FBD Extraction (`v12–v20` and unwrapped `v24+`):**
  * `SbRegion.Dat` decodes active `0xFAFA` `"Rung NT"` records (text length at `+0x39`, UTF-16LE neutral-text payload at odd offset `+0x3d`), ignoring `0xFDFD` free/deleted records.
  * `RegnLink.Dat` falls back to fixed-length 22-byte FairCom records (`reclen = 0x16` at header `+0x2c`, data starting at `0x906`), walking `(routine_id, curr_id, next_id)` linked lists with cycle guards to attach rungs in exact execution order while filtering deleted routines flagged with `0x806d`.
  * 4-pass `REGION NT` FBD graph reconstruction decodes compiled temp-wire aliases (`__l<hex>`), `EnableIn` / `start_block`...`end_block` blocks, standalone ORefs, and resolved IRefs/wires, while `_resolve_program_name` walks `parent_id` past collection containers (`RxRoutineCollection`, `RxProgramCollection`, `RxChartCollection`).
* **`v24+` `aa 96 aa 0a` Binary Envelope & Cleartext Recovery:**
  * Wrapped `SbRegion.Dat` payloads exhibit `~7.88 / 8.00` bits/byte Shannon entropy and are **never** decrypted or bypassed.
  * **Strict `OA004` Callout Gating:** `html_dossier.py` renders `.oa004-callout` (explaining the `aa 96 aa 0a` envelope and recommending `.L5X` export) **only** when `ir.format_id.lower() == "acd"` and an `OA004` diagnostic is present. Non-ACD projects always show a neutral EN/ES empty-routine notice.
  * Around `aa 96 aa 0a` payloads, `logix_acd.py` still recovers cleartext metadata:
    * `Comps.Dat` fixed headers (`+0x00..+0xe8`): Tasks (`0x0070`), Programs (`0x0068`, `mirror_class_id=0x0068` at `p[0xCA:0xCC]`), Routines (`0x0068/0x006D`), program tags (`0x0068/0x006B`), Hardware modules (`0x0069`), and SFC chart counts (`0x0318` steps, `0x0316` transitions, `0x0319` actions, including internal `$<hex>$` names walked up through `RxChartCollection`).
    * `XRefs.Dat`: fixed 46-byte FairCom records (`reclen = 0x2E` at header `+0x2c`, data at `0x906`) matching consecutive `(program_id, routine_id)` pairs to recover cleartext `source="XRefs.Dat"` cross-references (preserved by `build_xref()`).
    * `TagInfo.XML`: recurses through `<Program Name="...">` nodes so program-scoped tags retain their owning program scope instead of `"Controller"`.
    * `&<hex8>` I/O Module Prefix Resolution: `_resolve_obj_refs` resolves both `@<hex8>@` and `&<hex8>` prefixes (e.g., `&<id>:2:I.Ch0Data` → `Local:2:I.Ch0Data`) against `Comps.Dat`, keeping genuinely missing IDs intact.
    * `MapDevice` (`cls=0x0069`) CIP Identity Enrichment: extracts `<HHH` `(VendorID, ProductType, ProductCode)` at `+0xB6` (`v12–v21`) and `+0xEC` (`v24–v37` unwrapped) and maps standard ODVA CIP `ProductType` codes (`2`, `7`, `10`, `12`, `14`, `37`).

### 6.2 CCW Micro800 (`.ccwarc` / `.zip`) & PanelView 800 (`.cha`)

* **QuickLD (`#info= QLD`) `.stf` Parsing (`open_ab/parsers/ccw_micro800.py`):**
  * Real CCW QuickLD exports place `#info= QLD` at the top and `#end_info` at EOF wrapping the entire `SOR ... EOR` body; the parser strips directive lines only (never the span between `#info=` and `#end_info`).
  * Normalizes CRLF/CR line endings, splits cleanly into one `RungInfo` per `SOR [c,r] (...) (...) ... EOR [c,r]` block (tolerating extra whitespace), and captures the immediately preceding non-empty `(* ... *)` comment as `RungInfo.comment`.
  * Normalizes `[col,row]`-annotated instructions (`OP [c,r] (*Arg*) (**)` → `OP(Arg)`), supports `OTS`/`OTR` Set/Reset coils and `XIP`/`XIN` edge contacts, and flattens right-nested binary `BST ... NXB BST ... BND BND` branch trees in `neutral_ladder.py`.
  * Maps QuickLD FB blocks (`_QLD_FB_RE` handles nested `(*...*)` inside pin lists):
    * `1 gain` → `MOV(i1,o1)`.
    * Symbolic operators: `=`/`<>`/`<`/`<=`/`>`/`>=` → `EQU`/`NEQ`/`LES`/`LEQ`/`GRT`/`GEQ` (`i1, i2`); `+`/`-`/`*`/`/` → `ADD`/`SUB`/`MUL`/`DIV` (`i1, i2, o1`).
    * Inline rail FBs (`R_TRIG`, `F_TRIG`, `TON`, `TOF`, `CTU`, `CTD`) drop self-bound rail pins (`CLK`/`Q`/`IN`/`CU`/`CD`); general UDFBs keep only connected non-empty pins and skip `EN:EN`/`ENO:ENO` boilerplate.
* **PanelView 800 `.cha` Isolation:**
  * `.cha` archives expose an 80-byte cleartext `cHMIP` header (plus `Library.pvc` model metadata) followed by an encrypted payload starting at `0x50` (`7.997 / 8.000` bits/byte Shannon entropy). They emit an `OA004` metadata-only HMI screen diagnostic isolated strictly from PLC routine rendering.

### 6.3 4/4 IEC 61131-3 Visualizers & Multi-View Switching

* **`svg_ladder.py`:** Standard Logix `_BOX_PARAM_LABELS` (`PRE`/`ACC`, `Source`/`Dest`, `Source A`/`Source B`/`Dest`, `Low`/`Test`/`High`, `Source`/`Dest`/`Length`), `(S)`/`(R)` coil modifiers for `OTS`/`OTR`, and `|P|`/`|N|` contact modifiers for `XIP`/`XIN`.
* **`svg_fbd.py`:** 3-color DFS cycle-breaking column assignment, 6-sweep Sugiyama barycenter row ordering with single-side `IRef`/`ORef` Y-alignment, shared-trunk fan-out with ISA-101 junction dots, and 5-segment orthogonal corridor routing with dynamic gutters and bottom buses (zero wire-through-box crossings).
* **`svg_sfc.py` (added in `v0.4.0`):** ISA-101.01 / IEC 61131-3 GRAFCET SVG renderer with theme-aware `--svg-*` variables, `44px` header + `#2563EB` `SFC` pill, double-bordered initial steps, qualifier + operand/ST-body action blocks, `36×4px` transition bars + conditions, Simultaneous (double bar) & Selection (single bar) branches, stop nodes, and left-rail feedback loops. Backed by `.L5X` `<SFCContent>` parsing/export, `.L5K` `SFC_ROUTINE` parsing, `SfcChartInfo` dataclasses, and `xref.py` `source="SFC"` cross-references.
* **Multi-View Converters & Two-Level Segmented Switcher (`lang_convert.py`, `html_dossier.py`):**
  * Pure-stdlib converters: `rung_to_st`, `rung_to_fbd_routine` (wiring `OTS`/`OTR`/`OTL`/`OTU` through `IN`/`Q` → `OREF`, `MOV`/`FB` pins directly, `XIP`/`XIN` → `R_TRIG`/`F_TRIG`, and unconditional parallel `MOV` rungs with zero orphan blocks), `fbd_routine_to_st`, and `sfc_routine_to_st`.
  * Two-level segmented controls synced across **Classic** (`#bulk-view-toggle`) and **Compact** (`#compact-bulk-view-toggle`): global `[ Default | All LAD | All FBD | All ST ]` bar + per-card `[ LAD | FBD | ST ]` / `[ FBD | ST ]` / `[ SFC | ST ]` pills next to `Copy PNG` (auto-hidden in `ST` view, full EN/ES `data-i18n` localization including `sfcCardTitle` and SFC element badges).

### 6.4 Exporters, Web Shell & Verification Pipeline

* **Pure-Stdlib `.L5X` Exporter (`open_ab/exporters/l5x_export.py`):** Exports XML-1.0-sanitized `<RSLogix5000Content>` (`RLL`, `ST`, `FBD`, and `SFC` routines, `<Modules>` with CIP Identity, controller/program-scoped `<Tags>`, and `<Tasks>`), wired into CLI (`--format l5x`), bundle zip (`project.L5X`), and web `#export-select`.
* **`.L5X` BOM Hardening (`logix_l5x.py`):** Strips leading UTF-8 BOM (`\ufeff`) and whitespace on both `bytes` and `str` inputs before `ET.fromstring()`.
* **Cache-Busting & Pyodide `lzma`:** `scripts/build_demos.py` stamps deterministic SHA-256 `?v=<hash[:8]>` query strings onto `styles.css` and `app.js` in `web/index.html` and content hashes in `web/demos/manifest.json`. `web/app.js` lazily loads Pyodide's `lzma` package inside `try/catch`, and `open_ab/containers/sevenzip.py` guards `import lzma` so non-`.7z` formats parse cleanly even without `lzma`.
* **Dual Headless-Chromium Verification Gates:**
  * `scripts/visual_verify.py`: 25 checks across all 5 synthetic demos × (`Light`, `Dark`, `ES`, `Classic`, `Compact`).
  * `scripts/smoke_test.py`: 12 checks covering CLI `--version`, multi-family CLI exports (`L5X`, `ACD v15`, `.ccwarc`, `.csf`), web cache-busting tags, live Pyodide `.ACD v15` + `.L5X` drops, segmented toggle switching, `#export-select` `.L5X` reset, and 0 console/page errors (plus optional `--live` GitHub Pages HTTP 200 verification).

### 6.5 Format Depth, FBD Layout & ACD Attribution (`v0.4.6`–`v0.5.0`)

* **FactoryTalk Optix (`hmi_optix.py`):** Nested ZIP root-wrapper normalization, `MainWindow`/`Window`/`Dialog`/`ScreenType`/`TabPanel` + `LeftMargin`/`TopMargin` widget extraction (`Nodes/UI/**/*.yaml`), `Model`/`Retentivity`/`Alarms`/`CommDrivers` tag extraction, `Translations` locales, and `ProjectFiles/NetSolution/*.cs` C# NetLogic routines surfaced in the Logic tab.
* **PanelView Plus (`hmi_pvplus.py`, `detector.py`, `html_dossier.py`):** `ls00000409` string-table caption mapping, `.mer`/`.ggfx` routing, and bilingual `Widgets & Tag Bindings` / `Widgets y Enlaces de Tags` tables beneath HMI screen SVGs.
* **CCW Micro800 (`ccw_micro800.py`):** `<PouBody>` XML body extraction and non-POU metadata filtering across `.ccwarc`, `.UDFB.7z`, and `.zip` archives.
* **FBD Layout & Language Conversion (`svg_fbd.py`, `lang_convert.py`):** Target-pin-aware upstream row ordering with top corridor routing (`oy0 - 7.0`), and mixed output-branch `SeriesNode` condition lowering (`AND` in `RLL → FBD`, nested `IF ... THEN ... END_IF;` in `RLL → ST`).
* **Studio 5000 `.ACD` FBD Reconstruction & Attribution (`logix_acd.py`):**
  * Unlocked Studio 5000 v33–v36 `.ACD` projects store cleartext UTF-16LE `Rung NT` and `REGION NT` in `SbRegion.Dat` (`aa96=False`), with native `?` placeholders for runtime timer/counter `.PRE`/`.ACC` args; `aa 96 aa 0a` high-entropy wrapping triggers `OA004`.
  * Pass (0) 6-record FBD conditional-branch reconstruction (`LEQ`/`GRT`/comparison blocks), `RECON(...)`/`JMP`/`LBL NOP()` scaffolding suppression, and per-pin literal `IREF` nodes for zero-crossing constant wiring.
  * 3-hop `Nameless.Dat` parent-chain resolution (`parent_id` @ `rec[14:18]`, `obj_id` @ `rec[18:22]`) mapping `RegnLink.Dat` `sheet_id` chains to their owning `Comps.Dat` routine `obj_id` (splitting multi-FBD-routine projects under their real names and programs, keeping `MainProgram.FBD_Routine` as fallback).
  * PanelView 800 `.cha` (`cHMIP` header + encrypted payload at `0x50`) documented as `OA004` metadata-only HMI screen.

### 6.6 Hardening, Modularization & Real-Archive Polish (`v0.5.1`–`v0.6.3`)

* **Bounded Decompression Caps (`open_ab/containers/limits.py`):** Enforces `128 MiB` per stream/ZIP member (`MAX_DECOMPRESSED_BYTES`), `256 MiB` total ZIP (`MAX_ZIP_TOTAL_BYTES`), and `10,000` ZIP members (`MAX_ZIP_MEMBERS`) across container and archive parsers.
* **Pyodide Frontend Resilience (`web/app.js`):** Resets `pyodideReady = null` on load failure for clean retry, computes JSON/L5X/PLCopen/ZIP exports lazily on demand, unlinks `/input/` temp files in `finally`, and maintains EN/ES error parity.
* **Behavior-Preserving Modularization (`v0.6.0`):** Split `html_dossier.py` into `html_dossier_assets.py` + `html_dossier_sections.py` + `html_dossier.py` and `svg_fbd.py` into `svg_fbd_graph.py` + `svg_fbd.py` with byte-for-byte identical output across all 5 demos.
* **SFC/ST & v33 `.ACD` Polish (`v0.5.1`):** Resolved Studio 5000 `<Branch>` `<Leg ID>` endpoints in SFC `DirectedLink` graphs, normalized IEC 61131-3 action qualifiers (`N`/`S`/`R`/`P1`/`P0`/`L`/`D`/`SD`/`DS`/`SL`), raised action body preview to 6 lines (`+{remaining} more`), stripped `\r\n` from `<STContent><Line>` CDATA, cleaned trailing `;` in `sfc_routine_to_st()`, and guarded v33 `.ACD` compiled `IRD()` `REGION NT` records as `ST`.
* **Studio 5000 View Designer `.vpd` (`open_ab/parsers/hmi_vpd.py`, `v0.6.1`):** Clean-room detector and metadata parser reading cleartext `META-INF/MANIFEST.MF` (`Release-Version`, `Encryption`, `Schema-Version`, entry inventory), optional `META-INF/DIGEST.DF`, and asset inventory (`Documents/*.pdf`, `Images/res/*.vg`), emitting an `OA004` WARNING when AES-GCM encryption is present (no vendor decryption keys).
* **PanelView Plus Embedded Tag Extraction & Resilience (`open_ab/parsers/hmi_pvplus.py`, `v0.6.1` & `v0.6.3`):** Scans widget and `ls00000409` captions for `{[Shortcut]Tag}`, `{::[Shortcut]Program:Prog.Tag}`, `/*S:0 ...*/`, and `/*N:...*/` bindings into `widget.tag_refs`, `screen.tag_refs`, and `ProjectIR.xref`, and skips unreadable/non-OLE2 `.gfx` streams inside `.apa`/`.mer` archives instead of aborting the whole parse.
* **Scope-Aware `OA001` (`open_ab/analysis/lint.py`, `v0.6.1`):** Keys destructive `OTE` writes by controller, program, or `AOI:` scope so identically named local tags in sibling Programs/AOIs no longer trigger false positives while genuine duplicates remain flagged.
* **`.L5K` Multi-Line Parsing (`open_ab/parsers/logix_l5k.py`, `v0.6.2`):** Buffers multi-line `RC:` comments with L5K escape decoding (`$N`, `$Q`, `$'`, `$$`, etc.), buffers multi-line `N:` neutral-text rungs into a single `RungInfo`, and buffers multi-line `CONTROLLER (...)` headers to extract `ProcessorType`, `Major`, `Minor`, and `Description`.
* **Strict OLE2 → `"rss"` Detection & `.acd_v*` (`open_ab/parsers/detector.py`, `v0.6.3`):** `_sniff_ole2_format()` returns `"rss"` only when OLE2 streams match RSLogix 500 signatures (`PROGRAM FILES`, `DATA FILES`, `CONTROLLER`, `LAD `) or the extension is `.rss`, rejecting non-Rockwell Office/OLE2 files (`.xls`, `.doc`, `.ats`, `.ces`) as `"unknown"`. Recognizes version-suffixed `.acd_v*` FairCom `.ACD` archives as `"acd"`.
