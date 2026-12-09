"""Client et exportateur iCalendar (.ics) pour les calendriers Moodle."""

from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
from icalendar import Calendar, Event

from ..models import Assignment, CalendarEvent


def _to_aware_datetime(value: date | datetime, tz_name: str) -> datetime:
    tz = ZoneInfo(tz_name)
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=tz)
    return datetime(value.year, value.month, value.day, 23, 59, tzinfo=tz)


def _looks_like_assignment(summary: str, categories: str) -> bool:
    haystack = f"{summary} {categories}".lower()
    keywords = (
        "devoir",
        "remise",
        "à remettre",
        "a remettre",
        "rendu",
        "assignment",
        "due",
        "quiz",
        "test",
        "qcm",
        "examen",
        "dossier",
    )
    return any(kw in haystack for kw in keywords)


class ICalClient:
    """Lit un flux iCal (.ics) distant ou local et le convertit en événements/devoirs."""

    def __init__(self, timezone_name: str = "Europe/Paris", timeout: float = 20.0) -> None:
        self.timezone_name = timezone_name
        self.timeout = timeout

    def parse_bytes(self, raw_ics: bytes) -> tuple[list[CalendarEvent], list[Assignment]]:
        cal = Calendar.from_ical(raw_ics)
        events: list[CalendarEvent] = []
        assignments: list[Assignment] = []

        for component in cal.walk("VEVENT"):
            uid = str(component.get("UID", ""))
            summary = str(component.get("SUMMARY", "Événement sans titre"))
            description = str(component.get("DESCRIPTION", "") or "").strip()
            location = str(component.get("LOCATION", "") or "").strip() or None
            url = str(component.get("URL", "") or "").strip() or None

            categories_raw = component.get("CATEGORIES")
            if isinstance(categories_raw, list):
                categories = ", ".join(str(c.to_ical().decode("utf-8", errors="ignore")) for c in categories_raw)
            elif categories_raw is not None:
                categories = str(categories_raw.to_ical().decode("utf-8", errors="ignore"))
            else:
                categories = ""

            dtstart_prop = component.get("DTSTART")
            if dtstart_prop is None:
                continue
            start = _to_aware_datetime(dtstart_prop.dt, self.timezone_name)

            dtend_prop = component.get("DTEND")
            end = _to_aware_datetime(dtend_prop.dt, self.timezone_name) if dtend_prop else None

            course_name = categories or "Coursenligne (iCal)"
            event_id = uid or f"ical_{hash((summary, start.isoformat()))}"

            events.append(
                CalendarEvent(
                    id=event_id,
                    title=summary,
                    start=start,
                    end=end,
                    course_name=course_name,
                    event_type="Échéance iCal",
                    description=description,
                    location=location,
                    url=url,
                    source="ical",
                )
            )

            if _looks_like_assignment(summary, categories):
                assignments.append(
                    Assignment(
                        id=f"ical_assign_{event_id}",
                        title=summary,
                        course_name=course_name,
                        due_date=end or start,
                        submitted=False,
                        submission_status="À vérifier (iCal)",
                        description=description,
                        url=url,
                        source="ical",
                    )
                )

        return events, assignments

    def fetch_from_url(self, ical_url: str) -> tuple[list[CalendarEvent], list[Assignment]]:
        with httpx.Client(timeout=self.timeout, follow_redirects=True) as client:
            resp = client.get(ical_url)
            resp.raise_for_status()
            return self.parse_bytes(resp.content)

    def load_from_file(self, path: Path) -> tuple[list[CalendarEvent], list[Assignment]]:
        return self.parse_bytes(path.read_bytes())


def export_events_to_ics(events: list[CalendarEvent], dest_path: Path) -> Path:
    """Exporte une liste d'événements vers un fichier .ics standard."""
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    cal = Calendar()
    cal.add("prodid", "-//Nanterre Coursenligne Agent//FR")
    cal.add("version", "2.0")
    cal.add("x-wr-calname", "Paris Nanterre - Devoirs & Échéances")

    for ev in events:
        vevent = Event()
        vevent.add("uid", ev.id)
        vevent.add("summary", f"[{ev.course_name}] {ev.title}")
        vevent.add("dtstart", ev.start.astimezone(timezone.utc))
        if ev.end:
            vevent.add("dtend", ev.end.astimezone(timezone.utc))
        if ev.description:
            vevent.add("description", ev.description)
        if ev.location:
            vevent.add("location", ev.location)
        if ev.url:
            vevent.add("url", ev.url)
        cal.add_component(vevent)

    dest_path.write_bytes(cal.to_ical())
    return dest_path
