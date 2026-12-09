"""Générateur générique de rapports .docx pour les tâches annexes."""

from __future__ import annotations

from pathlib import Path
from typing import Sequence

from pydantic import BaseModel, Field

from .base import add_section_heading, add_styled_table, create_styled_document


class ReportTable(BaseModel):
    """Tableau structuré à inclure dans un rapport .docx libre."""

    headers: list[str]
    rows: list[list[str]]


class ReportSection(BaseModel):
    """Section d'un document .docx libre."""

    heading: str
    paragraphs: list[str] = Field(default_factory=list)
    bullets: list[str] = Field(default_factory=list)
    table: ReportTable | None = None


def export_custom_report_docx(
    title: str,
    sections: Sequence[ReportSection],
    output_path: Path,
    subtitle: str | None = None,
    sources_used: list[str] | None = None,
    tz_name: str = "Europe/Paris",
) -> Path:
    """Crée un document .docx structuré pour toute tâche annexe (fiche, bilan, synthèse)."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc = create_styled_document(
        title=title,
        subtitle=subtitle or "Université Paris Nanterre — Rapport généré par l'agent",
        sources_used=sources_used,
        tz_name=tz_name,
    )

    for sec in sections:
        add_section_heading(doc, sec.heading, level=1)
        for para in sec.paragraphs:
            doc.add_paragraph(para)
        for bullet in sec.bullets:
            doc.add_paragraph(bullet, style="List Bullet")
        if sec.table and sec.table.headers:
            add_styled_table(doc, headers=sec.table.headers, rows=sec.table.rows)

    doc.save(str(output_path))
    return output_path
