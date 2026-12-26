"""Self-contained ISA-101.01 HTML dossier exporter."""

from __future__ import annotations

import html
import re
from pathlib import Path

from open_ab import __version__
from open_ab.analysis.hardware import build_hardware_inventory
from open_ab.analysis.lint import run_lint
from open_ab.analysis.xref import build_xref
from open_ab.ir.model import ProjectIR, RoutineInfo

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
  --accent-error: #EF4444;
  --accent-error-bg: rgba(220, 38, 38, 0.22);
  --accent-error-ink: #FCA5A5;
  --accent-warn: #F59E0B;
  --accent-warn-bg: rgba(217, 119, 6, 0.22);
  --accent-warn-ink: #FCD34D;
  --accent-info: #38BDF8;
  --accent-info-bg: rgba(3, 105, 161, 0.24);
  --accent-info-ink: #93C5FD;
  --code-bg: #161A20;
  --hover-bg: #333C48;
  --svg-bg: #2D3540;
  --svg-hdr-bg: #252B33;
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
html, body { margin: 0; padding: 0; }
body {
  font-family: var(--font-ui);
  font-size: 14px;
  line-height: 1.5;
  background: var(--bg-canvas);
  color: var(--ink-primary);
}
.mono { font-family: var(--font-mono); }
.num { font-variant-numeric: tabular-nums; text-align: right; }

.dossier-header {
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
  line-height: 1.25;
}
.header-meta {
  font-size: 12px;
  color: var(--ink-secondary);
}
.kpi-strip {
  display: flex;
  align-items: center;
  gap: 6px;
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
  padding: 5px 10px;
  border-radius: 4px;
  border: 1px solid var(--border);
  background: var(--bg-elevated);
  color: var(--ink-primary);
  cursor: pointer;
}
.btn:hover { border-color: var(--accent-active); }
.btn-primary {
  background: var(--accent-active);
  border-color: var(--accent-active);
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
.pane-title {
  font-size: 14px;
  font-weight: 700;
}
.pane-body { padding: 12px; display: flex; flex-direction: column; gap: 10px; }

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
  background: var(--bg-surface);
  border-bottom: 1px solid var(--border);
}
.rung-comment { color: var(--ink-secondary); font-weight: 400; margin-left: 6px; }
.rung-svg-wrap { padding: 8px 10px; overflow-x: auto; background: var(--bg-elevated); }
.rung-svg-wrap svg.lad-svg { width: 100%; height: auto; display: block; }
.rung-svg-wrap svg.wide-svg { width: auto; min-width: 100%; max-width: none; height: auto; display: block; }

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
  padding: 8px 12px;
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
table.data-table {
  width: 100%;
  border-collapse: collapse;
}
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
  line-height: 1.3;
  padding: 2px 7px;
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

.muted { color: var(--ink-secondary); font-size: 13px; }
.footer {
  padding: 8px 18px;
  font-size: 11px;
  color: var(--ink-secondary);
  border-top: 1px solid var(--border);
  background: var(--bg-surface);
  margin-top: 12px;
}
"""

_DOSSIER_JS = """
(function() {
  var saved = null;
  try { saved = localStorage.getItem('open-ab-theme'); } catch (e) {}
  if (saved === 'dark' || saved === 'light') {
    document.documentElement.setAttribute('data-theme', saved);
  }
  var toggle = document.getElementById('theme-toggle');
  if (toggle) {
    toggle.addEventListener('click', function() {
      var cur = document.documentElement.getAttribute('data-theme') || 'light';
      var next = cur === 'dark' ? 'light' : 'dark';
      document.documentElement.setAttribute('data-theme', next);
      try { localStorage.setItem('open-ab-theme', next); } catch (e) {}
    });
  }
  document.querySelectorAll('.tab-btn').forEach(function(btn) {
    btn.addEventListener('click', function() {
      var target = btn.getAttribute('data-tab');
      document.querySelectorAll('.tab-btn').forEach(function(b) { b.classList.remove('active'); });
      document.querySelectorAll('.tab-panel').forEach(function(p) { p.classList.remove('active'); });
      btn.classList.add('active');
      var panel = document.getElementById('tab-' + target);
      if (panel) panel.classList.add('active');
    });
  });
  document.querySelectorAll('.explorer-item').forEach(function(btn) {
    btn.addEventListener('click', function() {
      var target = btn.getAttribute('data-routine');
      document.querySelectorAll('.explorer-item').forEach(function(b) { b.classList.remove('active'); });
      document.querySelectorAll('.routine-view').forEach(function(v) { v.classList.remove('active'); });
      btn.classList.add('active');
      var view = document.getElementById(target);
      if (view) view.classList.add('active');
    });
  });
  var filterInput = document.getElementById('global-filter');
  if (filterInput) {
    filterInput.addEventListener('input', function() {
      var q = filterInput.value.trim().toLowerCase();
      document.querySelectorAll('table.data-table tbody tr[data-search]').forEach(function(tr) {
        var hay = (tr.getAttribute('data-search') || '').toLowerCase();
        tr.style.display = (!q || hay.indexOf(q) !== -1) ? '' : 'none';
      });
    });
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
    comment_html = f'<span class="rung-comment">{_esc(comment)}</span>' if comment else ""
    try:
        from open_ab.ladder.svg_ladder import render_rung_svg

        svg = render_rung_svg(neutral_text, rung_number=rung_number, comment=comment)
        body = f'<div class="rung-svg-wrap">{svg}</div>'
    except (ImportError, ValueError, RuntimeError):
        body = f'<pre class="code-well">{_esc(neutral_text)}</pre>'
    return (
        f'<div class="rung-card">'
        f'<div class="rung-head"><span><strong>Rung {rung_number}</strong>{comment_html}</span>'
        f'<span class="badge">RLL</span></div>'
        f"{body}</div>"
    )


def _render_routine_detail(routine: RoutineInfo, owner: str, is_safety: bool) -> str:
    safety_badge = ' <span class="badge badge-safety">Safety</span>' if is_safety else ""
    blocks: list[str] = []
    if routine.rungs:
        for rung in routine.rungs:
            blocks.append(_render_rung_html(rung.neutral_text, rung.number, rung.comment))
    if routine.st_lines:
        raw_st = "\n".join(routine.st_lines)
        blocks.append(
            '<div class="rung-card">'
            '<div class="rung-head"><span><strong>Structured Text</strong></span>'
            '<span class="badge">ST</span></div>'
            f'<pre class="code-well">{_highlight_st(raw_st)}</pre>'
            "</div>"
        )
    if routine.fbd_elements or routine.language.upper() == "FBD":
        try:
            from open_ab.ladder.svg_fbd import render_fbd_svg

            fbd_svg = render_fbd_svg(routine)
            blocks.append(
                '<div class="rung-card">'
                '<div class="rung-head"><span><strong>Function Block Diagram</strong></span>'
                '<span class="badge">FBD</span></div>'
                f'<div class="rung-svg-wrap">{fbd_svg}</div>'
                "</div>"
            )
        except (ImportError, ValueError, RuntimeError):
            pass
    if routine.fbd_elements:
        rows = []
        for idx, elem in enumerate(routine.fbd_elements):
            etype = _esc(str(elem.get("type") or elem.get("kind") or "BLOCK"))
            ename = _esc(str(elem.get("name") or elem.get("operand") or elem.get("tag") or f"Elem_{idx}"))
            rows.append(
                f"<tr><td class=\"num mono\">{idx}</td>"
                f"<td><span class=\"badge\">{etype}</span></td>"
                f"<td class=\"mono\">{ename}</td>"
                f"<td class=\"muted\">{_esc(str(elem))}</td></tr>"
            )
        blocks.append(
            '<div class="card"><div class="sub-band">FBD Elements</div>'
            '<div class="table-wrap"><table class="data-table">'
            "<thead><tr><th class=\"num\">#</th><th>Type</th><th>Name / Operand</th><th>Details</th></tr></thead>"
            f"<tbody>{''.join(rows)}</tbody></table></div></div>"
        )
    if not blocks:
        blocks.append('<p class="muted">No rungs, ST lines, or FBD elements extracted for this routine.</p>')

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

    err_count = sum(1 for d in diagnostics if d.severity.upper() == "ERROR")
    warn_count = sum(1 for d in diagnostics if d.severity.upper() == "WARNING")
    info_count = sum(1 for d in diagnostics if d.severity.upper() == "INFO")

    task_safety = {t.name: t.is_safety for t in ir.tasks}
    explorer_parts: list[str] = ['<div class="explorer-title">Block Explorer</div>']
    routine_views: list[str] = []
    first_routine = True

    for prog in ir.programs:
        is_safety = prog.is_safety or task_safety.get(prog.task, False)
        safety_tag = ' <span class="badge badge-safety">Safety</span>' if is_safety else ""
        explorer_parts.append(f'<div class="explorer-group"><span>{_esc(prog.name)}</span>{safety_tag}</div>')
        for r_idx, routine in enumerate(prog.routines):
            rid = f"rt-p-{prog.name}-{routine.name}-{r_idx}".replace(" ", "_").replace(":", "_")
            active_cls = " active" if first_routine else ""
            explorer_parts.append(
                f'<button type="button" class="explorer-item{active_cls}" data-routine="{_esc(rid)}">'
                f"<span>{_esc(routine.name)}</span>"
                f'<span class="lang-badge">{_esc(routine.language)}</span></button>'
            )
            routine_views.append(
                f'<div id="{_esc(rid)}" class="routine-view{active_cls}">'
                f"{_render_routine_detail(routine, prog.name, is_safety)}</div>"
            )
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
            routine_views.append(
                f'<div id="{_esc(rid)}" class="routine-view{active_cls}">'
                f"{_render_routine_detail(routine, 'AOI:' + aoi.name, False)}</div>"
            )
            first_routine = False

    if not routine_views:
        routine_views.append(
            '<div class="routine-view active"><div class="pane-head">'
            '<span class="pane-title">No Routines</span></div>'
            '<div class="pane-body"><p class="muted">No PLC logic routines were found in this archive.</p></div></div>'
        )

    # Tags table
    tag_rows: list[str] = []
    for tag in ir.tags:
        sbadge = ' <span class="badge badge-safety">Safety</span>' if tag.is_safety else ""
        search = f"{tag.name} {tag.data_type} {tag.scope} {tag.address} {tag.description}"
        tag_rows.append(
            f'<tr data-search="{_esc(search)}">'
            f'<td class="mono">{_esc(tag.name)}{sbadge}</td>'
            f'<td class="mono">{_esc(tag.data_type)}</td>'
            f"<td>{_esc(tag.scope)}</td>"
            f'<td class="mono">{_esc(tag.address or tag.alias_for or "-")}</td>'
            f"<td>{_esc(tag.description)}</td></tr>"
        )
    tags_tbody = "".join(tag_rows) or '<tr><td colspan="5" class="muted">No tags extracted.</td></tr>'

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
    xref_tbody = "".join(xref_rows) or '<tr><td colspan="5" class="muted">No cross-references found.</td></tr>'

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
    lint_tbody = "".join(lint_rows) or '<tr><td colspan="5" class="muted">No lint diagnostics.</td></tr>'

    # Hardware Section 3g
    dev_rows: list[str] = []
    for node in ir.hardware:
        sbadge = ' <span class="badge badge-safety">Safety</span>' if node.is_safety else ""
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
        '<tr><td colspan="5" class="muted">No hardware modules recorded for this archive.</td></tr>'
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
            '<div class="sub-band spaced">Drives, Axes &amp; Technology Objects</div>'
            '<div class="table-wrap"><table class="data-table">'
            "<thead><tr><th>Name</th><th>Type / Model</th>"
            '<th class="num">Bus / Address</th><th>Details / Parameters</th></tr></thead>'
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
            '<div class="sub-band spaced">VFD Changed-From-Default Parameter Diffs</div>'
            '<div class="table-wrap"><table class="data-table">'
            "<thead><tr><th>Drive</th><th>Model / Rating</th><th class=\"num\">IP / Addr</th>"
            "<th>Param #</th><th>English Name</th><th>Group</th>"
            "<th>Default</th><th>Configured</th><th>Units</th></tr></thead>"
            f"<tbody>{''.join(diff_rows)}</tbody></table></div>"
        )

    # HMI section (inside Hardware 3g + standalone HMI tab)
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
    hmi_tbody = "".join(hmi_rows) or '<tr><td colspan="5" class="muted">No HMI screens found.</td></tr>'
    if ir.hmi_screens:
        hw_extra_sections.append(
            '<div class="sub-band spaced">HMI Inventory</div>'
            '<div class="table-wrap"><table class="data-table">'
            "<thead><tr><th>Name / Screen</th><th>Type</th>"
            '<th class="num">Size</th><th class="num">Widgets</th><th>Tag Refs</th></tr></thead>'
            f"<tbody>{hmi_tbody}</tbody></table></div>"
        )

    ctrl = ir.controller
    meta_parts = [p for p in [ir.format_id, ctrl.processor_type, ctrl.software_version] if p]
    meta_line = " · ".join(meta_parts)

    total_routines = sum(len(p.routines) for p in ir.programs) + sum(len(a.routines) for a in ir.aois)
    summary = hw_inv["summary"]

    err_pill = f'<span class="kpi-pill kpi-err">! {err_count} Errors</span>' if err_count else ""
    warn_pill = f'<span class="kpi-pill kpi-warn">▲ {warn_count} Warnings</span>' if warn_count else ""
    info_pill = f'<span class="kpi-pill kpi-info">◆ {info_count} Info</span>' if info_count else ""

    html_doc = f"""<!doctype html>
<html lang="en" data-theme="light">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{_esc(ctrl.name or ir.source_name)} — open-ab Dossier</title>
  <style>{_DOSSIER_CSS}</style>
</head>
<body>
  <header class="dossier-header">
    <div class="header-left">
      <h1>{_esc(ctrl.name or ir.source_name)}</h1>
      <div class="header-meta">{_esc(meta_line)}</div>
    </div>
    <div class="kpi-strip">
      <span class="kpi-pill">{len(ir.tasks)} Tasks</span>
      <span class="kpi-pill">{total_routines} Routines</span>
      <span class="kpi-pill">{len(ir.tags)} Tags</span>
      <span class="kpi-pill">{summary["motion_axis_count"]} Axes</span>
      <span class="kpi-pill">{summary["hmi_screen_count"]} HMI</span>
      {err_pill}{warn_pill}{info_pill}
    </div>
    <div class="header-actions">
      <input id="global-filter" class="filter-input" type="search" placeholder="Filter tags, xref, lint, hardware...">
      <button id="theme-toggle" class="btn" type="button">Toggle Theme</button>
    </div>
  </header>

  <nav class="tab-bar" role="tablist">
    <button class="tab-btn active" type="button" data-tab="logic">Logic</button>
    <button class="tab-btn" type="button" data-tab="tags">Tags ({len(ir.tags)})</button>
    <button class="tab-btn" type="button" data-tab="xref">Cross-Reference ({len(xref)})</button>
    <button class="tab-btn" type="button" data-tab="lint">Lint ({len(diagnostics)})</button>
    <button class="tab-btn" type="button" data-tab="hardware">Hardware &amp; Motion ({summary["device_count"]})</button>
    <button class="tab-btn" type="button" data-tab="hmi">HMI ({summary["hmi_screen_count"]})</button>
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
        <div class="table-toolbar"><strong>Tags &amp; Symbols</strong><span class="muted">{len(ir.tags)} total</span></div>
        <div class="table-wrap">
          <table class="data-table">
            <thead><tr><th>Name</th><th>Type</th><th>Scope</th><th>Address / Alias</th><th>Description</th></tr></thead>
            <tbody>{tags_tbody}</tbody>
          </table>
        </div>
      </div>
    </section>

    <section id="tab-xref" class="tab-panel">
      <div class="card">
        <div class="table-toolbar"><strong>Cross-Reference</strong><span class="muted">{len(xref)} references</span></div>
        <div class="table-wrap">
          <table class="data-table">
            <thead><tr><th>Tag</th><th>Location</th><th>Access</th><th>Instruction</th><th>Source</th></tr></thead>
            <tbody>{xref_tbody}</tbody>
          </table>
        </div>
      </div>
    </section>

    <section id="tab-lint" class="tab-panel">
      <div class="card">
        <div class="table-toolbar"><strong>Static Diagnostics (OA001–OA006)</strong><span class="muted">{len(diagnostics)} findings</span></div>
        <div class="table-wrap">
          <table class="data-table">
            <thead><tr><th>Code</th><th>Severity</th><th>Tag</th><th>Location</th><th>Message</th></tr></thead>
            <tbody>{lint_tbody}</tbody>
          </table>
        </div>
      </div>
    </section>

    <section id="tab-hardware" class="tab-panel">
      <div class="card">
        <div class="table-toolbar"><strong>Hardware, Motion &amp; Drive Inventory</strong><span class="muted">{summary["safety_count"]} safety module(s)</span></div>
        <div class="sub-band">Devices &amp; Modules</div>
        <div class="table-wrap">
          <table class="data-table">
            <thead><tr><th>Name / Station</th><th>Model / Catalog</th><th>Category</th><th class="num">Rack / Slot / Addr</th><th>Firmware / Details</th></tr></thead>
            <tbody>{dev_tbody}</tbody>
          </table>
        </div>
        {"".join(hw_extra_sections)}
      </div>
    </section>

    <section id="tab-hmi" class="tab-panel">
      <div class="card">
        <div class="table-toolbar"><strong>HMI Screens &amp; Tag Links</strong><span class="muted">{summary["hmi_screen_count"]} screen(s)</span></div>
        <div class="table-wrap">
          <table class="data-table">
            <thead><tr><th>Screen</th><th>Family</th><th class="num">Dimensions</th><th class="num">Widgets</th><th>Tag References</th></tr></thead>
            <tbody>{hmi_tbody}</tbody>
          </table>
        </div>
      </div>
    </section>
  </main>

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
