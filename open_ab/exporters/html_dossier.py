"""Self-contained ISA-101.01 HTML dossier exporter (Classic & Compact, EN/ES, Light/Dark)."""

from __future__ import annotations

import html
import json
import re
from pathlib import Path

from open_ab import __version__
from open_ab.analysis.hardware import build_hardware_inventory
from open_ab.analysis.lint import run_lint
from open_ab.analysis.xref import build_xref
from open_ab.exporters.plcopen_xml import export_plcopen_xml
from open_ab.ir.model import CrossRefEntry, HmiScreenInfo, ProjectIR, RoutineInfo

_ST_TOKEN_RE = re.compile(
    r"(?P<cmt>//[^\n]*|\(\*.*?\*\))"
    r"|(?P<str>'[^']*')"
    r"|(?P<num>\b(?:TRUE|FALSE|T#[0-9_a-zA-Z.]+|\d+(?:\.\d+)?)\b)"
    r"|(?P<kw>\b(?:IF|THEN|ELSIF|ELSE|END_IF|FOR|TO|BY|DO|END_FOR|WHILE|END_WHILE|"
    r"REPEAT|UNTIL|END_REPEAT|CASE|OF|END_CASE|RETURN|EXIT|AND|OR|XOR|NOT|MOD|"
    r"VAR|END_VAR|VAR_INPUT|VAR_OUTPUT|VAR_IN_OUT)\b)"
    r"|(?P<op>:=|<=|>=|<>|[+\-*/=<>])",
    re.DOTALL,
)

_DOSSIER_CSS = """
:root, [data-theme="light"] {
  --bg-canvas: #ECEEF2;
  --bg-surface: #F7F8FA;
  --bg-elevated: #FFFFFF;
  --ink-primary: #1E242B;
  --ink-secondary: #525D6B;
  --border: #CFD5DE;
  --accent-active: #2563EB;
  --accent-active-bg: #DBEAFE;
  --accent-active-ink: #1D4ED8;
  --accent-error: #DC2626;
  --accent-error-bg: #FEE2E2;
  --accent-error-ink: #B91C1C;
  --accent-warn: #D97706;
  --accent-warn-bg: #FEF3C7;
  --accent-warn-ink: #B45309;
  --accent-info: #0369A1;
  --accent-info-bg: #E0F2FE;
  --accent-info-ink: #0369A1;
  --code-bg: #F1F3F6;
  --hover-bg: #F7F8FA;
  --font-ui: "Segoe UI", system-ui, -apple-system, Arial, sans-serif;
  --font-mono: ui-monospace, "Cascadia Code", Consolas, monospace;
  --svg-bg: #FFFFFF;
  --svg-hdr-bg: #E8EDF3;
  --svg-hdr-border: #CBD5E1;
  --svg-box: #FFFFFF;
  --svg-box-hdr: #E2E8F0;
  --svg-box-stroke: #525D6B;
  --svg-rail: #1E242B;
  --svg-wire: #525D6B;
  --svg-sym: #1E242B;
  --svg-sym-accent: #2563EB;
  --svg-var-lbl: #1E242B;
  --svg-pin-lbl: #525D6B;
  --svg-inst-lbl: #525D6B;
  --hl-kw: #0550AE;
  --hl-cmt: #6B7280;
  --hl-num: #9A3412;
  --hl-str: #116329;
  --hl-op: #953800;
}

[data-theme="dark"] {
  --bg-canvas: #1C2026;
  --bg-surface: #252B33;
  --bg-elevated: #2D3540;
  --ink-primary: #E2E6EC;
  --ink-secondary: #98A2B3;
  --border: #38414D;
  --accent-active: #2563EB;
  --accent-active-bg: rgba(37, 99, 235, 0.24);
  --accent-active-ink: #93C5FD;
  --accent-error: #DC2626;
  --accent-error-bg: rgba(220, 38, 38, 0.22);
  --accent-error-ink: #FCA5A5;
  --accent-warn: #D97706;
  --accent-warn-bg: rgba(217, 119, 6, 0.22);
  --accent-warn-ink: #FCD34D;
  --accent-info: #0369A1;
  --accent-info-bg: rgba(3, 105, 161, 0.24);
  --accent-info-ink: #93C5FD;
  --code-bg: #161A20;
  --hover-bg: #333C48;
  --svg-bg: #2D3540;
  --svg-hdr-bg: #252B33;
  --svg-hdr-border: #38414D;
  --svg-box: #252B33;
  --svg-box-hdr: #333C48;
  --svg-box-stroke: #98A2B3;
  --svg-rail: #CBD5E1;
  --svg-wire: #98A2B3;
  --svg-sym: #E2E6EC;
  --svg-sym-accent: #60A5FA;
  --svg-var-lbl: #E2E6EC;
  --svg-pin-lbl: #98A2B3;
  --svg-inst-lbl: #93C5FD;
  --hl-kw: #79C0FF;
  --hl-cmt: #8B949E;
  --hl-num: #FDBA74;
  --hl-str: #7EE787;
  --hl-op: #FFA657;
}

* { box-sizing: border-box; }
html, body { margin: 0; padding: 0; overflow-x: hidden; }
body {
  font-family: var(--font-ui);
  font-size: 14px;
  line-height: 1.5;
  background: var(--bg-canvas);
  color: var(--ink-primary);
}
.mono { font-family: var(--font-mono); }
.num { font-variant-numeric: tabular-nums; text-align: right; }
.hidden { display: none !important; }

.dossier-header {
  position: sticky;
  top: 0;
  z-index: 20;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding: 8px 18px;
  background: var(--bg-surface);
  border-bottom: 1px solid var(--border);
}
.header-left h1 {
  margin: 0;
  font-size: 20px;
  font-weight: 700;
  letter-spacing: 0.01em;
}
.header-meta {
  font-size: 12px;
  color: var(--ink-secondary);
}
.kpi-strip {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.kpi-pill {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  height: 26px;
  padding: 0 10px;
  font-size: 12px;
  font-weight: 600;
  border-radius: 4px;
  border: 1px solid var(--border);
  background: var(--bg-elevated);
  color: var(--ink-primary);
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}
.kpi-err { background: var(--accent-error-bg); border-color: var(--accent-error); color: var(--accent-error-ink); }
.kpi-warn { background: var(--accent-warn-bg); border-color: var(--accent-warn); color: var(--accent-warn-ink); }
.kpi-info { background: var(--accent-info-bg); border-color: var(--accent-info); color: var(--accent-info-ink); }
[data-theme="dark"] .kpi-err { border-color: #EF4444; }
[data-theme="dark"] .kpi-warn { border-color: #F59E0B; }
[data-theme="dark"] .kpi-info { border-color: #38BDF8; }

.header-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}
.filter-input {
  height: 28px;
  min-width: 220px;
  padding: 0 10px;
  font-family: inherit;
  font-size: 12px;
  border-radius: 4px;
  border: 1px solid var(--border);
  background: var(--bg-elevated);
  color: var(--ink-primary);
}
.btn {
  font-family: inherit;
  font-size: 12px;
  font-weight: 600;
  line-height: 1.2;
  padding: 5px 10px;
  border-radius: 4px;
  border: 1px solid var(--border);
  background: var(--bg-elevated);
  color: var(--ink-primary);
  cursor: pointer;
  white-space: nowrap;
}
.btn:hover { border-color: var(--accent-active); }
.btn-primary,
[data-theme="dark"] .btn-primary {
  background: #2563EB;
  border-color: #2563EB;
  color: #FFFFFF;
}

.tab-bar {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 0 14px;
  background: var(--bg-surface);
  border-bottom: 1px solid var(--border);
  overflow-x: auto;
}
.tab-btn {
  font-family: inherit;
  font-size: 13px;
  font-weight: 600;
  line-height: 1.3;
  padding: 8px 12px;
  border: 0;
  border-bottom: 2px solid transparent;
  background: transparent;
  color: var(--ink-secondary);
  cursor: pointer;
  white-space: nowrap;
}
.tab-btn:hover { color: var(--ink-primary); }
.tab-btn.active {
  color: var(--accent-active-ink);
  border-bottom-color: var(--accent-active);
}

.tab-panel { display: none; padding: 12px; }
.tab-panel.active { display: block; }

.explorer-grid {
  display: grid;
  grid-template-columns: 260px minmax(0, 1fr);
  gap: 12px;
  align-items: start;
}
@media (max-width: 900px) {
  .explorer-grid { grid-template-columns: 1fr; }
}

.card {
  background: var(--bg-elevated);
  border: 1px solid var(--border);
  border-radius: 6px;
  overflow: hidden;
  min-width: 0;
}
.explorer-title {
  font-size: 11px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  padding: 8px 12px;
  background: var(--bg-surface);
  color: var(--ink-secondary);
  border-bottom: 1px solid var(--border);
}
.explorer-group {
  font-size: 11px;
  font-weight: 700;
  color: var(--ink-secondary);
  padding: 8px 10px 3px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
}
.explorer-item {
  width: 100%;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 7px 10px;
  border: 0;
  border-left: 3px solid transparent;
  background: transparent;
  color: var(--ink-primary);
  font-family: inherit;
  font-size: 13px;
  font-weight: 400;
  text-align: left;
  cursor: pointer;
}
.explorer-item:hover { background: var(--hover-bg); }
.explorer-item.active {
  border-left-color: var(--accent-active);
  background: var(--accent-active-bg);
  color: var(--accent-active-ink);
  font-weight: 600;
}
[data-theme="dark"] .explorer-item.active { color: var(--ink-primary); }
.lang-badge {
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.03em;
  text-transform: uppercase;
  padding: 2px 6px;
  border-radius: 4px;
  border: 1px solid var(--border);
  background: var(--bg-surface);
  color: var(--ink-secondary);
  flex-shrink: 0;
}

.pane-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px;
  padding: 8px 14px;
  min-height: 44px;
  background: var(--bg-surface);
  border-bottom: 1px solid var(--border);
}
.pane-title { font-size: 14px; font-weight: 700; }
.pane-body { padding: 10px 12px; display: flex; flex-direction: column; gap: 10px; }

.routine-view { display: none; }
.routine-view.active { display: block; }

.rung-card {
  border: 1px solid var(--border);
  border-radius: 4px;
  overflow: hidden;
  background: var(--bg-elevated);
}
.rung-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 6px 12px;
  font-size: 13px;
  line-height: 1.3;
  background: var(--bg-surface);
  border-bottom: 1px solid var(--border);
}
.rung-head-actions {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}
.seg-toggle {
  display: inline-flex;
  border: 1px solid var(--border);
  border-radius: 4px;
  overflow: hidden;
  flex-shrink: 0;
}
.seg-btn {
  background: var(--bg-elevated);
  color: var(--ink-primary);
  border: 0;
  border-right: 1px solid var(--border);
  padding: 4px 10px;
  font-family: inherit;
  font-size: 12px;
  font-weight: 600;
  line-height: 1.2;
  cursor: pointer;
  white-space: nowrap;
}
.seg-btn:last-child { border-right: 0; }
.seg-btn:hover:not(.active) { background: var(--hover-bg); }
.seg-btn.active { background: #2563EB; color: #FFFFFF; }
.seg-btn:disabled { opacity: 0.45; cursor: not-allowed; }
.bulk-view-toggle {
  margin-left: auto;
  align-self: center;
  margin-top: 4px;
  margin-bottom: 4px;
  max-width: 100%;
}
.bulk-view-toggle .seg-btn {
  padding: 3px 8px;
}
.bulk-view-toggle.hidden { display: none; }
.card-view { display: none; }
.card-view.active { display: block; }
.rung-card.view-st .btn-copy-png { display: none; }
.rung-comment { color: var(--ink-secondary); font-weight: 400; margin-left: 6px; }
.rung-svg-wrap { padding: 8px 10px; overflow-x: auto; background: var(--bg-elevated); }
.rung-svg-wrap svg.lad-svg { width: 100%; height: auto; display: block; }
.rung-svg-wrap svg.wide-svg { width: auto; min-width: 100%; max-width: none; height: auto; display: block; }
.rung-svg-wrap svg.fbd-svg,
.rung-svg-wrap svg.hmi-svg { max-width: 100%; height: auto; display: block; }

pre.code-well {
  margin: 0;
  padding: 12px 14px;
  background: var(--code-bg);
  color: var(--ink-primary);
  font-family: var(--font-mono);
  font-size: 13px;
  line-height: 1.5;
  overflow-x: auto;
}
.hl-kw { color: var(--hl-kw); font-weight: 600; }
.hl-cmt { color: var(--hl-cmt); font-style: italic; }
.hl-num { color: var(--hl-num); }
.hl-str { color: var(--hl-str); }
.hl-op { color: var(--hl-op); }

.table-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 8px 14px;
  min-height: 44px;
  background: var(--bg-surface);
  border-bottom: 1px solid var(--border);
}
.sub-band {
  font-size: 11px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  padding: 8px 12px;
  background: var(--bg-surface);
  color: var(--ink-secondary);
  border-bottom: 1px solid var(--border);
}
.sub-band.spaced { border-top: 1px solid var(--border); }

.table-wrap { overflow-x: auto; }
table.data-table { width: 100%; border-collapse: collapse; }
table.data-table th {
  font-size: 11px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  text-align: left;
  padding: 7px 10px;
  background: var(--bg-surface);
  color: var(--ink-secondary);
  border-bottom: 1px solid var(--border);
  white-space: nowrap;
}
table.data-table td {
  font-size: 13px;
  padding: 7px 10px;
  border-bottom: 1px solid var(--border);
  vertical-align: top;
}
table.data-table tbody tr:hover td { background: var(--hover-bg); }
table.data-table th.num, table.data-table td.num { text-align: right; }

.badge {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.03em;
  line-height: 1.3;
  padding: 2px 6px;
  border-radius: 4px;
  border: 1px solid var(--border);
  background: var(--bg-surface);
  color: var(--ink-secondary);
  white-space: nowrap;
}
.badge-error, .badge-safety {
  background: var(--accent-error-bg);
  border-color: var(--accent-error);
  color: var(--accent-error-ink);
}
.badge-warn {
  background: var(--accent-warn-bg);
  border-color: var(--accent-warn);
  color: var(--accent-warn-ink);
}
.badge-info {
  background: var(--accent-info-bg);
  border-color: var(--accent-info);
  color: var(--accent-info-ink);
}

.hmi-grid {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 12px;
}

.muted { color: var(--ink-secondary); font-size: 13px; }
.footer {
  padding: 8px 18px;
  font-size: 11px;
  color: var(--ink-secondary);
  border-top: 1px solid var(--border);
  background: var(--bg-surface);
  margin-top: 12px;
}
html.embedded .footer,
html.embedded #theme-toggle,
html.embedded #compact-theme-toggle {
  display: none !important;
}

/* Compact Sidebar Layout Mode (docs/design_guidelines.md Section 2) */
.compact-shell { display: none; }
[data-layout="compact"] header.dossier-header,
[data-layout="compact"] nav.tab-bar,
[data-layout="compact"] body > main { display: none !important; }
[data-layout="compact"] .compact-shell {
  display: grid;
  grid-template-columns: 220px minmax(0, 1fr);
  min-height: 100vh;
  width: 100%;
  background: var(--bg-canvas);
}
.compact-sidebar {
  background: var(--bg-surface);
  border-right: 1px solid var(--border);
  padding: 16px 14px;
  position: sticky;
  top: 0;
  height: 100vh;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.compact-brand-title { font-weight: 700; font-size: 16px; color: var(--ink-primary); }
.compact-brand-sub { font-size: 12px; color: var(--ink-secondary); }
.compact-nav { display: flex; flex-direction: column; gap: 2px; }
.compact-nav a {
  color: var(--ink-primary);
  text-decoration: none;
  padding: 6px 10px;
  border-radius: 4px;
  font-size: 13px;
  font-weight: 500;
}
.compact-nav a:hover { background: var(--bg-canvas); color: var(--accent-active); }
.compact-main {
  padding: 20px 24px 40px;
  max-width: none;
  width: 100%;
  min-width: 0;
}
.compact-overview-head {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 14px;
}
.compact-overview-head h1 { margin: 0; font-size: 20px; }
.kpi-grid {
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr));
  gap: 10px;
  margin-bottom: 22px;
}
@media (max-width: 1023px) {
  .kpi-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); }
}
@media (max-width: 599px) {
  .kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
.kpi-card {
  background: var(--bg-elevated);
  border: 1px solid var(--border);
  border-radius: 5px;
  padding: 10px 12px;
}
.kpi-card-err { background: var(--accent-error-bg); border-color: var(--accent-error); }
.kpi-card-err .kpi-card-label, .kpi-card-err .kpi-card-value { color: var(--accent-error-ink); }
.kpi-card-warn { background: var(--accent-warn-bg); border-color: var(--accent-warn); }
.kpi-card-warn .kpi-card-label, .kpi-card-warn .kpi-card-value { color: var(--accent-warn-ink); }
.kpi-card-info { background: var(--accent-info-bg); border-color: var(--accent-info); }
.kpi-card-info .kpi-card-label, .kpi-card-info .kpi-card-value { color: var(--accent-info-ink); }
.oa004-callout {
  background: var(--accent-info-bg);
  border: 1px solid var(--accent-info);
  border-left: 3px solid var(--accent-info);
  border-radius: 6px;
  padding: 12px 14px;
  margin-bottom: 12px;
  color: var(--ink-primary);
}
.oa004-callout-title {
  font-size: 13px;
  font-weight: 600;
  color: var(--accent-info-ink);
  margin-bottom: 4px;
}
.oa004-callout-body {
  font-size: 12.5px;
  line-height: 1.45;
  color: var(--ink-primary);
}
.oa004-callout-meta {
  margin-top: 6px;
  font-size: 12px;
  color: var(--ink-secondary);
}
[data-theme="dark"] .kpi-card-err { border-color: #EF4444; }
[data-theme="dark"] .kpi-card-warn { border-color: #F59E0B; }
[data-theme="dark"] .kpi-card-info { border-color: #38BDF8; }
.kpi-card-label {
  font-size: 11px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  color: var(--ink-secondary);
}
.kpi-card-value {
  font-size: 16px;
  font-weight: 700;
  margin-top: 3px;
  color: var(--ink-primary);
  font-variant-numeric: tabular-nums;
}
.compact-section {
  background: var(--bg-elevated);
  border: 1px solid var(--border);
  border-radius: 5px;
  overflow: hidden;
  margin-bottom: 16px;
}
.compact-section-head-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px;
}
.compact-section-head {
  font-size: 16px;
  font-weight: 700;
  padding: 12px 16px;
  background: var(--bg-surface);
  border-bottom: 1px solid var(--border);
}
.compact-section-body {
  padding: 12px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}
"""

_DOSSIER_JS = """
(function() {
  var I18N = {
    en: {
      tabLogic: "Logic",
      bulkDefault: "Default",
      bulkAllLad: "All LAD",
      bulkAllFbd: "All FBD",
      bulkAllSt: "All ST",
      tabTags: "Tags",
      tabXref: "Cross-Reference",
      tabLint: "Lint",
      tabHardware: "Hardware & Motion",
      tabHmi: "HMI",
      tabPlcopen: "PLCopen XML",
      explorerTitle: "Block Explorer",
      dossierSubtitle: "open-ab ISA-101 Dossier",
      filterPh: "Filter tags, xref, lint, hardware...",
      copyPng: "Copy PNG",
      copied: "Copied",
      copy: "Copy",
      downloadSt: "Download .st",
      downloadXml: "Download",
      toggleTheme: "Toggle Theme",
      overview: "Overview",
      tasks: "Tasks",
      routines: "Routines",
      tags: "Tags",
      axes: "Axes",
      drivesAxes: "Drives / Axes",
      hmiScreens: "HMI Screens",
      lintFindings: "Lint Findings",
      safetyBadge: "Safety",
      modeReplace: "Replace",
      modeOnTop: "On-Top",
      kpiTaskSingular: "{n} Task",
      kpiTasks: "{n} Tasks",
      kpiRoutineSingular: "{n} Routine",
      kpiRoutines: "{n} Routines",
      kpiTagSingular: "{n} Tag",
      kpiTags: "{n} Tags",
      kpiAxisSingular: "{n} Axis",
      kpiAxes: "{n} Axes",
      kpiHmi: "{n} HMI",
      kpiErrorSingular: "! {n} Error",
      kpiErrors: "! {n} Errors",
      kpiWarningSingular: "▲ {n} Warning",
      kpiWarnings: "▲ {n} Warnings",
      kpiInfo: "◆ {n} Info",
      tbCountTotal: "{n} total",
      tbCountRefs: "{n} references",
      tbCountFindings: "{n} findings",
      tbCountSafety: "{n} safety module(s)",
      tbCountScreens: "{n} screen(s)",
      hmiMetaWidgets: "{n} widget(s)",
      noRoutinesTitle: "No Routines",
      noRoutinesMsg: "No PLC logic routines were found in this archive.",
      noRoutineBody: "No logic statements or rungs in this routine.",
      oa004Title: "Protected Logic Body (OA004)",
      oa004Body: "This routine's logic body uses Studio 5000's aa 96 aa 0a binary envelope and cannot be decoded offline from the .ACD archive. Export the project as .L5X for full routine logic.",
      subXrefRefs: "Cleartext References (XRefs.Dat)",
      thAccess: "Access",
      thSource: "Source",
      noTagsMsg: "No tags extracted.",
      noXrefMsg: "No cross-references found.",
      noLintMsg: "No lint diagnostics.",
      noHwMsg: "No hardware modules recorded for this archive.",
      noHmiMsg: "No HMI screens found.",
      tbTags: "Tags & Symbols",
      tbXref: "Cross-Reference",
      tbLint: "Static Diagnostics (OA001–OA006)",
      tbHardware: "Hardware, Motion & Drive Inventory",
      tbHmi: "HMI Screens & Tag Links",
      subFbdElements: "FBD Elements",
      subSfcElements: "SFC Elements",
      sfcCardTitle: "Sequential Function Chart",
      sfcInitialStep: "Initial Step",
      sfcStep: "Step",
      sfcTransition: "Transition",
      sfcBranch: "Branch",
      sfcStop: "Stop",
      subDrivesAxes: "Drives, Axes & Technology Objects",
      subVfdDiffs: "VFD Changed-From-Default Parameter Diffs",
      subHmiInventory: "HMI Inventory",
      subDevicesModules: "Devices & Modules",
      subHmiSummary: "HMI Summary Table",
      thIndex: "#",
      thAccess: "Access",
      thAddr: "Addr",
      thAddress: "Address",
      thAddressAlias: "Address / Alias",
      thBusAddress: "Bus / Address",
      thCategory: "Category",
      thCode: "Code",
      thConfigured: "Configured",
      thDefault: "Default",
      thDescription: "Description",
      thDetails: "Details",
      thDetailsParams: "Details / Parameters",
      thDimensions: "Dimensions",
      thDrive: "Drive",
      thEnglishName: "English Name",
      thFamily: "Family",
      thFirmwareDetails: "Firmware / Details",
      thGroup: "Group",
      thIpAddr: "IP / Addr",
      thInstruction: "Instruction",
      thLocation: "Location",
      thMessage: "Message",
      thModel: "Model",
      thModelCatalog: "Model / Catalog",
      thModelRating: "Model / Rating",
      thName: "Name",
      thNameOperand: "Name / Operand",
      thNameScreen: "Name / Screen",
      thNameStation: "Name / Station",
      thParamNum: "Param #",
      thRackSlotAddr: "Rack / Slot / Addr",
      thScope: "Scope",
      thScreen: "Screen",
      thSeverity: "Severity",
      thSize: "Size",
      thSource: "Source",
      thTag: "Tag",
      thTagReferences: "Tag References",
      thTagRefs: "Tag Refs",
      thType: "Type",
      subHmiWidgets: "Widgets & Tag Bindings",
      thCaptionTags: "Caption / Tags",
      thTypeModel: "Type / Model",
      thUnits: "Units",
      thWidgets: "Widgets"
    },
    es: {
      tabLogic: "Lógica",
      bulkDefault: "Predet.",
      bulkAllLad: "Todo LAD",
      bulkAllFbd: "Todo FBD",
      bulkAllSt: "Todo ST",
      tabTags: "Etiquetas",
      tabXref: "Referencias Cruzadas",
      tabLint: "Diagnósticos",
      tabHardware: "Hardware y Movimiento",
      tabHmi: "HMI",
      tabPlcopen: "PLCopen XML",
      explorerTitle: "Explorador de Bloques",
      dossierSubtitle: "Informe ISA-101 de open-ab",
      filterPh: "Filtrar etiquetas, xref, lint, hardware...",
      copyPng: "Copiar PNG",
      copied: "Copiado",
      copy: "Copiar",
      downloadSt: "Descargar .st",
      downloadXml: "Descargar",
      toggleTheme: "Cambiar Tema",
      overview: "Resumen",
      tasks: "Tareas",
      routines: "Rutinas",
      tags: "Etiquetas",
      axes: "Ejes",
      drivesAxes: "Variadores / Ejes",
      hmiScreens: "Pantallas HMI",
      lintFindings: "Hallazgos Lint",
      safetyBadge: "Seguridad",
      modeReplace: "Reemplazar",
      modeOnTop: "Superpuesta",
      kpiTaskSingular: "{n} Tarea",
      kpiTasks: "{n} Tareas",
      kpiRoutineSingular: "{n} Rutina",
      kpiRoutines: "{n} Rutinas",
      kpiTagSingular: "{n} Etiqueta",
      kpiTags: "{n} Etiquetas",
      kpiAxisSingular: "{n} Eje",
      kpiAxes: "{n} Ejes",
      kpiHmi: "{n} HMI",
      kpiErrorSingular: "! {n} Error",
      kpiErrors: "! {n} Errores",
      kpiWarningSingular: "▲ {n} Advertencia",
      kpiWarnings: "▲ {n} Advertencias",
      kpiInfo: "◆ {n} Info",
      tbCountTotal: "{n} en total",
      tbCountRefs: "{n} referencias",
      tbCountFindings: "{n} hallazgos",
      tbCountSafety: "{n} módulo(s) de seguridad",
      tbCountScreens: "{n} pantalla(s)",
      hmiMetaWidgets: "{n} componente(s)",
      noRoutinesTitle: "Sin Rutinas",
      noRoutinesMsg: "No se encontraron rutinas de lógica PLC en este archivo.",
      noRoutineBody: "Esta rutina no contiene peldaños ni sentencias de lógica.",
      oa004Title: "Cuerpo Lógico Protegido (OA004)",
      oa004Body: "El cuerpo lógico de esta rutina utiliza el sobre binario aa 96 aa 0a de Studio 5000 y no puede decodificarse sin conexión desde el archivo .ACD. Exporte el proyecto como .L5X para ver la lógica completa.",
      subXrefRefs: "Referencias en Texto Plano (XRefs.Dat)",
      thAccess: "Acceso",
      thSource: "Origen",
      noTagsMsg: "No se extrajeron etiquetas.",
      noXrefMsg: "No se encontraron referencias cruzadas.",
      noLintMsg: "Sin diagnósticos de lint.",
      noHwMsg: "No hay módulos de hardware registrados para este archivo.",
      noHmiMsg: "No se encontraron pantallas HMI.",
      tbTags: "Etiquetas y Símbolos",
      tbXref: "Referencias Cruzadas",
      tbLint: "Diagnósticos Estáticos (OA001–OA006)",
      tbHardware: "Inventario de Hardware, Movimiento y Variadores",
      tbHmi: "Pantallas HMI y Vínculos de Etiquetas",
      subFbdElements: "Elementos FBD",
      subSfcElements: "Elementos SFC",
      sfcCardTitle: "Gráfico Secuencial (SFC)",
      sfcInitialStep: "Paso Inicial",
      sfcStep: "Paso",
      sfcTransition: "Transición",
      sfcBranch: "Rama",
      sfcStop: "Parada",
      subDrivesAxes: "Variadores, Ejes y Objetos Tecnológicos",
      subVfdDiffs: "Diferencias de Parámetros VFD respecto al Valor por Defecto",
      subHmiInventory: "Inventario HMI",
      subDevicesModules: "Dispositivos y Módulos",
      subHmiSummary: "Tabla Resumen HMI",
      thIndex: "#",
      thAccess: "Acceso",
      thAddr: "Dir.",
      thAddress: "Dirección",
      thAddressAlias: "Dirección / Alias",
      thBusAddress: "Bus / Dirección",
      thCategory: "Categoría",
      thCode: "Código",
      thConfigured: "Configurado",
      thDefault: "Por Defecto",
      thDescription: "Descripción",
      thDetails: "Detalles",
      thDetailsParams: "Detalles / Parámetros",
      thDimensions: "Dimensiones",
      thDrive: "Variador",
      thEnglishName: "Nombre",
      thFamily: "Familia",
      thFirmwareDetails: "Firmware / Detalles",
      thGroup: "Grupo",
      thIpAddr: "IP / Dir.",
      thInstruction: "Instrucción",
      thLocation: "Ubicación",
      thMessage: "Mensaje",
      thModel: "Modelo",
      thModelCatalog: "Modelo / Catálogo",
      thModelRating: "Modelo / Capacidad",
      thName: "Nombre",
      thNameOperand: "Nombre / Operando",
      thNameScreen: "Nombre / Pantalla",
      thNameStation: "Nombre / Estación",
      thParamNum: "Parám. #",
      thRackSlotAddr: "Bastidor / Ranura / Dir.",
      thScope: "Ámbito",
      thScreen: "Pantalla",
      thSeverity: "Severidad",
      thSize: "Tamaño",
      thSource: "Origen",
      thTag: "Etiqueta",
      thTagReferences: "Referencias de Etiqueta",
      thTagRefs: "Ref. de Etiquetas",
      thType: "Tipo",
      subHmiWidgets: "Widgets y Enlaces de Tags",
      thCaptionTags: "Texto / Tags",
      thTypeModel: "Tipo / Modelo",
      thUnits: "Unidades",
      thWidgets: "Componentes"
    }
  };

  var curLang = "en";
  try {
    var sl = localStorage.getItem("open-ab-lang");
    if (sl === "es" || sl === "en") curLang = sl;
    var st = localStorage.getItem("open-ab-theme");
    if (st === "dark" || st === "light") document.documentElement.setAttribute("data-theme", st);
    var ly = localStorage.getItem("open-ab-layout");
    if (ly === "compact" || ly === "classic") document.documentElement.setAttribute("data-layout", ly);
  } catch (e) {}

  function cropInlineSvgHeaders() {
    document.querySelectorAll(".rung-svg-wrap svg").forEach(function(svg) {
      if (svg.dataset.hdrCropped === "1") return;
      var hdr = svg.querySelector("g.svg-hdr");
      if (!hdr) return;
      var vb = svg.getAttribute("viewBox");
      if (!vb) return;
      var parts = vb.trim().split(/[\\s,]+/).map(Number);
      if (parts.length !== 4 || parts[3] <= 44) return;
      svg.dataset.origViewbox = vb;
      svg.dataset.origHeight = svg.getAttribute("height") || String(parts[3]);
      var newH = parts[3] - 44;
      svg.setAttribute("viewBox", parts[0] + " 44 " + parts[2] + " " + newH);
      svg.setAttribute("height", String(newH));
      hdr.style.display = "none";
      svg.dataset.hdrCropped = "1";
    });
  }

  function applyLang(lang) {
    curLang = lang === "es" ? "es" : "en";
    document.documentElement.lang = curLang;
    var d = I18N[curLang];
    document.querySelectorAll("[data-i18n]").forEach(function(el) {
      var k = el.getAttribute("data-i18n");
      var suffix = el.getAttribute("data-count") || "";
      if (d[k]) el.textContent = d[k] + suffix;
    });
    document.querySelectorAll("[data-i18n-tpl]").forEach(function(el) {
      var k = el.getAttribute("data-i18n-tpl");
      var n = el.getAttribute("data-n") || "0";
      if (d[k]) el.textContent = d[k].replace("{n}", n);
    });
    var fi = document.getElementById("global-filter");
    if (fi) fi.placeholder = d.filterPh;
    document.querySelectorAll(".btn-copy-png").forEach(function(b) {
      if (!b.dataset.busy) b.textContent = d.copyPng;
    });
  }

  function inlineSvgVars(svgEl, isDark) {
    var clone = svgEl.cloneNode(true);
    var origVb = svgEl.dataset.origViewbox;
    var origH = svgEl.dataset.origHeight;
    if (origVb) clone.setAttribute("viewBox", origVb);
    if (origH) clone.setAttribute("height", origH);
    var hdr = clone.querySelector("g.svg-hdr");
    if (hdr) hdr.style.display = "";

    var map = isDark ? {
      "--svg-bg": "#2D3540", "--svg-hdr-bg": "#252B33", "--svg-hdr-border": "#38414D",
      "--svg-box": "#252B33", "--svg-box-hdr": "#333C48", "--svg-box-stroke": "#98A2B3",
      "--svg-rail": "#CBD5E1", "--svg-wire": "#98A2B3", "--svg-sym": "#E2E6EC",
      "--svg-sym-accent": "#60A5FA", "--svg-var-lbl": "#E2E6EC", "--svg-pin-lbl": "#98A2B3",
      "--svg-inst-lbl": "#93C5FD", "--bg-surface": "#252B33", "--border": "#38414D",
      "--accent-active": "#2563EB"
    } : {
      "--svg-bg": "#FFFFFF", "--svg-hdr-bg": "#E8EDF3", "--svg-hdr-border": "#CBD5E1",
      "--svg-box": "#FFFFFF", "--svg-box-hdr": "#E2E8F0", "--svg-box-stroke": "#525D6B",
      "--svg-rail": "#1E242B", "--svg-wire": "#525D6B", "--svg-sym": "#1E242B",
      "--svg-sym-accent": "#2563EB", "--svg-var-lbl": "#1E242B", "--svg-pin-lbl": "#525D6B",
      "--svg-inst-lbl": "#525D6B", "--bg-surface": "#F7F8FA", "--border": "#CFD5DE",
      "--accent-active": "#2563EB"
    };
    var txt = new XMLSerializer().serializeToString(clone);
    Object.keys(map).forEach(function(k) {
      var re = new RegExp("var\\\\(" + k + "(?:\\\\s*,[^)]*)?\\\\)", "g");
      txt = txt.replace(re, map[k]);
    });
    return txt;
  }

  function copySvgAsPng(btn) {
    var card = btn.closest(".rung-card");
    var svg = card ? (card.querySelector(".card-view.active svg") || card.querySelector("svg")) : null;
    if (!svg) return;
    var isDark = document.documentElement.getAttribute("data-theme") === "dark";
    var origVb = (svg.dataset.origViewbox || svg.getAttribute("viewBox") || "0 0 800 400").split(/[\\s,]+/).map(Number);
    var w = Math.max(100, origVb[2] || 800);
    var h = Math.max(60, origVb[3] || 400);
    var svgText = inlineSvgVars(svg, isDark);
    var blob = new Blob([svgText], { type: "image/svg+xml;charset=utf-8" });
    var url = URL.createObjectURL(blob);
    var img = new Image();
    img.onload = function() {
      var scale = 2;
      var canvas = document.createElement("canvas");
      canvas.width = Math.round(w * scale);
      canvas.height = Math.round(h * scale);
      var ctx = canvas.getContext("2d");
      ctx.fillStyle = isDark ? "#2D3540" : "#FFFFFF";
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      ctx.scale(scale, scale);
      ctx.drawImage(img, 0, 0, w, h);
      URL.revokeObjectURL(url);
      canvas.toBlob(function(pngBlob) {
        if (pngBlob && navigator.clipboard && window.ClipboardItem) {
          navigator.clipboard.write([new ClipboardItem({ "image/png": pngBlob })]).catch(function() {});
        }
        btn.dataset.busy = "1";
        btn.textContent = I18N[curLang].copied;
        setTimeout(function() {
          delete btn.dataset.busy;
          btn.textContent = I18N[curLang].copyPng;
        }, 1200);
      }, "image/png");
    };
    img.onerror = function() { URL.revokeObjectURL(url); };
    img.src = url;
  }

  function downloadText(filename, content, mime) {
    var blob = new Blob([content], { type: mime });
    var url = URL.createObjectURL(blob);
    var a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  function switchTab(target) {
    document.querySelectorAll(".tab-btn").forEach(function(b) {
      b.classList.toggle("active", b.getAttribute("data-tab") === target);
    });
    document.querySelectorAll(".tab-panel").forEach(function(p) {
      p.classList.toggle("active", p.id === "tab-" + target);
    });
    var bulkBar = document.getElementById("bulk-view-toggle");
    if (bulkBar) {
      bulkBar.classList.toggle("hidden", target !== "logic");
    }
  }

  function setCardView(card, view) {
    var targetPane = card.querySelector('.card-view[data-view="' + view + '"]');
    if (!targetPane) return false;
    card.querySelectorAll(".card-view").forEach(function(p) {
      p.classList.toggle("active", p === targetPane);
    });
    card.querySelectorAll(".seg-toggle .seg-btn[data-card-view]").forEach(function(b) {
      b.classList.toggle("active", b.getAttribute("data-card-view") === view);
    });
    card.classList.toggle("view-st", view === "st");
    return true;
  }

  function applyBulkView(mode) {
    document.querySelectorAll(".bulk-view-toggle .seg-btn").forEach(function(b) {
      b.classList.toggle("active", b.getAttribute("data-bulk-view") === mode);
    });
    document.querySelectorAll(".rung-card[data-native-view]").forEach(function(card) {
      var target = mode === "default" ? card.getAttribute("data-native-view") : mode;
      setCardView(card, target);
    });
  }

  document.querySelectorAll(".bulk-view-toggle .seg-btn").forEach(function(btn) {
    btn.addEventListener("click", function() {
      applyBulkView(btn.getAttribute("data-bulk-view") || "default");
    });
  });

  document.querySelectorAll(".rung-card .seg-btn[data-card-view]").forEach(function(btn) {
    btn.addEventListener("click", function() {
      var card = btn.closest(".rung-card");
      if (card) setCardView(card, btn.getAttribute("data-card-view") || "");
    });
  });

  document.querySelectorAll(".tab-btn").forEach(function(btn) {
    btn.addEventListener("click", function() { switchTab(btn.getAttribute("data-tab")); });
  });
  document.querySelectorAll(".explorer-item").forEach(function(btn) {
    btn.addEventListener("click", function() {
      var hmiTarget = btn.getAttribute("data-hmi-target");
      if (hmiTarget) {
        document.querySelectorAll(".explorer-item").forEach(function(b) { b.classList.remove("active"); });
        btn.classList.add("active");
        switchTab("hmi");
        var hmiEl = document.getElementById(hmiTarget);
        if (hmiEl) {
          hmiEl.scrollIntoView({ behavior: "smooth", block: "start" });
        }
        return;
      }
      var target = btn.getAttribute("data-routine");
      if (!target) return;
      document.querySelectorAll(".explorer-item").forEach(function(b) { b.classList.remove("active"); });
      document.querySelectorAll(".routine-view").forEach(function(v) { v.classList.remove("active"); });
      btn.classList.add("active");
      var view = document.getElementById(target);
      if (view) view.classList.add("active");
    });
  });

  document.querySelectorAll(".btn-copy-png").forEach(function(btn) {
    btn.addEventListener("click", function() { copySvgAsPng(btn); });
  });
  document.querySelectorAll(".btn-copy-code").forEach(function(btn) {
    btn.addEventListener("click", function() {
      var ta = btn.closest(".rung-card, .card").querySelector("textarea.raw-source");
      if (!ta) return;
      navigator.clipboard && navigator.clipboard.writeText(ta.value).catch(function() {});
      btn.textContent = I18N[curLang].copied;
      setTimeout(function() { btn.textContent = I18N[curLang].copy; }, 1200);
    });
  });
  document.querySelectorAll(".btn-dl-code").forEach(function(btn) {
    btn.addEventListener("click", function() {
      var ta = btn.closest(".rung-card, .card").querySelector("textarea.raw-source");
      if (!ta) return;
      downloadText(
        btn.getAttribute("data-filename") || "source.txt",
        ta.value,
        btn.getAttribute("data-mime") || "text/plain;charset=utf-8"
      );
    });
  });

  function toggleTheme() {
    var cur = document.documentElement.getAttribute("data-theme") || "light";
    var next = cur === "dark" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", next);
    try { localStorage.setItem("open-ab-theme", next); } catch (e) {}
  }
  var tBtn = document.getElementById("theme-toggle");
  if (tBtn) tBtn.addEventListener("click", toggleTheme);
  var ctBtn = document.getElementById("compact-theme-toggle");
  if (ctBtn) ctBtn.addEventListener("click", toggleTheme);

  var filterInput = document.getElementById("global-filter");
  if (filterInput) {
    filterInput.addEventListener("input", function() {
      var q = filterInput.value.trim().toLowerCase();
      document.querySelectorAll("table.data-table tbody tr[data-search]").forEach(function(tr) {
        var hay = (tr.getAttribute("data-search") || "").toLowerCase();
        tr.style.display = (!q || hay.indexOf(q) !== -1) ? "" : "none";
      });
    });
  }

  window.addEventListener("message", function(ev) {
    var msg = ev.data;
    if (!msg || typeof msg !== "object") return;
    if (msg.theme === "dark" || msg.theme === "light") {
      document.documentElement.setAttribute("data-theme", msg.theme);
    }
    if (msg.layout === "compact" || msg.layout === "classic") {
      document.documentElement.setAttribute("data-layout", msg.layout);
    }
    if (msg.lang === "en" || msg.lang === "es") {
      applyLang(msg.lang);
    }
    if (typeof msg.switchTab === "string" && msg.switchTab) {
      switchTab(msg.switchTab);
    }
  });

  cropInlineSvgHeaders();
  applyLang(curLang);
  if (window.self !== window.top) {
    window.parent.postMessage({ type: "open-ab-ready" }, "*");
  }
})();
"""


def _esc(val: str) -> str:
    return html.escape(str(val), quote=True)


def _highlight_st(code: str) -> str:
    parts: list[str] = []
    pos = 0
    for match in _ST_TOKEN_RE.finditer(code):
        if match.start() > pos:
            parts.append(html.escape(code[pos : match.start()]))
        kind = match.lastgroup
        tok = html.escape(match.group(0))
        if kind:
            parts.append(f'<span class="hl-{kind}">{tok}</span>')
        else:
            parts.append(tok)
        pos = match.end()
    if pos < len(code):
        parts.append(html.escape(code[pos:]))
    return "".join(parts)


def _render_rung_html(neutral_text: str, rung_number: int, comment: str) -> str:
    from open_ab.ladder.lang_convert import rung_to_fbd_routine, rung_to_st

    comment_html = f'<span class="rung-comment">{_esc(comment)}</span>' if comment else ""
    panes: list[str] = []
    seg_btns: list[str] = []
    has_graph = False

    try:
        from open_ab.ladder.svg_ladder import render_rung_svg

        lad_svg = render_rung_svg(neutral_text, rung_number=rung_number, comment=comment)
        panes.append(f'<div class="card-view active" data-view="lad"><div class="rung-svg-wrap">{lad_svg}</div></div>')
        seg_btns.append('<button type="button" class="seg-btn active" data-card-view="lad">LAD</button>')
        has_graph = True
    except (ImportError, ValueError, RuntimeError):
        panes.append(
            f'<div class="card-view active" data-view="lad"><pre class="code-well">{_esc(neutral_text)}</pre></div>'
        )
        seg_btns.append('<button type="button" class="seg-btn active" data-card-view="lad">LAD</button>')

    try:
        from open_ab.ladder.svg_fbd import render_fbd_svg

        fbd_rtn = rung_to_fbd_routine(neutral_text, rung_number=rung_number, comment=comment)
        fbd_svg = render_fbd_svg(fbd_rtn)
        panes.append(f'<div class="card-view" data-view="fbd"><div class="rung-svg-wrap">{fbd_svg}</div></div>')
        seg_btns.append('<button type="button" class="seg-btn" data-card-view="fbd">FBD</button>')
        has_graph = True
    except (ImportError, ValueError, RuntimeError):
        pass

    st_code = rung_to_st(neutral_text, rung_number=rung_number, comment=comment)
    panes.append(f'<div class="card-view" data-view="st"><pre class="code-well">{_highlight_st(st_code)}</pre></div>')
    seg_btns.append('<button type="button" class="seg-btn" data-card-view="st">ST</button>')

    copy_btn = (
        '<button type="button" class="btn btn-copy-png" data-i18n="copyPng">Copy PNG</button>'
        if has_graph
        else ""
    )
    seg_html = f'<div class="seg-toggle" role="group" aria-label="Rung view">{"".join(seg_btns)}</div>'
    actions = f'{seg_html}<span class="badge">RLL</span>{copy_btn}'
    return (
        '<div class="rung-card" data-native-view="lad">'
        f'<div class="rung-head"><span><strong>Rung {rung_number}</strong>{comment_html}</span>'
        f'<span class="rung-head-actions">{actions}</span></div>'
        f"{''.join(panes)}</div>"
    )


def _render_hmi_card(screen: HmiScreenInfo, card_id: str = "") -> str:
    dims = f"{screen.width}x{screen.height}" if screen.width or screen.height else "auto"
    badge_txt = "P&ID" if screen.display_mode.upper() == "P&ID" else "HMI"
    try:
        from open_ab.ladder.svg_hmi import render_hmi_svg

        svg = render_hmi_svg(screen)
        body = f'<div class="rung-svg-wrap">{svg}</div>'
        copy_btn = '<button type="button" class="btn btn-copy-png" data-i18n="copyPng">Copy PNG</button>'
    except (ImportError, ValueError, RuntimeError):
        body = f'<div class="pane-body"><p class="muted">{_esc(screen.details)}</p></div>'
        copy_btn = ""
    meta_parts = [
        f"{_esc(dims)}",
        f'<span data-i18n-tpl="hmiMetaWidgets" data-n="{len(screen.widgets)}">{len(screen.widgets)} widget(s)</span>',
    ]
    if screen.display_mode:
        dm_low = screen.display_mode.strip().lower()
        if dm_low == "replace":
            meta_parts.append('<span data-i18n="modeReplace">Replace</span>')
        elif dm_low == "on-top":
            meta_parts.append('<span data-i18n="modeOnTop">On-Top</span>')
        else:
            meta_parts.append(_esc(screen.display_mode))
    if screen.update_rate_ms is not None:
        meta_parts.append(f"{screen.update_rate_ms} ms")
    meta_html = " · ".join(meta_parts)
    id_attr = f' id="{_esc(card_id)}"' if card_id else ""
    table_html = ""
    if screen.widgets:
        w_rows: list[str] = []
        shown = screen.widgets[:50]
        for w in shown:
            cap_tags = w.caption or "—"
            if w.tag_refs:
                cap_tags = f"{cap_tags} [{', '.join(w.tag_refs)}]" if w.caption else ", ".join(w.tag_refs)
            geom = f"{int(w.x)},{int(w.y)} {int(w.width)}×{int(w.height)}"
            w_rows.append(
                f'<tr><td><span class="badge">{_esc(w.widget_type)}</span></td>'
                f'<td class="mono">{_esc(w.name)}</td>'
                f'<td class="mono muted">{_esc(geom)}</td>'
                f'<td class="muted">{_esc(cap_tags)}</td></tr>'
            )
        extra_note = (
            f'<div class="pane-body"><span class="muted">+{len(screen.widgets) - 50} more widget(s)</span></div>'
            if len(screen.widgets) > 50
            else ""
        )
        table_html = (
            '<div class="sub-band" data-i18n="subHmiWidgets">Widgets &amp; Tag Bindings</div>'
            '<div class="table-wrap"><table class="data-table">'
            '<thead><tr><th data-i18n="thType">Type</th>'
            '<th data-i18n="thName">Name</th>'
            '<th data-i18n="thDetails">Details</th>'
            '<th data-i18n="thCaptionTags">Caption / Tags</th></tr></thead>'
            f"<tbody>{''.join(w_rows)}</tbody></table></div>{extra_note}"
        )
    return (
        f'<div class="rung-card"{id_attr}>'
        f'<div class="rung-head"><span><strong>{_esc(screen.name)}</strong>'
        f'<span class="rung-comment">{meta_html}</span></span>'
        f'<span class="rung-head-actions"><span class="badge">{badge_txt}</span>{copy_btn}</span></div>'
        f"{body}{table_html}</div>"
    )


def _render_routine_detail(
    routine: RoutineInfo,
    owner: str,
    is_safety: bool,
    *,
    has_oa004: bool = False,
    routine_xrefs: list[CrossRefEntry] | None = None,
) -> str:
    safety_badge = ' <span class="badge badge-safety">Safety</span>' if is_safety else ""
    blocks: list[str] = []
    if routine.rungs:
        for rung in routine.rungs:
            blocks.append(_render_rung_html(rung.neutral_text, rung.number, rung.comment))
    if routine.st_lines:
        raw_st = "\n".join(routine.st_lines)
        st_file = f"{owner}_{routine.name}.st".replace(":", "_").replace(" ", "_")
        blocks.append(
            '<div class="rung-card">'
            '<div class="rung-head"><span><strong>Structured Text</strong></span>'
            '<span class="rung-head-actions">'
            '<span class="badge">ST</span>'
            '<button type="button" class="btn btn-copy-code" data-i18n="copy">Copy</button>'
            f'<button type="button" class="btn btn-primary btn-dl-code" data-filename="{_esc(st_file)}" '
            'data-mime="text/plain;charset=utf-8" data-i18n="downloadSt">Download .st</button>'
            "</span></div>"
            f'<textarea class="raw-source hidden" aria-hidden="true">{html.escape(raw_st)}</textarea>'
            f'<pre class="code-well">{_highlight_st(raw_st)}</pre>'
            "</div>"
        )
    if routine.sfc is not None and not routine.sfc.is_empty:
        try:
            from open_ab.ladder.lang_convert import sfc_routine_to_st
            from open_ab.ladder.svg_sfc import render_sfc_svg

            sfc_svg = render_sfc_svg(routine)
            sfc_st = sfc_routine_to_st(routine)
            blocks.append(
                '<div class="rung-card" data-native-view="sfc">'
                '<div class="rung-head"><span><strong data-i18n="sfcCardTitle">Sequential Function Chart</strong></span>'
                '<span class="rung-head-actions">'
                '<div class="seg-toggle" role="group" aria-label="SFC view">'
                '<button type="button" class="seg-btn active" data-card-view="sfc">SFC</button>'
                '<button type="button" class="seg-btn" data-card-view="st">ST</button>'
                '</div>'
                '<span class="badge">SFC</span>'
                '<button type="button" class="btn btn-copy-png" data-i18n="copyPng">Copy PNG</button>'
                '</span></div>'
                f'<div class="card-view active" data-view="sfc"><div class="rung-svg-wrap">{sfc_svg}</div></div>'
                f'<div class="card-view" data-view="st"><pre class="code-well">{_highlight_st(sfc_st)}</pre></div>'
                '</div>'
            )
        except (ImportError, ValueError, RuntimeError):
            pass
        sfc_rows = []
        for s in routine.sfc.steps:
            acts_txt = ", ".join(f"[{a.qualifier}] {a.operand or a.id}" for a in s.actions) or "—"
            kind_key = "sfcInitialStep" if s.initial else "sfcStep"
            kind_lbl = "Initial Step" if s.initial else "Step"
            sfc_rows.append(
                f'<tr><td class="num mono">{_esc(s.id)}</td>'
                f'<td><span class="badge" data-i18n="{kind_key}">{kind_lbl}</span></td>'
                f'<td class="mono">{_esc(s.operand)}</td>'
                f'<td class="muted">{_esc(acts_txt)}</td></tr>'
            )
        for t in routine.sfc.transitions:
            sfc_rows.append(
                f'<tr><td class="num mono">{_esc(t.id)}</td>'
                '<td><span class="badge" data-i18n="sfcTransition">Transition</span></td>'
                f'<td class="mono">{_esc(t.operand)}</td>'
                f'<td class="muted mono">{_esc(t.condition)}</td></tr>'
            )
        for br in routine.sfc.branches:
            sfc_rows.append(
                f'<tr><td class="num mono">{_esc(br.id)}</td>'
                '<td><span class="badge" data-i18n="sfcBranch">Branch</span></td>'
                f'<td class="mono">{_esc(br.branch_type)} / {_esc(br.branch_flow)}</td>'
                f'<td class="muted mono">{_esc(", ".join(br.legs) or "—")}</td></tr>'
            )
        for stp in routine.sfc.stops:
            sfc_rows.append(
                f'<tr><td class="num mono">{_esc(stp.id)}</td>'
                '<td><span class="badge" data-i18n="sfcStop">Stop</span></td>'
                '<td class="mono">STOP</td>'
                '<td class="muted">—</td></tr>'
            )
        if sfc_rows:
            blocks.append(
                '<div class="card"><div class="sub-band" data-i18n="subSfcElements">SFC Elements</div>'
                '<div class="table-wrap"><table class="data-table">'
                '<thead><tr><th class="num" data-i18n="thIndex">#</th>'
                '<th data-i18n="thType">Type</th>'
                '<th data-i18n="thNameOperand">Name / Operand</th>'
                '<th data-i18n="thDetails">Details</th></tr></thead>'
                f"<tbody>{''.join(sfc_rows)}</tbody></table></div></div>"
            )
    elif routine.fbd_elements or routine.language.upper() == "FBD":
        try:
            from open_ab.ladder.lang_convert import fbd_routine_to_st
            from open_ab.ladder.svg_fbd import render_fbd_svg

            fbd_svg = render_fbd_svg(routine)
            fbd_st = fbd_routine_to_st(routine)
            blocks.append(
                '<div class="rung-card" data-native-view="fbd">'
                '<div class="rung-head"><span><strong>Function Block Diagram</strong></span>'
                '<span class="rung-head-actions">'
                '<div class="seg-toggle" role="group" aria-label="FBD view">'
                '<button type="button" class="seg-btn active" data-card-view="fbd">FBD</button>'
                '<button type="button" class="seg-btn" data-card-view="st">ST</button>'
                '</div>'
                '<span class="badge">FBD</span>'
                '<button type="button" class="btn btn-copy-png" data-i18n="copyPng">Copy PNG</button>'
                '</span></div>'
                f'<div class="card-view active" data-view="fbd"><div class="rung-svg-wrap">{fbd_svg}</div></div>'
                f'<div class="card-view" data-view="st"><pre class="code-well">{_highlight_st(fbd_st)}</pre></div>'
                '</div>'
            )
        except (ImportError, ValueError, RuntimeError):
            pass
    if routine.fbd_elements and not (routine.sfc is not None and not routine.sfc.is_empty):
        rows = []
        for idx, elem in enumerate(routine.fbd_elements):
            etype = _esc(str(elem.get("type") or elem.get("kind") or "BLOCK"))
            ename = _esc(str(elem.get("name") or elem.get("operand") or elem.get("tag") or f"Elem_{idx}"))
            rows.append(
                f'<tr><td class="num mono">{idx}</td>'
                f'<td><span class="badge">{etype}</span></td>'
                f'<td class="mono">{ename}</td>'
                f'<td class="muted">{_esc(json.dumps(elem, sort_keys=True))}</td></tr>'
            )
        blocks.append(
            '<div class="card"><div class="sub-band" data-i18n="subFbdElements">FBD Elements</div>'
            '<div class="table-wrap"><table class="data-table">'
            '<thead><tr><th class="num" data-i18n="thIndex">#</th>'
            '<th data-i18n="thType">Type</th>'
            '<th data-i18n="thNameOperand">Name / Operand</th>'
            '<th data-i18n="thDetails">Details</th></tr></thead>'
            f"<tbody>{''.join(rows)}</tbody></table></div></div>"
        )
    if not blocks:
        if has_oa004:
            meta_html = (
                f'<div class="oa004-callout-meta">{_esc(routine.description)}</div>'
                if routine.description
                else ""
            )
            blocks.append(
                '<div class="oa004-callout" role="note">'
                '<div class="oa004-callout-title" data-i18n="oa004Title">'
                "Protected Logic Body (OA004)</div>"
                '<div class="oa004-callout-body" data-i18n="oa004Body">'
                "This routine's logic body uses Studio 5000's aa 96 aa 0a binary envelope "
                "and cannot be decoded offline from the .ACD archive. Export the project as "
                ".L5X for full routine logic.</div>"
                f"{meta_html}</div>"
            )
            if routine_xrefs:
                xr_rows = "".join(
                    f'<tr><td class="mono">{_esc(xr.tag)}</td>'
                    f'<td><span class="badge">{_esc(xr.access)}</span></td>'
                    f'<td class="muted">{_esc(xr.source)}</td></tr>'
                    for xr in routine_xrefs
                )
                blocks.append(
                    '<div class="card"><div class="sub-band" data-i18n="subXrefRefs">'
                    "Cleartext References (XRefs.Dat)</div>"
                    '<div class="table-wrap"><table class="data-table">'
                    '<thead><tr><th data-i18n="thNameOperand">Name / Operand</th>'
                    '<th data-i18n="thAccess">Access</th>'
                    '<th data-i18n="thSource">Source</th></tr></thead>'
                    f"<tbody>{xr_rows}</tbody></table></div></div>"
                )
        else:
            blocks.append(
                '<p class="muted" data-i18n="noRoutineBody">'
                "No logic statements or rungs in this routine.</p>"
            )

    return (
        '<div class="pane-head">'
        f'<div><span class="pane-title">{_esc(owner)}.{_esc(routine.name)}</span>'
        f' <span class="badge">{_esc(routine.language)}</span>{safety_badge}</div>'
        f'<span class="muted">{_esc(routine.description)}</span>'
        "</div>"
        f'<div class="pane-body">{"".join(blocks)}</div>'
    )


def _severity_badge(severity: str) -> str:
    sev = severity.upper()
    if sev == "ERROR":
        return '<span class="badge badge-error">ERROR</span>'
    if sev == "WARNING":
        return '<span class="badge badge-warn">WARNING</span>'
    return '<span class="badge badge-info">INFO</span>'


def export_html_dossier(ir: ProjectIR, out_path: Path | None = None) -> str:
    """Render a self-contained ISA-101.01 HTML dossier for a ProjectIR."""
    xref = ir.xref if ir.xref else build_xref(ir)
    diagnostics = ir.diagnostics if ir.diagnostics else run_lint(ir)
    hw_inv = build_hardware_inventory(ir)
    plcopen_xml = export_plcopen_xml(ir)

    err_count = sum(1 for d in diagnostics if d.severity.upper() == "ERROR")
    warn_count = sum(1 for d in diagnostics if d.severity.upper() == "WARNING")
    info_count = sum(1 for d in diagnostics if d.severity.upper() == "INFO")
    has_oa004 = ir.format_id.lower() == "acd" and any(d.code == "OA004" for d in diagnostics)
    xrefs_by_loc: dict[str, list[CrossRefEntry]] = {}
    for xr in xref:
        if xr.source == "XRefs.Dat":
            xrefs_by_loc.setdefault(xr.location.lower(), []).append(xr)

    task_safety = {t.name: t.is_safety for t in ir.tasks}
    explorer_parts: list[str] = ['<div class="explorer-title" data-i18n="explorerTitle">Block Explorer</div>']
    routine_views: list[str] = []
    compact_logic_blocks: list[str] = []
    first_routine = True

    for prog in ir.programs:
        is_safety = prog.is_safety or task_safety.get(prog.task, False)
        safety_tag = ' <span class="badge badge-safety" data-i18n="safetyBadge">Safety</span>' if is_safety else ""
        explorer_parts.append(f'<div class="explorer-group"><span>{_esc(prog.name)}</span>{safety_tag}</div>')
        for r_idx, routine in enumerate(prog.routines):
            rid = f"rt-p-{prog.name}-{routine.name}-{r_idx}".replace(" ", "_").replace(":", "_")
            active_cls = " active" if first_routine else ""
            explorer_parts.append(
                f'<button type="button" class="explorer-item{active_cls}" data-routine="{_esc(rid)}">'
                f"<span>{_esc(routine.name)}</span>"
                f'<span class="lang-badge">{_esc(routine.language)}</span></button>'
            )
            detail_html = _render_routine_detail(
                routine,
                prog.name,
                is_safety,
                has_oa004=has_oa004,
                routine_xrefs=xrefs_by_loc.get(f"{prog.name}.{routine.name}".lower()),
            )
            routine_views.append(f'<div id="{_esc(rid)}" class="routine-view{active_cls}">{detail_html}</div>')
            compact_logic_blocks.append(f'<div class="card">{detail_html}</div>')
            first_routine = False

    for aoi in ir.aois:
        explorer_parts.append(
            f'<div class="explorer-group"><span>AOI: {_esc(aoi.name)}</span>'
            '<span class="badge">AOI</span></div>'
        )
        for r_idx, routine in enumerate(aoi.routines):
            rid = f"rt-a-{aoi.name}-{routine.name}-{r_idx}".replace(" ", "_").replace(":", "_")
            active_cls = " active" if first_routine else ""
            explorer_parts.append(
                f'<button type="button" class="explorer-item{active_cls}" data-routine="{_esc(rid)}">'
                f"<span>{_esc(routine.name)}</span>"
                f'<span class="lang-badge">{_esc(routine.language)}</span></button>'
            )
            detail_html = _render_routine_detail(
                routine,
                "AOI:" + aoi.name,
                False,
                has_oa004=has_oa004,
                routine_xrefs=xrefs_by_loc.get(f"AOI:{aoi.name}.{routine.name}".lower()),
            )
            routine_views.append(f'<div id="{_esc(rid)}" class="routine-view{active_cls}">{detail_html}</div>')
            compact_logic_blocks.append(f'<div class="card">{detail_html}</div>')
            first_routine = False

    # Include HMI screens in Block Explorer; clicking switches to the HMI tab and scrolls to screen
    if ir.hmi_screens:
        explorer_parts.append(
            '<div class="explorer-group"><span data-i18n="hmiScreens">HMI Screens</span>'
            '<span class="badge">HMI</span></div>'
        )
        for s_idx, screen in enumerate(ir.hmi_screens):
            rid = f"rt-h-{s_idx}-{screen.name}".replace(" ", "_").replace(":", "_")
            hmi_card_id = f"hmi-screen-{s_idx}"
            active_cls = " active" if first_routine else ""
            explorer_parts.append(
                f'<button type="button" class="explorer-item{active_cls}" '
                f'data-routine="{_esc(rid)}" data-hmi-target="{_esc(hmi_card_id)}">'
                f"<span>{_esc(screen.name)}</span>"
                '<span class="lang-badge">HMI</span></button>'
            )
            hmi_card = _render_hmi_card(screen)
            routine_views.append(
                f'<div id="{_esc(rid)}" class="routine-view{active_cls}">'
                f'<div class="pane-head"><span class="pane-title">{_esc(screen.name)}</span>'
                f'<span class="muted">{_esc(screen.hmi_family)}</span></div>'
                f'<div class="pane-body">{hmi_card}</div></div>'
            )
            first_routine = False

    if not routine_views:
        routine_views.append(
            '<div class="routine-view active"><div class="pane-head">'
            '<span class="pane-title" data-i18n="noRoutinesTitle">No Routines</span></div>'
            '<div class="pane-body"><p class="muted" data-i18n="noRoutinesMsg">'
            'No PLC logic routines were found in this archive.</p></div></div>'
        )

    # Tags table
    tag_rows: list[str] = []
    for tag in ir.tags:
        sbadge = ' <span class="badge badge-safety" data-i18n="safetyBadge">Safety</span>' if tag.is_safety else ""
        search = f"{tag.name} {tag.data_type} {tag.scope} {tag.address} {tag.description}"
        tag_rows.append(
            f'<tr data-search="{_esc(search)}">'
            f'<td class="mono">{_esc(tag.name)}{sbadge}</td>'
            f'<td class="mono">{_esc(tag.data_type)}</td>'
            f"<td>{_esc(tag.scope)}</td>"
            f'<td class="mono">{_esc(tag.address or tag.alias_for or "-")}</td>'
            f"<td>{_esc(tag.description)}</td></tr>"
        )
    tags_tbody = "".join(tag_rows) or '<tr><td colspan="5" class="muted" data-i18n="noTagsMsg">No tags extracted.</td></tr>'

    # XRef table
    xref_rows: list[str] = []
    for entry in xref:
        search = f"{entry.tag} {entry.location} {entry.access} {entry.instruction} {entry.source}"
        xref_rows.append(
            f'<tr data-search="{_esc(search)}">'
            f'<td class="mono">{_esc(entry.tag)}</td>'
            f'<td class="mono">{_esc(entry.location)}</td>'
            f'<td><span class="badge">{_esc(entry.access)}</span></td>'
            f'<td class="mono">{_esc(entry.instruction)}</td>'
            f"<td>{_esc(entry.source)}</td></tr>"
        )
    xref_tbody = "".join(xref_rows) or '<tr><td colspan="5" class="muted" data-i18n="noXrefMsg">No cross-references found.</td></tr>'

    # Lint table
    lint_rows: list[str] = []
    for diag in diagnostics:
        search = f"{diag.code} {diag.severity} {diag.tag} {diag.location} {diag.message}"
        lint_rows.append(
            f'<tr data-search="{_esc(search)}">'
            f'<td class="mono">{_esc(diag.code)}</td>'
            f"<td>{_severity_badge(diag.severity)}</td>"
            f'<td class="mono">{_esc(diag.tag or "-")}</td>'
            f'<td class="mono">{_esc(diag.location or "-")}</td>'
            f"<td>{_esc(diag.message)}</td></tr>"
        )
    lint_tbody = "".join(lint_rows) or '<tr><td colspan="5" class="muted" data-i18n="noLintMsg">No lint diagnostics.</td></tr>'

    # Hardware Section 3g
    dev_rows: list[str] = []
    for node in ir.hardware:
        sbadge = ' <span class="badge badge-safety" data-i18n="safetyBadge">Safety</span>' if node.is_safety else ""
        search = f"{node.name} {node.catalog_number} {node.category} {node.rack_slot_addr} {node.details}"
        dev_rows.append(
            f'<tr data-search="{_esc(search)}">'
            f'<td class="mono">{_esc(node.name)}{sbadge}</td>'
            f'<td class="mono">{_esc(node.catalog_number or "-")}</td>'
            f'<td><span class="badge">{_esc(node.category)}</span></td>'
            f'<td class="mono num">{_esc(node.rack_slot_addr or "-")}</td>'
            f"<td>{_esc(node.firmware)} {_esc(node.details)}</td></tr>"
        )
    dev_tbody = "".join(dev_rows) or (
        '<tr><td colspan="5" class="muted" data-i18n="noHwMsg">No hardware modules recorded for this archive.</td></tr>'
    )

    hw_extra_sections: list[str] = []
    if ir.motion_axes or ir.drives:
        motion_rows: list[str] = []
        for axis_d in hw_inv["motion_axes"]:
            inst_list = axis_d.get("instructions") or []
            inst = ", ".join(inst_list) if inst_list else "-"
            detail = f"Group: {axis_d.get('motion_group') or '-'} | Motion instructions: {inst}"
            if axis_d.get("details"):
                detail += f" | {axis_d['details']}"
            bus_addr = axis_d.get("address") or axis_d.get("module") or axis_d.get("motion_group") or "-"
            search = (
                f"{axis_d['name']} {axis_d['axis_type']} {axis_d.get('motion_group', '')} "
                f"{axis_d.get('module', '')} {bus_addr} {inst}"
            )
            motion_rows.append(
                f'<tr data-search="{_esc(search)}">'
                f'<td class="mono">{_esc(axis_d["name"])}</td>'
                f'<td class="mono">{_esc(axis_d["axis_type"])}</td>'
                f'<td class="mono num">{_esc(bus_addr)}</td>'
                f"<td>{_esc(detail)}</td></tr>"
            )
        for drive in ir.drives:
            model_rating = f"{drive.model} ({drive.rating})" if drive.rating else drive.model
            diff_summary = f"{len(drive.diffs)} non-default parameter(s)"
            search = f"{drive.name} {model_rating} {drive.address} {diff_summary}"
            motion_rows.append(
                f'<tr data-search="{_esc(search)}">'
                f'<td class="mono">{_esc(drive.name)}</td>'
                f'<td class="mono">{_esc(model_rating)}</td>'
                f'<td class="mono num">{_esc(drive.address)}</td>'
                f"<td>{_esc(diff_summary)}</td></tr>"
            )
        hw_extra_sections.append(
            '<div class="sub-band spaced" data-i18n="subDrivesAxes">Drives, Axes &amp; Technology Objects</div>'
            '<div class="table-wrap"><table class="data-table">'
            '<thead><tr><th data-i18n="thName">Name</th>'
            '<th data-i18n="thTypeModel">Type / Model</th>'
            '<th class="num" data-i18n="thBusAddress">Bus / Address</th>'
            '<th data-i18n="thDetailsParams">Details / Parameters</th></tr></thead>'
            f"<tbody>{''.join(motion_rows)}</tbody></table></div>"
        )

    if hw_inv["drive_diffs"]:
        diff_rows: list[str] = []
        for diff in hw_inv["drive_diffs"]:
            model_rating = f"{diff['model']} ({diff['rating']})" if diff["rating"] else diff["model"]
            search = (
                f"{diff['drive']} {model_rating} {diff['address']} "
                f"{diff['param_number']} {diff['name']} {diff['group']} {diff['category']}"
            )
            diff_rows.append(
                f'<tr data-search="{_esc(search)}">'
                f'<td class="mono">{_esc(diff["drive"])}</td>'
                f'<td class="mono">{_esc(model_rating)}</td>'
                f'<td class="mono num">{_esc(diff["address"])}</td>'
                f'<td class="mono">{_esc(diff["param_number"])}</td>'
                f"<td>{_esc(diff['name'])}</td>"
                f"<td>{_esc(diff['group'] or '-')}</td>"
                f'<td class="mono">{_esc(diff["default_value"])}</td>'
                f'<td class="mono">{_esc(diff["actual_value"])}</td>'
                f'<td class="mono">{_esc(diff["units"] or "-")}</td></tr>'
            )
        hw_extra_sections.append(
            '<div class="sub-band spaced" data-i18n="subVfdDiffs">VFD Changed-From-Default Parameter Diffs</div>'
            '<div class="table-wrap"><table class="data-table">'
            '<thead><tr><th data-i18n="thDrive">Drive</th>'
            '<th data-i18n="thModelRating">Model / Rating</th>'
            '<th class="num" data-i18n="thIpAddr">IP / Addr</th>'
            '<th data-i18n="thParamNum">Param #</th>'
            '<th data-i18n="thEnglishName">English Name</th>'
            '<th data-i18n="thGroup">Group</th>'
            '<th data-i18n="thDefault">Default</th>'
            '<th data-i18n="thConfigured">Configured</th>'
            '<th data-i18n="thUnits">Units</th></tr></thead>'
            f"<tbody>{''.join(diff_rows)}</tbody></table></div>"
        )

    # HMI cards + summary table
    hmi_cards_html = "".join(
        _render_hmi_card(screen, card_id=f"hmi-screen-{s_idx}")
        for s_idx, screen in enumerate(ir.hmi_screens)
    )
    hmi_rows: list[str] = []
    for screen in ir.hmi_screens:
        dims = f"{screen.width}x{screen.height}" if screen.width or screen.height else "-"
        refs = ", ".join(screen.tag_refs[:8]) if screen.tag_refs else "-"
        search = f"{screen.name} {screen.hmi_family} {refs} {screen.details}"
        hmi_rows.append(
            f'<tr data-search="{_esc(search)}">'
            f'<td class="mono">{_esc(screen.name)}</td>'
            f'<td><span class="badge">{_esc(screen.hmi_family or "HMI")}</span></td>'
            f'<td class="mono num">{_esc(dims)}</td>'
            f'<td class="num">{len(screen.widgets)}</td>'
            f'<td class="mono">{_esc(refs)}</td></tr>'
        )
    hmi_tbody = "".join(hmi_rows) or '<tr><td colspan="5" class="muted" data-i18n="noHmiMsg">No HMI screens found.</td></tr>'
    if ir.hmi_screens:
        hw_extra_sections.append(
            '<div class="sub-band spaced" data-i18n="subHmiInventory">HMI Inventory</div>'
            '<div class="table-wrap"><table class="data-table">'
            '<thead><tr><th data-i18n="thNameScreen">Name / Screen</th>'
            '<th data-i18n="thType">Type</th>'
            '<th class="num" data-i18n="thSize">Size</th>'
            '<th class="num" data-i18n="thWidgets">Widgets</th>'
            '<th data-i18n="thTagRefs">Tag Refs</th></tr></thead>'
            f"<tbody>{hmi_tbody}</tbody></table></div>"
        )

    ctrl = ir.controller
    meta_parts = [p for p in [ir.format_id, ctrl.processor_type, ctrl.software_version] if p]
    meta_line = " · ".join(meta_parts)
    total_routines = sum(len(p.routines) for p in ir.programs) + sum(len(a.routines) for a in ir.aois)
    summary = hw_inv["summary"]

    err_key = "kpiErrorSingular" if err_count == 1 else "kpiErrors"
    err_lbl = "Error" if err_count == 1 else "Errors"
    warn_key = "kpiWarningSingular" if warn_count == 1 else "kpiWarnings"
    warn_lbl = "Warning" if warn_count == 1 else "Warnings"
    err_pill = f'<span class="kpi-pill kpi-err" data-i18n-tpl="{err_key}" data-n="{err_count}">! {err_count} {err_lbl}</span>' if err_count else ""
    warn_pill = f'<span class="kpi-pill kpi-warn" data-i18n-tpl="{warn_key}" data-n="{warn_count}">▲ {warn_count} {warn_lbl}</span>' if warn_count else ""
    info_pill = f'<span class="kpi-pill kpi-info" data-i18n-tpl="kpiInfo" data-n="{info_count}">◆ {info_count} Info</span>' if info_count else ""

    n_tasks = len(ir.tasks)
    task_key = "kpiTaskSingular" if n_tasks == 1 else "kpiTasks"
    task_lbl = "Task" if n_tasks == 1 else "Tasks"
    rout_key = "kpiRoutineSingular" if total_routines == 1 else "kpiRoutines"
    rout_lbl = "Routine" if total_routines == 1 else "Routines"
    n_tags = len(ir.tags)
    tag_key = "kpiTagSingular" if n_tags == 1 else "kpiTags"
    tag_lbl = "Tag" if n_tags == 1 else "Tags"
    n_axes = summary["motion_axis_count"]
    axis_key = "kpiAxisSingular" if n_axes == 1 else "kpiAxes"
    axis_lbl = "Axis" if n_axes == 1 else "Axes"

    if err_count:
        lint_kpi_cls = " kpi-card-err"
    elif warn_count:
        lint_kpi_cls = " kpi-card-warn"
    elif info_count:
        lint_kpi_cls = " kpi-card-info"
    else:
        lint_kpi_cls = ""

    hmi_cards_block = f'<div class="hmi-grid">{hmi_cards_html}</div>' if hmi_cards_html else ""
    compact_logic_html = (
        "".join(compact_logic_blocks)
        or '<p class="muted" data-i18n="noRoutinesMsg">No PLC logic routines were found in this archive.</p>'
    )
    compact_hmi_html = (
        f'<section id="c-hmi" class="compact-section">'
        f'<div class="compact-section-head" data-i18n="tabHmi" data-count=" ({summary["hmi_screen_count"]})">HMI ({summary["hmi_screen_count"]})</div>'
        f'<div class="compact-section-body">{hmi_cards_html}</div></section>'
        if hmi_cards_html
        else ""
    )

    html_doc = f"""<!doctype html>
<html lang="en" data-theme="light" data-layout="classic">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{_esc(ctrl.name or ir.source_name)} — open-ab Dossier</title>
  <style>{_DOSSIER_CSS}</style>
</head>
<body>
  <script>
    try {{ if (window.self !== window.top) {{ document.documentElement.classList.add("embedded"); }} }} catch (e) {{ document.documentElement.classList.add("embedded"); }}
    try {{
      var pl = (window.parent && window.parent !== window) ? window.parent.document.documentElement.getAttribute("data-layout") : null;
      if (pl === "compact" || pl === "classic") document.documentElement.setAttribute("data-layout", pl);
      var pt = (window.parent && window.parent !== window) ? window.parent.document.documentElement.getAttribute("data-theme") : null;
      if (pt === "dark" || pt === "light") document.documentElement.setAttribute("data-theme", pt);
    }} catch (e) {{}}
  </script>

  <header class="dossier-header">
    <div class="header-left">
      <h1>{_esc(ctrl.name or ir.source_name)}</h1>
      <div class="header-meta"><span data-i18n="dossierSubtitle">open-ab ISA-101 Dossier</span> &middot; {_esc(meta_line)}</div>
    </div>
    <div class="kpi-strip">
      <span class="kpi-pill" data-i18n-tpl="{task_key}" data-n="{n_tasks}">{n_tasks} {task_lbl}</span>
      <span class="kpi-pill" data-i18n-tpl="{rout_key}" data-n="{total_routines}">{total_routines} {rout_lbl}</span>
      <span class="kpi-pill" data-i18n-tpl="{tag_key}" data-n="{n_tags}">{n_tags} {tag_lbl}</span>
      <span class="kpi-pill" data-i18n-tpl="{axis_key}" data-n="{n_axes}">{n_axes} {axis_lbl}</span>
      <span class="kpi-pill" data-i18n-tpl="kpiHmi" data-n="{summary["hmi_screen_count"]}">{summary["hmi_screen_count"]} HMI</span>
      {err_pill}{warn_pill}{info_pill}
    </div>
    <div class="header-actions">
      <input id="global-filter" class="filter-input" type="search" placeholder="Filter tags, xref, lint, hardware...">
      <button id="theme-toggle" class="btn" type="button" data-i18n="toggleTheme">Toggle Theme</button>
    </div>
  </header>

  <nav class="tab-bar" role="tablist">
    <button class="tab-btn active" type="button" data-tab="logic" data-i18n="tabLogic">Logic</button>
    <button class="tab-btn" type="button" data-tab="tags" data-i18n="tabTags" data-count=" ({len(ir.tags)})">Tags ({len(ir.tags)})</button>
    <button class="tab-btn" type="button" data-tab="xref" data-i18n="tabXref" data-count=" ({len(xref)})">Cross-Reference ({len(xref)})</button>
    <button class="tab-btn" type="button" data-tab="lint" data-i18n="tabLint" data-count=" ({len(diagnostics)})">Lint ({len(diagnostics)})</button>
    <button class="tab-btn" type="button" data-tab="hardware" data-i18n="tabHardware" data-count=" ({summary["device_count"]})">Hardware &amp; Motion ({summary["device_count"]})</button>
    <button class="tab-btn" type="button" data-tab="hmi" data-i18n="tabHmi" data-count=" ({summary["hmi_screen_count"]})">HMI ({summary["hmi_screen_count"]})</button>
    <button class="tab-btn" type="button" data-tab="plcopen" data-i18n="tabPlcopen">PLCopen XML</button>
    <div class="seg-toggle bulk-view-toggle" id="bulk-view-toggle" role="group" aria-label="View all routines as">
      <button class="seg-btn active" data-bulk-view="default" type="button" data-i18n="bulkDefault">Default</button>
      <button class="seg-btn" data-bulk-view="lad" type="button" data-i18n="bulkAllLad">All LAD</button>
      <button class="seg-btn" data-bulk-view="fbd" type="button" data-i18n="bulkAllFbd">All FBD</button>
      <button class="seg-btn" data-bulk-view="st" type="button" data-i18n="bulkAllSt">All ST</button>
    </div>
  </nav>

  <main>
    <section id="tab-logic" class="tab-panel active">
      <div class="explorer-grid">
        <aside class="card">{"".join(explorer_parts)}</aside>
        <div class="card">{"".join(routine_views)}</div>
      </div>
    </section>

    <section id="tab-tags" class="tab-panel">
      <div class="card">
        <div class="table-toolbar"><strong data-i18n="tbTags">Tags &amp; Symbols</strong><span class="muted" data-i18n-tpl="tbCountTotal" data-n="{len(ir.tags)}">{len(ir.tags)} total</span></div>
        <div class="table-wrap">
          <table class="data-table">
            <thead><tr><th data-i18n="thName">Name</th><th data-i18n="thType">Type</th><th data-i18n="thScope">Scope</th><th data-i18n="thAddressAlias">Address / Alias</th><th data-i18n="thDescription">Description</th></tr></thead>
            <tbody>{tags_tbody}</tbody>
          </table>
        </div>
      </div>
    </section>

    <section id="tab-xref" class="tab-panel">
      <div class="card">
        <div class="table-toolbar"><strong data-i18n="tbXref">Cross-Reference</strong><span class="muted" data-i18n-tpl="tbCountRefs" data-n="{len(xref)}">{len(xref)} references</span></div>
        <div class="table-wrap">
          <table class="data-table">
            <thead><tr><th data-i18n="thTag">Tag</th><th data-i18n="thLocation">Location</th><th data-i18n="thAccess">Access</th><th data-i18n="thInstruction">Instruction</th><th data-i18n="thSource">Source</th></tr></thead>
            <tbody>{xref_tbody}</tbody>
          </table>
        </div>
      </div>
    </section>

    <section id="tab-lint" class="tab-panel">
      <div class="card">
        <div class="table-toolbar"><strong data-i18n="tbLint">Static Diagnostics (OA001–OA006)</strong><span class="muted" data-i18n-tpl="tbCountFindings" data-n="{len(diagnostics)}">{len(diagnostics)} findings</span></div>
        <div class="table-wrap">
          <table class="data-table">
            <thead><tr><th data-i18n="thCode">Code</th><th data-i18n="thSeverity">Severity</th><th data-i18n="thTag">Tag</th><th data-i18n="thLocation">Location</th><th data-i18n="thMessage">Message</th></tr></thead>
            <tbody>{lint_tbody}</tbody>
          </table>
        </div>
      </div>
    </section>

    <section id="tab-hardware" class="tab-panel">
      <div class="card">
        <div class="table-toolbar"><strong data-i18n="tbHardware">Hardware, Motion &amp; Drive Inventory</strong><span class="muted" data-i18n-tpl="tbCountSafety" data-n="{summary["safety_count"]}">{summary["safety_count"]} safety module(s)</span></div>
        <div class="sub-band" data-i18n="subDevicesModules">Devices &amp; Modules</div>
        <div class="table-wrap">
          <table class="data-table">
            <thead><tr><th data-i18n="thNameStation">Name / Station</th><th data-i18n="thModelCatalog">Model / Catalog</th><th data-i18n="thCategory">Category</th><th class="num" data-i18n="thRackSlotAddr">Rack / Slot / Addr</th><th data-i18n="thFirmwareDetails">Firmware / Details</th></tr></thead>
            <tbody>{dev_tbody}</tbody>
          </table>
        </div>
        {"".join(hw_extra_sections)}
      </div>
    </section>

    <section id="tab-hmi" class="tab-panel">
      <div class="card">
        <div class="table-toolbar"><strong data-i18n="tbHmi">HMI Screens &amp; Tag Links</strong><span class="muted" data-i18n-tpl="tbCountScreens" data-n="{summary["hmi_screen_count"]}">{summary["hmi_screen_count"]} screen(s)</span></div>
        {hmi_cards_block}
        <div class="sub-band" data-i18n="subHmiSummary">HMI Summary Table</div>
        <div class="table-wrap">
          <table class="data-table">
            <thead><tr><th data-i18n="thScreen">Screen</th><th data-i18n="thFamily">Family</th><th class="num" data-i18n="thDimensions">Dimensions</th><th class="num" data-i18n="thWidgets">Widgets</th><th data-i18n="thTagReferences">Tag References</th></tr></thead>
            <tbody>{hmi_tbody}</tbody>
          </table>
        </div>
      </div>
    </section>

    <section id="tab-plcopen" class="tab-panel">
      <div class="card">
        <div class="table-toolbar">
          <span style="display:flex;align-items:center;gap:8px">
            <strong class="mono">plcopen.xml</strong>
            <span class="badge">TC6 XML (tc6_0201)</span>
          </span>
          <span style="display:flex;gap:6px">
            <button type="button" class="btn btn-copy-code" data-i18n="copy">Copy</button>
            <button type="button" class="btn btn-primary btn-dl-code" data-filename="plcopen.xml" data-mime="application/xml;charset=utf-8" data-i18n="downloadXml">Download</button>
          </span>
        </div>
        <textarea class="raw-source hidden" aria-hidden="true">{html.escape(plcopen_xml)}</textarea>
        <pre class="code-well">{html.escape(plcopen_xml)}</pre>
      </div>
    </section>
  </main>

  <div class="compact-shell">
    <aside class="compact-sidebar">
      <div>
        <div class="compact-brand-title">{_esc(ctrl.name or ir.source_name)}</div>
        <div class="compact-brand-sub">{_esc(meta_line)}</div>
      </div>
      <nav class="compact-nav">
        <a href="#c-overview" data-i18n="overview">Overview</a>
        <a href="#c-logic" data-i18n="tabLogic">Logic</a>
        <a href="#c-hmi" data-i18n="tabHmi">HMI</a>
        <a href="#c-hardware" data-i18n="tabHardware">Hardware &amp; Motion</a>
        <a href="#c-tags" data-i18n="tabTags">Tags</a>
        <a href="#c-lint" data-i18n="tabLint">Lint</a>
        <a href="#c-plcopen" data-i18n="tabPlcopen">PLCopen XML</a>
      </nav>
      <button id="compact-theme-toggle" class="btn" type="button" data-i18n="toggleTheme">Toggle Theme</button>
    </aside>
    <div class="compact-main">
      <section id="c-overview">
        <div class="compact-overview-head">
          <h1>{_esc(ctrl.name or ir.source_name)}</h1>
          <span class="muted">{_esc(meta_line)}</span>
        </div>
        <div class="kpi-grid">
          <div class="kpi-card"><div class="kpi-card-label" data-i18n="tasks">Tasks</div><div class="kpi-card-value">{len(ir.tasks)}</div></div>
          <div class="kpi-card"><div class="kpi-card-label" data-i18n="routines">Routines</div><div class="kpi-card-value">{total_routines}</div></div>
          <div class="kpi-card"><div class="kpi-card-label" data-i18n="tags">Tags</div><div class="kpi-card-value">{len(ir.tags)}</div></div>
          <div class="kpi-card"><div class="kpi-card-label" data-i18n="drivesAxes">Drives / Axes</div><div class="kpi-card-value">{summary["drive_count"]} / {summary["motion_axis_count"]}</div></div>
          <div class="kpi-card"><div class="kpi-card-label" data-i18n="hmiScreens">HMI Screens</div><div class="kpi-card-value">{summary["hmi_screen_count"]}</div></div>
          <div class="kpi-card{lint_kpi_cls}"><div class="kpi-card-label" data-i18n="lintFindings">Lint Findings</div><div class="kpi-card-value">{len(diagnostics)}</div></div>
        </div>
      </section>
      <section id="c-logic" class="compact-section">
        <div class="compact-section-head compact-section-head-row">
          <span data-i18n="tabLogic" data-count=" ({total_routines})">Logic ({total_routines})</span>
          <div class="seg-toggle bulk-view-toggle" id="compact-bulk-view-toggle" role="group" aria-label="View all routines as">
            <button class="seg-btn active" data-bulk-view="default" type="button" data-i18n="bulkDefault">Default</button>
            <button class="seg-btn" data-bulk-view="lad" type="button" data-i18n="bulkAllLad">All LAD</button>
            <button class="seg-btn" data-bulk-view="fbd" type="button" data-i18n="bulkAllFbd">All FBD</button>
            <button class="seg-btn" data-bulk-view="st" type="button" data-i18n="bulkAllSt">All ST</button>
          </div>
        </div>
        <div class="compact-section-body">{compact_logic_html}</div>
      </section>
      {compact_hmi_html}
      <section id="c-hardware" class="compact-section">
        <div class="compact-section-head" data-i18n="tabHardware" data-count=" ({summary["device_count"]})">Hardware &amp; Motion ({summary["device_count"]})</div>
        <div class="table-wrap"><table class="data-table">
          <thead><tr><th data-i18n="thName">Name</th><th data-i18n="thModel">Model</th><th data-i18n="thCategory">Category</th><th class="num" data-i18n="thAddr">Addr</th><th data-i18n="thDetails">Details</th></tr></thead>
          <tbody>{dev_tbody}</tbody>
        </table></div>
      </section>
      <section id="c-tags" class="compact-section">
        <div class="compact-section-head" data-i18n="tabTags" data-count=" ({len(ir.tags)})">Tags ({len(ir.tags)})</div>
        <div class="table-wrap"><table class="data-table">
          <thead><tr><th data-i18n="thName">Name</th><th data-i18n="thType">Type</th><th data-i18n="thScope">Scope</th><th data-i18n="thAddress">Address</th><th data-i18n="thDescription">Description</th></tr></thead>
          <tbody>{tags_tbody}</tbody>
        </table></div>
      </section>
      <section id="c-lint" class="compact-section">
        <div class="compact-section-head" data-i18n="tabLint" data-count=" ({len(diagnostics)})">Lint ({len(diagnostics)})</div>
        <div class="table-wrap"><table class="data-table">
          <thead><tr><th data-i18n="thCode">Code</th><th data-i18n="thSeverity">Severity</th><th data-i18n="thTag">Tag</th><th data-i18n="thLocation">Location</th><th data-i18n="thMessage">Message</th></tr></thead>
          <tbody>{lint_tbody}</tbody>
        </table></div>
      </section>
      <section id="c-plcopen" class="compact-section">
        <div class="compact-section-head" data-i18n="tabPlcopen">PLCopen XML</div>
        <pre class="code-well">{html.escape(plcopen_xml)}</pre>
      </section>
    </div>
  </div>

  <footer class="footer">
    Generated offline by <strong>open-ab {_esc(__version__)}</strong> (clean-room MIT). Not affiliated with Rockwell Automation or Allen-Bradley.
  </footer>
  <script>{_DOSSIER_JS}</script>
</body>
</html>
"""
    if out_path is not None:
        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(html_doc, encoding="utf-8")
    return html_doc
