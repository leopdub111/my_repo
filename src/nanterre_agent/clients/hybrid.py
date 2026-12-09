"""Client hybride unifiant API Moodle (Token), session Playwright (MFA) et flux iCal."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from ..config import Settings
from ..models import Assignment, CalendarEvent, Course, CourseResource, SyncSnapshot
from .ical_client import ICalClient
from .moodle_api import MoodleAPIClient, MoodleAPIError
from .playwright_auth import PlaywrightMoodleSessionClient, PlaywrightSessionError


def _norm_key(title: str, course_name: str) -> str:
    return f"{course_name.strip().lower()}::{title.strip().lower()}"


class HybridMoodleClient:
    """
    Orchestrateur hybride pour Coursenligne Paris Nanterre :
    1. API REST Moodle (si `MOODLE_TOKEN` est configuré)
    2. Session navigateur Playwright sauvegardée (gère le CAS + MFA)
    3. Flux iCal `.ics` (complément ou mode léger pour le calendrier)
    """

    def __init__(
        self,
        settings: Settings,
        api_client_factory: Callable[[], MoodleAPIClient] | None = None,
        pw_client_factory: Callable[[], PlaywrightMoodleSessionClient] | None = None,
        ical_client: ICalClient | None = None,
    ) -> None:
        self.settings = settings
        self._api_factory = api_client_factory
        self._pw_factory = pw_client_factory
        self.ical_client = ical_client or ICalClient(timezone_name=settings.timezone)

    def _build_api_client(self) -> MoodleAPIClient | None:
        if self._api_factory is not None:
            return self._api_factory()
        if self.settings.moodle_token:
            return MoodleAPIClient(self.settings.moodle_url, self.settings.moodle_token)
        return None

    def _build_pw_client(self) -> PlaywrightMoodleSessionClient | None:
        if self._pw_factory is not None:
            return self._pw_factory()
        if self.settings.playwright_storage_state.exists():
            return PlaywrightMoodleSessionClient(
                self.settings.moodle_url,
                self.settings.playwright_storage_state,
                tz_name=self.settings.timezone,
            )
        return None

    def sync(
        self,
        include_resources: bool = True,
        ical_file: Path | None = None,
        course_filter: str | None = None,
    ) -> SyncSnapshot:
        """Synchronise cours, devoirs, calendrier et ressources via les sources actives."""
        snapshot = SyncSnapshot()
        courses_by_id: dict[str, Course] = {}
        assigns_by_key: dict[str, Assignment] = {}
        events_by_key: dict[str, CalendarEvent] = {}
        resources_by_id: dict[str, CourseResource] = {}

        # 1. API REST Moodle (Token)
        api_client = self._build_api_client()
        if api_client is not None:
            try:
                with api_client:
                    courses = api_client.get_courses()
                    for c in courses:
                        courses_by_id[c.id] = c
                    cids = [c.id for c in courses]
                    for a in api_client.get_assignments(cids):
                        assigns_by_key[_norm_key(a.title, a.course_name)] = a
                    for ev in api_client.get_calendar_events():
                        events_by_key[_norm_key(ev.title, ev.course_name)] = ev
                    if include_resources:
                        for c in courses:
                            if course_filter and course_filter.lower() not in c.fullname.lower():
                                continue
                            for res in api_client.get_course_resources(c.id, c.fullname):
                                resources_by_id[res.id] = res
                    snapshot.sources_used.append("moodle_api")
            except (MoodleAPIError, Exception) as exc:
                snapshot.warnings.append(f"API Moodle indisponible ou en erreur : {exc}")

        # 2. Session Playwright (CAS + MFA)
        pw_client = self._build_pw_client()
        if pw_client is not None and (not courses_by_id or not assigns_by_key or include_resources):
            try:
                with pw_client:
                    pw_courses = pw_client.get_courses()
                    for c in pw_courses:
                        courses_by_id.setdefault(c.id, c)
                    pw_events, pw_assigns = pw_client.get_upcoming_events_and_assignments()
                    for a in pw_assigns:
                        assigns_by_key.setdefault(_norm_key(a.title, a.course_name), a)
                    for ev in pw_events:
                        events_by_key.setdefault(_norm_key(ev.title, ev.course_name), ev)
                    if include_resources and not resources_by_id:
                        for c in list(courses_by_id.values()):
                            if course_filter and course_filter.lower() not in c.fullname.lower():
                                continue
                            for res in pw_client.get_course_resources(c.id, c.fullname):
                                resources_by_id.setdefault(res.id, res)
                    snapshot.sources_used.append("playwright")
            except (PlaywrightSessionError, Exception) as exc:
                snapshot.warnings.append(f"Session Playwright indisponible : {exc}")

        # 3. Flux iCal (.ics distant ou fichier local)
        if ical_file is not None and ical_file.exists():
            try:
                ical_events, ical_assigns = self.ical_client.load_from_file(ical_file)
                for ev in ical_events:
                    events_by_key.setdefault(_norm_key(ev.title, ev.course_name), ev)
                for a in ical_assigns:
                    assigns_by_key.setdefault(_norm_key(a.title, a.course_name), a)
                snapshot.sources_used.append("ical_file")
            except Exception as exc:
                snapshot.warnings.append(f"Lecture iCal locale impossible : {exc}")
        elif self.settings.moodle_ical_url:
            try:
                ical_events, ical_assigns = self.ical_client.fetch_from_url(self.settings.moodle_ical_url)
                for ev in ical_events:
                    events_by_key.setdefault(_norm_key(ev.title, ev.course_name), ev)
                for a in ical_assigns:
                    assigns_by_key.setdefault(_norm_key(a.title, a.course_name), a)
                snapshot.sources_used.append("ical_url")
            except Exception as exc:
                snapshot.warnings.append(f"Récupération flux iCal impossible : {exc}")

        if not snapshot.sources_used:
            snapshot.warnings.append(
                "Aucune source authentifiée active. Configurez MOODLE_TOKEN, MOODLE_ICAL_URL, "
                "ou lancez `nanterre-agent login` pour la connexion CAS + MFA."
            )

        # Ajout automatique des devoirs datés au calendrier si absents des événements
        for a in assigns_by_key.values():
            if a.due_date is not None:
                key = _norm_key(a.title, a.course_name)
                events_by_key.setdefault(
                    key,
                    CalendarEvent(
                        id=f"cal_{a.id}",
                        title=a.title,
                        start=a.due_date,
                        course_name=a.course_name,
                        event_type="Devoir à rendre",
                        description=a.description,
                        url=a.url,
                        source="assignment",
                    ),
                )

        snapshot.courses = sorted(courses_by_id.values(), key=lambda c: c.fullname.lower())
        snapshot.assignments = sorted(
            assigns_by_key.values(),
            key=lambda a: (a.due_date is None, a.due_date or datetime_max_utc()),
        )
        snapshot.events = sorted(events_by_key.values(), key=lambda e: e.start)
        snapshot.resources = list(resources_by_id.values())
        return snapshot

    def download_resource(self, resource: CourseResource, dest_path: Path) -> Path:
        """Télécharge une ressource via l'API Moodle ou la session Playwright."""
        if not resource.file_url:
            raise ValueError(f"Aucune URL téléchargeable pour la ressource {resource.title}")

        api_client = self._build_api_client()
        if api_client is not None and "pluginfile.php" in resource.file_url:
            with api_client:
                return api_client.download_file(resource.file_url, dest_path)

        pw_client = self._build_pw_client()
        if pw_client is not None:
            with pw_client:
                return pw_client.download_file(resource.file_url, dest_path)

        if api_client is not None:
            with api_client:
                return api_client.download_file(resource.file_url, dest_path)

        raise PlaywrightSessionError(
            "Impossible de télécharger le fichier : ni MOODLE_TOKEN ni session Playwright valide."
        )


def datetime_max_utc():
    from datetime import datetime, timezone

    return datetime.max.replace(tzinfo=timezone.utc)
