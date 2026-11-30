"""Configuration lue depuis les variables d'environnement (fichier .env en production)."""

from __future__ import annotations

import os
from pathlib import Path


def _env(name: str, default: str = "") -> str:
    value = os.environ.get(name)
    return default if value is None or value == "" else value


class Settings:
    """Parametres du serveur. Tout vient de l'environnement, rien n'est code en dur."""

    def __init__(self) -> None:
        self.data_dir = Path(_env("DATA_DIR", "./data")).resolve()
        self.app_password = _env("APP_PASSWORD", "")
        self.secret_key = _env("SECRET_KEY", "")
        self.base_url = _env("BASE_URL", "").rstrip("/")

        # Claude (OCR des images et PDF scannes, resume)
        self.anthropic_api_key = _env("ANTHROPIC_API_KEY", "")
        self.claude_model = _env("CLAUDE_MODEL", "claude-opus-5-5")

        # Synthese vocale
        self.tts_provider = _env("TTS_PROVIDER", "auto")
        self.google_tts_api_key = _env("GOOGLE_TTS_API_KEY", "")
        self.openai_api_key = _env("OPENAI_API_KEY", "")
        self.openai_tts_model = _env("OPENAI_TTS_MODEL", "gpt-4o-mini-tts")
        self.elevenlabs_api_key = _env("ELEVENLABS_API_KEY", "")
        self.elevenlabs_model = _env("ELEVENLABS_MODEL", "eleven_multilingual_v2")

        self.default_language = _env("DEFAULT_LANGUAGE", "fr-FR")
        self.max_upload_mb = int(_env("MAX_UPLOAD_MB", "100"))
        self.tts_concurrency = int(_env("TTS_CONCURRENCY", "3"))
        self.chunk_chars = int(_env("TTS_CHUNK_CHARS", "2500"))

    @property
    def docs_dir(self) -> Path:
        return self.data_dir / "docs"

    @property
    def previews_dir(self) -> Path:
        return self.data_dir / "previews"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "lismoi.sqlite3"

    def ensure_dirs(self) -> None:
        self.docs_dir.mkdir(parents=True, exist_ok=True)
        self.previews_dir.mkdir(parents=True, exist_ok=True)


settings = Settings()
