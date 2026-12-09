"""Tests des modèles métier et du client iCal."""

from datetime import datetime, timedelta, timezone
from pathlib import Path

from nanterre_agent.clients.ical_client import ICalClient, export_events_to_ics
from nanterre_agent.models import Assignment, CalendarEvent, UrgencyLevel


def test_assignment_urgency_levels() -> None:
    now = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)

    overdue = Assignment(id="1", title="Retard", due_date=now - timedelta(hours=2))
    urgent = Assignment(id="2", title="Urgent", due_date=now + timedelta(days=2))
    week = Assignment(id="3", title="Semaine", due_date=now + timedelta(days=5))
    later = Assignment(id="4", title="Plus tard", due_date=now + timedelta(days=14))
    done = Assignment(id="5", title="Fait", due_date=now + timedelta(days=1), submitted=True)
    undated = Assignment(id="6", title="Sans date")

    assert overdue.urgency(now=now) == UrgencyLevel.OVERDUE
    assert urgent.urgency(now=now) == UrgencyLevel.URGENT
    assert week.urgency(now=now) == UrgencyLevel.THIS_WEEK
    assert later.urgency(now=now) == UrgencyLevel.UPCOMING
    assert done.urgency(now=now) == UrgencyLevel.SUBMITTED
    assert undated.urgency(now=now) == UrgencyLevel.UNDATED


def test_ical_parse_and_roundtrip(tmp_path: Path) -> None:
    sample_ics = """BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//Moodle//FR
BEGIN:VEVENT
UID:ev-101@parisnanterre.fr
SUMMARY:Devoir 1 - Dissertation à remettre
CATEGORIES:Droit Constitutionnel
DTSTART:20261215T180000Z
DTEND:20261215T225900Z
DESCRIPTION:Déposer en PDF sur Coursenligne.
URL:https://coursenligne.parisnanterre.fr/mod/assign/view.php?id=42
END:VEVENT
BEGIN:VEVENT
UID:ev-102@parisnanterre.fr
SUMMARY:Cours magistral Amphi B
CATEGORIES:Histoire Moderne
DTSTART:20261216T090000Z
DTEND:20261216T110000Z
LOCATION:Bâtiment Veil - Amphi B
END:VEVENT
END:VCALENDAR
""".encode("utf-8")
    client = ICalClient()
    events, assignments = client.parse_bytes(sample_ics)

    assert len(events) == 2
    assert len(assignments) == 1
    assert assignments[0].title == "Devoir 1 - Dissertation à remettre"
    assert assignments[0].course_name == "Droit Constitutionnel"

    out_ics = tmp_path / "export.ics"
    export_events_to_ics(events, out_ics)
    assert out_ics.exists()

    reloaded_events, _ = client.load_from_file(out_ics)
    assert len(reloaded_events) == 2
    assert "Droit Constitutionnel" in reloaded_events[0].title
