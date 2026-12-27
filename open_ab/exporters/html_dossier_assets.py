"""Static CSS and JavaScript assets for the ISA-101.01 HTML dossier exporter."""

from __future__ import annotations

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
