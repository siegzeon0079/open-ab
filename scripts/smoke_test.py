"""Clean-room smoke test suite for open-ab (CLI + Pyodide drop-zone + optional --live).

Uses ONLY synthetic in-memory/temporary fixtures (zero vendor files).
Reuses the pure-stdlib headless Chromium CDP helpers from ``scripts/visual_verify.py``.

Usage:
    python3 scripts/smoke_test.py          # CLI + local Pyodide drop-zone
    python3 scripts/smoke_test.py --live   # Also verify live GitHub Pages deployment
"""

from __future__ import annotations

import argparse
import functools
import http.server
import json
import re
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))

from visual_verify import _find_chrome, _free_port, _MinimalWsClient, _QuietHandler

from open_ab import __version__
from open_ab.containers.faircom import build_acd_bytes
from open_ab.demos.generator import generate_demo_1, generate_demo_4

WEB_DIR = REPO_ROOT / "web"
LIVE_URL = "https://siegzeon0079.github.io/open-ab/"


def _build_synthetic_v15_acd() -> bytes:
    """Create a tiny clean-room v15 .ACD archive with 1 program, 1 routine, and 1 rung."""

    def _comp(obj_id: int, parent_id: int, name: str, class_id: int) -> bytes:
        pl = bytearray(0x68)
        struct.pack_into("<I", pl, 8, obj_id)
        struct.pack_into("<I", pl, 12, parent_id)
        enc = name.encode("utf-16le")[:64]
        pl[0x10 : 0x10 + len(enc)] = enc
        struct.pack_into("<H", pl, 0x64, class_id)
        tot = 10 + len(pl)
        return b"\xfa\xfa" + struct.pack("<II", tot, tot) + bytes(pl)

    def _rung(rung_id: int, text: str) -> bytes:
        u16 = text.encode("utf-16le")
        pl = bytearray(0x33 + len(u16))
        struct.pack_into("<I", pl, 2, rung_id)
        pl[6:13] = b"Rung NT"
        struct.pack_into("<I", pl, 0x2F, len(u16))
        pl[0x33:] = u16
        tot = 10 + len(pl)
        return b"\xfa\xfa" + struct.pack("<II", tot, tot) + bytes(pl)

    prog_id, coll_id, rtn_id, rung_id = 0x300, 0x310, 0x401, 0x701
    comps = (
        _comp(prog_id, 0, "SmokeProg", 0x0002)
        + _comp(coll_id, prog_id, "RxRoutineCollection", 0x0009)
        + _comp(rtn_id, coll_id, "SmokeMain", 0x0003)
    )
    sb = _rung(rung_id, "XIC(StartIn)OTE(RunOut);")
    rl_hdr = bytearray(0x906)
    struct.pack_into("<H", rl_hdr, 0x2C, 22)
    rl_body = bytearray()
    for r_id, c_id, n_id in [(rtn_id, rtn_id, rung_id), (rtn_id, rung_id, 0xFFFFFFFF)]:
        slot = bytearray(22)
        struct.pack_into("<III", slot, 10, r_id, c_id, n_id)
        rl_body.extend(slot)
    taginfo = (
        b'<?xml version="1.0" encoding="utf-8"?>'
        b'<Controller Name="SmokeACDCtrl">'
        b'<Tag Name="StartIn" DataType="BOOL"/>'
        b'<Tag Name="RunOut" DataType="BOOL"/>'
        b"</Controller>"
    )
    return build_acd_bytes(
        {
            "Comps.Dat": comps,
            "SbRegion.Dat": sb,
            "RegnLink.Dat": bytes(rl_hdr) + bytes(rl_body),
            "TagInfo.XML": taginfo,
        },
        build_ver=3215,
        compress=True,
    )


def _run_cli(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "open_ab", *args],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def run_cli_smoke(tmp_dir: Path) -> list[tuple[str, bool, str]]:
    results: list[tuple[str, bool, str]] = []

    # 1. Version check
    ver = _run_cli(["--version"])
    expected_ver = f"open-ab {__version__}"
    ok = ver.returncode == 0 and ver.stdout.strip() == expected_ver
    results.append(("CLI --version", ok, ver.stdout.strip() or ver.stderr.strip()))

    # 2. Generate synthetic fixtures
    l5x_path = generate_demo_1(tmp_dir)
    ccw_path = generate_demo_4(tmp_dir)
    acd_path = tmp_dir / "smoke_v15.acd"
    acd_path.write_bytes(_build_synthetic_v15_acd())
    csf_path = tmp_dir / "smoke_pf40p.csf"
    csf_path.write_text(
        "[Parameter List]\nP036 = 2\nP038 = 3\nP039 = 5.0\n",
        encoding="utf-8",
    )

    for label, fixture in [
        ("L5X (LAD+FBD)", l5x_path),
        ("ACD v15", acd_path),
        ("CCW .ccwarc", ccw_path),
        ("PF40P .csf", csf_path),
    ]:
        out_dir = tmp_dir / f"out_{fixture.stem}"
        out_dir.mkdir(parents=True, exist_ok=True)
        errs: list[str] = []

        for fmt, filename in [
            ("html", "dossier.html"),
            ("l5x", "project.L5X"),
            ("plcopen", "plcopen.xml"),
            ("zip", "export.zip"),
        ]:
            target = out_dir / filename
            proc = _run_cli(["export", str(fixture), "-o", str(target), "--format", fmt])
            if proc.returncode != 0:
                errs.append(f"{fmt}: rc={proc.returncode} {proc.stderr.strip()}")
                continue
            if not target.exists() or target.stat().st_size == 0:
                errs.append(f"{fmt}: empty output")
                continue
            if fmt in ("l5x", "plcopen"):
                try:
                    ET.fromstring(target.read_text(encoding="utf-8"))
                except ET.ParseError as exc:
                    errs.append(f"{fmt}: invalid XML ({exc})")
            elif fmt == "zip":
                with zipfile.ZipFile(target) as zf:
                    names = set(zf.namelist())
                    if "dossier.html" not in names or "project.L5X" not in names:
                        errs.append(f"zip: missing entries ({sorted(names)[:5]})")

        results.append((f"CLI export {label}", not errs, "ok" if not errs else "; ".join(errs)))

    return results


def _cdp_eval(ws: _MinimalWsClient, expr: str, events: list[dict[str, Any]], *, await_promise: bool = True) -> Any:
    res = ws.call(
        "Runtime.evaluate",
        {"expression": expr, "returnByValue": True, "awaitPromise": await_promise},
        events=events,
    )
    if "exceptionDetails" in res:
        raise RuntimeError(f"JS exception: {res['exceptionDetails']}")
    return res.get("result", {}).get("value")


def run_pyodide_smoke(tmp_dir: Path) -> list[tuple[str, bool, str]]:
    results: list[tuple[str, bool, str]] = []

    index_html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    has_css_v = bool(re.search(r'href="styles\.css\?v=[0-9a-f]{8}"', index_html))
    has_js_v = bool(re.search(r'src="app\.js\?v=[0-9a-f]{8}"', index_html))
    results.append(
        (
            "Web cache-busting tags",
            has_css_v and has_js_v,
            f"css_v={has_css_v} js_v={has_js_v}",
        )
    )

    l5x_fixture = generate_demo_1(tmp_dir / "drop")
    acd_fixture = tmp_dir / "drop" / "smoke_drop_v15.acd"
    acd_fixture.write_bytes(_build_synthetic_v15_acd())

    port = _free_port()
    handler = functools.partial(_QuietHandler, directory=str(WEB_DIR))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    chrome_bin = _find_chrome()
    dbg_port = _free_port()
    proc = subprocess.Popen(
        [
            chrome_bin,
            "--headless=new",
            "--disable-gpu",
            "--no-sandbox",
            "--disable-dev-shm-usage",
            f"--remote-debugging-port={dbg_port}",
            "--window-size=1368,768",
            "about:blank",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    ws: _MinimalWsClient | None = None
    try:
        ws_url = ""
        for _ in range(50):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{dbg_port}/json/list", timeout=2) as resp:
                    targets = json.loads(resp.read().decode("utf-8"))
                    page = next((t for t in targets if t.get("type") == "page"), None)
                    if page and page.get("webSocketDebuggerUrl"):
                        ws_url = page["webSocketDebuggerUrl"]
                        break
            except (urllib.error.URLError, OSError, json.JSONDecodeError):
                time.sleep(0.1)
        if not ws_url:
            results.append(("Pyodide browser start", False, "Could not connect to Chromium CDP"))
            return results

        ws = _MinimalWsClient(ws_url)
        events: list[dict[str, Any]] = []
        ws.call("Page.enable", events=events)
        ws.call("Runtime.enable", events=events)
        ws.call("DOM.enable", events=events)

        url = f"http://127.0.0.1:{port}/index.html"
        ws.call("Page.navigate", {"url": url}, events=events)
        time.sleep(1.5)

        # Verify manifest loads and demo dropdown populated
        manifest_ok = _cdp_eval(
            ws,
            """(async () => {
                const r = await fetch("demos/manifest.json", {cache: "no-store"});
                if (!r.ok) return {ok: false, status: r.status};
                const m = await r.json();
                return {ok: Array.isArray(m.demos) && m.demos.length >= 5, count: (m.demos || []).length};
            })()""",
            events,
        )
        results.append(("Web manifest.json", bool(manifest_ok and manifest_ok.get("ok")), str(manifest_ok)))

        def _drop_and_wait(label: str, path: Path, expect_text: str) -> None:
            doc = ws.call("DOM.getDocument", {"depth": -1}, events=events)
            root_id = doc["root"]["nodeId"]
            q = ws.call("DOM.querySelector", {"nodeId": root_id, "selector": "#file-input"}, events=events)
            ws.call(
                "DOM.setFileInputFiles",
                {"nodeId": q["nodeId"], "files": [str(path)]},
                events=events,
            )
            parsed = _cdp_eval(
                ws,
                f"""(async () => {{
                    const expected = {json.dumps(expect_text)};
                    for (let i = 0; i < 180; i++) {{
                        const err = (document.getElementById("error-banner").textContent || "").trim();
                        if (err) return {{ok: false, err}};
                        const iframe = document.getElementById("viewer");
                        try {{
                            const iDoc = iframe && iframe.contentDocument;
                            const h1 = iDoc && iDoc.querySelector("h1");
                            if (h1 && h1.textContent.includes(expected)) {{
                                const svgs = iDoc.querySelectorAll("svg").length;
                                const bodyTxt = iDoc.body ? iDoc.body.textContent : "";
                                return {{ok: !bodyTxt.includes("Traceback"), h1: h1.textContent.trim(), svgs}};
                            }}
                        }} catch (_) {{}}
                        await new Promise(r => setTimeout(r, 250));
                    }}
                    return {{ok: false, err: "timeout waiting for " + expected}};
                }})()""",
                events,
            )
            results.append((label, bool(parsed and parsed.get("ok")), str(parsed)))

        # Drop .ACD v15 first (unique title, avoids matching auto-loaded Demo 1)
        _drop_and_wait("Pyodide drop .ACD v15", acd_fixture, "SmokeACDCtrl")
        _drop_and_wait("Pyodide drop .L5X", l5x_fixture, "BottlingLine_PLC")

        # Verify two-level segmented language switcher inside the rendered dossier
        toggle_res = _cdp_eval(
            ws,
            """(() => {
                const iDoc = document.getElementById("viewer")?.contentDocument;
                if (!iDoc) return {ok: false, err: "missing iframe document"};
                const bulk = iDoc.getElementById("bulk-view-toggle");
                if (!bulk) return {ok: false, err: "missing #bulk-view-toggle"};
                const cards = [...iDoc.querySelectorAll(".rung-card[data-native-view]")];
                if (!cards.length) return {ok: false, err: "no toggleable cards"};
                const before = cards.map(c => c.querySelector(".card-view.active")?.getAttribute("data-view"));
                bulk.querySelector('[data-bulk-view="st"]').click();
                const allSt = cards.every(c => c.querySelector(".card-view.active")?.getAttribute("data-view") === "st");
                bulk.querySelector('[data-bulk-view="fbd"]').click();
                const hasFbd = cards.some(c => c.querySelector(".card-view.active")?.getAttribute("data-view") === "fbd");
                bulk.querySelector('[data-bulk-view="default"]').click();
                const restored = JSON.stringify(before) === JSON.stringify(
                    cards.map(c => c.querySelector(".card-view.active")?.getAttribute("data-view"))
                );
                return {ok: allSt && hasFbd && restored, cards: cards.length, allSt, hasFbd, restored};
            })()""",
            events,
        )
        results.append(("Web segmented toggles", bool(toggle_res and toggle_res.get("ok")), str(toggle_res)))

        # Trigger L5X export in #export-select and confirm reset to placeholder
        exp_res = _cdp_eval(
            ws,
            """(async () => {
                const sel = document.getElementById("export-select");
                if (!sel) return {ok: false, err: "missing #export-select"};
                sel.value = "l5x";
                sel.dispatchEvent(new Event("change", {bubbles: true}));
                await new Promise(r => setTimeout(r, 150));
                const err = (document.getElementById("error-banner").textContent || "").trim();
                return {ok: sel.value === "" && !err, valueAfter: sel.value, err};
            })()""",
            events,
        )
        results.append(("Web #export-select L5X", bool(exp_res and exp_res.get("ok")), str(exp_res)))

        # Check collected CDP console errors / uncaught page errors
        console_errs = []
        for ev in events:
            m = ev.get("method")
            if m == "Runtime.exceptionThrown":
                console_errs.append(str(ev.get("params", {}).get("exceptionDetails", {}).get("text", "exception")))
            elif m == "Runtime.consoleAPICalled" and ev.get("params", {}).get("type") == "error":
                args = ev["params"].get("args", [])
                console_errs.append(" ".join(str(a.get("value", a.get("description", ""))) for a in args))
        results.append(("Web 0 console/page errors", not console_errs, "ok" if not console_errs else "; ".join(console_errs)[:160]))
    finally:
        if ws is not None:
            ws.close()
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        server.shutdown()
        server.server_close()

    return results


def run_live_smoke() -> list[tuple[str, bool, str]]:
    results: list[tuple[str, bool, str]] = []
    try:
        with urllib.request.urlopen(LIVE_URL, timeout=15) as resp:
            ok = resp.status == 200
            results.append(("Live index HTTP 200", ok, f"status={resp.status}"))
    except urllib.error.URLError as exc:
        results.append(("Live index HTTP 200", False, str(exc)))
        return results

    try:
        with urllib.request.urlopen(f"{LIVE_URL}demos/manifest.json", timeout=15) as resp:
            manifest = json.loads(resp.read().decode("utf-8"))
        demos = manifest.get("demos", [])
        results.append(("Live manifest.json", len(demos) == 5, f"demos={len(demos)}"))
    except (urllib.error.URLError, OSError, json.JSONDecodeError) as exc:
        results.append(("Live manifest.json", False, str(exc)))
        return results

    missing: list[str] = []
    for d in demos:
        url = f"{LIVE_URL}{d['html']}"
        try:
            with urllib.request.urlopen(url, timeout=15) as resp:
                if resp.status != 200:
                    missing.append(f"{d['id']}:{resp.status}")
        except (urllib.error.URLError, OSError) as exc:
            missing.append(f"{d['id']}:{exc}")
    results.append(("Live 5 demo dossiers", not missing, "5/5 HTTP 200" if not missing else "; ".join(missing)))
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="Clean-room smoke test suite for open-ab.")
    parser.add_argument("--live", action="store_true", help="Also verify the live GitHub Pages deployment.")
    args = parser.parse_args()

    all_results: list[tuple[str, bool, str]] = []
    with tempfile.TemporaryDirectory(prefix="open_ab_smoke_") as tmp:
        tmp_path = Path(tmp)
        all_results.extend(run_cli_smoke(tmp_path))
        all_results.extend(run_pyodide_smoke(tmp_path))
    if args.live:
        all_results.extend(run_live_smoke())

    failed = 0
    print("Smoke test summary:")
    for name, ok, detail in all_results:
        badge = "PASS" if ok else "FAIL"
        if not ok:
            failed += 1
        print(f"  [{badge}] {name:<30} {detail}")
    print(f"Total: {len(all_results) - failed}/{len(all_results)} passed, {failed} failure(s).")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
