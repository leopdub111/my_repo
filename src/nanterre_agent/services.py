"""Couche d'orchestration des tâches de l'agent Coursenligne Paris Nanterre."""

from __future__ import annotations

import re
from pathlib import Path

from docx import Document as ReadDocx
from pypdf import PdfReader

from .clients.hybrid import HybridMoodleClient
from .clients.ical_client import export_events_to_ics
from .clients.playwright_auth import interactive_cas_login
from .config import Settings
from .docx_export import (
    export_assignments_docx,
    export_calendar_docx,
    export_custom_report_docx,
    export_documents_docx,
)
from .docx_export.custom_doc import ReportSection
from .models import CourseResource, SyncSnapshot


def sanitize_filename(value: str, fallback: str = "element") -> str:
    """Nettoie une chaîne pour l'utiliser comme nom de fichier ou dossier."""
    cleaned = re.sub(r"[\\/:*?\"<>|]+", "_", value).strip().strip(".")
    cleaned = re.sub(r"\s+", "_", cleaned)
    return cleaned[:90] or fallback


def extract_text_from_file(path: Path, max_chars: int = 8000) -> str:
    """Extrait le texte d'un fichier local (.pdf, .docx, .txt, .md, .csv)."""
    if not path.exists() or not path.is_file():
        return ""
    suffix = path.suffix.lower()

    try:
        if suffix == ".pdf":
            reader = PdfReader(str(path))
            chunks = [page.extract_text() or "" for page in reader.pages]
            text = "\n".join(chunks)
        elif suffix == ".docx":
            doc = ReadDocx(str(path))
            text = "\n".join(p.text for p in doc.paragraphs if p.text.strip())
        elif suffix in {".txt", ".md", ".csv", ".json", ".py", ".html", ".htm"}:
            text = path.read_text(encoding="utf-8", errors="replace")
        else:
            return ""
    except Exception:
        return ""

    normalized = re.sub(r"\s+", " ", text).strip()
    if len(normalized) > max_chars:
        return normalized[:max_chars].rstrip() + "…"
    return normalized


class NanterreAgentService:
    """Service principal utilisé à la fois par le serveur MCP et la CLI."""

    def __init__(
        self,
        settings: Settings | None = None,
        client: HybridMoodleClient | None = None,
    ) -> None:
        self.settings = settings or Settings.from_env()
        self.settings.ensure_directories()
        self.client = client or HybridMoodleClient(self.settings)

    def connection_status(self) -> dict[str, object]:
        """Retourne l'état des modes de connexion configurés."""
        return {
            "moodle_url": self.settings.moodle_url,
            "moodle_token_configured": bool(self.settings.moodle_token),
            "playwright_session_saved": self.settings.playwright_storage_state.exists(),
            "playwright_storage_state": str(self.settings.playwright_storage_state),
            "ical_url_configured": bool(self.settings.moodle_ical_url),
            "output_dir": str(self.settings.output_dir),
            "downloads_dir": str(self.settings.downloads_dir),
        }

    def login_cas_mfa(self, timeout_seconds: int = 180, headless: bool | None = None) -> Path:
        """Lance le navigateur Playwright pour la connexion CAS + MFA."""
        use_headless = self.settings.playwright_headless if headless is None else headless
        return interactive_cas_login(
            moodle_url=self.settings.moodle_url,
            storage_state_path=self.settings.playwright_storage_state,
            user_data_dir=self.settings.playwright_user_data_dir,
            timeout_seconds=timeout_seconds,
            headless=use_headless,
        )

    def generate_assignments_report(
        self,
        output_path: Path | None = None,
        ical_file: Path | None = None,
        course_filter: str | None = None,
    ) -> tuple[SyncSnapshot, Path]:
        """Synchronise et génère la synthèse des devoirs dans un fichier .docx."""
        snapshot = self.client.sync(
            include_resources=False,
            ical_file=ical_file,
            course_filter=course_filter,
        )
        if course_filter:
            needle = course_filter.lower()
            snapshot.assignments = [
                a for a in snapshot.assignments if needle in a.course_name.lower() or needle in a.title.lower()
            ]
        target = output_path or (self.settings.output_dir / "synthese_devoirs.docx")
        export_assignments_docx(snapshot, target, tz_name=self.settings.timezone)
        return snapshot, target

    def generate_calendar_report(
        self,
        output_path: Path | None = None,
        ical_file: Path | None = None,
        also_export_ics: bool = False,
    ) -> tuple[SyncSnapshot, Path, Path | None]:
        """Génère le calendrier des échéances dans un .docx (et optionnellement un .ics)."""
        snapshot = self.client.sync(include_resources=False, ical_file=ical_file)
        target_docx = output_path or (self.settings.output_dir / "calendrier_devoirs.docx")
        export_calendar_docx(snapshot, target_docx, tz_name=self.settings.timezone)

        target_ics: Path | None = None
        if also_export_ics:
            target_ics = target_docx.with_suffix(".ics")
            export_events_to_ics(snapshot.events, target_ics)
        return snapshot, target_docx, target_ics

    def aggregate_course_documents(
        self,
        course_filter: str | None = None,
        download_files: bool = True,
        output_path: Path | None = None,
        max_excerpt_chars: int = 800,
    ) -> tuple[list[CourseResource], Path, list[str]]:
        """Agrège les documents de cours localement et génère un dossier .docx."""
        snapshot = self.client.sync(include_resources=True, course_filter=course_filter)
        resources = snapshot.resources
        warnings = list(snapshot.warnings)

        if course_filter:
            needle = course_filter.lower()
            resources = [r for r in resources if needle in r.course_name.lower() or needle in r.title.lower()]

        for res in resources:
            if download_files and res.file_url and (res.filename or "pluginfile.php" in res.file_url or res.resource_type == "resource"):
                course_dir = sanitize_filename(res.course_name, fallback=f"cours_{res.course_id}")
                sec_dir = sanitize_filename(res.section_name, fallback="General")
                raw_name = res.filename or f"{sanitize_filename(res.title)}.pdf"
                filename = sanitize_filename(raw_name, fallback="document")
                dest = self.settings.downloads_dir / course_dir / sec_dir / filename
                try:
                    self.client.download_resource(res, dest)
                    res.local_path = dest
                    if dest.exists():
                        res.file_size_bytes = res.file_size_bytes or dest.stat().st_size
                        res.extracted_excerpt = extract_text_from_file(dest, max_chars=max_excerpt_chars)
                except Exception as exc:
                    warnings.append(f"Échec téléchargement '{res.title}' : {exc}")

        target = output_path or (self.settings.output_dir / "documents_agreges.docx")
        title = (
            f"Agrégation des documents — {course_filter}"
            if course_filter
            else "Agrégation des documents de cours"
        )
        export_documents_docx(
            resources=resources,
            output_path=target,
            title=title,
            sources_used=snapshot.sources_used,
            tz_name=self.settings.timezone,
        )
        return resources, target, warnings

    def generate_custom_report(
        self,
        title: str,
        sections: list[ReportSection],
        output_path: Path | None = None,
        subtitle: str | None = None,
    ) -> Path:
        """Génère un document .docx libre pour toute tâche annexe."""
        filename = f"{sanitize_filename(title, fallback='rapport')}.docx"
        target = output_path or (self.settings.output_dir / filename)
        return export_custom_report_docx(
            title=title,
            sections=sections,
            output_path=target,
            subtitle=subtitle,
            tz_name=self.settings.timezone,
        )
