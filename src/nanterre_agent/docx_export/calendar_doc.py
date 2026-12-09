"""Génération du calendrier des devoirs et échéances au format .docx."""

from __future__ import annotations

import calendar
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from ..models import CalendarEvent, SyncSnapshot
from .base import (
    MONTHS_FR,
    add_section_heading,
    add_styled_table,
    create_styled_document,
    format_short_date_fr,
    set_cell_margins,
    set_cell_shading,
    set_table_borders,
)
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.shared import Cm, Pt, RGBColor


def _event_bg_hex(event_type: str) -> str | None:
    lower = event_type.lower()
    if any(k in lower for k in ("devoir", "assign", "due", "remise")):
        return "FFEDD5"
    if any(k in lower for k in ("exam", "quiz", "test", "partiel")):
        return "FEE2E2"
    return None


def _add_month_grid(
    doc,
    year: int,
    month: int,
    events_by_day: dict[tuple[int, int, int], list[CalendarEvent]],
) -> None:
    add_section_heading(doc, f"{MONTHS_FR[month - 1].capitalize()} {year}", level=2)
    cal = calendar.Calendar(firstweekday=0)
    weeks = cal.monthdayscalendar(year, month)

    table = doc.add_table(rows=1 + len(weeks), cols=7)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    set_table_borders(table)

    day_headers = ["Lun", "Mar", "Mer", "Jeu", "Ven", "Sam", "Dim"]
    for idx, label in enumerate(day_headers):
        cell = table.rows[0].cells[idx]
        set_cell_shading(cell, "1B365D")
        set_cell_margins(cell, top=60, bottom=60, left=60, right=60)
        cell.width = Cm(2.45)
        p = cell.paragraphs[0]
        run = p.add_run(label)
        run.bold = True
        run.font.size = Pt(8.5)
        run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)

    for w_idx, week in enumerate(weeks):
        row = table.rows[w_idx + 1]
        for d_idx, day_num in enumerate(week):
            cell = row.cells[d_idx]
            cell.width = Cm(2.45)
            set_cell_margins(cell, top=50, bottom=50, left=55, right=55)
            p = cell.paragraphs[0]
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(2)
            if day_num == 0:
                set_cell_shading(cell, "F1F5F9")
                continue

            day_events = events_by_day.get((year, month, day_num), [])
            if day_events:
                set_cell_shading(cell, "FEF3C7")

            num_run = p.add_run(str(day_num))
            num_run.bold = True
            num_run.font.size = Pt(9.0)

            for ev in day_events[:3]:
                ep = cell.add_paragraph()
                ep.paragraph_format.space_before = Pt(0)
                ep.paragraph_format.space_after = Pt(1)
                short_title = ev.title[:22] + ("…" if len(ev.title) > 22 else "")
                er = ep.add_run(f"• {short_title}")
                er.font.size = Pt(7.5)

            if len(day_events) > 3:
                mp = cell.add_paragraph()
                mp.paragraph_format.space_before = Pt(0)
                mp.paragraph_format.space_after = Pt(0)
                mr = mp.add_run(f"+{len(day_events) - 3} autre(s)")
                mr.italic = True
                mr.font.size = Pt(7.0)

    doc.add_paragraph()


def export_calendar_docx(
    snapshot: SyncSnapshot,
    output_path: Path,
    tz_name: str = "Europe/Paris",
) -> Path:
    """Rédige le calendrier complet (vues mensuelles + planning chronologique) en .docx."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tz = ZoneInfo(tz_name)
    doc = create_styled_document(
        title="Calendrier des échéances et devoirs",
        subtitle="Université Paris Nanterre — Coursenligne",
        sources_used=snapshot.sources_used,
        tz_name=tz_name,
    )

    events = sorted(snapshot.events, key=lambda e: e.start)
    events_by_day: dict[tuple[int, int, int], list[CalendarEvent]] = defaultdict(list)
    months_present: list[tuple[int, int]] = []

    for ev in events:
        local_dt = ev.start.astimezone(tz) if ev.start.tzinfo else ev.start.replace(tzinfo=tz)
        events_by_day[(local_dt.year, local_dt.month, local_dt.day)].append(ev)
        ym = (local_dt.year, local_dt.month)
        if ym not in months_present:
            months_present.append(ym)

    if not months_present:
        now = datetime.now(tz)
        months_present.append((now.year, now.month))

    add_section_heading(doc, "1. Vue mensuelle", level=1)
    for year, month in sorted(months_present):
        _add_month_grid(doc, year, month, events_by_day)

    add_section_heading(doc, "2. Planning chronologique détaillé", level=1)
    if not events:
        doc.add_paragraph("Aucun événement ou échéance n'a été trouvé.")
    else:
        rows: list[list[str]] = []
        bg_colors: list[str | None] = []
        for ev in events:
            rows.append(
                [
                    format_short_date_fr(ev.start, tz_name=tz_name),
                    ev.course_name,
                    ev.title,
                    ev.event_type,
                    ev.location or ev.source,
                ]
            )
            bg_colors.append(_event_bg_hex(ev.event_type))

        add_styled_table(
            doc,
            headers=["Date & Heure", "Cours", "Événement / Devoir", "Type", "Lieu / Source"],
            rows=rows,
            col_widths_cm=[3.1, 4.0, 5.2, 2.5, 2.6],
            row_bg_colors=bg_colors,
        )

    doc.save(str(output_path))
    return output_path
