"""Configuration de l'agent Coursenligne Paris Nanterre."""

from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv
from pydantic import BaseModel, Field


class Settings(BaseModel):
    """Paramètres de connexion et chemins de sortie de l'agent."""

    moodle_url: str = Field(default="https://coursenligne.parisnanterre.fr")
    cas_url: str = Field(default="https://cas.parisnanterre.fr/login")
    moodle_token: str | None = Field(default=None)
    playwright_storage_state: Path = Field(default=Path("./session/storage_state.json"))
    playwright_user_data_dir: Path = Field(default=Path("./session/chromium_profile"))
    playwright_headless: bool = Field(default=False)
    moodle_ical_url: str | None = Field(default=None)
    output_dir: Path = Field(default=Path("./output"))
    downloads_dir: Path = Field(default=Path("./downloads"))
    timezone: str = Field(default="Europe/Paris")

    @classmethod
    def from_env(cls, env_file: Path | str | None = None) -> "Settings":
        """Charge la configuration depuis les variables d'environnement et un fichier .env."""
        if env_file is not None:
            load_dotenv(env_file, override=False)
        else:
            load_dotenv(override=False)

        def _opt_str(key: str) -> str | None:
            val = os.getenv(key, "").strip()
            return val or None

        def _bool(key: str, default: bool) -> bool:
            val = os.getenv(key)
            if val is None:
                return default
            return val.strip().lower() in {"1", "true", "yes", "oui"}

        return cls(
            moodle_url=(_opt_str("NANTERRE_MOODLE_URL") or "https://coursenligne.parisnanterre.fr").rstrip("/"),
            cas_url=_opt_str("NANTERRE_CAS_URL") or "https://cas.parisnanterre.fr/login",
            moodle_token=_opt_str("MOODLE_TOKEN"),
            playwright_storage_state=Path(_opt_str("PLAYWRIGHT_STORAGE_STATE") or "./session/storage_state.json"),
            playwright_user_data_dir=Path(_opt_str("PLAYWRIGHT_USER_DATA_DIR") or "./session/chromium_profile"),
            playwright_headless=_bool("PLAYWRIGHT_HEADLESS", False),
            moodle_ical_url=_opt_str("MOODLE_ICAL_URL"),
            output_dir=Path(_opt_str("OUTPUT_DIR") or "./output"),
            downloads_dir=Path(_opt_str("DOWNLOADS_DIR") or "./downloads"),
            timezone=_opt_str("TIMEZONE") or "Europe/Paris",
        )

    def ensure_directories(self) -> None:
        """Crée les répertoires locaux nécessaires s'ils n'existent pas."""
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.downloads_dir.mkdir(parents=True, exist_ok=True)
        self.playwright_storage_state.parent.mkdir(parents=True, exist_ok=True)
