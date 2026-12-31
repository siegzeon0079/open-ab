(function() {
  "use strict";

  const PYODIDE_URL = "https://cdn.jsdelivr.net/pyodide/v0.27.5/full/pyodide.js";

  const I18N = {
    en: {
      privacy: "100% Local in Your Browser (WebAssembly) — Files Never Leave Your Device",
      layoutClassic: "Classic",
      layoutCompact: "Compact",
      toggleTheme: "Toggle Theme",
      demosLabel: "DEMOS",
      demoPlaceholder: "Instant Demos...",
      exportPlaceholder: "Export...",
      exportL5x: "Export L5X (.L5X)",
      dropTitle: "Drop an Allen-Bradley archive (.L5X, .ACD, .RSS, .ccwarc, .apa, .vpd, .zip), or click to select",
      footer: "open-ab is an independent clean-room MIT project not affiliated with Rockwell Automation, Red Lion, or PLCopen. All trademarks belong to their respective owners.",
      errLoadManifest: "Failed to load demos/manifest.json",
      errLoadDemo: "Failed to load demo dossier",
      errPyodideCdn: "Could not load Pyodide runtime from CDN.",
      errFetchPkg: "Could not fetch demos/open_ab.zip",
      errLocalParse: "Local parse failed",
      errDownload: "Download failed"
    },
    es: {
      privacy: "100% Local en tu Navegador (WebAssembly) — Sin subir archivos",
      layoutClassic: "Clásico",
      layoutCompact: "Compacto",
      toggleTheme: "Cambiar Tema",
      demosLabel: "DEMOS",
      demoPlaceholder: "Demos rápidos...",
      exportPlaceholder: "Exportar...",
      exportL5x: "Exportar L5X (.L5X)",
      dropTitle: "Arrastra un archivo Allen-Bradley (.L5X, .ACD, .RSS, .ccwarc, .apa, .vpd, .zip), o haz clic",
      footer: "open-ab es un proyecto independiente MIT (clean-room) sin afiliación con Rockwell Automation, Red Lion ni PLCopen. Todas las marcas pertenecen a sus dueños.",
      errLoadManifest: "No se pudo cargar demos/manifest.json",
      errLoadDemo: "No se pudo cargar el dossier de demo",
      errPyodideCdn: "No se pudo cargar el entorno Pyodide desde la CDN.",
      errFetchPkg: "No se pudo descargar demos/open_ab.zip",
      errLocalParse: "Error de análisis local",
      errDownload: "Error de descarga"
    }
  };

  let lang = (() => {
    try { return localStorage.getItem("open-ab-lang") === "es" ? "es" : "en"; } catch (_) { return "en"; }
  })();
  let theme = (() => {
    try { return localStorage.getItem("open-ab-theme") === "dark" ? "dark" : "light"; } catch (_) { return "light"; }
  })();
  let layout = (() => {
    try { return localStorage.getItem("open-ab-layout") === "compact" ? "compact" : "classic"; } catch (_) { return "classic"; }
  })();

  let manifest = null;
  let pyodideReady = null;
  let loadSeq = 0;
  let currentViewerBlobUrl = null;
  let currentExports = null; // { name, html, json, plcopen, zipB64, urls }

  const viewer = document.getElementById("viewer");
  const demoSelect = document.getElementById("demo-select");
  const exportSelect = document.getElementById("export-select");
  const errBanner = document.getElementById("error-banner");

  function showError(msg) {
    if (!msg) {
      errBanner.textContent = "";
      errBanner.classList.remove("visible");
      return;
    }
    errBanner.textContent = msg;
    errBanner.classList.add("visible");
  }

  function syncIframe() {
    try {
      if (viewer.contentWindow) {
        viewer.contentWindow.postMessage({ lang, theme, layout }, "*");
      }
    } catch (_) {}
  }

  function setViewerHtml(htmlText) {
    if (currentViewerBlobUrl) {
      URL.revokeObjectURL(currentViewerBlobUrl);
      currentViewerBlobUrl = null;
    }
    const blob = new Blob([htmlText], { type: "text/html;charset=utf-8" });
    currentViewerBlobUrl = URL.createObjectURL(blob);
    viewer.src = currentViewerBlobUrl;
  }

  function populateDemoOptions() {
    if (!manifest || !Array.isArray(manifest.demos)) return;
    const prev = demoSelect.value;
    demoSelect.innerHTML = "";
    const placeholder = document.createElement("option");
    placeholder.value = "";
    placeholder.disabled = true;
    placeholder.setAttribute("data-i18n", "demoPlaceholder");
    placeholder.textContent = I18N[lang].demoPlaceholder;
    demoSelect.appendChild(placeholder);

    manifest.demos.forEach((d) => {
      const opt = document.createElement("option");
      opt.value = d.id;
      opt.textContent = lang === "es" ? d.label_es : d.label_en;
      if (d.id === prev) opt.selected = true;
      demoSelect.appendChild(opt);
    });
    if (!demoSelect.value && manifest.demos.length > 0) {
      demoSelect.value = manifest.demos[0].id;
    }
  }

  function applyUi() {
    document.documentElement.lang = lang;
    document.documentElement.setAttribute("data-theme", theme);
    document.documentElement.setAttribute("data-layout", layout);

    const dict = I18N[lang];
    document.querySelectorAll("[data-i18n]").forEach((el) => {
      const key = el.getAttribute("data-i18n");
      if (dict[key]) el.textContent = dict[key];
    });
    document.querySelectorAll("[data-layout-btn]").forEach((btn) => {
      btn.classList.toggle("active", btn.getAttribute("data-layout-btn") === layout);
    });
    document.querySelectorAll("[data-lang-btn]").forEach((btn) => {
      btn.classList.toggle("active", btn.getAttribute("data-lang-btn") === lang);
    });
    if (manifest) populateDemoOptions();
    syncIframe();
  }

  function downloadBlob(blob, filename) {
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  function downloadBase64Zip(b64, filename) {
    const bin = atob(b64);
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    downloadBlob(new Blob([bytes], { type: "application/zip" }), filename);
  }

  async function loadManifest() {
    const resp = await fetch("demos/manifest.json?v=" + Date.now(), { cache: "no-store" });
    if (!resp.ok) throw new Error(I18N[lang].errLoadManifest + " (" + resp.status + ")");
    manifest = await resp.json();
    populateDemoOptions();
  }

  async function loadDemoById(demoId) {
    if (!manifest) return;
    const entry = manifest.demos.find((d) => d.id === demoId);
    if (!entry) return;
    const seq = ++loadSeq;
    showError("");
    try {
      const v = encodeURIComponent(manifest.build_hash || "dev");
      const resp = await fetch(entry.html + "?v=" + v, { cache: "no-store" });
      if (seq !== loadSeq) return;
      if (!resp.ok) {
        showError(I18N[lang].errLoadDemo + ": " + entry.html);
        return;
      }
      const htmlText = await resp.text();
      if (seq !== loadSeq) return;
      setViewerHtml(htmlText);
      currentExports = {
        name: entry.id,
        urls: {
          html: entry.html + "?v=" + v,
          json: entry.json + "?v=" + v,
          l5x: (entry.l5x || ("demos/" + entry.id + ".L5X")) + "?v=" + v,
          plcopen: entry.plcopen + "?v=" + v,
          zip: entry.export_zip + "?v=" + v
        }
      };
      exportSelect.disabled = false;
      exportSelect.value = "";
    } catch (err) {
      if (seq === loadSeq) {
        showError(err && err.message ? err.message : String(err));
      }
    }
  }

  async function ensurePyodide() {
    if (pyodideReady) return pyodideReady;
    pyodideReady = (async () => {
      try {
        await new Promise((resolve, reject) => {
          const s = document.createElement("script");
          s.src = PYODIDE_URL;
          s.onload = resolve;
          s.onerror = () => reject(new Error(I18N[lang].errPyodideCdn));
          document.head.appendChild(s);
        });
        const py = await window.loadPyodide();
        try {
          await py.loadPackage("lzma");
        } catch (err) {
          console.warn("Optional Pyodide 'lzma' package could not be loaded (.7z archives unavailable):", err);
        }
        const pkgHash = manifest ? manifest.pkg_hash : "dev";
        const pkgResp = await fetch("demos/open_ab.zip?v=" + encodeURIComponent(pkgHash), { cache: "no-store" });
        if (!pkgResp.ok) throw new Error(I18N[lang].errFetchPkg);
        const pkgBuf = new Uint8Array(await pkgResp.arrayBuffer());
        py.FS.writeFile("/open_ab.zip", pkgBuf);
        await py.runPythonAsync(`
import sys, zipfile
with zipfile.ZipFile("/open_ab.zip", "r") as zf:
    zf.extractall("/pkg")
if "/pkg" not in sys.path:
    sys.path.insert(0, "/pkg")
`);
        return py;
      } catch (err) {
        pyodideReady = null;
        throw err;
      }
    })();
    return pyodideReady;
  }

  async function handleUserFile(file) {
    const seq = ++loadSeq;
    showError("");
    let py = null;
    let inPath = null;
    try {
      py = await ensurePyodide();
      if (seq !== loadSeq) return;
      const buf = new Uint8Array(await file.arrayBuffer());
      if (seq !== loadSeq) return;
      const safeName = file.name.replace(/[^A-Za-z0-9_.-]+/g, "_");
      inPath = "/input/" + safeName;
      py.FS.mkdirTree("/input");
      py.FS.writeFile(inPath, buf);
      py.globals.set("INPUT_PATH", inPath);

      const resJson = await py.runPythonAsync(`
import json
from pathlib import Path
from open_ab.parsers.detector import parse_file
from open_ab.exporters.html_dossier import export_html_dossier

_CURRENT_IR = parse_file(Path(INPUT_PATH))
html_doc = export_html_dossier(_CURRENT_IR)
json.dumps({
    "name": Path(INPUT_PATH).stem,
    "html": html_doc,
})
`);
      const res = JSON.parse(resJson);
      if (seq !== loadSeq) return;
      currentExports = { name: res.name, html: res.html, lazyPy: true };
      demoSelect.value = "";
      exportSelect.disabled = false;
      exportSelect.value = "";
      setViewerHtml(res.html);
    } catch (err) {
      if (seq === loadSeq) {
        showError(I18N[lang].errLocalParse + ": " + (err && err.message ? err.message : String(err)));
      }
    } finally {
      if (py && inPath) {
        try { py.FS.unlink(inPath); } catch (_) {}
      }
    }
  }

  async function generateLazyExport(kind) {
    const py = await ensurePyodide();
    py.globals.set("EXPORT_KIND", kind);
    return await py.runPythonAsync(`
import base64
from pathlib import Path
from open_ab.exporters.json_export import export_json
from open_ab.exporters.l5x_export import export_l5x
from open_ab.exporters.plcopen_xml import export_plcopen_xml
from open_ab.exporters.bundle_export import export_zip_bundle

if EXPORT_KIND == "json":
    _out = export_json(_CURRENT_IR)
elif EXPORT_KIND == "l5x":
    _out = export_l5x(_CURRENT_IR)
elif EXPORT_KIND == "plcopen":
    _out = export_plcopen_xml(_CURRENT_IR)
elif EXPORT_KIND == "zip":
    _zip_path = Path("/out_export.zip")
    export_zip_bundle(_CURRENT_IR, _zip_path)
    _out = base64.b64encode(_zip_path.read_bytes()).decode("ascii")
    try:
        _zip_path.unlink()
    except OSError:
        pass
else:
    _out = ""
_out
`);
  }

  exportSelect.addEventListener("change", async (ev) => {
    const kind = ev.target.value;
    ev.target.value = "";
    if (!kind || !currentExports) return;
    const base = currentExports.name || "open_ab";
    try {
      if (currentExports.urls && currentExports.urls[kind]) {
        const resp = await fetch(currentExports.urls[kind], { cache: "no-store" });
        if (!resp.ok) throw new Error(I18N[lang].errDownload + ": " + resp.status);
        const blob = await resp.blob();
        const extMap = { html: "_dossier.html", json: ".json", l5x: ".L5X", plcopen: ".plcopen.xml", zip: "_export.zip" };
        downloadBlob(blob, base + (extMap[kind] || ""));
      } else if (kind === "html" && currentExports.html) {
        downloadBlob(new Blob([currentExports.html], { type: "text/html;charset=utf-8" }), base + "_dossier.html");
      } else if (currentExports.lazyPy) {
        const payload = await generateLazyExport(kind);
        if (kind === "json") {
          downloadBlob(new Blob([payload], { type: "application/json;charset=utf-8" }), base + ".json");
        } else if (kind === "l5x") {
          downloadBlob(new Blob([payload], { type: "application/xml;charset=utf-8" }), base + ".L5X");
        } else if (kind === "plcopen") {
          downloadBlob(new Blob([payload], { type: "application/xml;charset=utf-8" }), base + ".plcopen.xml");
        } else if (kind === "zip") {
          downloadBase64Zip(payload, base + "_export.zip");
        }
      } else if (kind === "json" && currentExports.json) {
        downloadBlob(new Blob([currentExports.json], { type: "application/json;charset=utf-8" }), base + ".json");
      } else if (kind === "l5x" && currentExports.l5x) {
        downloadBlob(new Blob([currentExports.l5x], { type: "application/xml;charset=utf-8" }), base + ".L5X");
      } else if (kind === "plcopen" && currentExports.plcopen) {
        downloadBlob(new Blob([currentExports.plcopen], { type: "application/xml;charset=utf-8" }), base + ".plcopen.xml");
      } else if (kind === "zip" && currentExports.zipB64) {
        downloadBase64Zip(currentExports.zipB64, base + "_export.zip");
      }
    } catch (err) {
      showError(err && err.message ? err.message : String(err));
    }
  });

  demoSelect.addEventListener("change", (ev) => {
    if (ev.target.value) loadDemoById(ev.target.value);
  });

  document.querySelectorAll("[data-layout-btn]").forEach((btn) => {
    btn.addEventListener("click", () => {
      layout = btn.getAttribute("data-layout-btn") === "compact" ? "compact" : "classic";
      try { localStorage.setItem("open-ab-layout", layout); } catch (_) {}
      applyUi();
    });
  });

  document.querySelectorAll("[data-lang-btn]").forEach((btn) => {
    btn.addEventListener("click", () => {
      lang = btn.getAttribute("data-lang-btn") === "es" ? "es" : "en";
      try { localStorage.setItem("open-ab-lang", lang); } catch (_) {}
      applyUi();
    });
  });

  document.getElementById("btn-theme").addEventListener("click", () => {
    theme = theme === "dark" ? "light" : "dark";
    try { localStorage.setItem("open-ab-theme", theme); } catch (_) {}
    applyUi();
  });

  const dropzone = document.getElementById("dropzone");
  const fileInput = document.getElementById("file-input");
  dropzone.addEventListener("click", () => fileInput.click());
  dropzone.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      fileInput.click();
    }
  });
  fileInput.addEventListener("change", () => {
    const file = fileInput.files && fileInput.files[0];
    fileInput.value = "";
    if (file) handleUserFile(file);
  });
  dropzone.addEventListener("dragover", (e) => { e.preventDefault(); dropzone.classList.add("dragover"); });
  dropzone.addEventListener("dragleave", () => dropzone.classList.remove("dragover"));
  dropzone.addEventListener("drop", (e) => {
    e.preventDefault();
    dropzone.classList.remove("dragover");
    const file = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
    if (file) handleUserFile(file);
  });

  viewer.addEventListener("load", syncIframe);
  window.addEventListener("message", (ev) => {
    if (ev.data && ev.data.type === "open-ab-ready") syncIframe();
  });

  applyUi();
  const startupLoadSeq = loadSeq;
  loadManifest()
    .then(() => {
      if (loadSeq === startupLoadSeq && manifest && manifest.demos && manifest.demos.length > 0) {
        return loadDemoById(manifest.demos[0].id);
      }
      return undefined;
    })
    .catch((err) => {
      if (loadSeq === startupLoadSeq) {
        showError(err && err.message ? err.message : String(err));
      }
    });
})();
