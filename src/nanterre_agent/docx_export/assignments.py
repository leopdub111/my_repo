"""Génération de la synthèse des devoirs à rendre au format .docx."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from docx.shared import Pt, RGBColor

from ..models import Assignment, SyncSnapshot, UrgencyLevel
from .base import (
    MUTED,
    add_section_heading,
    add_styled_table,
    create_styled_document,
    format_dt_fr,
    format_short_date_fr,
    urgency_bg_hex,
    urgency_label_fr,
)

_URGENCY_ORDER = {
    UrgencyLevel.OVERDUE: 0,
    UrgencyLevel.URGENT: 1,
    UrgencyLevel.THIS_WEEK: 2,
    UrgencyLevel.UPCOMING: 3,
    UrgencyLevel.UNDATED: 4,
    UrgencyLevel.SUBMITTED: 5,
}


def export_assignments_docx(
    snapshot: SyncSnapshot,
    output_path: Path,
    now: datetime | None = None,
    tz_name: str = "Europe/Paris",
) -> Path:
    """Rédige la synthèse complète des devoirs à rendre dans un document .docx."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc = create_styled_document(
        title="Synthèse des devoirs à rendre",
        subtitle="Université Paris Nanterre — Coursenligne",
        sources_used=snapshot.sources_used,
        tz_name=tz_name,
    )

    assignments = snapshot.assignments
    urgency_pairs: list[tuple[Assignment, UrgencyLevel]] = [
        (a, a.urgency(now=now, tz_name=tz_name)) for a in assignments
    ]
    urgency_pairs.sort(
        key=lambda pair: (
            _URGENCY_ORDER[pair[1]],
            pair[0].due_date is None,
            pair[0].due_date.timestamp() if pair[0].due_date else float("inf"),
        )
    )

    counts = Counter(u for _, u in urgency_pairs)

    add_section_heading(doc, "1. Tableau de bord", level=1)
    summary_rows = [
        ["Total des devoirs détectés", str(len(assignments))],
        ["En retard", str(counts[UrgencyLevel.OVERDUE])],
        ["Urgents (≤ 3 jours)", str(counts[UrgencyLevel.URGENT])],
        ["À rendre cette semaine (≤ 7 jours)", str(counts[UrgencyLevel.THIS_WEEK])],
        ["À venir (> 7 jours)", str(counts[UrgencyLevel.UPCOMING])],
        ["Déjà rendus", str(counts[UrgencyLevel.SUBMITTED])],
        ["Cours suivis détectés", str(len(snapshot.courses))],
    ]
    add_styled_table(
        doc,
        headers=["Indicateur", "Nombre"],
        rows=summary_rows,
        col_widths_cm=[12.0, 4.5],
    )

    add_section_heading(doc, "2. Liste priorisée des devoirs", level=1)
    if not urgency_pairs:
        doc.add_paragraph("Aucun devoir n'a été détecté sur les sources configurées.")
    else:
        rows: list[list[str]] = []
        bg_colors: list[str | None] = []
        for a, urg in urgency_pairs:
            rows.append(
                [
                    urgency_label_fr(urg),
                    a.course_name,
                    a.title,
                    format_short_date_fr(a.due_date, tz_name=tz_name),
                    a.submission_status,
                ]
            )
            bg_colors.append(urgency_bg_hex(urg))

        add_styled_table(
            doc,
            headers=["Priorité", "Matière / Cours", "Devoir", "Échéance", "Statut"],
            rows=rows,
            col_widths_cm=[3.2, 4.2, 4.5, 3.0, 2.5],
            row_bg_colors=bg_colors,
        )

    add_section_heading(doc, "3. Détail par cours", level=1)
    by_course: dict[str, list[tuple[Assignment, UrgencyLevel]]] = defaultdict(list)
    for pair in urgency_pairs:
        by_course[pair[0].course_name].append(pair)

    if not by_course:
        doc.add_paragraph("Aucun cours avec devoirs à afficher.")
    else:
        for course_name, items in sorted(by_course.items(), key=lambda kv: kv[0].lower()):
            add_section_heading(doc, course_name, level=2)
            for a, urg in items:
                p = doc.add_paragraph(style="List Bullet")
                title_run = p.add_run(f"{a.title} ")
                title_run.bold = True
                badge_run = p.add_run(f"[{urgency_label_fr(urg)}]")
                badge_run.bold = True
                if urg in {UrgencyLevel.OVERDUE, UrgencyLevel.URGENT}:
                    badge_run.font.color.rgb = RGBColor(0xB9, 0x1C, 0x1C)

                meta = doc.add_paragraph()
                meta.paragraph_format.left_indent = Pt(18)
                meta.paragraph_format.space_after = Pt(2)
                meta_run = meta.add_run(
                    f"Échéance : {format_dt_fr(a.due_date, tz_name)} | Statut : {a.submission_status}"
                )
                meta_run.font.size = Pt(9.5)
                meta_run.font.color.rgb = MUTED

                if a.description:
                    desc = doc.add_paragraph()
                    desc.paragraph_format.left_indent = Pt(18)
                    desc.paragraph_format.space_after = Pt(3)
                    desc_run = desc.add_run(f"Consignes : {a.description[:600]}")
                    desc_run.font.size = Pt(9.5)

                if a.url:
                    link_p = doc.add_paragraph()
                    link_p.paragraph_format.left_indent = Pt(18)
                    link_p.paragraph_format.space_after = Pt(6)
                    link_run = link_p.add_run(f"Lien Coursenligne : {a.url}")
                    link_run.font.size = Pt(8.5)
                    link_run.font.color.rgb = MUTED

    if snapshot.warnings:
        add_section_heading(doc, "4. Avertissements de synchronisation", level=1)
        for warning in snapshot.warnings:
            doc.add_paragraph(warning, style="List Bullet")

    doc.save(str(output_path))
    return output_path
