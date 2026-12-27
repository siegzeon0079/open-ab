# Contributing to open-ab

Thank you for contributing to `open-ab`! This project is an independent, clean-room, zero-dependency Python 3.11+ toolkit.

## Local Development Setup

```bash
git clone https://github.com/siegzeon0079/open-ab.git
cd open-ab
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

## Verification Checks

Before opening a pull request, run the full verification gate:

```bash
# Lint with ruff
.venv/bin/ruff check .

# Run the unit and regression test suite
.venv/bin/pytest -q

# Rebuild deterministic synthetic demos and cache-busted web shell hashes
.venv/bin/python3 scripts/build_demos.py

# Headless Chromium visual verification (25 checks across 5 demos & 5 modes)
.venv/bin/python3 scripts/visual_verify.py

# End-to-end CLI + Pyodide WASM smoke test (12 checks)
.venv/bin/python3 scripts/smoke_test.py

# Confirm design guidelines stay byte-for-byte identical with open-awl
cmp -s docs/design_guidelines.md ../open-awl/docs/design_guidelines.md
```

Runtime code under `open_ab/` must remain **zero-dependency** (Python 3.11+ standard library only, with `lzma` imported lazily) so it runs identically on CLI and inside Pyodide WebAssembly.

## Clean-Room & Privacy Rules

To protect contributors and plant owners, every contribution **must** follow these rules:

1. **Never commit proprietary or confidential data:** Do not commit real `.ACD`, `.L5X`, `.L5K`, `.RSS`, `.ccwarc`, `.apa`, `.mer`, `.gfx`, `.pba`, `.pva`, `.cha`, `.cd3`, `.csf`, `.iuux`, or `.7z` archives, `Samples/`, vendor binaries, or client-identifying strings.
2. **No hardcoded local paths:** Keep tests, scripts, and docs free of machine-specific user paths.
3. **Synthetic fixtures only:** When adding unit tests for new instructions, binary layouts, or HMI widget types, construct minimal synthetic fixtures programmatically in test code.
4. **No decryption or bypass:** Protected/encrypted vendor envelopes (e.g., Studio 5000 v24+ `aa 96 aa 0a` payloads and encrypted `.cha` files) must emit `OA004` and stay metadata-only.

## Keeping Documentation in Sync

When adding features, CLI flags, linter rules, or changing format coverage:

- Update both `README.md` (English) and `README.es.md` (Spanish).
- Add an entry to `CHANGELOG.md`.
- Update `docs/architecture.md` if module boundaries, binary offsets, or renderer contracts change.
- Do **not** edit `docs/design_guidelines.md` in isolation — keep it byte-for-byte identical across the sibling suite.

## Pull Request Checklist

- [ ] `.venv/bin/ruff check .` passes with zero errors.
- [ ] `.venv/bin/pytest -q` passes 100%.
- [ ] `.venv/bin/python3 scripts/visual_verify.py` and `.venv/bin/python3 scripts/smoke_test.py` pass when UI/demo/SVG code changes.
- [ ] Zero new runtime dependencies added to `open_ab/`.
- [ ] No proprietary project files, sample filenames, or customer tags included.
- [ ] `README.md`, `README.es.md`, and `CHANGELOG.md` updated when user-facing behavior changes.
