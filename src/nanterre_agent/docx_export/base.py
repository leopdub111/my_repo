"""Utilitaires de mise en forme partagés pour les documents .docx."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Pt, RGBColor

from ..models import UrgencyLevel

NAVY = RGBColor(0x1B, 0x36, 0x5D)
ACCENT = RGBColor(0x2B, 0x6C, 0xB0)
MUTED = RGBColor(0x64, 0x74, 0x8B)
TEXT_DARK = RGBColor(0x1E, 0x29, 0x3B)

DAYS_FR = ["Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche"]
MONTHS_FR = [
    "janvier",
    "février",
    "mars",
    "avril",
    "mai",
    "juin",
    "juillet",
    "août",
    "septembre",
    "octobre",
    "novembre",
    "décembre",
]


def format_dt_fr(dt: datetime | None, tz_name: str = "Europe/Paris") -> str:
    """Formate une date en français lisible."""
    if dt is None:
        return "Non précisée"
    tz = ZoneInfo(tz_name)
    local_dt = dt.astimezone(tz) if dt.tzinfo else dt.replace(tzinfo=tz)
    day_name = DAYS_FR[local_dt.weekday()]
    month_name = MONTHS_FR[local_dt.month - 1]
    return f"{day_name} {local_dt.day} {month_name} {local_dt.year} à {local_dt:%H}h{local_dt:%M}"


def format_short_date_fr(dt: datetime | None, tz_name: str = "Europe/Paris") -> str:
    """Formate une date courte JJ/MM/AAAA HH:MM."""
    if dt is None:
        return "—"
    tz = ZoneInfo(tz_name)
    local_dt = dt.astimezone(tz) if dt.tzinfo else dt.replace(tzinfo=tz)
    return local_dt.strftime("%d/%m/%Y %H:%M")


def urgency_label_fr(urgency: UrgencyLevel) -> str:
    return {
        UrgencyLevel.OVERDUE: "En retard",
        UrgencyLevel.URGENT: "Urgent (≤ 3 j)",
        UrgencyLevel.THIS_WEEK: "Cette semaine (≤ 7 j)",
        UrgencyLevel.UPCOMING: "À venir",
        UrgencyLevel.SUBMITTED: "Rendu",
        UrgencyLevel.UNDATED: "Sans date",
    }[urgency]


def urgency_bg_hex(urgency: UrgencyLevel) -> str:
    return {
        UrgencyLevel.OVERDUE: "FEE2E2",
        UrgencyLevel.URGENT: "FFEDD5",
        UrgencyLevel.THIS_WEEK: "FEF9C3",
        UrgencyLevel.UPCOMING: "EFF6FF",
        UrgencyLevel.SUBMITTED: "DCFCE7",
        UrgencyLevel.UNDATED: "F1F5F9",
    }[urgency]


def set_cell_shading(cell, hex_color: str) -> None:
    shading = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{hex_color}"/>')
    cell._tc.get_or_add_tcPr().append(shading)


def set_cell_margins(cell, top: int = 80, bottom: int = 80, left: int = 110, right: int = 110) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_mar = OxmlElement("w:tcMar")
    for side, val in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
        node = OxmlElement(f"w:{side}")
        node.set(qn("w:w"), str(val))
        node.set(qn("w:type"), "dxa")
        tc_mar.append(node)
    tc_pr.append(tc_mar)


def set_table_borders(table, color: str = "CBD5E1") -> None:
    tbl_pr = table._tbl.tblPr
    borders = parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        f'<w:top w:val="single" w:sz="6" w:space="0" w:color="{color}"/>'
        f'<w:bottom w:val="single" w:sz="6" w:space="0" w:color="{color}"/>'
        f'<w:insideH w:val="single" w:sz="4" w:space="0" w:color="{color}"/>'
        f'<w:left w:val="none"/>'
        f'<w:right w:val="none"/>'
        f'<w:insideV w:val="single" w:sz="4" w:space="0" w:color="E2E8F0"/>'
        f"</w:tblBorders>"
    )
    tbl_pr.append(borders)


def create_styled_document(
    title: str,
    subtitle: str | None = None,
    sources_used: list[str] | None = None,
    tz_name: str = "Europe/Paris",
) -> Document:
    """Crée un document Word formaté avec en-tête Université Paris Nanterre."""
    doc = Document()

    for section in doc.sections:
        section.top_margin = Cm(1.8)
        section.bottom_margin = Cm(1.8)
        section.left_margin = Cm(1.8)
        section.right_margin = Cm(1.8)
        header = section.header.paragraphs[0]
        header.text = "Université Paris Nanterre — Coursenligne (Agent MCP)"
        header.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        if header.runs:
            header.runs[0].font.size = Pt(8.5)
            header.runs[0].font.color.rgb = MUTED

        footer = section.footer.paragraphs[0]
        footer.text = f"Généré le {format_dt_fr(datetime.now(ZoneInfo(tz_name)), tz_name)}"
        footer.alignment = WD_ALIGN_PARAGRAPH.LEFT
        if footer.runs:
            footer.runs[0].font.size = Pt(8.5)
            footer.runs[0].font.color.rgb = MUTED

    normal_style = doc.styles["Normal"]
    normal_style.font.name = "Calibri"
    normal_style.font.size = Pt(10.5)
    normal_style.font.color.rgb = TEXT_DARK

    title_p = doc.add_paragraph()
    title_p.paragraph_format.space_after = Pt(4)
    title_run = title_p.add_run(title)
    title_run.bold = True
    title_run.font.size = Pt(20)
    title_run.font.color.rgb = NAVY

    if subtitle:
        sub_p = doc.add_paragraph()
        sub_p.paragraph_format.space_after = Pt(4)
        sub_run = sub_p.add_run(subtitle)
        sub_run.font.size = Pt(11.5)
        sub_run.font.color.rgb = ACCENT

    meta_parts = [f"Date de génération : {format_dt_fr(datetime.now(ZoneInfo(tz_name)), tz_name)}"]
    if sources_used:
        meta_parts.append(f"Sources : {', '.join(sources_used)}")
    meta_p = doc.add_paragraph()
    meta_p.paragraph_format.space_after = Pt(12)
    meta_run = meta_p.add_run(" | ".join(meta_parts))
    meta_run.italic = True
    meta_run.font.size = Pt(9.5)
    meta_run.font.color.rgb = MUTED

    return doc


def add_section_heading(doc: Document, text: str, level: int = 1) -> None:
    heading = doc.add_heading(text, level=level)
    for run in heading.runs:
        run.font.name = "Calibri"
        run.font.color.rgb = NAVY if level == 1 else ACCENT


def add_styled_table(
    doc: Document,
    headers: list[str],
    rows: list[list[str]],
    col_widths_cm: list[float] | None = None,
    row_bg_colors: list[str | None] | None = None,
):
    """Ajoute un tableau mis en forme avec en-tête bleu marine et bordures douces."""
    table = doc.add_table(rows=1 + len(rows), cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    set_table_borders(table)

    hdr_row = table.rows[0]
    tr_pr = hdr_row._tr.get_or_add_trPr()
    tr_pr.append(OxmlElement("w:tblHeader"))

    for idx, text in enumerate(headers):
        cell = hdr_row.cells[idx]
        set_cell_shading(cell, "1B365D")
        set_cell_margins(cell, top=100, bottom=100, left=110, right=110)
        p = cell.paragraphs[0]
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(0)
        run = p.add_run(text)
        run.bold = True
        run.font.size = Pt(9.5)
        run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
        if col_widths_cm and idx < len(col_widths_cm):
            cell.width = Cm(col_widths_cm[idx])

    for r_idx, row_data in enumerate(rows):
        row = table.rows[r_idx + 1]
        bg = row_bg_colors[r_idx] if row_bg_colors and r_idx < len(row_bg_colors) else None
        if bg is None and r_idx % 2 == 1:
            bg = "F8FAFC"
        for c_idx, val in enumerate(row_data):
            cell = row.cells[c_idx]
            if bg:
                set_cell_shading(cell, bg)
            set_cell_margins(cell, top=70, bottom=70, left=110, right=110)
            p = cell.paragraphs[0]
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(0)
            run = p.add_run(val)
            run.font.size = Pt(9.0)
            run.font.color.rgb = TEXT_DARK
            if col_widths_cm and c_idx < len(col_widths_cm):
                cell.width = Cm(col_widths_cm[c_idx])

    doc.add_paragraph()
    return table
