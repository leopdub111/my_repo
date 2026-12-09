"""Modèles de données unifiés pour Coursenligne (Moodle / Playwright / iCal)."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field


class UrgencyLevel(str, Enum):
    """Niveau d'urgence d'un devoir ou d'une échéance."""

    SUBMITTED = "rendu"
    OVERDUE = "en_retard"
    URGENT = "urgent"        # <= 3 jours
    THIS_WEEK = "cette_semaine"  # <= 7 jours
    UPCOMING = "a_venir"     # > 7 jours
    UNDATED = "sans_date"


class Course(BaseModel):
    """Représente un cours inscrit sur Coursenligne."""

    id: str
    fullname: str
    shortname: str = ""
    url: str | None = None
    category: str | None = None
    progress: float | None = None


class Assignment(BaseModel):
    """Représente un devoir ou une activité à rendre."""

    id: str
    title: str
    course_id: str = ""
    course_name: str = "Cours non précisé"
    due_date: datetime | None = None
    submitted: bool = False
    submission_status: str = "À faire"
    description: str = ""
    url: str | None = None
    source: Literal["moodle_api", "playwright", "ical"] = "moodle_api"

    def urgency(self, now: datetime | None = None, tz_name: str = "Europe/Paris") -> UrgencyLevel:
        """Calcule l'urgence du devoir par rapport à l'instant présent."""
        if self.submitted:
            return UrgencyLevel.SUBMITTED
        if self.due_date is None:
            return UrgencyLevel.UNDATED

        tz = ZoneInfo(tz_name)
        ref = now.astimezone(tz) if now else datetime.now(tz)
        due = self.due_date.astimezone(tz) if self.due_date.tzinfo else self.due_date.replace(tzinfo=tz)
        delta_days = (due - ref).total_seconds() / 86400.0

        if delta_days < 0:
            return UrgencyLevel.OVERDUE
        if delta_days <= 3:
            return UrgencyLevel.URGENT
        if delta_days <= 7:
            return UrgencyLevel.THIS_WEEK
        return UrgencyLevel.UPCOMING


class CalendarEvent(BaseModel):
    """Événement de calendrier (devoir, examen, cours, échéance Moodle/iCal)."""

    id: str
    title: str
    start: datetime
    end: datetime | None = None
    course_name: str = "Général"
    event_type: str = "Échéance"
    description: str = ""
    location: str | None = None
    url: str | None = None
    source: Literal["moodle_api", "playwright", "ical", "assignment"] = "moodle_api"


class CourseResource(BaseModel):
    """Document ou ressource pédagogique disponible dans un cours."""

    id: str
    title: str
    course_id: str
    course_name: str
    section_name: str = "Général"
    resource_type: str = "file"
    filename: str | None = None
    file_url: str | None = None
    mime_type: str | None = None
    file_size_bytes: int | None = None
    local_path: Path | None = None
    extracted_excerpt: str = ""


class SyncSnapshot(BaseModel):
    """Instantané consolidé récupéré depuis les différentes sources hybrides."""

    fetched_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    sources_used: list[str] = Field(default_factory=list)
    courses: list[Course] = Field(default_factory=list)
    assignments: list[Assignment] = Field(default_factory=list)
    events: list[CalendarEvent] = Field(default_factory=list)
    resources: list[CourseResource] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
