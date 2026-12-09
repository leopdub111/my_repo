"""Tests du parseur HTML/AJAX Playwright et du client de session CAS/MFA."""

from pathlib import Path

import httpx

from nanterre_agent.clients.playwright_auth import (
    PlaywrightMoodleSessionClient,
    parse_calendar_upcoming_html,
    parse_course_resources_html,
    parse_courses_html,
    parse_sesskey,
)


def test_html_parsers_extract_courses_events_and_resources() -> None:
    my_html = """
    <html><body>
      <script>M.cfg = {"sesskey":"AbCdEf1234"};</script>
      <a href="https://coursenligne.parisnanterre.fr/course/view.php?id=42">Economie Politique</a>
      <a href="/course/view.php?id=43">Statistiques L2</a>
    </body></html>
    """
    assert parse_sesskey(my_html) == "AbCdEf1234"
    courses = parse_courses_html(my_html, "https://coursenligne.parisnanterre.fr")
    assert [c.id for c in courses] == ["42", "43"]
    assert courses[0].fullname == "Economie Politique"

    cal_html = """
    <div class="event" data-event-id="88" data-event-eventtype="due">
      <h3 class="name">Devoir maison 1</h3>
      <a href="/course/view.php?id=42">Economie Politique</a>
      <a href="/mod/assign/view.php?id=555">Remettre</a>
      <time data-timestamp="1797638340">18 déc. 2026</time>
      <div class="description-content">Rédiger 4 pages.</div>
    </div>
    """
    events, assigns = parse_calendar_upcoming_html(cal_html, "https://coursenligne.parisnanterre.fr")
    assert len(events) == 1
    assert len(assigns) == 1
    assert assigns[0].title == "Devoir maison 1"

    course_html = """
    <ul>
      <li class="section">
        <h3 class="sectionname">Chapitre 1 : Marchés</h3>
        <ul>
          <li class="activity resource" data-id="701">
            <a class="aalink" href="/mod/resource/view.php?id=701">
              <span class="instancename">Support Chapitre 1</span>
            </a>
          </li>
        </ul>
      </li>
    </ul>
    """
    resources = parse_course_resources_html(course_html, "42", "Economie Politique", "https://coursenligne.parisnanterre.fr")
    assert len(resources) == 1
    assert resources[0].section_name == "Chapitre 1 : Marchés"
    assert resources[0].resource_type == "resource"


def test_playwright_session_client_ajax_and_download(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/my/":
            return httpx.Response(200, text='<script>M.cfg={"sesskey":"KEY999"};</script>')
        if request.url.path == "/lib/ajax/service.php":
            info = request.url.params.get("info", "")
            if info == "core_course_get_enrolled_courses_by_timeline_classification":
                return httpx.Response(
                    200,
                    json=[{"error": False, "data": {"courses": [{"id": 42, "fullname": "Economie Politique"}]}}],
                )
            if info == "core_calendar_get_action_events_by_timesort":
                return httpx.Response(
                    200,
                    json=[
                        {
                            "error": False,
                            "data": {
                                "events": [
                                    {
                                        "id": 9,
                                        "instance": 19,
                                        "name": "Commentaire de texte",
                                        "timesort": 1797638340,
                                        "modulename": "assign",
                                        "url": "https://coursenligne.parisnanterre.fr/mod/assign/view.php?id=19",
                                        "course": {"id": 42, "fullname": "Economie Politique"},
                                    }
                                ]
                            },
                        }
                    ],
                )
        if request.url.path == "/mod/resource/view.php":
            return httpx.Response(
                200,
                headers={"content-type": "text/html"},
                text='<a href="/pluginfile.php/123/mod_resource/content/1/poly.txt">Télécharger</a>',
            )
        if request.url.path == "/pluginfile.php/123/mod_resource/content/1/poly.txt":
            return httpx.Response(200, content=b"Polycopie Economie")
        return httpx.Response(404)

    storage = tmp_path / "storage.json"
    storage.write_text('{"cookies": []}', encoding="utf-8")

    http = httpx.Client(transport=httpx.MockTransport(handler))
    client = PlaywrightMoodleSessionClient("https://coursenligne.parisnanterre.fr", storage, http_client=http)

    courses = client.get_courses()
    assert len(courses) == 1
    events, assigns = client.get_upcoming_events_and_assignments()
    assert len(events) == 1
    assert len(assigns) == 1
    assert assigns[0].title == "Commentaire de texte"

    dl = client.download_file(
        "https://coursenligne.parisnanterre.fr/mod/resource/view.php?id=701",
        tmp_path / "poly.txt",
    )
    assert dl.read_text(encoding="utf-8") == "Polycopie Economie"
