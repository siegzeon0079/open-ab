"""Self-contained ISA-101.01 HTML dossier exporter (Classic & Compact, EN/ES, Light/Dark)."""

from __future__ import annotations

import html
from pathlib import Path

from open_ab import __version__
from open_ab.analysis.hardware import build_hardware_inventory
from open_ab.analysis.lint import run_lint
from open_ab.analysis.xref import build_xref
from open_ab.exporters.html_dossier_assets import _DOSSIER_CSS, _DOSSIER_JS
from open_ab.exporters.html_dossier_sections import (
    _esc,
    _highlight_st,
    _render_hmi_card,
    _render_routine_detail,
    _render_rung_html,
    _severity_badge,
)
from open_ab.exporters.plcopen_xml import export_plcopen_xml
from open_ab.ir.model import CrossRefEntry, ProjectIR

__all__ = [
    "_DOSSIER_CSS",
    "_DOSSIER_JS",
    "_esc",
    "_highlight_st",
    "_render_hmi_card",
    "_render_routine_detail",
    "_render_rung_html",
    "_severity_badge",
    "export_html_dossier",
]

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
