"""Clients de connexion hybrides pour Coursenligne Paris Nanterre."""

from .hybrid import HybridMoodleClient
from .ical_client import ICalClient, export_events_to_ics
from .moodle_api import MoodleAPIClient, MoodleAPIError
from .playwright_auth import PlaywrightMoodleSessionClient, interactive_cas_login

__all__ = [
    "HybridMoodleClient",
    "ICalClient",
    "MoodleAPIClient",
    "MoodleAPIError",
    "PlaywrightMoodleSessionClient",
    "export_events_to_ics",
    "interactive_cas_login",
]
