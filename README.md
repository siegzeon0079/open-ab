# open-ab

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python >=3.11](https://img.shields.io/badge/Python-%3E%3D3.11-blue.svg)](pyproject.toml)
[![Dependencies: Zero](https://img.shields.io/badge/Dependencies-Zero-brightgreen.svg)](pyproject.toml)

Clean-room, zero-dependency Python 3.11+ offline inspector for Allen-Bradley / Rockwell Automation PLC, HMI, Motion, Safety, and Drive archives. Built to sibling parity with `open-awl`, `open-zap`, and `open-smc2`.

## Phase 3 (`v0.3.0`) Supported Formats

- **Studio 5000 / RSLogix 5000:** `.L5X` (`Controller`, `AddOnInstructionDefinition`, `Routine`, `Rung`), `.ACD` (`v12`–`v37` `Comps.Dat`, `SbRegion.Dat`, `Nameless.Dat` ST/FBD), `.L5K` (`IE_VER := 2.2+`, incl. `FBD_ROUTINE`).
- **RSLogix 500:** `.RSS` (OLE2 `CIns` 57-opcode decoder with timebase-split timers), `.SLC` neutral-text + `.SY5` symbol tables.
- **CCW Micro800 & Drives:** `.ccwarc` (QuickLD `.stf`, ST UDFBs, `LogicalValues.csv`, PanelView 800 `Library.pvc` + `.cha` header guard, embedded PowerFlex 525 `.iuux`), `.zip` / `.UDFB.7z` UDFBs, PowerFlex 525 `.iuux` (OPC ZIP-in-ZIP diff), and PowerFlex 40P `.csf`.
- **All 5 HMI Families:** PanelView Plus (`.apa` / `.gfx`, chunked LZSS + `ls00000409`), FactoryTalk Optix (`.optix` / `.yaml`, 4-hop `RAEtherNetIPTag` + 4-layer SVG P&ID), PanelBuilder32 (`.PBA` OLE2 / `.PVA` CP850), PanelView 800 (`.cha` 80-byte guard), and Red Lion Crimson 3.0 (`.cd3` LZF).
- **Container primitives:** OLE2 CFB, FairCom `.ACD` / `0xFAFA`, LZF, FactoryTalk View chunked LZSS, and pure-stdlib 7z solid-block (`LZMA1` / `LZMA2`).

## Installation

```bash
pip install -e ".[dev]"
```

## CLI Usage

```bash
# Print version (open-ab 0.3.0)
open-ab --version
python3 -m open_ab --version

# Generate all 5 clean-room synthetic demos (01 through 05)
python3 -m open_ab demos --out /tmp/open_ab_demos

# Inspect an archive or demo
python3 -m open_ab inspect /tmp/open_ab_demos/01_bottling_line_logix.L5X
python3 -m open_ab inspect /tmp/open_ab_demos/02_water_treatment_optix.zip
python3 -m open_ab inspect /tmp/open_ab_demos/05_palletizer_hmi_cell.zip

# Run static lint checks (OA001-OA006)
python3 -m open_ab lint /tmp/open_ab_demos/01_bottling_line_logix.L5X

# Export standalone ISA-101.01 HTML dossier, JSON IR, PLCopen XML, CSV bundle, or export.zip
python3 -m open_ab export /tmp/open_ab_demos/01_bottling_line_logix.L5X -o out/dossier.html --format html
python3 -m open_ab export /tmp/open_ab_demos/01_bottling_line_logix.L5X -o out/project.json --format json
python3 -m open_ab export /tmp/open_ab_demos/01_bottling_line_logix.L5X -o out/plcopen.xml --format plcopen
python3 -m open_ab export /tmp/open_ab_demos/01_bottling_line_logix.L5X -o out/csv --format csv
python3 -m open_ab export /tmp/open_ab_demos/01_bottling_line_logix.L5X -o out/export.zip --format zip

# Build web/demos/ for the GitHub Pages Pyodide shell & run visual verification gate
python3 scripts/build_demos.py
python3 scripts/visual_verify.py
```

## Static PLC Linter (`OA001`–`OA006`)

| Rule | Severity | Description |
| --- | --- | --- |
| `OA001` | `ERROR` | Duplicate destructive coil write (`OTE`) to the same tag/address. |
| `OA002` | `WARNING` | Latch/unlatch imbalance (`OTL` without matching `OTU`, or vice versa). |
| `OA003` | `WARNING` | Unused tag defined in controller/program scope with no references. |
| `OA004` | `INFO` | Wrapped/protected `.ACD` region detected (`aa 96 aa 0a ... UiU`); graceful fallback used. |
| `OA005` | `WARNING` | Non-default drive safety or communication parameter override detected. |
| `OA006` | `WARNING` | Unresolved HMI tag reference not found in controller tag table. |

## Development & Tests

```bash
ruff check .
pytest -q
```

## Disclaimers & Notices

### Trademark & Non-Affiliation Disclaimer

`open-ab` is an independent, clean-room open-source project and is **not affiliated with, endorsed by, or sponsored by Rockwell Automation, Inc., Red Lion Controls, Inc., or PLCopen**.

Allen-Bradley, Rockwell Automation, Studio 5000, RSLogix, RSLogix 500, ControlLogix, GuardLogix, CompactLogix, Micro800, MicroLogix, SLC 500, PowerFlex, Kinetix, PanelView, PanelBuilder32, FactoryTalk, FactoryTalk View, FactoryTalk Optix, and Connected Components Workbench are trademarks of Rockwell Automation, Inc. Red Lion and Crimson are trademarks of Red Lion Controls, Inc. PLCopen is a trademark of PLCopen.

### Engineering & Industrial Safety Disclaimer

`open-ab` is a read-only offline inspection, documentation, linting, and migration-assistance tool provided **"as is"** under the [MIT License](LICENSE). It is **not safety-rated**; all PLC logic, safety tasks, motion parameters, drive configurations, and tag mappings must be verified in official vendor engineering software before commissioning on live industrial machinery.

### Clean-Room & Privacy Notice

`open-ab` is MIT clean-room software with zero telemetry, zero external Python runtime dependencies, and no vendor binaries or proprietary archives committed. All demos and test fixtures are 100% original synthetic artifacts generated programmatically in Python.

### AI-Assisted Development

`open-ab` was designed, implemented, tested, and documented with the assistance of AI-assisted software engineering tools under human direction, review, and verification.

## License

MIT — see [LICENSE](LICENSE).
