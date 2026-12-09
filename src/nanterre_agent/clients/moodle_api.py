"""Client REST API officiel pour Moodle (coursenligne.parisnanterre.fr)."""

from __future__ import annotations

import html
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import httpx
from bs4 import BeautifulSoup

from ..models import Assignment, CalendarEvent, Course, CourseResource


class MoodleAPIError(RuntimeError):
    """Erreur retournée par l'API Web Services de Moodle."""


def _strip_html(raw: str | None) -> str:
    if not raw:
        return ""
    text = BeautifulSoup(raw, "html.parser").get_text(" ", strip=True)
    return html.unescape(re.sub(r"\s+", " ", text)).strip()


def _ts_to_dt(ts: int | float | None) -> datetime | None:
    if not ts:
        return None
    return datetime.fromtimestamp(float(ts), tz=timezone.utc)


def append_token_to_url(url: str, token: str) -> str:
    """Ajoute proprement le paramètre token à une URL Moodle."""
    parsed = urlparse(url)
    query = dict(parse_qsl(parsed.query))
    query.setdefault("token", token)
    return urlunparse(parsed._replace(query=urlencode(query)))


class MoodleAPIClient:
    """Client synchrone pour l'API Moodle REST (`webservice/rest/server.php`)."""

    def __init__(
        self,
        base_url: str,
        token: str,
        timeout: float = 25.0,
        http_client: httpx.Client | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.endpoint = f"{self.base_url}/webservice/rest/server.php"
        self._owns_client = http_client is None
        self._client = http_client or httpx.Client(timeout=timeout, follow_redirects=True)

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> "MoodleAPIClient":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def call(self, wsfunction: str, **params: Any) -> Any:
        """Exécute un appel `wsfunction` sur l'API REST Moodle."""
        payload: dict[str, Any] = {
            "wstoken": self.token,
            "wsfunction": wsfunction,
            "moodlewsrestformat": "json",
        }
        for key, value in params.items():
            if isinstance(value, list):
                for idx, item in enumerate(value):
                    payload[f"{key}[{idx}]"] = item
            elif value is not None:
                payload[key] = value

        response = self._client.post(self.endpoint, data=payload)
        response.raise_for_status()
        data = response.json()
        if isinstance(data, dict) and data.get("exception"):
            code = data.get("errorcode", "unknown")
            msg = data.get("message", "Erreur API Moodle")
            raise MoodleAPIError(f"[{code}] {msg}")
        return data

    def get_site_info(self) -> dict[str, Any]:
        return self.call("core_webservice_get_site_info")

    def get_courses(self, userid: int | None = None) -> list[Course]:
        if userid is None:
            userid = int(self.get_site_info()["userid"])
        raw_courses = self.call("core_enrol_get_users_courses", userid=userid)
        courses: list[Course] = []
        for item in raw_courses:
            cid = str(item["id"])
            courses.append(
                Course(
                    id=cid,
                    fullname=html.unescape(item.get("fullname", f"Cours {cid}")),
                    shortname=html.unescape(item.get("shortname", "")),
                    url=f"{self.base_url}/course/view.php?id={cid}",
                    progress=item.get("progress"),
                )
            )
        return courses

    def get_assignments(self, course_ids: list[str] | None = None) -> list[Assignment]:
        params: dict[str, Any] = {}
        if course_ids:
            params["courseids"] = [int(cid) for cid in course_ids if cid.isdigit()]
        data = self.call("mod_assign_get_assignments", **params)

        assignments: list[Assignment] = []
        for course_block in data.get("courses", []):
            cid = str(course_block.get("id", ""))
            cname = html.unescape(course_block.get("fullname") or course_block.get("shortname") or f"Cours {cid}")
            for raw in course_block.get("assignments", []):
                aid = str(raw["id"])
                cmid = raw.get("cmid")
                url = f"{self.base_url}/mod/assign/view.php?id={cmid}" if cmid else None
                submitted = False
                status_label = "À faire"
                try:
                    sub_info = self.call("mod_assign_get_submission_status", assignid=int(aid))
                    last_attempt = sub_info.get("lastattempt", {})
                    submission = last_attempt.get("submission") or {}
                    status = submission.get("status", "")
                    if status == "submitted":
                        submitted = True
                        status_label = "Rendu"
                    elif status == "draft":
                        status_label = "Brouillon"
                except MoodleAPIError:
                    pass

                assignments.append(
                    Assignment(
                        id=f"assign_{aid}",
                        title=html.unescape(raw.get("name", "Devoir sans titre")),
                        course_id=cid,
                        course_name=cname,
                        due_date=_ts_to_dt(raw.get("duedate")),
                        submitted=submitted,
                        submission_status=status_label,
                        description=_strip_html(raw.get("intro")),
                        url=url,
                        source="moodle_api",
                    )
                )
        return assignments

    def get_calendar_events(self) -> list[CalendarEvent]:
        events: list[CalendarEvent] = []
        raw_events: list[dict[str, Any]] = []
        try:
            view = self.call("core_calendar_get_calendar_upcoming_view")
            raw_events = view.get("events", [])
        except MoodleAPIError:
            now_ts = int(datetime.now(timezone.utc).timestamp())
            data = self.call(
                "core_calendar_get_action_events_by_timesort",
                timesortfrom=now_ts - 7 * 86400,
                limitnum=50,
            )
            raw_events = data.get("events", [])

        for ev in raw_events:
            start = _ts_to_dt(ev.get("timestart"))
            if start is None:
                continue
            duration = ev.get("timeduration") or 0
            end = _ts_to_dt(ev["timestart"] + duration) if duration else None
            course_info = ev.get("course") or {}
            cname = html.unescape(course_info.get("fullname") or "Général")
            events.append(
                CalendarEvent(
                    id=f"moodle_ev_{ev.get('id')}",
                    title=html.unescape(ev.get("name", "Événement")),
                    start=start,
                    end=end,
                    course_name=cname,
                    event_type=ev.get("eventtype") or "Échéance",
                    description=_strip_html(ev.get("description")),
                    location=ev.get("location") or None,
                    url=ev.get("url") or None,
                    source="moodle_api",
                )
            )
        return events

    def get_course_resources(self, course_id: str, course_name: str) -> list[CourseResource]:
        sections = self.call("core_course_get_contents", courseid=int(course_id))
        resources: list[CourseResource] = []
        for section in sections:
            section_name = html.unescape(section.get("name") or "Général")
            for mod in section.get("modules", []):
                modname = mod.get("modname", "")
                mod_title = html.unescape(mod.get("name", "Document"))
                contents = mod.get("contents") or []
                if contents:
                    for idx, item in enumerate(contents):
                        if item.get("type") != "file":
                            continue
                        file_url = item.get("fileurl")
                        resources.append(
                            CourseResource(
                                id=f"res_{course_id}_{mod.get('id')}_{idx}",
                                title=mod_title,
                                course_id=course_id,
                                course_name=course_name,
                                section_name=section_name,
                                resource_type=modname or "file",
                                filename=item.get("filename"),
                                file_url=file_url,
                                mime_type=item.get("mimetype"),
                                file_size_bytes=item.get("filesize"),
                            )
                        )
                elif modname in {"url", "page", "folder"} and mod.get("url"):
                    resources.append(
                        CourseResource(
                            id=f"mod_{course_id}_{mod.get('id')}",
                            title=mod_title,
                            course_id=course_id,
                            course_name=course_name,
                            section_name=section_name,
                            resource_type=modname,
                            file_url=mod.get("url"),
                        )
                    )
        return resources

    def download_file(self, file_url: str, dest_path: Path) -> Path:
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        authed_url = append_token_to_url(file_url, self.token)
        with self._client.stream("GET", authed_url) as resp:
            resp.raise_for_status()
            with dest_path.open("wb") as handle:
                for chunk in resp.iter_bytes():
                    handle.write(chunk)
        return dest_path
