# Changelog

All notable changes to `open-ab` are documented in this file.
This project adheres to [Semantic Versioning 2.0.0](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.7.4] - 2026-12-30

### Added
- Added Python 3.13 to the CI test matrix.

### Fixed
- Hardened XML DTD/entity rejection against UTF-16/32 encodings and added a cumulative archive budget for PowerFlex 525 archives.
- Updated web uploads to accept `.ggfx`, guard against stale concurrent loads, and permit reselecting the same file.

## [0.7.3] - 2026-12-30

### Security
- **Security Hardening (`AB8.1`):**
  - Added `validate_zip_member_path()` (rejecting `..` traversal, absolute paths, drive letters, and NUL bytes) inside `check_zip_limits()` and `read_all_zip_members_bounded()` in `open_ab/containers/limits.py`.
  - Added `parse_xml_safe()` (rejecting `<!DOCTYPE`/`<!ENTITY` declarations on both `str` and `bytes` payloads) in `open_ab/containers/limits.py` and wired it into `open_ab/parsers/logix_l5x.py`.
  - Added `sanitize_csv_cell()` in `open_ab/exporters/csv_export.py` (prefixing formula-leading `=`, `+`, `-`, `@`, `\t`, `\r` string cells with `'`, while preserving pure negative numeric values) and applied it across all 5 CSV outputs (`tags.csv`, `hardware.csv`, `xref.csv`, `lint.csv`, `drives_diff.csv`).
  - Verified `.github/workflows/pages.yml` already uses the two-job `build` + `deploy` split with `concurrency: { group: "pages", cancel-in-progress: false }`, and `web/index.html` already includes `rel="noopener noreferrer"` on `target="_blank"`.
  - Added focused unit tests in `tests/test_security_hardening.py`.

### Documentation
- **Doc & Screenshot Parity (`AB8.6`):** Added `1280×800` ISA-101 Web UI demo screenshots (`docs/assets/isa101_web_ui.png`, `isa101_optix_pid.png`, `isa101_hardware_dark.png`) and synced bilingual README embeds and `docs/architecture.md` link parity.

## [0.7.2] - 2026-12-28

### Added
- **Parallel Local Sample Runner (`scripts/test_samples.py`):** Added pure-stdlib `ProcessPoolExecutor` sample-archive runner with `-j`/`--workers` (`--workers 1` sequential mode).
- **PanelBuilder32 `.PVA` `HWCFG` + CP850 String Pool (`AB8.4b`):** Upgraded `parse_pb32_pva()` in `open_ab/parsers/hmi_pb32.py` to capture the full `HWCFG` record, decode contiguous `type=0x01` CP850 string-pool runs (`record_len == str_len + 6`), emit `AlarmText`/`Text` widgets, and emit `OA004` `INFO` noting geometry requires `.PBA`.

## [0.7.1] - 2026-12-28

### Added
- **Studio 5000 `.L5K` vs `.L5X` Parity (`AB8.2`):** Added `MOTION_GROUP`, `AXIS_*` motion axes, `SafetyTask`/safety metadata, `ADD_ON_INSTRUCTION_DEFINITION`, and `DATATYPE` UDT extraction in `open_ab/parsers/logix_l5k.py`.

## [0.7.0] - 2026-12-28

### Added
- **Generalized `.rss` `OBJECTDATA` Discovery (`AB8.1`):** Added exact-match + case-insensitive nested `PROGRAM FILES`/`OBJECTDATA` discovery in `open_ab/parsers/slc_rss.py`.
- **Technical Guides & Sibling Parity (`AB7.1`–`AB7.3`):** Added `docs/AB_FORMAT.md` and `docs/AB_PROGRAMMING_GUIDE.md` and synced bilingual READMEs and `TODO.md`.

## [0.6.4] - 2026-12-27

### Security
- **1:1 sibling decompression-bounds parity (`open_ab/containers/limits.py`):** Added `MAX_ZIP_DEPTH = 3`, `check_zip_limits()`, and `decompress_zlib_bounded()` matching `open-awl` (`v0.11.4`), `open-zap` (`v0.11.1`), and `open-smc2` (`v0.11.3`).
- **Wired into remaining call sites:** Called `check_zip_limits()` with cumulative byte tracking inside `drive_pf525._read_xml_from_zip_bytes()`, and replaced inline `zlib.decompressobj()` in `slc_rss._read_rss_object_data()` with `decompress_zlib_bounded()`.

## [0.6.3] - 2026-12-27

### Fixed
- **Strict OLE2 → `"rss"` detection (`open_ab/parsers/detector.py`):** `_sniff_ole2_format()` now returns `"rss"` only when OLE2 stream paths match genuine RSLogix 500 signatures (`PROGRAM FILES`, `DATA FILES`, `CONTROLLER`, `LAD `) or the extension is `.rss`, returning `"unknown"` for non-Rockwell Office/OLE2 files (`.xls`, `.doc`, `.ats`, `.ces`). Also recognizes version-suffixed `.acd_v*` FairCom `.ACD` files as `"acd"` and preserves `.mer` / `.ggfx` extension mapping under the OLE2 branch.
- **Resilient `.apa`/`.mer` screen unpacking (`open_ab/parsers/hmi_pvplus.py`):** skips unreadable or non-OLE2 `.gfx` streams inside `.apa`/`.mer` containers instead of aborting the entire project parse.

## [0.6.2] - 2026-12-27

### Fixed
- **Multi-line `.L5K` `RC:` rung comments & `N:` rungs (`open_ab/parsers/logix_l5k.py`):** buffers multi-line `RC:` comment blocks until the terminating `;`, decodes standard L5K escapes (`$N`, `$Q`, `$'`, `$$`, etc.), attaches comments to the following rung without emitting continuation lines as fake rungs, and buffers multi-line `N:` neutral-text rungs into a single `RungInfo`.
- **Multi-line `.L5K` `CONTROLLER (...)` header parsing (`open_ab/parsers/logix_l5k.py`):** buffers multi-line `CONTROLLER (...)` attribute blocks until the closing `)` so `ProcessorType`, `Major`, `Minor`, and `Description` are extracted accurately; populates `controller.software_version` from `Major`/`Minor` when present (falling back to `IE_VER`).

## [0.6.1] - 2026-12-27

### Added
- **Clean-room Studio 5000 View Designer `.vpd` metadata parser (`open_ab/parsers/hmi_vpd.py`):** detects `.vpd` archives by extension or ZIP contents (`ViewProject.h2.db` + `META-INF/MANIFEST.MF`), extracts cleartext manifest metadata (`Release-Version`, `Encryption`, `Schema-Version`, entry inventory), optional `META-INF/DIGEST.DF`, and cleartext asset inventory (`Documents/*.pdf`, `Images/res/*.vg`), and emits an `OA004` WARNING when AES-GCM encryption is present (without embedding or implementing vendor decryption keys). Added `.vpd` to `detector.py`, `web/index.html`, and `web/app.js`.
- **PanelView Plus `.apa`/`.mer` embedded tag expression extraction (`open_ab/parsers/hmi_pvplus.py`):** scans widget and localized captions for FactoryTalk View ME bindings (`{[Shortcut]Tag}`, `{::[Shortcut]Program:Prog.Tag}`, `/*S:0 ...*/`, `/*N:...*/`), populates deduplicated `widget.tag_refs` and `screen.tag_refs`, and emits `CrossRefEntry` records (`instruction="HMI"`, `access="READ"`, `location="HMI:<screen>"`) into `ProjectIR.xref`.

### Fixed
- **Scope-aware `OA001` duplicate destructive `OTE` check (`open_ab/analysis/lint.py`):** tracks controller-scoped tags, program-scoped tags, and AOI scopes so identically named local tags written in sibling Programs or sibling AOIs no longer trigger false positives, while genuine duplicate `OTE` writes to the same controller tag or within the same Program/AOI are still flagged.

## [0.6.0] - 2026-12-26

### Refactored
- **Behavior-preserving modularization of `html_dossier.py` (`2,092L`) into 3 cohesive modules** (100% byte-for-byte identical HTML output verified across all 5 demos):
  - `open_ab/exporters/html_dossier_assets.py` — `_DOSSIER_CSS` and `_DOSSIER_JS` (`1,184L`).
  - `open_ab/exporters/html_dossier_sections.py` — `_esc`, `_highlight_st`, `_render_rung_html`, `_render_hmi_card`, `_render_routine_detail`, and `_severity_badge` (`355L`).
  - `open_ab/exporters/html_dossier.py` — `export_html_dossier()` with full re-exports for backwards compatibility (`571L`).
- **Behavior-preserving modularization of `svg_fbd.py` (`1,091L`) into 2 cohesive modules** (100% byte-for-byte identical FBD SVG output verified across all 5 demos):
  - `open_ab/ladder/svg_fbd_graph.py` — constants, `FbdBoxRect`, `FbdLayout`, `_FbdNode`, `_FbdWire`, element parsing, sizing, 3-color DFS column assignment, Sugiyama barycenter ordering, and `_pin_y` (`439L`).
  - `open_ab/ladder/svg_fbd.py` — SVG rendering, corridor routing, geometry checking, and full re-exports (`693L`).

## [0.5.2] - 2026-12-26

### Added & Verified
- **1:1 sibling documentation parity with `open-awl`:** added `README.es.md` (with `English | Español` top switcher in both READMEs), `SECURITY.md` (offline privacy guarantee, R1 bounded decompression caps, XML/HTML/SVG escaping, `OA004` protected-archive policy), and `CONTRIBUTING.md` (verification gate, clean-room rules, PR checklist).
- **Read-only anonymized multi-format sweep across local `Samples/`:** verified `parse_file()`, `export_html_dossier()`, `export_l5x()`, and LAD/FBD/SFC SVG rendering across all supported archives.

## [0.5.1] - 2026-12-26

### Fixed & Hardened
- **`.L5X` SFC/ST fixes (`svg_sfc.py`, `logix_l5x.py`, `lang_convert.py`):**
  - Resolved Studio 5000 `<Branch>` `<Leg ID>` endpoints in `DirectedLink` graphs (skipping post-resolution self-loops and duplicate edges) so diverging/converging branches and feedback loops render vertically as one connected graph.
  - Mapped Studio 5000 SFC qualifier names to IEC 61131-3 short codes (`NonStored → N`, `Stored → S`, `Reset → R`, `PulseRising → P1`, `PulseFalling → P0`, `TimeLimited → L`, `TimeDelayed → D`, `StoredAndTimeDelayed → SD`, `DelayedAndStored → DS`, `StoredAndTimeLimited → SL`).
  - Raised SFC action body preview from 2 lines to 6 lines with `+{remaining} more` truncation indicator.
  - Stripped leading/trailing `\r\n` on `<STContent><Line>` CDATA entries in `logix_l5x.py` and trailing `;` from transition conditions in `sfc_routine_to_st()`.
- **v33 `.ACD` compiled ST/SFC `REGION NT` guard (`logix_acd.py`):** emit routines whose `REGION NT` records are all fallback dicts containing `IRD()` as `language="ST"` with an explanatory header instead of misclassifying them as FBD `REGION_NT` boxes.
- **Bounded archive decompression caps (`open_ab/containers/limits.py`):** enforced `128 MiB` per-member/stream, `256 MiB` total ZIP, and `10,000` member caps across `faircom.py`, `detector.py`, `ccw_micro800.py`, `hmi_optix.py`, `hmi_pvplus.py`, and `drive_pf525.py`.
- **Web shell resilience & lazy exports (`web/app.js`):** reset `pyodideReady = null` on CDN/load failure for retry, generate only HTML dossier on upload (computing JSON/L5X/PLCopen/ZIP lazily on demand), unlink `/input/` temp files in `finally`, and localize remaining runtime error strings in EN/ES.
- **Defensive revision parsing (`l5x_export.py`):** coerce `software_version` / `major_rev` / `minor_rev` to `str` before regex/formatting.

## [0.5.0] - 2026-12-26

### Added & Fixed
- **Per-pin literal `IREF`s in `.ACD` FBD reconstruction** (`open_ab/parsers/logix_acd.py`): keep deduplicating real tag `IREF`s by name, while emitting dedicated `IREF` nodes for numeric/base/boolean literals (`0`, `300`, `1.5`, `-1`, `16#...`, `TRUE`, `FALSE`) so repeated constants on non-adjacent pins (e.g. `SCL.InRawMin=0` and `SCL.InEUMin=0` straddling `InEUMax=300`) render with **0 wire-wire crossings** and **0 wire-box crossings**.
- **Architecture documentation synced (`v0.4.6`–`v0.5.0`)** in `docs/architecture.md` covering FactoryTalk Optix depth, PanelView Plus captions & `.mer`/`.ggfx`, CCW Micro800 `<PouBody>` UDFB extraction, target-pin-aware FBD routing & mixed output-branch lowering, and Studio 5000 `.ACD` FBD conditional reconstruction + 3-hop `Nameless.Dat` routine attribution.
- **Milestone release** consolidating `v0.4.0`–`v0.4.10` (4/4 IEC 61131-3 visualizers, two-level segmented language switcher, pure-stdlib `.L5X` exporter, zero-crossing FBD rendering, and clean-room verified multi-family parsing).

## [0.4.10] - 2026-12-26

### Fixed
- **Lower leading conditions inside mixed `RLL → FBD` / `RLL → ST` output branches** in `open_ab/ladder/lang_convert.py`:
  - Call `_split_cond_and_outputs()` on `SeriesNode` inside `_wire_output()` and `_collect_output_stmts()` so rungs like `XIC(A)XIO(B)[XIC(C) TON(T1,?,?) ,OTL(D)]` emit an `AND` block feeding `TON.EN` (and a nested `IF C THEN ... END_IF;` in ST) instead of literal `BLOCK(type="XIC")` / `BLOCK(type="XIO")` blocks.
- **Attribute `.ACD` FBD `REGION NT` chains to their real `Comps.Dat` routine & program** in `open_ab/parsers/logix_acd.py`:
  - Parse `Nameless.Dat` `0xFAFA` parent links (`obj_id -> parent_id`) and walk from each `RegnLink.Dat` FBD `sheet_id` to its owning `Comps.Dat` routine `obj_id` (3 hops), emitting separate FBD routines under their real `name` and owning `program` while keeping `MainProgram.FBD_Routine` as fallback when unlinked.

## [0.4.9] - 2026-12-26

### Fixed
- **Studio 5000 FBD compiler-scaffolding cleanup & 6-record conditional block reconstruction** in `open_ab/parsers/logix_acd.py`:
  - Reconstruct 6-record `REGION NT` conditional-branch blocks (`<CMP> IRD() JMP(@L1@) / MOV(v_false, dst) / JMP(@L2@) / LBL(@L1@) NOP() / MOV(v_true, dst) / LBL(@L2@) NOP()`) ahead of the alias/ORef passes so no spurious `1 -> dst` wires are emitted.
  - Map double-guard `NEQ(src,0) GRT(src,0)` with `v_false=1, v_true=0` to `LEQ(src, 0)` (inverted `0/1` to `GRT(src, 0)`), and single-comparison guards (`EQU`/`NEQ`/`GRT`/`GEQ`/`LES`/`LEQ`) to their matching (or inverted) FBD block.
  - Suppress internal compiler scaffolding (`RECON(...)`, standalone `JMP(@...@);`, and standalone `LBL(@...@) NOP( );`) so no fallback `REGION_NT` boxes leak into FBD SVGs.

## [0.4.8] - 2026-12-26

### Fixed
- **CCW Micro800 `.isaxml` `<PouBody>` & UDFB archive extraction** in `open_ab/parsers/ccw_micro800.py`:
  - Extract `<PouBody>` (plus case-insensitive `bodytext`/`st`/`ld`/`source`/`code` nodes), `.stf` files, and POU `.xml` files inside `udfb_7z`/`udfb_zip` packages.
  - Skip creating empty `AoiInfo`/`RoutineInfo` stubs for non-POU `.isaxml` metadata files (`Project`, `Configuration`, `Resource`) while still harvesting project names, variable comments, and initial values.
  - Strip `FUNCTION_BLOCK` / `END_FUNCTION_BLOCK` wrapper lines in QuickLD normalization.
  - Eliminated all empty routine stubs across CCW Micro800 archives (pure Python stdlib, lazy `lzma` preserved for Pyodide).
- **Target-pin-aware upstream row ordering in FBD SVG layout** in `open_ab/ladder/svg_fbd.py`:
  - Propagate destination input pin offsets upstream through single-input/single-output chain blocks (e.g., `NOT` feeding `AND.In2`) during the Sugiyama backward barycenter sweep.
  - Allow inter-row corridor routing strictly above obstacles (`oy0 - 7.0`) and rank clear candidates by crossing count against adjacent wires, eliminating wire crossings on `XIC(A)XIO(B)OTE(C)` (and reducing total crossings across the 5 demos from 8 to 2 with 0 wire-box crossings).

## [0.4.7] - 2026-12-26

### Added
- **PanelView HMI caption mapping, `.mer`/`.ggfx` routing & widget table:**
  - `open_ab/parsers/hmi_pvplus.py`: map unmatched `ls00000409` localized English captions sequentially onto uncaptioned `.gfx` widgets when `OABW` trailers are absent (22/22 real widgets captioned across 7 `.gfx` displays) and support `.ggfx` global objects.
  - `open_ab/parsers/detector.py`: route `.mer` runtimes and `.ggfx` global object files through the PanelView Plus parser.
  - `open_ab/exporters/html_dossier.py`: render a concise bilingual (`EN`/`ES`) `Widgets & Tag Bindings` table beneath each HMI screen SVG card (capped cleanly at 50 rows with overflow count).
  - Added clean-room regression tests in `tests/test_panelview_audit.py`.

## [0.4.6] - 2026-12-26

### Added
- **Expanded FactoryTalk Optix project extraction** in `open_ab/parsers/hmi_optix.py`:
  - Normalized single common root wrapper folders inside GitHub/Optix `.zip` archives.
  - Extracted `.optix` metadata (`ProductVersion`/`CoreVersion`, `Module` list, `Locales`).
  - Recognized `MainWindow`, `Window`, `Dialog`, `DialogType`, `ScreenType`, `TabPanel`, and `Supertype` screen nodes plus `LeftMargin`/`TopMargin` widget margins.
  - Exposed `ProjectFiles/NetSolution/*.cs` (and other `.cs` files) as readable `ST` routines under a `NetLogic` program in the `Logic` tab.
  - Extracted `Model`, `Retentivity`, `Alarms`, and `CommDrivers` variables/nodes into `TagInfo` and `Translations` dictionaries into metadata.
  - Added clean-room regression test `tests/test_optix_full.py`.

## [0.4.5] - 2026-12-26

### Added
- **CCW QuickLD symbolic operator FB mapping** in `open_ab/parsers/ccw_micro800.py`: map `=`/`<>`/`<`/`<=`/`>`/`>=` to `EQU`/`NEQ`/`LES`/`LEQ`/`GRT`/`GEQ`, `+`/`-`/`*`/`/` to `ADD`/`SUB`/`MUL`/`DIV`, and strip self-bound rail pins on `R_TRIG`/`F_TRIG`/`TON`/`TOF`/`CTU`/`CTD`.
- **`XIP`/`XIN` edge contacts** across `open_ab/ladder/{neutral_ladder,svg_ladder,lang_convert}.py`: render `XIP` as `--|P|--` and `XIN` as `--|N|--` in LAD, and emit `R_TRIG`/`F_TRIG` blocks in ST and FBD.

### Fixed
- **`.L5X` BOM + leading whitespace stripping** in `open_ab/parsers/logix_l5x.py` before `ET.fromstring(text)`.

## [0.4.4] - 2026-12-26

### Fixed
- **Gate `OA004` protected-body callout strictly to `.ACD` archives** in `open_ab/exporters/html_dossier.py`: non-ACD projects (e.g., `.ccwarc` with `.cha` header-only `OA004` diagnostics) now render a neutral EN/ES empty-routine notice instead of the `.ACD` `aa 96 aa 0a` callout.
- **Fix CCW QuickLD `#info= QLD` ... `#end_info` span stripping** in `open_ab/parsers/ccw_micro800.py`: `#info= QLD` wraps the entire `SOR ... EOR` body until `#end_info` at EOF; removing the destructive span regex restores all rungs cleanly (including CRLF and double-spaced `SOR  [c,r]` headers).

## [0.4.3] - 2026-12-26

### Fixed
- **CCW Micro800 QuickLD (`#info= QLD`) parsing** in `open_ab/parsers/ccw_micro800.py`: split `.stf` files into one `RungInfo` per `SOR ... EOR` block, preserve preceding `(* ... *)` comments, strip `BOF`/`EOF`/`#info`/`SOR`/`EOR`/`[col,row]`/`(*...*)` artifacts, normalize `FB (*1 gain*)` to `MOV(src,dst)`, and emit compact connected-pin UDFB/FB calls skipping `EN:EN`/`ENO:ENO`.
- **`OTS`/`OTR` coils & nested `BST` flattening** in `open_ab/ladder/{neutral_ladder,svg_ladder,lang_convert}.py`: render `OTS`/`OTR` as `(S)`/`(R)` coils and flatten right-nested binary `BST ... NXB BST ... BND BND` branch trees into flat multi-way branches.
- **LAD → FBD wiring** in `open_ab/ladder/lang_convert.py`: wire conditional `OTS`/`OTR`/`OTL`/`OTU` coils through `IN`/`Q` to `OREF` targets, wire `MOV`/`FB` pins directly with `IREF`/`OREF` nodes, and handle unconditional parallel `MOV` rungs with zero orphan blocks.

## [0.4.2] - 2026-12-26

### Fixed
- **Spanish (`ES`) SFC localization** in `open_ab/exporters/html_dossier.py`: added `data-i18n` EN/ES keys for the SFC card header (`sfcCardTitle`: `Gráfico Secuencial (SFC)`) and `SFC Elements` type badges (`sfcInitialStep`, `sfcStep`, `sfcTransition`, `sfcBranch`, `sfcStop`).
- **Compact-mode global language switcher** in `open_ab/exporters/html_dossier.py`: surfaced `#compact-bulk-view-toggle` (`Default | All LAD | All FBD | All ST`) inside the Compact `Logic` section header, wired to the same `applyBulkView()` handler and synced with Classic mode.

## [0.4.1] - 2026-12-26

### Added
- **Two-level sibling segmented language-switching controls** in `open_ab/exporters/html_dossier.py` (1:1 parity with `open-awl` / `docs/design_guidelines.md`):
  - Global right-aligned `[ Default | All LAD | All FBD | All ST ]` bulk view bar inside `<nav class="tab-bar">` (auto-hidden on non-Logic tabs, bilingual `EN`/`ES`).
  - Per-card segmented pills next to `Copy PNG`: `[ LAD | FBD | ST ]` on RLL rungs, `[ FBD | ST ]` on FBD routines, and `[ SFC | ST ]` on SFC routines.
  - Added pure-stdlib multi-view converter module `open_ab/ladder/lang_convert.py` (`rung_to_st`, `rung_to_fbd_routine`, `fbd_routine_to_st`, `sfc_routine_to_st`).
  - `Copy PNG` automatically hides in `ST` text view and rasterizes the active graphical view (`LAD`/`FBD`/`SFC`).

## [0.4.0] - 2026-12-26

### Added
- **Full IEC 61131-3 SFC (GRAFCET) support (completing 4/4 IEC 61131-3 languages):**
  - Added structured SFC dataclasses on `RoutineInfo` (`SfcChartInfo`, `SfcStepInfo`, `SfcActionInfo`, `SfcTransitionInfo`, `SfcBranchInfo`, `SfcStopInfo`, `SfcLinkInfo`) in `open_ab/ir/model.py`.
  - Parsed Studio 5000 `.L5X` `<SFCContent>` (`<Step>`, `<Action>` + `<Body><STContent>`, `<Transition>` + `<Condition><STContent>`, `<Branch>`/`<Leg>`, `<Stop>`, `<DirectedLink>`) in `open_ab/parsers/logix_l5x.py`.
  - Parsed plain-text `.L5K` `SFC_ROUTINE` blocks (`STEP`, `ACTION`, `TRANSITION`, `BRANCH`, `STOP`, `LINK`) in `open_ab/parsers/logix_l5k.py`.
  - Built ISA-101.01 / IEC 61131-3 GRAFCET SVG renderer `open_ab/ladder/svg_sfc.py` with CSS theme variables (`Light`/`Dark`), `44px` header banner + `SFC` pill badge, double-bordered initial steps, qualifier + operand/ST-body action blocks, `36×4px` transition bars with conditions, Simultaneous (double bar) & Selection (single bar) branches, stop terminators, left-rail feedback loops, XML 1.0 control-char sanitization, and geometry overlap checks.
  - Exported `<SFCContent>` in `open_ab/exporters/l5x_export.py` for full SFC round-trip export.
  - Extracted SFC cross-references (step operands, action qualifiers/ST bodies, and transition condition expressions) in `open_ab/analysis/xref.py`.
  - Wired SFC SVG rendering and bilingual (`EN`/`ES`) `SFC Elements` table into `open_ab/exporters/html_dossier.py`.
  - Added synthetic `BottleSeq` SFC showcase routine to Demo 1 (`01_bottling_line_logix.L5X`).
  - Added clean-room unit & round-trip tests in `tests/test_sfc.py`.

## [0.3.21] - 2026-12-26

### Added
- Clean-room smoke test suite (`scripts/smoke_test.py`):
  - CLI smoke tests across synthetic `.L5X` (LAD+FBD), `.ACD` v15, CCW `.ccwarc`, and PowerFlex 40P `.csf` fixtures verifying `--version` and `--format html|l5x|plcopen|zip` exports (strict XML validation).
  - Local Pyodide drop-zone smoke test (headless Chromium via stdlib CDP) verifying cache-busting tags, `demos/manifest.json`, live in-browser `.L5X` + `.ACD` parsing, rendered `<svg>` elements, `#export-select` `.L5X` reset, and zero console/page errors.
  - Optional `--live` flag verifying `https://siegzeon0079.github.io/open-ab/`, `demos/manifest.json`, and all 5 demo dossiers return HTTP `200`.

## [0.3.20] - 2026-12-26

### Added
- Clean-room pure-stdlib `.L5X` exporter (`open_ab.exporters.l5x_export`):
  - Emits strictly valid, XML-1.0-sanitized `RSLogix5000Content` (controller, optional UDT `<DataTypes>`, `<Modules>` with CIP identity/ports, controller/program-scoped `<Tags>`, `<Programs>` with `RLLContent`/`STContent`/`FBDContent`, and `<Tasks>`), stripping illegal control characters and escaping `]]>`.
  - Wired into `open_ab.exporters.__init__`, `export_zip_bundle` (`project.L5X`), `open-ab export --format l5x`, `scripts/build_demos.py` (`.L5X` demo export + manifest entry), and the Web UI Export `<select>` (`Export L5X (.L5X)` / `Exportar L5X (.L5X)`).
- `.ACD` `MapDevice` (`cls=0x0069`) CIP Identity enrichment (`open_ab.parsers.logix_acd`):
  - Added `_extract_mapdevice_hardware` reading `<HHH (VendorID, ProductType, ProductCode)` at verified payload offsets (`+0xB6` on `v12-v20`/`v21`, `+0xEC` on `v24-v37`) and mapping standard ODVA CIP `ProductType` codes (`2`, `7`, `10`, `12`, `14`, `37`).
- Added synthetic regression tests `test_acd_to_l5x_roundtrip_preserves_controller_tags_rungs_and_fbd` and `test_l5x_export_strips_illegal_xml_control_chars` in `tests/test_regression_hardening.py`.

## [0.3.19] - 2026-12-26

### Fixed
- FBD crossing minimization & pin Y-alignment (`open_ab.ladder.svg_fbd`):
  - Added `_order_columns_barycenter` using alternating left-to-right and right-to-left Sugiyama barycenter sweeps (seeded by raw coordinates and natural instance/label order, with pin-index tie-breaking) to eliminate unnecessary wire crossings between parallel columns.
  - Aligned single-side `IRef` / `ORef` columns vertically to their connected block pin centers (sorted by target Y and spaced by `ROW_GAP`), turning parallel multi-channel FBD diagrams into straight horizontal lanes with zero crossings.
  - Added synthetic regression test `test_fbd_four_channel_barycenter_ordering_zero_wire_crossings` in `tests/test_regression_hardening.py`.

## [0.3.18] - 2026-12-26

### Fixed
- `&<hex8>` I/O module prefix resolution (`open_ab.parsers.logix_acd`): updated `_resolve_obj_refs` to resolve `&<hex8>` (and `&<hex8>&`) object-ID prefixes against `Comps.Dat` (e.g., `&da16ad6b:2:I.Ch3Data` -> `Local:2:I.Ch3Data`), preserving unresolved hex tokens when absent.
- Standard Logix LAD box parameter labels (`open_ab.ladder.svg_ladder`): added `_BOX_PARAM_LABELS` for `TON`, `TOF`, `RTO`, `CTU`, `CTD`, `MOV`, `ADD`, `SUB`, `MUL`, `DIV`, `MOD`, `EQU`, `NEQ`, `GRT`, `LES`, `GEQ`, `LEQ`, `LIM`, `COP`, `CPS`, and `FLL` so operands render with parameter names (e.g., `PRE: ?`, `ACC: ?`) and box widths expand cleanly.
- Documentation (`README.md`): added the **Protected & Encrypted Archives** notice clarifying `OA004` cleartext metadata fallback and `.L5X` export guidance.
- Added synthetic regression tests `test_acd_amp_hex8_io_module_resolution_and_missing_id_preserved` and `test_lad_ton_box_renders_pre_and_acc_parameter_labels_without_overflow` in `tests/test_regression_hardening.py`.

## [0.3.17] - 2026-12-26

### Fixed
- Cleartext `XRefs.Dat`, `TagInfo.XML` program scoping, SFC chart counts, and `OA004` routine callout on Studio 5000 v24+ `aa 96 aa 0a`-wrapped `.ACD` archives:
  - Added `_parse_xrefs_dat` in `open_ab.parsers.logix_acd` to decode fixed 46-byte FairCom `XRefs.Dat` records (`reclen = 0x2E`), linking `(program_id, routine_id)` pairs to referenced `Comps.Dat` tag/subroutine IDs at `+10:14` and `+14:18` relative to `routine_id` while skipping built-in datatype names and `$...$` internal objects. Preserved `XRefs.Dat` entries across `build_xref()` in `open_ab.analysis.xref`.
  - Updated `_parse_taginfo_xml` to walk `<Program Name="...">` nodes recursively so program-scoped tags retain their real program scope instead of defaulting to `"Controller"`.
  - Filtered `Rx*Collection` records out of v24+ `Comps.Dat` Program/Routine extraction, and added SFC chart detection (`0x0318` steps, `0x0316` transitions, `0x0319` actions, including Studio 5000's internal `$<hex>$` node names) tagging the routine as `"SFC"` with chart counts in its description.
  - Added an ISA-101.01 `OA004` protected-body callout (`EN` + `ES` `data-i18n`) in `open_ab.exporters.html_dossier` replacing the generic empty-routine line for wrapped routines, displaying SFC chart metadata and cleartext `XRefs.Dat` references directly below it.
  - Added synthetic regression test `test_v24_wrapped_acd_xrefs_program_tag_scope_sfc_and_oa004_callout` in `tests/test_regression_hardening.py`.

## [0.3.16] - 2026-12-26

### Fixed
- Studio 5000 v24+ `aa 96 aa 0a`-wrapped `.ACD` skeleton extraction (`open_ab.parsers.logix_acd`):
  - Preserved `mirror_class_id` (`p[0xCA:0xCC]`) on `v24-v37` `Comps.Dat` records and added `_attach_v24_comps_skeleton` to extract cleartext headers preceding the `+0xE8` `aa 96 aa 0a` payload boundary on wrapped archives without duplicating unwrapped `RegnLink.Dat` / `TagInfo.XML` items.
  - Surfaces Tasks (`0x0070`), Programs (`0x0068/0x0068`), Routines (`0x0068/0x006D`, skipping `$...$` internals and `0x806D` deleted flags, walking `parent_id` past `RxRoutineCollection`), program-scoped tags (`0x0068/0x006B`), and Hardware modules (`0x0069`) in the KPI bar, Block Explorer, and Hardware tab.
  - Updated `OA004` warning wording to note the Studio 5000 v24+ `aa 96 aa 0a` protected payload format and recommend `.L5X` export for full routine logic.
  - Added synthetic regression test `test_v24_wrapped_acd_extracts_cleartext_comps_skeleton` in `tests/test_regression_hardening.py`.

## [0.3.15] - 2026-12-26

### Fixed
- FBD cycle-breaking layout & zero-box-crossing corridor routing (`open_ab.ladder.svg_fbd`):
  - Upgraded `_assign_columns` with 3-color iterative DFS back-edge detection (seeded from IRefs and 0-indegree roots) so cyclic PID loops flow left-to-right cleanly and only true feedback edges point backward.
  - Added 5-segment orthogonal corridor routing (`(sx, sy) -> (x_exit, sy) -> (x_exit, y_corridor) -> (x_enter, y_corridor) -> (x_enter, dy) -> (dx, dy)`) for multi-column skip wires and feedback/same-column edges using staggered vertical gutters and guaranteed-clear inter-row or bottom-bus horizontal corridors, dynamically expanding SVG width/height so zero wires ever cross a block or clip outside `viewBox`.
  - Preserved shared-stem fan-out with ISA-101 junction dots (`<circle class="wire-dot" r="3">`) when a source port fans out to adjacent and/or skip/feedback targets.
  - Added synthetic regression test `test_fbd_cyclic_pid_loop_zero_wire_box_intersections` in `tests/test_regression_hardening.py`.

## [0.3.14] - 2026-12-26

### Fixed
- ACD `REGION NT` FBD graph reconstruction (`open_ab.parsers.logix_acd`): added 4-pass `_parse_fbd_region_nt_records` decoder converting compiled `REGION NT` statements (temp-wire `__lXXXX` aliases, `XIC(...EnableIn)OPCODE(...)` / `start_block(...)OPCODE(...)end_block(...)` blocks, `MOV`/`MOVE` & `XIC+OTE[+ATI]` wires, standalone ORefs, and feedback loops) into real FBD blocks, IRefs, ORefs, and wires, falling back to `REGION_NT` placeholders only for unrecognized records.
- ACD `RxRoutineCollection` program parenting (`open_ab.parsers.logix_acd`): added `_resolve_program_name` walking upward past `Rx*Collection` containers in `Comps.Dat` so routines group under their real owning `Program`.
- ACD `QuickInfo.XML` version extraction (`open_ab.parsers.logix_acd`): added `_parse_quickinfo_version` preferring `<SWVersion String="..."/>` (and `<DeviceIdentity MajorRevision MinorRevision/>`) over the raw footer `build_ver`.
- Added synthetic clean-room tests covering `REGION NT` FBD graph reconstruction, `RxRoutineCollection` parenting, and `QuickInfo.XML` version override in `tests/test_regression_hardening.py`.

## [0.3.13] - 2026-12-26

### Fixed
- RSLogix 5000 / Studio 5000 `.ACD` rung extraction (`open_ab.parsers.logix_acd`):
  - Fixed `_detect_comps_schema` to detect `v12-v20` vs `v24-v37` structurally from `Comps.Dat` instead of misreading the ACD internal footer build number (e.g. `3149`–`3905`) as a major version `>= 24`.
  - Added `_decode_rung_nt_record` to parse active `0xFAFA` ASCII `"Rung NT"` records in `SbRegion.Dat` (`rung_id` at `+0x0c:0x10`, `"Rung NT"` at `+0x10`, `u32 text_byte_len` at `+0x39`, UTF-16LE neutral-text at odd offset `+0x3d`), cleanly ignoring `0xFDFD` deleted records.
  - Added `_parse_regnlink_chains` to parse fixed 22-byte `RegnLink.Dat` FairCom records (`reclen = 22` at header `+0x2c`, `<III (routine_id, curr_id, next_id)` at `+10:22`), walking each routine's chain in execution order with cycle guards and skipping deleted routines flagged with `class_id = 0x806d`.
  - Added synthetic regression tests covering v15 `.ACD` (`SbRegion.Dat` + `RegnLink.Dat` + deleted `0xFDFD`/`0x806d`) and `.zip`-wrapped `.ACD` parsing in `tests/test_regression_hardening.py`.

## [0.3.12] - 2026-12-26

### Fixed & Polished
- Web asset cache-busting (`scripts/build_demos.py`, `web/index.html`, `web/app.js`):
  - Automatically stamp deterministic SHA-256 `?v=<hash>` query strings onto `styles.css` and `app.js` in `web/index.html` on every `build_demos.py` run so returning GitHub Pages visitors always load fresh CSS/JS.
  - Added `?v=<timestamp>` alongside `{ cache: "no-store" }` on `fetch("demos/manifest.json")` in `web/app.js` to bypass intermediate caches.

## [0.3.11] - 2026-12-26

### Fixed
- FBD same-source fan-out wire routing (`open_ab.ladder.svg_fbd`): grouped outgoing forward wires by source port `(from_id, from_param)` so `2+` target fan-outs share a single vertical trunk `trunk_x` with crisp ISA-101 junction dots (`<circle class="wire-dot" r="3" />`) at intermediate tees instead of staggered self-crossing wires. Distinct source ports keep separate lane `trunk_x` positions.
- Added synthetic regression test `test_fbd_fanout_single_shared_trunk_and_junction_dots` (1-to-7 fan-out) in `tests/test_regression_hardening.py`.

## [0.3.10] - 2026-12-26

### Polished
- LAD SVG header & vertical rhythm parity (`open_ab.ladder.svg_ladder`): aligned `.rung-title` (`12px` → `13px`, `x="20"`, `y="27"`), `.lad-pill-txt` (`11px` → `10px`), `LAD` pill geometry (`44×22 rx="4"` → `40×20 rx="3"` at `20px` right margin), header truncation width factor (`7.4` → `7.8`), and `BODY_BOTTOM_PAD` (`16px` → `14px`) with `docs/design_guidelines.md` Section 3d, `open-awl`, `open-zap`, and `open-smc2`.

## [0.3.9] - 2026-12-26

### Fixed
- Pyodide `ModuleNotFoundError: No module named 'lzma'` crash when dropping local files in the web shell:
  - `open_ab.containers.sevenzip` & `open_ab.cli`: made `import lzma` optional at import time; decoding/encoding LZMA1/LZMA2 `.7z` archives without `lzma` now raises a clear `ValueError("7z LZMA decompression requires the 'lzma' module")`.
  - `web/app.js`: preload optional `lzma` via `await py.loadPackage("lzma")` inside a `try/catch` warning right after `loadPyodide(...)` so `.UDFB.7z` and all other archives parse cleanly in-browser.
  - Added synthetic regression test `test_import_and_parse_l5x_without_lzma` in `tests/test_regression_hardening.py`.

## [0.3.8] - 2026-12-26

### Polished
- Classic dossier header parity (`open_ab.exporters.html_dossier`): aligned `.dossier-header` (`position: sticky; top: 0; z-index: 20;`), `.header-left h1` (`letter-spacing: 0.01em;`), bilingual subtitle prefix (`open-ab ISA-101 Dossier · ...` / `Informe ISA-101 de open-ab · ...`), and Dark-mode KPI severity pill/card borders (`#EF4444` / `#F59E0B` / `#38BDF8`) 1:1 with `docs/design_guidelines.md` Section 2, `open-awl`, `open-zap`, and `open-smc2`.

## [0.3.7] - 2026-12-26

### Polished
- Typography & spacing parity (`open_ab.exporters.html_dossier`): aligned `.kpi-card-value` (`15px` → `16px`), `.kpi-strip` (`gap: 6px` → `8px`), and `.badge` (`padding: 2px 7px` → `2px 6px`, added `letter-spacing: 0.03em`) with `docs/design_guidelines.md`, `open-awl`, and `open-zap`.

## [0.3.6] - 2026-12-26

### Fixed & Polished
- KPI color parity (`open_ab.exporters.html_dossier`): aligned Dark-mode `--accent-error` (`#DC2626`), `--accent-warn` (`#D97706`), and `--accent-info` (`#0369A1`) with `docs/design_guidelines.md` and `open-awl`/`open-zap` (fixing the `.kpi-info` border/text hue mismatch), added matching semantic severity styling (`.kpi-card-err` / `.kpi-card-warn` / `.kpi-card-info`) to the Compact `LINT FINDINGS` card, and fixed singular/plural grammar (`1 Axis` vs `N Axes`, `1 Task`, `1 Routine`, `1 Tag`, `1 Error`, `1 Warning`).
- Compact `.kpi-grid` responsive layout (`open_ab.exporters.html_dossier`): switched to `repeat(6, minmax(0, 1fr))` on desktop (`>= 1024px`), `repeat(3, minmax(0, 1fr))` under `1024px`, and `repeat(2, minmax(0, 1fr))` under `600px` so all 6 cards sit on 1 even row at both `1280×720` and `1368×768` with no `5+1` orphan wrap.
- Spanish (`ES`) live translation coverage (`open_ab.exporters.html_dossier`): added `data-i18n-tpl` ES translations for tab toolbar count badges (`{n} total`, `{n} references`, `{n} findings`, `{n} safety module(s)`, `{n} screen(s)`) alongside KPI pills, cards, and HMI empty-state strings.

## [0.3.5] - 2026-12-26

### Fixed & Polished
- HMI oval/ellipse indicator labels (`open_ab.ladder.svg_hmi`, `open_ab.demos.generator`): replaced hardcoded 8-character truncation with inscribed-width wrapping + `<ellipse>` `<clipPath>` so Demo 3 (`Kiln Running`) and Demo 5 (`Cycle Active`, `Auto Mode`, `Palletizer Ready`, `Safety OK`) render cleanly without clipping.
- Metadata-only / 0-widget HMI screens (`open_ab.ladder.svg_hmi`): render a centered ISA-101.01 empty-state card (`OA004` pill + screen metadata notice) using `--bg-elevated` / `--border` / `--ink-secondary` tokens instead of a blank box (e.g., encrypted PV800 `.cha` `GrainSilo_HMI`).
- Demo 2 P&ID & Block Explorer (`open_ab.demos.generator`, `open_ab.ladder.svg_hmi`, `open_ab.exporters.html_dossier`): deduplicated `P-201` and `AT-301` labels in `Clarifier_Overview`, and updated the `BLOCK EXPLORER` click handler so clicking any HMI screen activates the `HMI` tab and scrolls directly to that screen.
- Compact KPI 6-card grid (`open_ab.exporters.html_dossier`): updated `.kpi-grid` to `repeat(auto-fit, minmax(155px, 1fr))` (with `repeat(3, minmax(0, 1fr))` under `900px`) so all 6 cards lay out evenly at `1368×768` with no `5+1` orphan wrap.
- Spanish (`ES`) localization (`web/index.html`, `web/app.js`, `open_ab.exporters.html_dossier`): tightened EN/ES drop-zone prompt so neither clips inside the `44px` subbar, and added `data-i18n` / `data-i18n-tpl` ES translations for Classic/Compact KPI pills and cards, `HMI Screens` sidebar heading, `widget(s)` / `Replace` / `On-Top` / `Safety` badges, tab toolbars, and empty-state notices.

## [0.3.4] - 2026-12-26

### Fixed & Hardened
- RSLogix 500 `.RSS` OLE2 parser (`open_ab.parsers.slc_rss`): unwrapped 16-byte `ObjectData` headers (`flags=2` zlib with `max_bytes` cap / `flags=0` raw), decoded MFC `CArchive` `CProgHolder` -> `CLadFile` -> `CRung` -> `CIns` instructions with `RSS_CINS_OPCODES`, and emitted `OA004` when a valid OLE2 `.RSS` archive genuinely has no decodable program stream.
- ZIP bundle detector (`open_ab.parsers.detector`): added support for nested `.ccwarc` archives (even alongside docs) and unpacked CCW project `.zip` archives containing `.acfproj` / `.stf` / `.isaxml` directly without a `.ccwarc` wrapper.
- CLI error handling (`open_ab.cli`): caught expected file/archive/parse errors and emitted a clean single-line `open-ab: error: <message>` to `stderr` with exit code `1` and zero raw Python tracebacks.
- Decompression safety caps (`open_ab.containers.{lzf,lzss_ftview,sevenzip}`): added `DEFAULT_MAX_OUTPUT_BYTES = 64 * 1024 * 1024` (overridable via `max_bytes`) raising `ValueError` on overflow.

### Added
- CSV & bundle exports (`open_ab.exporters.csv_export` / `bundle_export`): emit `lint.csv` (`code,severity,location,tag,message`) whenever diagnostics exist.
- Complete Spanish (`ES`) i18n coverage (`open_ab.exporters.html_dossier`): added `data-i18n` attributes and ES translations for all 44 static `<th>` headers, all 6 `.sub-band` headers, and all 6 `.compact-section-head` headings.
- Added synthetic clean-room regression tests covering all fixes in `tests/test_regression_hardening.py` and `tests/test_cli.py`.

## [0.3.3] - 2026-12-26

### Fixed & Improved
- Completed XML 1.0 illegal control-character stripping (`[\x00-\x08\x0b\x0c\x0e-\x1f]`) across `open_ab.ladder.svg_ladder` and `open_ab.ladder.svg_fbd`, matching `svg_hmi.py` parity.
- Added synthetic regression test covering ladder and FBD SVG control-character sanitization in `tests/test_regression_hardening.py`.
- Renamed `docs/open_ab_v010_architecture.md` to `docs/architecture.md` for clean repo hygiene.

## [0.3.2] - 2026-12-26

### Fixed
- Stripped XML 1.0 illegal control characters (`[\x00-\x08\x0b\x0c\x0e-\x1f]`) in `open_ab.parsers.hmi_pb32` and `open_ab.ladder.svg_hmi` so legacy PanelBuilder32 `.PBA` screens containing control bytes always render valid, parseable SVG.
- Added synthetic clean-room regression test covering PB32 and HMI SVG XML control-character sanitization in `tests/test_regression_hardening.py`.

## [0.3.1] - 2026-12-26

### Fixed & Hardened
- Pure-stdlib 7z container reader (`open_ab.containers.sevenzip`): added EOS-free `LZMA1` stream decoding support for solid-block `.UDFB.7z` archives.
- PanelView Plus `.apa` / `.gfx` parser (`open_ab.parsers.hmi_pvplus`) and Red Lion Crimson 3.0 `.cd3` parser (`open_ab.parsers.hmi_crimson3`): hardened archive parsing, metadata extraction, and edge-case resilience.

### Added
- GitHub Actions CI workflow (`.github/workflows/ci.yml`: Python 3.11 & 3.12, `ruff check .`, `pytest -q`, `python3 -m open_ab --version`).
- GitHub Pages deployment workflow (`.github/workflows/pages.yml`: builds deterministic `web/demos/` via `scripts/build_demos.py` and deploys `web/`).
- Expanded `README.md` to full sibling parity (`open-awl` / `open-zap` / `open-smc2`), including Live Demo badge, compact Supported Formats matrix, unified `v0.10.0` web shell documentation, and standardized Disclaimers & Notices.

## [0.3.0] - 2026-12-26

### Added
- All 5 HMI family parsers (`open_ab.parsers`):
  - `hmi_pvplus.py`: PanelView Plus `.apa` / `.gfx` with chunked FactoryTalk View LZSS unpacking, `Settings` (`0x57`/`0x67`/`0x6f`), `Contents` screen dimensions (`*NI` `EOF-90` / `*KI` `EOF-66`), `<6f affine> + 01000000 01000000 + <4H RECT>` widget extraction, `ls00000409` UTF-16LE caption pool, and synthetic builders.
  - `hmi_optix.py`: FactoryTalk Optix `.optix` / `Nodes/**/*.yaml` 4-hop `RAEtherNetIPTag` -> `Station` -> `CommDriver` -> PLC tag cross-linking and 4-layer SVG P&ID geometry extraction.
  - `hmi_pb32.py`: PanelBuilder32 `.PBA` (OLE2 `SUMMARY`, `TAGS_AND_DEVICES`, `MSGTXT`, `SCREENVIEWS`, `OBJECTS`), `.PVA` (`HWCFG` + CP850 runtime strings/alarms), and PanelView 800 `.cha` 80-byte plaintext header guard (`OA004`).
  - `hmi_crimson3.py`: Full Red Lion Crimson 3.0 `.cd3` LZF page, widget, dimension, and PLC tag extraction.
- Chunked FTView LZSS helper (`decompress_ftview_lzss_chunked`) in `open_ab.containers.lzss_ftview`.
- ISA-101.01 HMI & 4-layer P&ID SVG renderer (`open_ab.ladder.svg_hmi`) with `assert_no_hmi_overlaps` geometry checks.
- IEC 61131-3 PLCopen TC6 XML v2.01 exporter (`open_ab.exporters.plcopen_xml`) and deterministic `export.zip` bundle exporter (`open_ab.exporters.bundle_export`), wired into CLI (`--format plcopen`, `--format zip`).
- Upgraded cross-reference (`open_ab.analysis.xref`) with Rockwell `{[Shortcut]Tag}` normalization and Drive cross-references, plus refined `OA006` unresolved HMI tag checks.
- Completed all 5 clean-room synthetic English demos (`01`–`05`): added Demo 2 (`02_water_treatment_optix.zip`) and Demo 5 (`05_palletizer_hmi_cell.zip`), and updated `open-ab demos` to emit all 5 demos.
- Upgraded `html_dossier.py` with embedded HMI SVGs, `PLCopen XML` tab, `Copy PNG` (`2×` HiDPI canvas with inline `44px` header crop/restore), ST `Copy` + `Download .st`, Compact sidebar layout, bilingual `EN | ES`, and `postMessage` sync.
- GitHub Pages Pyodide web shell (`web/index.html`, `web/styles.css`, `web/app.js`) with `v0.10.0` 3-part toolbar parity, `scripts/build_demos.py`, and pure-stdlib headless Chromium visual verification gate (`scripts/visual_verify.py`).

## [0.2.0] - 2026-12-26

### Added
- CCW Micro800 parser (`open_ab.parsers.ccw_micro800`) supporting `.ccwarc` archives (`Project.ccwsln`, `.stf` ST and `#info= QLD` QuickLD, `LogicalValues.csv`, PanelView 800 `Library.pvc` + 80-byte `.cha` header guard, embedded `.iuux` drives), standalone `.zip` UDFBs, and pure-stdlib `.UDFB.7z` archives.
- PowerFlex 525 OPC ZIP-in-ZIP `.iuux` parser (`open_ab.parsers.drive_pf525`) with hex parameter scaling, English `.dlf` names/groups, and `build_pf525_iuux_bytes` synthetic builder, plus PowerFlex 40P `.csf` parser (`open_ab.parsers.drive_pf40p`).
- ISA-101.01 FBD SVG renderer (`open_ab.ladder.svg_fbd`) for `.L5X`, `.L5K`, and `.ACD` FBD routines with `44px` header banner, orthogonal wire routing, and zero-overlap geometry checks.
- Extended IR (`DriveParamDiff.group`, `DriveParamDiff.units`, `DriveUnitInfo.rating`), Section 3g flattened `drive_diffs`, enhanced `OA005` safety/start-source/speed-reference VFD override checks, `drives_diff.csv` parity columns, and FBD SVG embedding in `html_dossier.py`.
- Clean-room synthetic Demo 4 (`04_grain_silo_micro850.ccwarc`) with `GrainSilo_M850`, QuickLD + ST UDFB, PV800 `2711R-T7T` metadata, and two OPC ZIP-in-ZIP PowerFlex 525 drives (`Auger_VFD.iuux`, `Elevator_VFD.iuux`).

## [0.1.0] - 2026-12-26

### Added
- Repository scaffolding with pure Python `>=3.11` stdlib-only runtime (`dependencies = []`) and `open-ab` CLI entry point.
- Byte-for-byte synced `docs/design_guidelines.md` matching sibling suite (`open-awl`, `open-zap`, `open-smc2`).
- Unified intermediate representation (`open_ab.ir.model`) with dataclasses for controllers, tasks (including `SafetyTask`), programs, routines (`RLL`, `ST`, `FBD`, `SFC`), rungs, tags, AOIs, hardware nodes, motion axes, drive units/diffs, HMI screens/widgets, cross-references, and lint diagnostics.
- Pure-stdlib binary container primitives (`open_ab.containers`):
  - `ole2.py`: OLE2 CFB reader (DIFAT, FAT, MiniFAT, MiniStream) with synthetic writer.
  - `faircom.py`: `.ACD` footer TOC reader (`528 B` stride + gzip) and FairCom `0xFAFA` record walker (`tot_len` includes 10-byte header).
  - `lzf.py`: pure-Python LZF decompressor with Crimson 3 `.cd3` 22-byte prefix support.
  - `lzss_ftview.py`: chunked FactoryTalk View LZSS decompressor.
  - `sevenzip.py`: pure-stdlib `lzma` 7z solid-block reader (Copy, LZMA1, LZMA2).
- Phase 1 parsers (`open_ab.parsers`):
  - `logix_l5x.py`: Studio 5000 `.L5X` (`Controller`, `AddOnInstructionDefinition`, `Routine`, `Rung` with optional `TargetName`).
  - `logix_acd.py`: Studio 5000 `.ACD` (`Comps.Dat` v12–v20/v21/v24–v37, `SbRegion.Dat` `Rung NT` + v18 `0xFAFA` fallback, `Nameless.Dat` ST/FBD, wrapped-region `OA004` guard).
  - `logix_l5k.py`: RSLogix 5000 plain-text `.L5K` (`IE_VER := 2.2+`, incl. `FBD_ROUTINE`).
  - `slc_rss.py`: RSLogix 500 OLE2 `.RSS` `CIns` decoder with 57 mapped opcodes (incl. timebase-split timers).
  - `slc_text.py`: RSLogix 500 `.SLC` neutral-text + `.SY5` symbols (+ bundled Crimson 3 `.cd3` stub).
  - `detector.py`: magic-byte and extension dispatcher with `.zip` bundle support.
- Unified neutral-text ladder AST (`open_ab.ladder.neutral_ladder`) and ISA-101.01 / IEC 61131-3 SVG renderer (`open_ab.ladder.svg_ladder`) with `MIN_LAD_WIDTH = 960` and zero-overlap geometry assertions.
- Static analysis (`open_ab.analysis`): cross-reference engine, lint rules `OA001`–`OA006`, and hardware/motion inventory.
- Exporters (`open_ab.exporters`): JSON IR, CSV (`tags.csv`, `hardware.csv`, `xref.csv`), and standalone ISA-101.01 HTML dossier.
- CLI (`open_ab.cli`): `--version`, `inspect`, `export`, `lint`, `demos`.
- Clean-room synthetic demo generator (`open_ab.demos.generator`) producing Demo 1 (`01_bottling_line_logix.L5X`) and Demo 3 (`03_kiln_furnace_slc500.zip`), with hooks for Demos 2, 4, and 5.
