# Changelog

All notable changes to `open-ab` are documented in this file.
This project adheres to [Semantic Versioning 2.0.0](https://semver.org/spec/v2.0.0.html).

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
