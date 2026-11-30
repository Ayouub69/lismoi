"""Interface commune des fournisseurs de synthese vocale."""

from __future__ import annotations

from dataclasses import asdict, dataclass


class TTSError(Exception):
    """Erreur lisible par l'utilisateur."""


@dataclass
class Voice:
    id: str
    name: str
    provider: str
    language: str = ""
    gender: str = ""
    description: str = ""

    def to_dict(self) -> dict:
        data = asdict(self)
        data["key"] = f"{self.provider}:{self.id}"
        return data


class TTSProvider:
    name = "base"
    label = "Base"
    max_chars = 2500
    default_voice = ""

    async def voices(self) -> list[Voice]:
        raise NotImplementedError

    async def synthesize(self, text: str, voice_id: str) -> bytes:
        """Retourne un fichier MP3 pour un morceau de texte (<= max_chars)."""
        raise NotImplementedError
