"""Serveur MCP (Model Context Protocol) pour Coursenligne Paris Nanterre."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

try:
    from mcp.server.mcpserver import MCPServer
except ImportError:  # Compatibilité mcp < 2.0
    from mcp.server.fastmcp import FastMCP as MCPServer  # type: ignore[no-redef]

from .docx_export.custom_doc import ReportSection, ReportTable
from .services import NanterreAgentService, extract_text_from_file

mcp = MCPServer("nanterre-coursenligne")


def _service() -> NanterreAgentService:
    return NanterreAgentService()


@mcp.tool()
def status_connexion() -> str:
    """Vérifie les méthodes de connexion actives (Token Moodle, session Playwright MFA, iCal)."""
    svc = _service()
    return json.dumps(svc.connection_status(), ensure_ascii=False, indent=2)


@mcp.tool()
def connecter_cas_mfa(timeout_seconds: int = 180) -> str:
    """
    Ouvre un navigateur Chromium pour se connecter au CAS de Paris Nanterre avec MFA
    et enregistre la session localement.
    """
    svc = _service()
    saved_path = svc.login_cas_mfa(timeout_seconds=timeout_seconds, headless=False)
    return json.dumps(
        {"status": "ok", "storage_state": str(saved_path)},
        ensure_ascii=False,
        indent=2,
    )


@mcp.tool()
def lister_cours(generer_docx: bool = True, output_filename: str = "liste_cours.docx") -> str:
    """
    Récupère les cours suivis sur Coursenligne et rédige un récapitulatif .docx
    (toutes les sorties sont produites au format .docx).
    """
    svc = _service()
    snapshot = svc.client.sync(include_resources=False)
    docx_path: Path | None = None
    if generer_docx:
        rows = [[c.id, c.fullname, c.shortname or "—", c.url or "—"] for c in snapshot.courses]
        sections = [
            ReportSection(
                heading="Cours inscrits sur Coursenligne",
                paragraphs=[f"Nombre total de cours détectés : {len(snapshot.courses)}"],
                table=ReportTable(
                    headers=["ID", "Nom du cours", "Code", "Lien"],
                    rows=rows or [["—", "Aucun cours détecté", "—", "—"]],
                ),
            )
        ]
        if snapshot.warnings:
            sections.append(ReportSection(heading="Avertissements", bullets=snapshot.warnings))
        docx_path = svc.generate_custom_report(
            title="Liste des cours — Paris Nanterre",
            sections=sections,
            output_path=svc.settings.output_dir / output_filename,
        )

    return json.dumps(
        {
            "courses_count": len(snapshot.courses),
            "courses": [c.model_dump() for c in snapshot.courses],
            "docx_path": str(docx_path) if docx_path else None,
            "sources_used": snapshot.sources_used,
            "warnings": snapshot.warnings,
        },
        ensure_ascii=False,
        indent=2,
        default=str,
    )


@mcp.tool()
def synthese_devoirs_docx(
    output_filename: str = "synthese_devoirs.docx",
    course_filter: str | None = None,
    ical_file: str | None = None,
) -> str:
    """
    Accède à Coursenligne Paris Nanterre, analyse les devoirs à rendre par urgence
    et génère la synthèse complète dans un document .docx.
    """
    svc = _service()
    snapshot, out_path = svc.generate_assignments_report(
        output_path=svc.settings.output_dir / output_filename,
        ical_file=Path(ical_file) if ical_file else None,
        course_filter=course_filter,
    )
    return json.dumps(
        {
            "docx_path": str(out_path),
            "assignments_count": len(snapshot.assignments),
            "sources_used": snapshot.sources_used,
            "warnings": snapshot.warnings,
        },
        ensure_ascii=False,
        indent=2,
    )


@mcp.tool()
def generer_calendrier_docx(
    output_filename: str = "calendrier_devoirs.docx",
    ical_file: str | None = None,
    also_export_ics: bool = False,
) -> str:
    """
    Produit un calendrier mensuel et chronologique des devoirs et échéances dans un fichier .docx
    (et optionnellement un fichier .ics complémentaire).
    """
    svc = _service()
    snapshot, docx_path, ics_path = svc.generate_calendar_report(
        output_path=svc.settings.output_dir / output_filename,
        ical_file=Path(ical_file) if ical_file else None,
        also_export_ics=also_export_ics,
    )
    return json.dumps(
        {
            "docx_path": str(docx_path),
            "ics_path": str(ics_path) if ics_path else None,
            "events_count": len(snapshot.events),
            "sources_used": snapshot.sources_used,
            "warnings": snapshot.warnings,
        },
        ensure_ascii=False,
        indent=2,
    )


@mcp.tool()
def agreger_documents_cours_docx(
    course_filter: str | None = None,
    download_files: bool = True,
    output_filename: str = "documents_agreges.docx",
) -> str:
    """
    Agrège les documents de cours (téléchargement organisé par matière/section + extraction
    d'extraits) et rédige un dossier consolidé au format .docx.
    """
    svc = _service()
    resources, docx_path, warnings = svc.aggregate_course_documents(
        course_filter=course_filter,
        download_files=download_files,
        output_path=svc.settings.output_dir / output_filename,
    )
    return json.dumps(
        {
            "docx_path": str(docx_path),
            "resources_count": len(resources),
            "downloaded_count": sum(1 for r in resources if r.local_path is not None),
            "downloads_dir": str(svc.settings.downloads_dir),
            "warnings": warnings,
        },
        ensure_ascii=False,
        indent=2,
    )


@mcp.tool()
def lire_document_local(file_path: str, max_chars: int = 8000) -> str:
    """
    Lit le contenu textuel d'un document de cours déjà téléchargé (.pdf, .docx, .txt, .md)
    afin de préparer une synthèse, une fiche de révision ou un autre rapport .docx.
    """
    target = Path(file_path)
    text = extract_text_from_file(target, max_chars=max_chars)
    return json.dumps(
        {"file_path": str(target), "exists": target.exists(), "text": text},
        ensure_ascii=False,
        indent=2,
    )


@mcp.tool()
def generer_rapport_docx(
    title: str,
    sections: list[dict[str, Any]],
    output_filename: str | None = None,
    subtitle: str | None = None,
) -> str:
    """
    Génère un document .docx personnalisé pour toute tâche annexe (fiche de révision,
    plan de travail, résumé de documents, etc.).
    Chaque section peut contenir : heading, paragraphs (list[str]), bullets (list[str]),
    table ({headers: list[str], rows: list[list[str]]}).
    """
    svc = _service()
    parsed_sections = [ReportSection.model_validate(sec) for sec in sections]
    target = (svc.settings.output_dir / output_filename) if output_filename else None
    out_path = svc.generate_custom_report(
        title=title,
        sections=parsed_sections,
        output_path=target,
        subtitle=subtitle,
    )
    return json.dumps({"docx_path": str(out_path)}, ensure_ascii=False, indent=2)


def main() -> None:
    """Point d'entrée stdio du serveur MCP."""
    mcp.run()


if __name__ == "__main__":
    main()
