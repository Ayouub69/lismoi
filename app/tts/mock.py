"""Fournisseur de test : produit du silence proportionnel a la longueur du texte (aucune cle requise)."""

from __future__ import annotations

import tempfile
from pathlib import Path

from .audio import silence_mp3
from .base import TTSProvider, Voice

CHARS_PER_SECOND = 15.0


class MockTTS(TTSProvider):
    name = "mock"
    label = "Test (silence)"
    max_chars = 2500
    default_voice = "silence"

    async def voices(self) -> list[Voice]:
        return [Voice(id="silence", name="Silence (test)", provider=self.name, language="fr-FR")]

    async def synthesize(self, text: str, voice_id: str) -> bytes:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "part.mp3"
            await silence_mp3(len(text) / CHARS_PER_SECOND, out)
            return out.read_bytes()
