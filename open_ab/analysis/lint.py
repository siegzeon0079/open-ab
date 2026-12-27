"""Clean-room static diagnostics (OA001-OA006)."""

from __future__ import annotations

import re
from collections import defaultdict

from open_ab.analysis.xref import build_xref
from open_ab.ir.model import CrossRefEntry, LintDiagnostic, ProjectIR

_HMI_EXPR_RE = re.compile(r"\{(?:::)?\[[^\]]+\](?:Program:[^.}]+?\.)?([^}\s]+)\}")

_SAFETY_COMM_CATEGORIES = frozenset(
    {
        "safety",
        "comm",
        "comms",
        "communication",
        "communications",
        "network",
        "ethernet",
        "fieldbus",
    }
)

_SAFETY_COMM_KEYWORDS = (
    "safety",
    "sto",
    "safe torque",
    "comm",
    "ethernet",
    "ip addr",
    "subnet",
    "gateway",
    "baud",
    "node addr",
    "fault action",
    "start source",
    "speed reference",
)


def _normalize_base_tag(name: str) -> str:
    base = name.strip()
    if "[" in base:
        base = base.split("[", 1)[0]
    if "." in base:
        base = base.split(".", 1)[0]
    return base


def _is_safety_or_comm_override(category: str, name: str, param_number: str) -> bool:
    cat = category.strip().lower()
    if cat in _SAFETY_COMM_CATEGORIES:
        return True
    haystack = f"{name} {param_number}".lower()
    return any(kw in haystack for kw in _SAFETY_COMM_KEYWORDS)


def _collect_known_tag_keys(ir: ProjectIR) -> set[str]:
    keys: set[str] = set()
    has_plc = bool(ir.programs or ir.aois)
    for tag in ir.tags:
        # When paired with a PLC, prefer resolving HMI refs against PLC/symbol tags
        # and HMI_TagDB entries whose addresses exist.
        if has_plc and tag.scope == "HMI_TagDB" and not tag.address:
            continue
        if tag.name:
            keys.add(tag.name.lower())
            keys.add(_normalize_base_tag(tag.name).lower())
        if tag.address:
            keys.add(tag.address.lower())
            keys.add(_normalize_base_tag(tag.address).lower())
    for axis in ir.motion_axes:
        if axis.name:
            keys.add(axis.name.lower())
    for drive in ir.drives:
        if drive.name:
            keys.add(drive.name.lower())
    return keys


def _run_oa001(ir: ProjectIR, xref: list[CrossRefEntry]) -> list[LintDiagnostic]:
    """OA001: Duplicate destructive OTE coil on the same scoped tag."""
    ctrl_tags: set[str] = set()
    prog_tags: dict[str, set[str]] = defaultdict(set)
    for tag in ir.tags:
        if not tag.name:
            continue
        base = _normalize_base_tag(tag.name).lower()
        scope_low = tag.scope.strip().lower()
        if scope_low in ("controller", "global", ""):
            ctrl_tags.add(base)
        else:
            if scope_low.startswith("program:"):
                scope_low = scope_low.split(":", 1)[1].strip()
            prog_tags[scope_low].add(base)
    aoi_names: set[str] = {a.name.lower() for a in ir.aois if a.name}

    ote_locs: dict[tuple[str, str], list[str]] = defaultdict(list)
    for entry in xref:
        if entry.instruction.upper() != "OTE" or entry.access != "WRITE":
            continue
        base = _normalize_base_tag(entry.tag).lower()
        loc = entry.location
        if loc.startswith("AOI:"):
            rest = loc[4:]
            aoi_owner = rest.split(".", 1)[0].split(":", 1)[0]
            scope_key = (f"AOI:{aoi_owner}", entry.tag)
        else:
            owner = loc.split(".", 1)[0] if "." in loc else ""
            owner_low = owner.lower()
            if owner and (
                owner_low in aoi_names
                or base in prog_tags.get(owner_low, set())
                or (bool(ctrl_tags) and base not in ctrl_tags)
            ):
                scope_key = (owner, entry.tag)
            else:
                scope_key = ("Controller", entry.tag)
        if loc not in ote_locs[scope_key]:
            ote_locs[scope_key].append(loc)

    diags: list[LintDiagnostic] = []
    for (scope, tag) in sorted(ote_locs):
        locs = ote_locs[(scope, tag)]
        if len(locs) > 1:
            diags.append(
                LintDiagnostic(
                    code="OA001",
                    severity="ERROR",
                    message=(
                        f"Duplicate destructive OTE coil for '{tag}' at {len(locs)} locations: "
                        + ", ".join(locs)
                    ),
                    location=locs[0],
                    tag=tag,
                )
            )
    return diags


def _run_oa002(xref: list[CrossRefEntry]) -> list[LintDiagnostic]:
    """OA002: OTL/OTU latch-unlatch imbalance."""
    otl_locs: dict[str, list[str]] = defaultdict(list)
    otu_locs: dict[str, list[str]] = defaultdict(list)
    for entry in xref:
        op = entry.instruction.upper()
        if op == "OTL" and entry.access == "WRITE":
            otl_locs[entry.tag].append(entry.location)
        elif op == "OTU" and entry.access == "WRITE":
            otu_locs[entry.tag].append(entry.location)

    diags: list[LintDiagnostic] = []
    all_tags = sorted(set(otl_locs) | set(otu_locs))
    for tag in all_tags:
        has_otl = bool(otl_locs.get(tag))
        has_otu = bool(otu_locs.get(tag))
        if has_otl and not has_otu:
            diags.append(
                LintDiagnostic(
                    code="OA002",
                    severity="WARNING",
                    message=f"OTL/OTU imbalance: '{tag}' is latched (OTL) without a matching OTU.",
                    location=otl_locs[tag][0],
                    tag=tag,
                )
            )
        elif has_otu and not has_otl:
            diags.append(
                LintDiagnostic(
                    code="OA002",
                    severity="WARNING",
                    message=f"OTL/OTU imbalance: '{tag}' is unlatched (OTU) without a matching OTL.",
                    location=otu_locs[tag][0],
                    tag=tag,
                )
            )
    return diags


def _run_oa003(ir: ProjectIR, xref: list[CrossRefEntry]) -> list[LintDiagnostic]:
    """OA003: Unused tag (not referenced in logic or HMI)."""
    used_keys: set[str] = set()
    for entry in xref:
        if entry.tag:
            used_keys.add(entry.tag.lower())
            used_keys.add(_normalize_base_tag(entry.tag).lower())
            # Strip bit suffix for SLC addresses like B3:0/0 -> B3:0
            if "/" in entry.tag:
                used_keys.add(entry.tag.split("/", 1)[0].lower())

    # If tag A is an alias for tag B and A is used, mark B used too
    for tag in ir.tags:
        if tag.alias_for:
            name_low = tag.name.lower()
            if name_low in used_keys or _normalize_base_tag(tag.name).lower() in used_keys:
                used_keys.add(tag.alias_for.lower())
                used_keys.add(_normalize_base_tag(tag.alias_for).lower())

    diags: list[LintDiagnostic] = []
    for tag in ir.tags:
        if not tag.name:
            continue
        candidates = {tag.name.lower(), _normalize_base_tag(tag.name).lower()}
        if tag.address:
            candidates.add(tag.address.lower())
            candidates.add(_normalize_base_tag(tag.address).lower())
        if not (candidates & used_keys):
            diags.append(
                LintDiagnostic(
                    code="OA003",
                    severity="INFO",
                    message=f"Tag '{tag.name}' is declared in {tag.scope} scope but unused.",
                    location=tag.scope,
                    tag=tag.name,
                )
            )
    return diags


def _run_oa004(ir: ProjectIR) -> list[LintDiagnostic]:
    """OA004: Preserve/detect wrapped or protected ACD regions."""
    diags: list[LintDiagnostic] = []
    seen: set[tuple[str, str]] = set()
    for existing in ir.diagnostics:
        if existing.code == "OA004":
            key = (existing.location, existing.message)
            if key not in seen:
                seen.add(key)
                diags.append(existing)

    wrapped = ir.metadata.get("wrapped_regions")
    if isinstance(wrapped, list):
        for region in wrapped:
            loc = str(region)
            msg = f"Wrapped/protected ACD region detected: {loc}"
            key = (loc, msg)
            if key not in seen:
                seen.add(key)
                diags.append(
                    LintDiagnostic(
                        code="OA004",
                        severity="WARNING",
                        message=msg,
                        location=loc,
                    )
                )
    return diags


def _run_oa005(ir: ProjectIR) -> list[LintDiagnostic]:
    """OA005: Non-default drive safety or communication parameter override."""
    diags: list[LintDiagnostic] = []
    for drive in ir.drives:
        for diff in drive.diffs:
            if diff.default_value == diff.actual_value:
                continue
            if _is_safety_or_comm_override(diff.category, diff.name, diff.param_number):
                diags.append(
                    LintDiagnostic(
                        code="OA005",
                        severity="WARNING",
                        message=(
                            f"Drive '{drive.name}' parameter {diff.param_number} ({diff.name}) "
                            f"overrides default {diff.default_value!r} -> {diff.actual_value!r} "
                            f"[{diff.category}]."
                        ),
                        location=f"Drive:{drive.name}:{diff.param_number}",
                        tag=diff.name,
                    )
                )
    return diags


def _run_oa006(ir: ProjectIR) -> list[LintDiagnostic]:
    """OA006: Unresolved HMI tag reference."""
    known_keys = _collect_known_tag_keys(ir)
    diags: list[LintDiagnostic] = []
    seen: set[tuple[str, str]] = set()

    for screen in ir.hmi_screens:
        refs_with_loc: list[tuple[str, str]] = []
        for widget in screen.widgets:
            for ref in widget.tag_refs:
                refs_with_loc.append((ref, f"HMI:{screen.name}:{widget.name}"))
        for ref in screen.tag_refs:
            refs_with_loc.append((ref, f"HMI:{screen.name}"))

        for raw_ref, loc in refs_with_loc:
            clean = raw_ref.strip()
            m = _HMI_EXPR_RE.search(clean)
            if m:
                clean = m.group(1).strip()
            if not clean:
                continue
            low = clean.lower()
            base_low = _normalize_base_tag(clean).lower()
            bit_base = clean.split("/", 1)[0].lower() if "/" in clean else low
            if low in known_keys or base_low in known_keys or bit_base in known_keys:
                continue
            key = (screen.name, clean)
            if key in seen:
                continue
            seen.add(key)
            diags.append(
                LintDiagnostic(
                    code="OA006",
                    severity="WARNING",
                    message=f"Unresolved HMI tag reference '{clean}' on screen '{screen.name}'.",
                    location=loc,
                    tag=clean,
                )
            )
    return diags


def run_lint(ir: ProjectIR) -> list[LintDiagnostic]:
    """Run static diagnostics OA001-OA006 and return a sorted diagnostic list."""
    xref = ir.xref if ir.xref else build_xref(ir)
    diagnostics: list[LintDiagnostic] = []
    diagnostics.extend(_run_oa001(ir, xref))
    diagnostics.extend(_run_oa002(xref))
    diagnostics.extend(_run_oa003(ir, xref))
    diagnostics.extend(_run_oa004(ir))
    diagnostics.extend(_run_oa005(ir))
    diagnostics.extend(_run_oa006(ir))
    return diagnostics
