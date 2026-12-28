# Allen-Bradley / Rockwell Programming & Analysis Guide (`open-ab`)

> **Clean-room notice:** All instruction mappings, HMI binding patterns, lint rules, and cross-reference behaviors below are verified directly against `open_ab/analysis/`, `open_ab/parsers/`, and `open_ab/ladder/`.

---

## 1. Instruction & Language Mapping Across PLC Families

`open-ab` normalizes programs and routines into a unified `ProjectIR` (`open_ab/ir/model.py`).

### Studio 5000 / RSLogix 5000 (`.L5X`, `.L5K`, `.ACD`)

| Language | IR Representation | Notes |
| :--- | :--- | :--- |
| `RLL` (Ladder Logic) | `RoutineInfo.rungs` (`RungInfo.neutral_text`) | Logix call syntax `OP(arg1, arg2)` (e.g., `XIC(Start)`, `OTE(Motor)`, `TON(T1, ?, ?)`). Branching uses `BST`/`NXB`/`BND`. |
| `ST` (Structured Text) | `RoutineInfo.st_lines` | Strips `//` line comments, `(* ... *)` block comments, and `'...'` string literals during xref analysis. Supports `:=` assignments, AOI calls, and structured keywords (`IF`, `ELSIF`, `ELSE`, `FOR`, `WHILE`, `REPEAT`, `CASE`). |
| `FBD` (Function Block Diagram) | `RoutineInfo.fbd_elements` | Elements carry `type`/`kind`, `operand`/`tag`/`target`, `inputs`, `outputs`, and optional `access`. `IREF` → `READ`, `OREF` → `WRITE`, blocks → `CALL`. |
| `SFC` (Sequential Function Chart) | `RoutineInfo.sfc` | Structured `steps` (with `actions`, `qualifier`, and optional ST `body`) and `transitions` (with optional `condition` expression). |

### RSLogix 500 — SLC 500 & MicroLogix (`.RSS`, `.SLC`, `.SY5`)

- Processor families inferred from catalog prefix in `slc_rss.py`:
  - `1761-`, `1762-`, `1763-`, `1764-`, `1766-` → `"MicroLogix"`
  - Otherwise (e.g., `1747-`) → `"SLC 500"`
- Neutral-text rungs use whitespace-delimited `SOR ... EOR` format (e.g., `SOR XIC I:0/0 TON T4:0 0.01 500 0 EOR`).
- `SLC_OPCODES` maps **57** binary opcodes (including timebase-split timers and MicroLogix instructions):
  - **Bit & Program Control:** `XIC` (`0x01`), `XIO` (`0x02`), `OTE` (`0x03`), `OTL` (`0x04`), `OTU` (`0x05`), `OSR` (`0x06`), `JSR` (`0x07`), `SBR` (`0x08`), `RET/AFI/NOP` (`0x09`), `JMP` (`0x0A`), `LBL` (`0x0B`).
  - **Timers & Counters:** `CTU` (`0x0C`), `CTD` (`0x0D`), `TOF` 0.01s (`0x0E`), `TON` 0.01s (`0x0F`), `RTO` 0.01s (`0x10`), `RES` (`0x11`), `RTO/TOF` 1.0s (`0x54`), `TON` 1.0s (`0x56`), `TON` 0.001s (`0xA7`).
  - **Compare:** `EQU` (`0x12`), `NEQ` (`0x13`), `LES` (`0x14`), `LEQ` (`0x15`), `GRT` (`0x16`), `GEQ` (`0x17`), `LIM` (`0x18`), `MEQ` (`0x19`).
  - **Math & Logical:** `ADD` (`0x1A`), `SUB` (`0x1B`), `MUL` (`0x1C`), `DIV` (`0x1D`), `CLR` (`0x1E`), `SQR` (`0x1F`), `NEG` (`0x20`), `NOT` (`0x21`), `OR` (`0x22`), `AND` (`0x23`), `XOR` (`0x24`).
  - **Move / File / Sequencer / Shift / FIFO:** `MOV` (`0x25`), `MVM` (`0x26`), `COP` (`0x27`), `FLL` (`0x28`), `SQO` (`0x29`), `SQC` (`0x2A`), `BSL` (`0x2C`), `BSR` (`0x2D`), `FFL` (`0x2E`), `FFU` (`0x2F`), `TOD` (`0x30`), `FRD` (`0x31`), `PID` (`0x32`), `SCP` (`0x33`).
  - **MicroLogix Extensions:** `MSG` (`0x9C`), `CPW` (`0xAE`), `RCP` (`0xB0`), `LCD` (`0xB2`).
- `RSS_CINS_OPCODES` maps the distinct MFC `CArchive` `CIns` opcode IDs embedded inside `PROGRAM FILES/OBJECTDATA` (e.g., `0x39` = `XIC`, `0x3A` = `XIO`, `0x2F` = `OTE`, `0x30` = `OTL`, `0x31` = `OTU`, `0xAB` = `ONS`, `0x1B` = `ABS`).

### Connected Components Workbench — Micro800 (`.ccwarc`, `.udfb.7z`, UDFB `.zip`)

- `ccw_micro800.py` normalizes Quick Ladder (`QLD`) syntax into neutral `RLL` rungs:
  - Rung headers/footers: `SOR [r,c] (*...*)` / `EOR [r,c]`.
  - Function blocks: `FB [r,c] (*type*)(*inst*)(pin: arg, ...)`. Rail FBs (`_QLD_RAIL_FBS`): `R_TRIG`, `F_TRIG`, `TON`, `TOF`, `CTU`, `CTD`.
  - Comparisons (`_QLD_CMP_MAP`): `=` → `EQU`, `<>` → `NEQ`, `<` → `LES`, `<=` → `LEQ`, `>` → `GRT`, `>=` → `GEQ`.
  - Math (`_QLD_MATH_MAP`): `+` → `ADD`, `-` → `SUB`, `*` → `MUL`, `/` → `DIV`.
- Structured text (`.stf`), XML (`.isaxml`), and `Summary.xml` UDFB definitions are also extracted as programs / `AoiInfo` blocks.

---

## 2. PanelView Plus / FactoryTalk View ME Tag Bindings (`hmi_pvplus.py`)

`open_ab/parsers/hmi_pvplus.py`, `open_ab/analysis/xref.py`, and `open_ab/analysis/lint.py` share the same core tag expression regex:

```python
r"\{(?:::)?\[[^\]]+\](?:Program:[^.}]+?\.)?([^}\s]+)\}"
```

Supported forms:
- **Controller-scope shortcut binding:** `{[PLC]Motor_Run}` → `Motor_Run`
- **Program-scope shortcut binding:** `{::[PLC]Program:Station1.Val}` → `Val`
- **Embedded string caption variable:** `/*S:0 {[PLC]Recipe.Name}*/` → `Recipe.Name`
- **Embedded numeric caption variable:** `/*N:9 {::[PLC]Program:Station1.Val} NOFILL DP:3*/` → `Val`

`normalize_rockwell_hmi_tag()` strips the enclosing `{...}`, optional `::`, `[Shortcut]`, and optional `Program:<name>.` prefix so HMI references resolve cleanly against PLC tags in `xref` and `OA006`.

---

## 3. Static Diagnostics (`open_ab/analysis/lint.py`)

`run_lint(ir)` executes **OA001–OA006** using the project's cross-reference table:

| Code | Severity | Scope / Trigger |
| :--- | :--- | :--- |
| `OA001` | `ERROR` | **Duplicate destructive `OTE` coil** on the same scoped tag. Scope resolution checks AOI prefix (`AOI:<name>`), program-scoped tags in `ir.tags`, and controller-scoped tags (`ctrl_tags`) so identical local tag names in separate programs or AOIs do **not** produce false positives. |
| `OA002` | `WARNING` | **`OTL`/`OTU` latch-unlatch imbalance:** a tag is written with `OTL` without a matching `OTU`, or `OTU` without a matching `OTL`. |
| `OA003` | `INFO` | **Unused tag:** declared in `ir.tags` but neither the tag name, normalized base tag, address, nor an alias pointing to it appears in `xref`. |
| `OA004` | `WARNING` / `INFO` | **Protected / metadata-only archive or region:** preserves parser-emitted `OA004` diagnostics (`.acd` v24+ `aa 96 aa 0a` wrapped streams, `.vpd` AES-encrypted `ViewProject.h2.db`, `.cha` 80-byte header-only guard, `.rss` with no decodable instruction stream) and also emits warnings for entries in `ir.metadata["wrapped_regions"]`. |
| `OA005` | `WARNING` | **Drive safety or communication override:** non-default parameter value in `drive.diffs` whose category is in `{safety, comm, comms, communication, communications, network, ethernet, fieldbus}` or whose name/number matches safety/comm keywords (`safety`, `sto`, `safe torque`, `comm`, `ethernet`, `ip addr`, `subnet`, `gateway`, `baud`, `node addr`, `fault action`, `start source`, `speed reference`). |
| `OA006` | `WARNING` | **Unresolved HMI tag reference:** HMI widget/screen tag reference (after normalizing `{[Shortcut]...}`) does not match any known tag name/address, motion axis, or drive name. When paired with a PLC (`ir.programs` or `ir.aois`), `HMI_TagDB` entries without an address are excluded from known keys. |

---

## 4. Cross-Reference (`xref`) Extraction (`open_ab/analysis/xref.py`)

`build_xref(ir)` produces `list[CrossRefEntry]` across all available sources:

- **Pre-existing `XRefs.Dat` entries** (from `.ACD`) are preserved and deduplicated by `(tag.lower(), location.lower(), access.upper())`.
- **RLL (`source="RLL"`):**
  - Handles both Logix `OP(arg1, arg2)` and SLC/RSLogix 500 token-stream syntax (`SOR ... EOR`).
  - Access classification:
    - `CALL`: `JSR` (target arg 0), `SBR`, `FOR`, and calls to known `aoi_names`.
    - `WRITE`: operand `0` of `_WRITE_SINGLE_OP` (`OTE`, `OTL`, `OTU`, `RES`, `CLR`, `TON`, `TOF`, `RTO`, `CTU`, `CTD`, motion commands `MSO`/`MSF`/`MAM`/`MAJ`/`MAS`/`MAH`/`MAW`/`MAR`/`MAFR`/`MGS`, `SQO`); destination operand of `_DEST_LAST_OP` (`COP`/`CPS`/`CPW`/`FLL` index `1`, `SCP` index `5`, `MOV`/`ABS`/`NEG`/`NOT`/`SQR` last operand, arithmetic/bitwise last operand, `CPT` index `0`).
    - `READ`: all other operand positions.
- **ST (`source="ST"`):** strips comments/strings; LHS of `:=` → `WRITE`, calls to `aoi_names` → `CALL`, matching `known_tags` (or base tag before `.`) → `READ`.
- **FBD (`source="FBD"`):** `OREF` / `access=="WRITE"` → `WRITE`, `IREF` / `access=="READ"` → `READ`, other blocks → `CALL`; also extracts `inputs` (`READ`) and `outputs` (`WRITE`).
- **SFC (`source="SFC"`):** steps and actions emit `WRITE` (`STEP`, `ACTION:<qualifier>`, `:=`), action ST bodies and transition conditions emit `READ` (`ACTION_ST`, `TRANSITION`, `CONDITION`).
- **HMI (`source="HMI"`):** normalizes `{[Shortcut]Tag}` bindings; emits `READ` at `HMI:<screen>:<widget>` (or `HMI:<screen>` for screen-level tags not already emitted on a widget).
- **Drive (`source="DRIVE"`):** emits `WRITE` (`VFD_PARAM`) for each override in `drive.diffs` and `READ` (`VFD_TAG`) for tags sharing the drive's base prefix.
