"""Génération du dossier d'agrégation des documents de cours au format .docx."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from docx.shared import Pt

from ..models import CourseResource
from .base import (
    MUTED,
    add_section_heading,
    add_styled_table,
    create_styled_document,
)


def _format_size(size_bytes: int | None) -> str:
    if size_bytes is None:
        return "—"
    if size_bytes < 1024:
        return f"{size_bytes} o"
    if size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} Ko"
    return f"{size_bytes / (1024 * 1024):.1f} Mo"


def export_documents_docx(
    resources: list[CourseResource],
    output_path: Path,
    title: str = "Agrégation des documents de cours",
    sources_used: list[str] | None = None,
    tz_name: str = "Europe/Paris",
) -> Path:
    """Produit un document .docx compilant l'inventaire et les extraits des cours agrégés."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc = create_styled_document(
        title=title,
        subtitle="Université Paris Nanterre — Dossier documentaire consolidé",
        sources_used=sources_used,
        tz_name=tz_name,
    )

    add_section_heading(doc, "1. Inventaire des ressources agrégées", level=1)
    if not resources:
        doc.add_paragraph("Aucun document de cours n'a été agrégé.")
        doc.save(str(output_path))
        return output_path

    rows = []
    for res in resources:
        local_str = str(res.local_path) if res.local_path else "Non téléchargé (lien distant)"
        rows.append(
            [
                res.course_name,
                res.section_name,
                res.title,
                res.resource_type,
                _format_size(res.file_size_bytes),
                local_str,
            ]
        )

    add_styled_table(
        doc,
        headers=["Cours", "Section", "Document", "Type", "Taille", "Emplacement"],
        rows=rows,
        col_widths_cm=[3.2, 2.8, 3.6, 1.8, 1.8, 4.2],
    )

    add_section_heading(doc, "2. Contenu et extraits par matière", level=1)
    by_course: dict[str, list[CourseResource]] = defaultdict(list)
    for res in resources:
        by_course[res.course_name].append(res)

    for course_name, items in sorted(by_course.items(), key=lambda kv: kv[0].lower()):
        add_section_heading(doc, course_name, level=2)
        by_section: dict[str, list[CourseResource]] = defaultdict(list)
        for item in items:
            by_section[item.section_name].append(item)

        for section_name, sec_items in by_section.items():
            sec_p = doc.add_paragraph()
            sec_run = sec_p.add_run(f"Section : {section_name}")
            sec_run.bold = True
            sec_run.font.size = Pt(11)

            for res in sec_items:
                p = doc.add_paragraph(style="List Bullet")
                r_title = p.add_run(f"{res.title} ")
                r_title.bold = True
                if res.filename:
                    r_fn = p.add_run(f"({res.filename})")
                    r_fn.font.color.rgb = MUTED

                if res.file_url:
                    url_p = doc.add_paragraph()
                    url_p.paragraph_format.left_indent = Pt(18)
                    url_p.paragraph_format.space_after = Pt(2)
                    u_run = url_p.add_run(f"URL : {res.file_url}")
                    u_run.font.size = Pt(8.5)
                    u_run.font.color.rgb = MUTED

                if res.extracted_excerpt:
                    ext_p = doc.add_paragraph()
                    ext_p.paragraph_format.left_indent = Pt(18)
                    ext_p.paragraph_format.space_after = Pt(6)
                    e_run = ext_p.add_run(f"Extrait : {res.extracted_excerpt}")
                    e_run.font.size = Pt(9.5)

    doc.save(str(output_path))
    return output_path
