# Security Policy

## Threat Model & Privacy Guarantee

`open-ab` is designed for **offline, read-only** inspection of Allen-Bradley / Rockwell Automation PLC, HMI, Motion, Safety, and Drive archives:

- **Zero network calls:** The CLI and Python library never contact external servers, send telemetry, or auto-update.
- **Zero writes to source archives:** Input files (`.ACD`, `.L5X`, `.L5K`, `.RSS`, `.SLC`, `.SY5`, `.ccwarc`, `.zip`, `.7z`, `.apa`, `.mer`, `.gfx`, `.vpd`, `.pba`, `.pva`, `.cha`, `.cd3`, `.csf`, `.iuux`) are opened strictly read-only.
- **100% client-side browser app:** The live GitHub Pages inspector executes inside Pyodide WebAssembly directly in your browser. Uploaded files **never leave your device**, and temporary `/input/` files written to Pyodide's virtual filesystem are unlinked in a `finally` block after parsing.
- **Bounded archive decompression (`open_ab/containers/limits.py`):** To protect against decompression bombs and zip-flood inputs, gzip and ZIP extraction enforce strict caps:
  - `128 MiB` maximum per decompressed stream or ZIP member (`MAX_DECOMPRESSED_BYTES`)
  - `256 MiB` maximum total decompressed bytes per ZIP archive (`MAX_ZIP_TOTAL_BYTES`)
  - `10,000` maximum members per ZIP archive (`MAX_ZIP_MEMBERS`)
- **Strict XML / HTML / SVG escaping:** Control characters illegal in XML 1.0 are stripped and all dynamic text is escaped when emitting SVG diagrams, standalone HTML dossiers, PLCopen TC6 XML, and `.L5X` exports.
- **Clean-room handling of protected archives:** Studio 5000 v24+ `.ACD` files wrapped with the `aa 96 aa 0a` protected payload envelope, Studio 5000 View Designer `.vpd` AES-GCM encrypted archives, and encrypted PanelView 800 `.cha` payloads are **not** decrypted or bypassed; `open-ab` emits an `OA004` diagnostic and extracts only cleartext metadata (and, for `.vpd`, the cleartext manifest/asset inventory).
- **Zero runtime dependencies:** Only the Python 3.11+ standard library is used at runtime (with `lzma` imported lazily for `.7z` support in minimal Pyodide environments), minimizing supply-chain exposure.

## Supported Versions

| Version | Supported |
| --- | --- |
| `0.6.x` | Yes (latest `0.6.3`) |
| `< 0.6.0` | No (upgrade to latest release) |

## Reporting a Vulnerability

Please **do not** open a public GitHub issue for security vulnerabilities.

Instead, report vulnerabilities privately through **GitHub Security Advisories**:
1. Open the repository's **Security** tab on GitHub.
2. Click **Report a vulnerability** to open a private draft advisory.
3. Include a minimal synthetic reproduction (for example, a small crafted XML/ZIP/gzip snippet or isolated record bytes).

## Handling Confidential Plant Backups

Never attach real customer, OEM, or production plant backups (`.ACD`, `.L5X`, `.RSS`, `.ccwarc`, `.apa`, `.mer`, etc.) to public issues, pull requests, or discussions. If you need help diagnosing a parsing or rendering issue, share only an anonymized or synthetic minimal snippet.
