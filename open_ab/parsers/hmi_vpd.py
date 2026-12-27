"""Clean-room Studio 5000 View Designer (.vpd) metadata parser (pure stdlib).

View Designer ``.vpd`` project archives are ZIP containers whose database
(``ViewProject.h2.db``) and graphical assets may be encrypted with AES-GCM.
This module never embeds or implements vendor decryption keys; it only reads
cleartext manifest metadata (``META-INF/MANIFEST.MF``), optional digest metadata
(``META-INF/DIGEST.DF``), and the ZIP member inventory.
"""

from __future__ import annotations

import io
import zipfile
from pathlib import Path
from typing import Any

from open_ab.containers.limits import (
    MAX_ZIP_MEMBERS,
    MAX_ZIP_TOTAL_BYTES,
    read_zip_member_bounded,
)
from open_ab.ir.model import (
    ControllerInfo,
    HardwareNode,
    LintDiagnostic,
    ProjectIR,
)


def is_vpd_zip(data: bytes) -> bool:
    """Return True if *data* is a ZIP containing ViewProject.h2.db and META-INF/MANIFEST.MF."""
    if not data or not data.startswith(b"PK\x03\x04"):
        return False
    try:
        with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
            names_low = {info.filename.replace("\\", "/").lower() for info in zf.infolist()}
    except (zipfile.BadZipFile, OSError, ValueError):
        return False
    return "viewproject.h2.db" in names_low and "meta-inf/manifest.mf" in names_low


def is_vpd_path(path: Path) -> bool:
    """Return True if *path* is a ZIP file containing ViewProject.h2.db and META-INF/MANIFEST.MF."""
    if not path.exists() or not path.is_file():
        return False
    try:
        with zipfile.ZipFile(path, "r") as zf:
            names_low = {info.filename.replace("\\", "/").lower() for info in zf.infolist()}
    except (zipfile.BadZipFile, OSError, ValueError):
        return False
    return "viewproject.h2.db" in names_low and "meta-inf/manifest.mf" in names_low


def parse_vpd_manifest(text: str) -> dict[str, Any]:
    """Parse a cleartext ``META-INF/MANIFEST.MF`` file into main headers and entry inventory."""
    # Unfold RFC-style manifest continuation lines (lines starting with a single space).
    unfolded: list[str] = []
    for raw_line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if raw_line.startswith(" ") and unfolded:
            unfolded[-1] += raw_line[1:]
        else:
            unfolded.append(raw_line)

    sections: list[dict[str, str]] = []
    current: dict[str, str] = {}
    for line in unfolded:
        if not line.strip():
            if current:
                sections.append(current)
                current = {}
            continue
        if ":" in line:
            key, val = line.split(":", 1)
            current[key.strip()] = val.strip()
    if current:
        sections.append(current)

    main_headers = sections[0] if sections else {}
    entries: list[dict[str, str]] = []
    for sec in sections[1:]:
        entry: dict[str, str] = {}
        for k, v in sec.items():
            kl = k.lower()
            if kl == "name":
                entry["name"] = v
            elif kl == "filetype":
                entry["file_type"] = v
            else:
                entry[k] = v
        if entry:
            entries.append(entry)

    def _get_ci(headers: dict[str, str], target: str) -> str:
        tlow = target.lower()
        for k, v in headers.items():
            if k.lower() == tlow:
                return v
        return ""

    return {
        "headers": main_headers,
        "release_version": _get_ci(main_headers, "Release-Version"),
        "encryption": _get_ci(main_headers, "Encryption"),
        "schema_version": _get_ci(main_headers, "Schema-Version"),
        "entries": entries,
    }


def _summarize_assets(member_names: list[str]) -> dict[str, Any]:
    documents = sorted(
        n for n in member_names if n.lower().startswith("documents/") and not n.endswith("/")
    )
    vector_graphics = sorted(
        n
        for n in member_names
        if n.lower().startswith("images/res/") and n.lower().endswith(".vg")
    )
    pdfs = [n for n in documents if n.lower().endswith(".pdf")]
    other_images = sorted(
        n
        for n in member_names
        if n.lower().startswith("images/")
        and n not in vector_graphics
        and not n.endswith("/")
    )
    return {
        "total_members": len(member_names),
        "documents": documents,
        "document_pdfs": pdfs,
        "vector_graphics": vector_graphics,
        "other_images": other_images,
    }


def parse_vpd_project(data: bytes, source_name: str = "") -> ProjectIR:
    """Parse a Studio 5000 View Designer ``.vpd`` archive into :class:`ProjectIR`."""
    if not data or not data.startswith(b"PK\x03\x04"):
        raise ValueError("Invalid .vpd archive (expected ZIP container)")

    manifest_text = ""
    digest_text = ""
    member_names: list[str] = []
    has_db = False

    with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
        infos = [i for i in zf.infolist() if not i.is_dir()]
        if len(infos) > MAX_ZIP_MEMBERS:
            raise ValueError(
                f"ZIP archive contains {len(infos)} members, exceeding limit ({MAX_ZIP_MEMBERS})"
            )
        total_read = 0
        for info in infos:
            norm = info.filename.replace("\\", "/")
            low = norm.lower()
            member_names.append(norm)
            if low == "viewproject.h2.db":
                has_db = True
            elif low == "meta-inf/manifest.mf":
                raw = read_zip_member_bounded(zf, info)
                total_read += len(raw)
                if total_read > MAX_ZIP_TOTAL_BYTES:
                    raise ValueError(
                        f"ZIP archive exceeds maximum total decompressed size "
                        f"({MAX_ZIP_TOTAL_BYTES} bytes)"
                    )
                manifest_text = raw.decode("utf-8-sig", errors="replace")
            elif low == "meta-inf/digest.df":
                raw = read_zip_member_bounded(zf, info)
                total_read += len(raw)
                if total_read > MAX_ZIP_TOTAL_BYTES:
                    raise ValueError(
                        f"ZIP archive exceeds maximum total decompressed size "
                        f"({MAX_ZIP_TOTAL_BYTES} bytes)"
                    )
                digest_text = raw.decode("utf-8-sig", errors="replace")

    manifest = parse_vpd_manifest(manifest_text) if manifest_text else {
        "headers": {},
        "release_version": "",
        "encryption": "",
        "schema_version": "",
        "entries": [],
    }
    release_version = str(manifest["release_version"])
    encryption = str(manifest["encryption"])
    schema_version = str(manifest["schema_version"])
    assets = _summarize_assets(member_names)

    ctrl_name = Path(source_name).stem if source_name else "ViewDesigner_HMI"

    detail_parts = ["Studio 5000 View Designer (.vpd)"]
    if release_version:
        detail_parts.append(f"Release {release_version}")
    if schema_version:
        detail_parts.append(f"Schema {schema_version}")
    if encryption:
        detail_parts.append(f"Encryption: {encryption}")
    if assets["documents"]:
        doc_names = ", ".join(Path(p).name for p in assets["documents"][:5])
        if len(assets["documents"]) > 5:
            doc_names += f", +{len(assets['documents']) - 5} more"
        detail_parts.append(f"Documents ({len(assets['documents'])}): {doc_names}")
    if assets["vector_graphics"]:
        vg_names = ", ".join(Path(p).name for p in assets["vector_graphics"][:5])
        if len(assets["vector_graphics"]) > 5:
            vg_names += f", +{len(assets['vector_graphics']) - 5} more"
        detail_parts.append(f"Vector graphics ({len(assets['vector_graphics'])}): {vg_names}")

    details = " · ".join(detail_parts)

    diagnostics: list[LintDiagnostic] = []
    if encryption:
        diagnostics.append(
            LintDiagnostic(
                code="OA004",
                severity="WARNING",
                message=(
                    f"Studio 5000 View Designer .vpd archive encrypts ViewProject.h2.db and assets "
                    f"with AES-{encryption}; only cleartext manifest metadata and asset inventory "
                    f"are extracted offline."
                ),
                location="META-INF/MANIFEST.MF",
            )
        )

    metadata: dict[str, Any] = {
        "vpd_manifest": manifest,
        "vpd_assets": assets,
        "vpd_has_database": has_db,
    }
    if digest_text:
        metadata["vpd_digest"] = digest_text.strip()

    return ProjectIR(
        source_name=source_name,
        format_id="vpd",
        controller=ControllerInfo(
            name=ctrl_name,
            processor_type="PanelView 5000",
            family="PanelView 5000",
            software_version=release_version,
            target_type="HMI",
            description=details,
        ),
        hardware=[
            HardwareNode(
                name=ctrl_name,
                catalog_number="PanelView 5000",
                category="HMI",
                vendor="Rockwell Automation",
                firmware=release_version,
                details=details,
            )
        ],
        diagnostics=diagnostics,
        metadata=metadata,
    )
