"""Tests du client API Moodle et de l'orchestrateur hybride."""

from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest

from nanterre_agent.clients.hybrid import HybridMoodleClient
from nanterre_agent.clients.moodle_api import MoodleAPIClient, MoodleAPIError, append_token_to_url
from nanterre_agent.config import Settings


def _mock_moodle_transport() -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/webservice/rest/server.php":
            body = request.content.decode("utf-8")
            if "wsfunction=core_webservice_get_site_info" in body:
                return httpx.Response(200, json={"userid": 99, "fullname": "Léo Dubois"})
            if "wsfunction=core_enrol_get_users_courses" in body:
                return httpx.Response(
                    200,
                    json=[
                        {"id": 10, "fullname": "Algorithmique L3", "shortname": "ALGO-L3"},
                        {"id": 20, "fullname": "Droit du Numérique", "shortname": "DROIT-NUM"},
                    ],
                )
            if "wsfunction=mod_assign_get_assignments" in body:
                return httpx.Response(
                    200,
                    json={
                        "courses": [
                            {
                                "id": 10,
                                "fullname": "Algorithmique L3",
                                "assignments": [
                                    {
                                        "id": 501,
                                        "cmid": 9001,
                                        "name": "TP Graphes",
                                        "duedate": int(datetime(2026, 12, 18, 22, 59, tzinfo=timezone.utc).timestamp()),
                                        "intro": "<p>Implémenter Dijkstra en <b>Python</b>.</p>",
                                    }
                                ],
                            }
                        ]
                    },
                )
            if "wsfunction=mod_assign_get_submission_status" in body:
                return httpx.Response(200, json={"lastattempt": {"submission": {"status": "new"}}})
            if "wsfunction=core_calendar_get_calendar_upcoming_view" in body:
                return httpx.Response(
                    200,
                    json={
                        "events": [
                            {
                                "id": 77,
                                "name": "Partiel blanc",
                                "timestart": int(datetime(2026, 12, 20, 10, 0, tzinfo=timezone.utc).timestamp()),
                                "timeduration": 3600,
                                "eventtype": "course",
                                "course": {"fullname": "Droit du Numérique"},
                            }
                        ]
                    },
                )
            if "wsfunction=core_course_get_contents" in body:
                return httpx.Response(
                    200,
                    json=[
                        {
                            "name": "Semaine 1 - Introduction",
                            "modules": [
                                {
                                    "id": 301,
                                    "modname": "resource",
                                    "name": "Cours 1 - Complexité",
                                    "contents": [
                                        {
                                            "type": "file",
                                            "filename": "cours1.txt",
                                            "fileurl": "https://coursenligne.parisnanterre.fr/webservice/pluginfile.php/1/mod_resource/content/1/cours1.txt",
                                            "mimetype": "text/plain",
                                            "filesize": 24,
                                        }
                                    ],
                                }
                            ],
                        }
                    ],
                )
        if "pluginfile.php" in request.url.path:
            return httpx.Response(200, content=b"Contenu du cours sur les graphes")
        return httpx.Response(404)

    return httpx.MockTransport(handler)


def test_append_token_to_url() -> None:
    url = "https://coursenligne.parisnanterre.fr/pluginfile.php/12/file.pdf?forcedownload=1"
    result = append_token_to_url(url, "SECRET")
    assert "token=SECRET" in result
    assert "forcedownload=1" in result


def test_moodle_api_client_and_error(tmp_path: Path) -> None:
    http = httpx.Client(transport=_mock_moodle_transport())
    client = MoodleAPIClient("https://coursenligne.parisnanterre.fr", "tok123", http_client=http)

    courses = client.get_courses()
    assert len(courses) == 2
    assert courses[0].fullname == "Algorithmique L3"

    assignments = client.get_assignments(["10"])
    assert len(assignments) == 1
    assert assignments[0].title == "TP Graphes"
    assert "Dijkstra" in assignments[0].description

    resources = client.get_course_resources("10", "Algorithmique L3")
    assert len(resources) == 1
    dest = client.download_file(resources[0].file_url, tmp_path / "cours1.txt")
    assert dest.read_text(encoding="utf-8") == "Contenu du cours sur les graphes"


def test_moodle_api_raises_on_exception_payload() -> None:
    def err_handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"exception": "moodle_exception", "errorcode": "invalidtoken", "message": "Jeton invalide"})

    http = httpx.Client(transport=httpx.MockTransport(err_handler))
    client = MoodleAPIClient("https://coursenligne.parisnanterre.fr", "bad", http_client=http)
    with pytest.raises(MoodleAPIError, match="invalidtoken"):
        client.get_site_info()


def test_hybrid_client_combines_api_and_ical(tmp_path: Path) -> None:
    ics_file = tmp_path / "cal.ics"
    ics_file.write_text(
        "BEGIN:VCALENDAR\nVERSION:2.0\nBEGIN:VEVENT\nUID:u1\nSUMMARY:Devoir Droit à remettre\n"
        "CATEGORIES:Droit du Numérique\nDTSTART:20261222T180000Z\nEND:VEVENT\nEND:VCALENDAR\n",
        encoding="utf-8",
    )

    settings = Settings(output_dir=tmp_path / "out", downloads_dir=tmp_path / "dl", moodle_token="tok123")
    hybrid = HybridMoodleClient(
        settings,
        api_client_factory=lambda: MoodleAPIClient(
            "https://coursenligne.parisnanterre.fr",
            "tok123",
            http_client=httpx.Client(transport=_mock_moodle_transport()),
        ),
    )

    snapshot = hybrid.sync(include_resources=True, ical_file=ics_file)
    assert "moodle_api" in snapshot.sources_used
    assert "ical_file" in snapshot.sources_used
    assert len(snapshot.courses) == 2
    assert len(snapshot.assignments) == 2
    assert len(snapshot.events) >= 3
    assert len(snapshot.resources) == 2
