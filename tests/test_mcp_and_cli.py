"""Tests bout-en-bout du service, des outils MCP et de la CLI."""

import json
from datetime import datetime, timezone
from pathlib import Path

from docx import Document
from typer.testing import CliRunner

from nanterre_agent import mcp_server
from nanterre_agent.cli import app
from nanterre_agent.config import Settings
from nanterre_agent.models import Assignment, CalendarEvent, Course, CourseResource, SyncSnapshot
from nanterre_agent.services import NanterreAgentService, extract_text_from_file


class _FakeHybridClient:
    def __init__(self, sample_file: Path) -> None:
        self._sample_file = sample_file

    def sync(self, include_resources: bool = True, ical_file=None, course_filter=None) -> SyncSnapshot:
        return SyncSnapshot(
            sources_used=["moodle_api"],
            courses=[Course(id="1", fullname="Systèmes d'Exploitation", shortname="SE")],
            assignments=[
                Assignment(
                    id="a1",
                    title="Projet Ordonnanceur",
                    course_id="1",
                    course_name="Systèmes d'Exploitation",
                    due_date=datetime(2026, 12, 20, 22, 59, tzinfo=timezone.utc),
                )
            ],
            events=[
                CalendarEvent(
                    id="e1",
                    title="Projet Ordonnanceur",
                    start=datetime(2026, 12, 20, 22, 59, tzinfo=timezone.utc),
                    course_name="Systèmes d'Exploitation",
                )
            ],
            resources=[
                CourseResource(
                    id="r1",
                    title="CM1 Processus",
                    course_id="1",
                    course_name="Systèmes d'Exploitation",
                    section_name="Semaine 1",
                    resource_type="resource",
                    filename="cm1.txt",
                    file_url="https://coursenligne.parisnanterre.fr/pluginfile.php/1/cm1.txt",
                )
            ]
            if include_resources
            else [],
        )

    def download_resource(self, resource: CourseResource, dest_path: Path) -> Path:
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        dest_path.write_text(self._sample_file.read_text(encoding="utf-8"), encoding="utf-8")
        return dest_path


def test_service_and_mcp_tools(tmp_path: Path, monkeypatch) -> None:
    sample_txt = tmp_path / "cm1.txt"
    sample_txt.write_text("Un processus possède son propre espace d'adressage.", encoding="utf-8")

    settings = Settings(
        output_dir=tmp_path / "output",
        downloads_dir=tmp_path / "downloads",
        playwright_storage_state=tmp_path / "session" / "storage.json",
    )
    service = NanterreAgentService(settings=settings, client=_FakeHybridClient(sample_txt))  # type: ignore[arg-type]

    monkeypatch.setattr(mcp_server, "_service", lambda: service)

    status_res = json.loads(mcp_server.status_connexion())
    assert status_res["moodle_url"] == "https://coursenligne.parisnanterre.fr"

    courses_res = json.loads(mcp_server.lister_cours())
    assert courses_res["courses_count"] == 1
    assert Path(courses_res["docx_path"]).exists()

    devoirs_res = json.loads(mcp_server.synthese_devoirs_docx())
    assert devoirs_res["assignments_count"] == 1
    assert Path(devoirs_res["docx_path"]).suffix == ".docx"
    assert Path(devoirs_res["docx_path"]).exists()

    cal_res = json.loads(mcp_server.generer_calendrier_docx())
    assert cal_res["events_count"] == 1
    assert Path(cal_res["docx_path"]).exists()

    agg_res = json.loads(mcp_server.agreger_documents_cours_docx())
    assert agg_res["resources_count"] == 1
    assert agg_res["downloaded_count"] == 1
    assert Path(agg_res["docx_path"]).exists()

    downloaded = settings.downloads_dir / "Systèmes_d'Exploitation" / "Semaine_1" / "cm1.txt"
    assert downloaded.exists()
    read_res = json.loads(mcp_server.lire_document_local(str(downloaded)))
    assert "espace d'adressage" in read_res["text"]

    custom_res = json.loads(
        mcp_server.generer_rapport_docx(
            title="Fiche Processus",
            sections=[{"heading": "Définition", "paragraphs": ["Un processus est une instance d'exécution."]}],
        )
    )
    custom_docx = Path(custom_res["docx_path"])
    assert custom_docx.exists()
    assert "instance d'exécution" in extract_text_from_file(custom_docx)


def test_cli_status_and_devoirs_with_ical(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("OUTPUT_DIR", str(tmp_path / "out"))
    monkeypatch.setenv("DOWNLOADS_DIR", str(tmp_path / "dl"))
    monkeypatch.setenv("PLAYWRIGHT_STORAGE_STATE", str(tmp_path / "sess" / "state.json"))

    ics_file = tmp_path / "mon_calendrier.ics"
    ics_file.write_text(
        "BEGIN:VCALENDAR\nVERSION:2.0\nBEGIN:VEVENT\nUID:cli-1\nSUMMARY:Devoir CLI à remettre\n"
        "CATEGORIES:Licence Info\nDTSTART:20261221T180000Z\nEND:VEVENT\nEND:VCALENDAR\n",
        encoding="utf-8",
    )

    runner = CliRunner()
    res_status = runner.invoke(app, ["status"])
    assert res_status.exit_code == 0
    assert "coursenligne.parisnanterre.fr" in res_status.stdout

    out_docx = tmp_path / "cli_devoirs.docx"
    res_devoirs = runner.invoke(app, ["devoirs", "--ical", str(ics_file), "--output", str(out_docx)])
    assert res_devoirs.exit_code == 0
    assert out_docx.exists()
    doc = Document(str(out_docx))
    assert any("Devoir CLI à remettre" in p.text for p in doc.paragraphs)
