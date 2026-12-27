"""Section and card HTML rendering helpers for the ISA-101.01 HTML dossier exporter."""

from __future__ import annotations

import html
import json
import re

from open_ab.ir.model import CrossRefEntry, HmiScreenInfo, RoutineInfo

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

