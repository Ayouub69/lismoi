"""Fournisseurs de synthese vocale et registre."""

from __future__ import annotations

from ..config import Settings
from .base import TTSProvider, Voice
from .elevenlabs import ElevenLabsTTS
from .google import GoogleTTS
from .mock import MockTTS
from .openai_tts import OpenAITTS

PROVIDER_ORDER = ("google", "elevenlabs", "openai", "mock")


class TTSRegistry:
    """Instancie les fournisseurs configures et choisit celui par defaut."""

    def __init__(self, settings: Settings) -> None:
        self.providers: dict[str, TTSProvider] = {}
        if settings.google_tts_api_key:
            self.providers["google"] = GoogleTTS(settings.google_tts_api_key, settings.default_language)
        if settings.elevenlabs_api_key:
            self.providers["elevenlabs"] = ElevenLabsTTS(settings.elevenlabs_api_key, settings.elevenlabs_model)
        if settings.openai_api_key:
            self.providers["openai"] = OpenAITTS(settings.openai_api_key, settings.openai_tts_model)
        if settings.tts_provider == "mock" or not self.providers:
            self.providers["mock"] = MockTTS()

        if settings.tts_provider != "auto" and settings.tts_provider in self.providers:
            self.default_name = settings.tts_provider
        else:
            self.default_name = next(n for n in PROVIDER_ORDER if n in self.providers)

    @property
    def default(self) -> TTSProvider:
        return self.providers[self.default_name]

    def get(self, name: str) -> TTSProvider:
        if name not in self.providers:
            raise KeyError(f"Fournisseur de voix non configure : {name}")
        return self.providers[name]

    def describe(self) -> list[dict]:
        return [
            {"name": name, "label": p.label, "default": name == self.default_name}
            for name, p in self.providers.items()
        ]

    def resolve_voice(self, voice: str | None) -> tuple[TTSProvider, str]:
        """'fournisseur:identifiant' -> (fournisseur, identifiant). Vide -> voix par defaut."""
        if not voice:
            return self.default, self.default.default_voice
        provider_name, _, voice_id = voice.partition(":")
        provider = self.get(provider_name)
        return provider, (voice_id or provider.default_voice)


__all__ = ["TTSRegistry", "TTSProvider", "Voice"]
