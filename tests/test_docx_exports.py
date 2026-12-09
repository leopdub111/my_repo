"""Tests des exportateurs .docx (synthèse devoirs, calendrier, documents, rapport libre)."""

from datetime import datetime, timedelta, timezone
from pathlib import Path

from docx import Document

from nanterre_agent.docx_export import (
    export_assignments_docx,
    export_calendar_docx,
    export_custom_report_docx,
    export_documents_docx,
)
from nanterre_agent.docx_export.custom_doc import ReportSection, ReportTable
from nanterre_agent.models import Assignment, CalendarEvent, Course, CourseResource, SyncSnapshot


def _sample_snapshot() -> SyncSnapshot:
    now = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
    return SyncSnapshot(
        sources_used=["moodle_api"],
        courses=[Course(id="1", fullname="Droit Constitutionnel")],
        assignments=[
            Assignment(
                id="a1",
                title="Dissertation État de droit",
                course_id="1",
                course_name="Droit Constitutionnel",
                due_date=now + timedelta(days=2),
                submitted=False,
                submission_status="À faire",
                description="Minimum 5 pages.",
                url="https://coursenligne.parisnanterre.fr/mod/assign/view.php?id=10",
            ),
            Assignment(
                id="a2",
                title="QCM Introduction",
                course_id="1",
                course_name="Droit Constitutionnel",
                due_date=now - timedelta(days=1),
                submitted=True,
                submission_status="Rendu",
            ),
        ],
        events=[
            CalendarEvent(
                id="e1",
                title="Dissertation État de droit",
                start=now + timedelta(days=2),
                course_name="Droit Constitutionnel",
                event_type="Devoir à rendre",
            )
        ],
    )


def test_export_assignments_and_calendar_docx(tmp_path: Path) -> None:
    snap = _sample_snapshot()
    now = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)

    assign_path = export_assignments_docx(snap, tmp_path / "devoirs.docx", now=now)
    assert assign_path.exists()
    doc_a = Document(str(assign_path))
    full_text_a = "\n".join(p.text for p in doc_a.paragraphs)
    assert "Synthèse des devoirs à rendre" in full_text_a
    assert "Dissertation État de droit" in full_text_a
    assert len(doc_a.tables) == 2

    cal_path = export_calendar_docx(snap, tmp_path / "calendrier.docx")
    assert cal_path.exists()
    doc_c = Document(str(cal_path))
    full_text_c = "\n".join(p.text for p in doc_c.paragraphs)
    assert "Calendrier des échéances et devoirs" in full_text_c
    assert "Décembre 2026" in full_text_c
    assert len(doc_c.tables) == 2  # grille mensuelle + tableau chronologique


def test_export_documents_and_custom_docx(tmp_path: Path) -> None:
    resources = [
        CourseResource(
            id="r1",
            title="Cours 1 - Sources du droit",
            course_id="1",
            course_name="Droit Constitutionnel",
            section_name="Séance 1",
            filename="seance1.pdf",
            file_size_bytes=204800,
            local_path=tmp_path / "seance1.pdf",
            extracted_excerpt="La Constitution est au sommet de la hiérarchie des normes.",
        )
    ]
    docs_path = export_documents_docx(resources, tmp_path / "docs.docx")
    doc_d = Document(str(docs_path))
    text_d = "\n".join(p.text for p in doc_d.paragraphs)
    assert "Agrégation des documents de cours" in text_d
    assert "hiérarchie des normes" in text_d

    custom_path = export_custom_report_docx(
        title="Fiche de révision — Chapitre 1",
        sections=[
            ReportSection(
                heading="Notions clés",
                paragraphs=["La pyramide de Kelsen structure l'ordre juridique."],
                bullets=["Bloc de constitutionnalité", "Contrôle de conventionnalité"],
                table=ReportTable(headers=["Concept", "Auteur"], rows=[["Normativisme", "Hans Kelsen"]]),
            )
        ],
        output_path=tmp_path / "fiche.docx",
    )
    doc_r = Document(str(custom_path))
    text_r = "\n".join(p.text for p in doc_r.paragraphs)
    assert "Fiche de révision" in text_r
    assert "Bloc de constitutionnalité" in text_r
    assert len(doc_r.tables) == 1
