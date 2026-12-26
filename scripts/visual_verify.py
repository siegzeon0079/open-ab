"""Pure-stdlib headless Chromium visual verification gate (1368x768).

Serves ``web/`` locally on an ephemeral port, launches headless Chrome/Chromium
with ``--remote-debugging-port``, drives it over a minimal stdlib RFC 6455
WebSocket CDP client, and asserts across all 5 demos and 5 modes
(Light, Dark, ES, Classic, Compact):
- 0 JS exceptions and 0 console errors
- 0px horizontal overflow on outer shell and inner dossier
- Correct theme / lang / layout / Export... / Exportar... state
- Embedded footer deduplication
- Positive SVG viewBox bounds and 0 out-of-bounds SVG text overflows
"""

from __future__ import annotations

import base64
import functools
import hashlib
import http.server
import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = REPO_ROOT / "web"
VIEWPORT_W = 1368
VIEWPORT_H = 768

_CHECK_SCRIPT = """
(async () => {
  const wait = (ms) => new Promise(r => setTimeout(r, ms));
  const mode = __MODE_JSON__;
  const demoId = __DEMO_ID_JSON__;

  // Set demo if needed
  const demoSel = document.getElementById("demo-select");
  if (demoSel && demoSel.value !== demoId) {
    demoSel.value = demoId;
    demoSel.dispatchEvent(new Event("change", { bubbles: true }));
    await wait(250);
  }

  // Wait for iframe document to finish loading
  const iframe = document.getElementById("viewer");
  for (let i = 0; i < 40; i++) {
    try {
      if (iframe && iframe.contentDocument && iframe.contentDocument.readyState === "complete" &&
          iframe.contentDocument.body && iframe.contentDocument.body.children.length > 0) {
        break;
      }
    } catch (_) {}
    await wait(50);
  }

  // Apply mode toggles via UI controls
  const curTheme = document.documentElement.getAttribute("data-theme");
  if (mode.theme !== curTheme) {
    document.getElementById("btn-theme").click();
  }
  const curLayout = document.documentElement.getAttribute("data-layout");
  if (mode.layout !== curLayout) {
    document.getElementById("btn-layout-" + mode.layout).click();
  }
  const curLang = document.documentElement.lang;
  if (mode.lang !== curLang) {
    document.getElementById("btn-lang-" + mode.lang).click();
  }
  await wait(120);

  const errors = [];
  const docEl = document.documentElement;
  if (docEl.scrollWidth > window.innerWidth + 1) {
    errors.push(`Outer horizontal overflow: scrollWidth=${docEl.scrollWidth} > innerWidth=${window.innerWidth}`);
  }
  for (const sel of ["header", ".subbar", "footer"]) {
    const el = document.querySelector(sel);
    if (el && el.scrollWidth > el.clientWidth + 2) {
      errors.push(`Shell element overflow (${sel}): scrollWidth=${el.scrollWidth} > clientWidth=${el.clientWidth}`);
    }
  }

  // Verify toolbar state
  const exportSel = document.getElementById("export-select");
  const expectedExport = mode.lang === "es" ? "Exportar..." : "Export...";
  if (!exportSel || exportSel.options[0].textContent.trim() !== expectedExport) {
    errors.push(`Unexpected export placeholder: got=${exportSel ? exportSel.options[0].textContent : "missing"} expected=${expectedExport}`);
  }
  if (docEl.getAttribute("data-theme") !== mode.theme) {
    errors.push(`Outer theme mismatch: ${docEl.getAttribute("data-theme")} != ${mode.theme}`);
  }
  if (docEl.getAttribute("data-layout") !== mode.layout) {
    errors.push(`Outer layout mismatch: ${docEl.getAttribute("data-layout")} != ${mode.layout}`);
  }
  if (docEl.lang !== mode.lang) {
    errors.push(`Outer lang mismatch: ${docEl.lang} != ${mode.lang}`);
  }

  // Inspect iframe
  const iDoc = iframe.contentDocument;
  const iWin = iframe.contentWindow;
  if (!iDoc || !iDoc.body) {
    errors.push("Missing iframe document");
    return { ok: false, errors, svgCount: 0 };
  }
  if (iDoc.documentElement.getAttribute("data-theme") !== mode.theme) {
    errors.push(`Inner theme mismatch: ${iDoc.documentElement.getAttribute("data-theme")} != ${mode.theme}`);
  }
  if (iDoc.documentElement.getAttribute("data-layout") !== mode.layout) {
    errors.push(`Inner layout mismatch: ${iDoc.documentElement.getAttribute("data-layout")} != ${mode.layout}`);
  }
  const innerFooter = iDoc.querySelector(".footer");
  if (innerFooter && iWin.getComputedStyle(innerFooter).display !== "none") {
    errors.push("Embedded inner footer should be hidden");
  }

  let svgCount = 0;
  function auditVisibleSvgs(label) {
    iDoc.querySelectorAll("svg").forEach((svg, idx) => {
      const rect = svg.getBoundingClientRect();
      if (rect.width <= 0 || rect.height <= 0) return;
      svgCount++;
      const vb = svg.getAttribute("viewBox");
      if (!vb) {
        errors.push(`SVG missing viewBox (${label} #${idx})`);
        return;
      }
      const parts = vb.trim().split(/[\\s,]+/).map(Number);
      if (parts.length !== 4 || parts[2] <= 0 || parts[3] <= 0) {
        errors.push(`Invalid SVG viewBox (${label} #${idx}): ${vb}`);
        return;
      }
      const [vx, vy, vw, vh] = parts;
      svg.querySelectorAll("text").forEach((txt) => {
        if (txt.closest("g.svg-hdr") && svg.dataset.hdrCropped === "1") return;
        try {
          const bb = txt.getBBox();
          if (bb.width === 0 && bb.height === 0) return;
          if (bb.x < vx - 2 || bb.y < vy - 2 || bb.x + bb.width > vx + vw + 2 || bb.y + bb.height > vy + vh + 2) {
            errors.push(`SVG text overflow (${label} #${idx}): "${txt.textContent.trim().slice(0,24)}" bbox=(${bb.x.toFixed(1)},${bb.y.toFixed(1)},${bb.width.toFixed(1)},${bb.height.toFixed(1)}) vb=${vb}`);
          }
        } catch (_) {}
      });
    });
  }

  auditVisibleSvgs("initial");

  // Also check HMI tab SVGs in classic mode
  if (mode.layout === "classic") {
    const hmiBtn = iDoc.querySelector('.tab-btn[data-tab="hmi"]');
    if (hmiBtn) {
      hmiBtn.click();
      await wait(60);
      auditVisibleSvgs("hmi-tab");
    }
    const logicBtn = iDoc.querySelector('.tab-btn[data-tab="logic"]');
    if (logicBtn) logicBtn.click();
  }

  return { ok: errors.length === 0, errors, svgCount };
})()
"""


class _MinimalWsClient:
    """Tiny pure-stdlib RFC 6455 WebSocket client for local Chrome DevTools Protocol."""

    def __init__(self, url: str) -> None:
        # Expect ws://127.0.0.1:<port>/<path>
        without_scheme = url.split("://", 1)[1]
        host_port, path = without_scheme.split("/", 1)
        host, port_str = host_port.split(":", 1)
        self._sock = socket.create_connection((host, int(port_str)), timeout=20.0)
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        req = (
            f"GET /{path} HTTP/1.1\r\n"
            f"Host: {host_port}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n"
        )
        self._sock.sendall(req.encode("ascii"))
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = self._sock.recv(4096)
            if not chunk:
                raise RuntimeError("WebSocket handshake closed unexpectedly")
            buf += chunk
        accept = base64.b64encode(
            hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode("ascii")).digest()
        ).decode("ascii")
        if accept.encode("ascii") not in buf:
            raise RuntimeError("WebSocket handshake failed Sec-WebSocket-Accept check")
        self._buf = buf.split(b"\r\n\r\n", 1)[1]
        self._msg_id = 0

    def _recv_exact(self, n: int) -> bytes:
        while len(self._buf) < n:
            chunk = self._sock.recv(65536)
            if not chunk:
                raise RuntimeError("WebSocket connection closed")
            self._buf += chunk
        out = self._buf[:n]
        self._buf = self._buf[n:]
        return out

    def send_text(self, text: str) -> None:
        payload = text.encode("utf-8")
        mask = os.urandom(4)
        header = bytearray([0x81])
        length = len(payload)
        if length < 126:
            header.append(0x80 | length)
        elif length < 65536:
            header.append(0x80 | 126)
            header.extend(struct.pack("!H", length))
        else:
            header.append(0x80 | 127)
            header.extend(struct.pack("!Q", length))
        header.extend(mask)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self._sock.sendall(bytes(header) + masked)

    def recv_json(self) -> dict[str, Any]:
        while True:
            b0, b1 = self._recv_exact(2)
            opcode = b0 & 0x0F
            length = b1 & 0x7F
            if length == 126:
                length = struct.unpack("!H", self._recv_exact(2))[0]
            elif length == 127:
                length = struct.unpack("!Q", self._recv_exact(8))[0]
            data = self._recv_exact(length)
            if opcode == 0x01:
                return json.loads(data.decode("utf-8"))
            if opcode == 0x08:
                raise RuntimeError("WebSocket closed by Chrome")
            if opcode == 0x09:
                # Pong
                mask = os.urandom(4)
                frame = bytearray([0x8A, 0x80 | len(data)])
                frame.extend(mask)
                frame.extend(bytes(b ^ mask[i % 4] for i, b in enumerate(data)))
                self._sock.sendall(bytes(frame))

    def call(self, method: str, params: dict[str, Any] | None = None, events: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        self._msg_id += 1
        cid = self._msg_id
        self.send_text(json.dumps({"id": cid, "method": method, "params": params or {}}))
        while True:
            msg = self.recv_json()
            if msg.get("id") == cid:
                if "error" in msg:
                    raise RuntimeError(f"CDP error in {method}: {msg['error']}")
                return msg.get("result", {})
            if events is not None and "method" in msg:
                events.append(msg)

    def close(self) -> None:
        try:
            self._sock.close()
        except OSError:
            pass


def _find_chrome() -> str:
    for name in ("google-chrome", "chromium", "chromium-browser"):
        found = shutil.which(name)
        if found:
            return found
    raise RuntimeError("No Chromium/Chrome executable found on PATH")


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        return


def main() -> int:
    manifest_path = WEB_DIR / "demos" / "manifest.json"
    if not manifest_path.exists():
        print("ERROR: web/demos/manifest.json missing. Run scripts/build_demos.py first.", file=sys.stderr)
        return 1
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    demo_ids = [d["id"] for d in manifest.get("demos", [])]
    if not demo_ids:
        print("ERROR: manifest contains no demos.", file=sys.stderr)
        return 1

    handler = functools.partial(_QuietHandler, directory=str(WEB_DIR))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    web_port = httpd.server_address[1]
    server_thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    server_thread.start()

    debug_port = _free_port()
    chrome_bin = _find_chrome()
    chrome = subprocess.Popen(
        [
            chrome_bin,
            "--headless=new",
            "--no-sandbox",
            "--disable-gpu",
            "--disable-dev-shm-usage",
            f"--window-size={VIEWPORT_W},{VIEWPORT_H}",
            f"--remote-debugging-port={debug_port}",
            "about:blank",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )

    ws: _MinimalWsClient | None = None
    failures: list[str] = []
    events: list[dict[str, Any]] = []
    try:
        ws_url = ""
        for _ in range(50):
            if chrome.poll() is not None:
                stderr = (chrome.stderr.read() if chrome.stderr else b"").decode("utf-8", errors="replace")
                raise RuntimeError(f"Chrome exited early ({chrome.returncode}): {stderr[:500]}")
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{debug_port}/json/list", timeout=1.0) as resp:
                    targets = json.loads(resp.read().decode("utf-8"))
                page_targets = [t for t in targets if t.get("type") == "page" and t.get("webSocketDebuggerUrl")]
                if page_targets:
                    ws_url = page_targets[0]["webSocketDebuggerUrl"]
                    break
            except OSError:
                time.sleep(0.1)
        if not ws_url:
            raise RuntimeError("Timed out waiting for Chrome DevTools WebSocket URL")

        ws = _MinimalWsClient(ws_url)
        ws.call("Runtime.enable", events=events)
        ws.call("Log.enable", events=events)
        ws.call("Page.enable", events=events)
        ws.call(
            "Emulation.setDeviceMetricsOverride",
            {"width": VIEWPORT_W, "height": VIEWPORT_H, "deviceScaleFactor": 1, "mobile": False},
            events=events,
        )
        ws.call("Page.navigate", {"url": f"http://127.0.0.1:{web_port}/index.html"}, events=events)
        time.sleep(0.8)

        modes = [
            {"name": "Light", "theme": "light", "lang": "en", "layout": "classic"},
            {"name": "Dark", "theme": "dark", "lang": "en", "layout": "classic"},
            {"name": "ES", "theme": "light", "lang": "es", "layout": "classic"},
            {"name": "Classic", "theme": "light", "lang": "en", "layout": "classic"},
            {"name": "Compact", "theme": "light", "lang": "en", "layout": "compact"},
        ]

        total_checks = 0
        for demo_id in demo_ids:
            for mode in modes:
                total_checks += 1
                expr = (
                    _CHECK_SCRIPT
                    .replace("__MODE_JSON__", json.dumps(mode))
                    .replace("__DEMO_ID_JSON__", json.dumps(demo_id))
                )
                res = ws.call(
                    "Runtime.evaluate",
                    {"expression": expr, "awaitPromise": True, "returnByValue": True},
                    events=events,
                )
                val = res.get("result", {}).get("value", {})
                ok = bool(val.get("ok"))
                svg_count = val.get("svgCount", 0)
                status = "PASS" if ok else "FAIL"
                print(f"[{status}] {demo_id} | {mode['name']} (svgs={svg_count})")
                if not ok:
                    for err in val.get("errors", ["Unknown failure"]):
                        msg = f"{demo_id} [{mode['name']}]: {err}"
                        print(f"       - {msg}")
                        failures.append(msg)

        for ev in events:
            method = ev.get("method", "")
            params = ev.get("params", {})
            if method == "Runtime.exceptionThrown":
                desc = params.get("exceptionDetails", {}).get("text", "JS exception")
                failures.append(f"JS exception: {desc}")
            elif method == "Log.entryAdded":
                entry = params.get("entry", {})
                if entry.get("level") == "error":
                    txt = entry.get("text", "")
                    if "favicon.ico" in txt:
                        continue
                    failures.append(f"Console/Log error: {txt}")

        print(f"\nVisual verify summary: {total_checks} checks across {len(demo_ids)} demos, {len(failures)} failure(s).")
    finally:
        if ws is not None:
            ws.close()
        chrome.terminate()
        try:
            chrome.wait(timeout=5)
        except subprocess.TimeoutExpired:
            chrome.kill()
        httpd.shutdown()

    if failures:
        print("Failures:", file=sys.stderr)
        for f in failures:
            print(f"  - {f}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
