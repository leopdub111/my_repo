"""Authentification CAS + MFA via Playwright et client de session Moodle."""

from __future__ import annotations

import html
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urljoin
from zoneinfo import ZoneInfo

import httpx
from bs4 import BeautifulSoup

from ..models import Assignment, CalendarEvent, Course, CourseResource


class PlaywrightSessionError(RuntimeError):
    """Erreur liée à la session Playwright / CAS de Paris Nanterre."""


def parse_sesskey(page_html: str) -> str | None:
    """Extrait le jeton `sesskey` depuis le HTML d'une page Moodle authentifiée."""
    match = re.search(r'"sesskey"\s*:\s*"([A-Za-z0-9]+)"', page_html)
    if match:
        return match.group(1)
    match_input = re.search(r'name="sesskey"\s+value="([A-Za-z0-9]+)"', page_html)
    return match_input.group(1) if match_input else None


def parse_courses_html(page_html: str, base_url: str) -> list[Course]:
    """Extrait les cours depuis une page Moodle (`/my/` ou `/my/courses.php`)."""
    soup = BeautifulSoup(page_html, "html.parser")
    seen: dict[str, Course] = {}

    for link in soup.select('a[href*="/course/view.php?id="]'):
        href = link.get("href", "")
        match = re.search(r"[?&]id=(\d+)", href)
        if not match:
            continue
        cid = match.group(1)
        title = html.unescape(" ".join(link.get_text(" ", strip=True).split()))
        if not title or title.lower() in {"cours", "accéder au cours"}:
            continue
        if cid not in seen or len(title) > len(seen[cid].fullname):
            seen[cid] = Course(
                id=cid,
                fullname=title,
                url=urljoin(base_url, f"/course/view.php?id={cid}"),
            )
    return list(seen.values())


def parse_calendar_upcoming_html(
    page_html: str,
    base_url: str,
    tz_name: str = "Europe/Paris",
) -> tuple[list[CalendarEvent], list[Assignment]]:
    """Extrait les événements et devoirs depuis `/calendar/view.php?view=upcoming`."""
    soup = BeautifulSoup(page_html, "html.parser")
    tz = ZoneInfo(tz_name)
    events: list[CalendarEvent] = []
    assignments: list[Assignment] = []

    cards = soup.select(".event[data-event-id], [data-type='event']")
    for card in cards:
        ev_id = str(card.get("data-event-id") or card.get("id") or len(events))
        title_el = card.select_one("h3.name, .eventtitle, .card-title")
        title = title_el.get_text(" ", strip=True) if title_el else "Échéance Moodle"

        course_el = card.select_one('a[href*="/course/view.php"]')
        course_name = course_el.get_text(" ", strip=True) if course_el else "Coursenligne"

        link_el = card.select_one('a[href*="/mod/"]')
        url = urljoin(base_url, link_el["href"]) if link_el and link_el.get("href") else None

        time_el = card.select_one("time[datetime], [data-timestamp]")
        dt: datetime | None = None
        if time_el and time_el.get("data-timestamp"):
            dt = datetime.fromtimestamp(float(time_el["data-timestamp"]), tz=timezone.utc).astimezone(tz)
        elif time_el and time_el.get("datetime"):
            try:
                dt = datetime.fromisoformat(time_el["datetime"].replace("Z", "+00:00"))
            except ValueError:
                dt = None
        if dt is None:
            dt = datetime.now(tz)

        desc_el = card.select_one(".description-content, .eventdescription")
        description = desc_el.get_text(" ", strip=True) if desc_el else ""

        events.append(
            CalendarEvent(
                id=f"pw_ev_{ev_id}",
                title=title,
                start=dt,
                course_name=course_name,
                event_type=card.get("data-event-eventtype") or "Échéance",
                description=description,
                url=url,
                source="playwright",
            )
        )

        if (url and "/mod/assign/" in url) or any(
            kw in title.lower() for kw in ("devoir", "remise", "à remettre", "assignment")
        ):
            assignments.append(
                Assignment(
                    id=f"pw_assign_{ev_id}",
                    title=title,
                    course_name=course_name,
                    due_date=dt,
                    submitted=False,
                    submission_status="À vérifier",
                    description=description,
                    url=url,
                    source="playwright",
                )
            )
    return events, assignments


def parse_course_resources_html(
    page_html: str,
    course_id: str,
    course_name: str,
    base_url: str,
) -> list[CourseResource]:
    """Extrait les fichiers, dossiers et liens depuis la page HTML d'un cours Moodle."""
    soup = BeautifulSoup(page_html, "html.parser")
    resources: list[CourseResource] = []
    seen_urls: set[str] = set()

    sections = soup.select("li.section, section.course-section")
    if not sections:
        sections = [soup]

    for sec in sections:
        sec_title_el = sec.select_one("h3.sectionname, .sectionname, h2, h3")
        sec_name = sec_title_el.get_text(" ", strip=True) if sec_title_el else "Général"

        for act in sec.select("li.activity, .activity-item"):
            link = act.select_one('a.aalink[href], a[href*="/mod/resource/"], a[href*="/mod/folder/"], a[href*="/mod/url/"], a[href*="/pluginfile.php/"]')
            if not link:
                continue
            href = urljoin(base_url, link.get("href", ""))
            if not href or href in seen_urls:
                continue
            seen_urls.add(href)

            mod_type = "file"
            for candidate in ("resource", "folder", "url", "page", "assign", "quiz"):
                if f"/mod/{candidate}/" in href or candidate in (act.get("class") or []):
                    mod_type = candidate
                    break

            name_el = act.select_one(".instancename") or link
            title = " ".join(name_el.get_text(" ", strip=True).split())
            act_id = act.get("data-id") or act.get("id") or str(len(resources))

            resources.append(
                CourseResource(
                    id=f"pw_res_{course_id}_{act_id}",
                    title=title or "Ressource",
                    course_id=course_id,
                    course_name=course_name,
                    section_name=sec_name,
                    resource_type=mod_type,
                    file_url=href,
                )
            )
    return resources


def interactive_cas_login(
    moodle_url: str,
    storage_state_path: Path,
    user_data_dir: Path | None = None,
    timeout_seconds: int = 180,
    headless: bool = False,
) -> Path:
    """
    Ouvre un navigateur Playwright sur Coursenligne Paris Nanterre afin que l'utilisateur
    valide son login CAS et sa double authentification (MFA), puis sauvegarde la session.
    """
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise PlaywrightSessionError(
            "Playwright n'est pas installé. Exécutez `pip install playwright && playwright install chromium`."
        ) from exc

    storage_state_path.parent.mkdir(parents=True, exist_ok=True)
    target_login = f"{moodle_url.rstrip('/')}/login/index.php"
    moodle_host = moodle_url.rstrip("/").split("://", 1)[-1].split("/", 1)[0]

    with sync_playwright() as pw:
        if user_data_dir is not None:
            user_data_dir.mkdir(parents=True, exist_ok=True)
            context = pw.chromium.launch_persistent_context(
                str(user_data_dir),
                headless=headless,
            )
            page = context.pages[0] if context.pages else context.new_page()
            browser = None
        else:
            browser = pw.chromium.launch(headless=headless)
            context = browser.new_context()
            page = context.new_page()

        try:
            page.goto(target_login, wait_until="domcontentloaded")
            page.wait_for_function(
                """(host) => window.location.hostname === host && !window.location.pathname.includes('/login/')""",
                arg=moodle_host,
                timeout=timeout_seconds * 1000,
            )
            page.wait_for_load_state("networkidle", timeout=15000)
            context.storage_state(path=str(storage_state_path))
        finally:
            context.close()
            if browser is not None:
                browser.close()

    return storage_state_path


def load_httpx_cookies_from_storage_state(storage_state_path: Path) -> httpx.Cookies:
    """Charge les cookies d'un fichier Playwright `storage_state.json` dans `httpx.Cookies`."""
    data = json.loads(storage_state_path.read_text(encoding="utf-8"))
    cookies = httpx.Cookies()
    for c in data.get("cookies", []):
        cookies.set(
            name=c["name"],
            value=c["value"],
            domain=c.get("domain"),
            path=c.get("path", "/"),
        )
    return cookies


class PlaywrightMoodleSessionClient:
    """Client HTTP réutilisant une session CAS/MFA sauvegardée par Playwright."""

    def __init__(
        self,
        base_url: str,
        storage_state_path: Path,
        tz_name: str = "Europe/Paris",
        timeout: float = 25.0,
        http_client: httpx.Client | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.storage_state_path = storage_state_path
        self.tz_name = tz_name
        self._owns_client = http_client is None
        if http_client is not None:
            self._client = http_client
        else:
            if not storage_state_path.exists():
                raise PlaywrightSessionError(
                    f"Session introuvable ({storage_state_path}). Lancez d'abord `nanterre-agent login`."
                )
            cookies = load_httpx_cookies_from_storage_state(storage_state_path)
            self._client = httpx.Client(cookies=cookies, timeout=timeout, follow_redirects=True)
        self._sesskey: str | None = None

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> "PlaywrightMoodleSessionClient":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def ensure_sesskey(self) -> str:
        """Vérifie que la session est active et récupère le `sesskey` Moodle."""
        if self._sesskey:
            return self._sesskey
        resp = self._client.get(f"{self.base_url}/my/")
        resp.raise_for_status()
        if "cas.parisnanterre.fr" in str(resp.url) or "/login/" in str(resp.url):
            raise PlaywrightSessionError(
                "La session Moodle a expiré (redirection vers CAS). Relancez `nanterre-agent login`."
            )
        sesskey = parse_sesskey(resp.text)
        if not sesskey:
            raise PlaywrightSessionError("Impossible d'extraire le sesskey Moodle depuis `/my/`.")
        self._sesskey = sesskey
        return sesskey

    def call_ajax(self, methodname: str, args: dict[str, Any]) -> Any:
        """Appelle un service interne Moodle `/lib/ajax/service.php` avec `sesskey`."""
        sesskey = self.ensure_sesskey()
        resp = self._client.post(
            f"{self.base_url}/lib/ajax/service.php",
            params={"sesskey": sesskey, "info": methodname},
            json=[{"index": 0, "methodname": methodname, "args": args}],
        )
        resp.raise_for_status()
        payload = resp.json()
        if isinstance(payload, list) and payload:
            first = payload[0]
            if first.get("error"):
                exc_info = first.get("exception") or {}
                raise PlaywrightSessionError(exc_info.get("message", "Erreur AJAX Moodle"))
            return first.get("data")
        raise PlaywrightSessionError(f"Réponse AJAX inattendue pour {methodname}")

    def get_courses(self) -> list[Course]:
        self.ensure_sesskey()
        try:
            data = self.call_ajax(
                "core_course_get_enrolled_courses_by_timeline_classification",
                {"classification": "all", "limit": 100, "offset": 0, "sort": "fullname"},
            )
            courses = []
            for c in data.get("courses", []):
                courses.append(
                    Course(
                        id=str(c["id"]),
                        fullname=html.unescape(c.get("fullname", "")),
                        shortname=html.unescape(c.get("shortname", "")),
                        url=c.get("viewurl") or f"{self.base_url}/course/view.php?id={c['id']}",
                        category=c.get("coursecategory"),
                        progress=c.get("progress"),
                    )
                )
            if courses:
                return courses
        except PlaywrightSessionError:
            pass

        resp = self._client.get(f"{self.base_url}/my/courses.php")
        resp.raise_for_status()
        return parse_courses_html(resp.text, self.base_url)

    def get_upcoming_events_and_assignments(self) -> tuple[list[CalendarEvent], list[Assignment]]:
        self.ensure_sesskey()
        events: list[CalendarEvent] = []
        assignments: list[Assignment] = []
        try:
            now_ts = int(datetime.now(timezone.utc).timestamp())
            data = self.call_ajax(
                "core_calendar_get_action_events_by_timesort",
                {"timesortfrom": now_ts - 7 * 86400, "limitnum": 50},
            )
            tz = ZoneInfo(self.tz_name)
            for ev in data.get("events", []):
                ts = ev.get("timesort") or ev.get("timestart")
                if not ts:
                    continue
                dt = datetime.fromtimestamp(float(ts), tz=timezone.utc).astimezone(tz)
                course_obj = ev.get("course") or {}
                cname = html.unescape(course_obj.get("fullname") or "Coursenligne")
                cid = str(course_obj.get("id") or "")
                title = html.unescape(ev.get("name") or "Échéance")
                url = ev.get("url")
                modulename = ev.get("modulename") or ""

                events.append(
                    CalendarEvent(
                        id=f"pw_ev_{ev.get('id')}",
                        title=title,
                        start=dt,
                        course_name=cname,
                        event_type=ev.get("eventtype") or "Échéance",
                        description=BeautifulSoup(ev.get("description") or "", "html.parser").get_text(" ", strip=True),
                        url=url,
                        source="playwright",
                    )
                )
                if modulename == "assign" or (url and "/mod/assign/" in url):
                    assignments.append(
                        Assignment(
                            id=f"pw_assign_{ev.get('instance') or ev.get('id')}",
                            title=title,
                            course_id=cid,
                            course_name=cname,
                            due_date=dt,
                            submitted=False,
                            submission_status="À faire",
                            url=url,
                            source="playwright",
                        )
                    )
            if events or assignments:
                return events, assignments
        except PlaywrightSessionError:
            pass

        resp = self._client.get(f"{self.base_url}/calendar/view.php?view=upcoming")
        resp.raise_for_status()
        return parse_calendar_upcoming_html(resp.text, self.base_url, self.tz_name)

    def get_course_resources(self, course_id: str, course_name: str) -> list[CourseResource]:
        self.ensure_sesskey()
        resp = self._client.get(f"{self.base_url}/course/view.php", params={"id": course_id})
        resp.raise_for_status()
        return parse_course_resources_html(resp.text, course_id, course_name, self.base_url)

    def download_file(self, file_url: str, dest_path: Path) -> Path:
        """Télécharge un fichier authentifié (gère les redirections `/mod/resource/view.php` -> `pluginfile.php`)."""
        self.ensure_sesskey()
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        resp = self._client.get(file_url)
        resp.raise_for_status()

        content_type = resp.headers.get("content-type", "")
        if "text/html" in content_type and "/mod/resource/view.php" in file_url:
            soup = BeautifulSoup(resp.text, "html.parser")
            plugin_link = soup.select_one('a[href*="/pluginfile.php/"], object[data*="/pluginfile.php/"]')
            if plugin_link:
                direct_url = plugin_link.get("href") or plugin_link.get("data")
                if direct_url:
                    resp = self._client.get(urljoin(self.base_url, direct_url))
                    resp.raise_for_status()

        dest_path.write_bytes(resp.content)
        return dest_path
