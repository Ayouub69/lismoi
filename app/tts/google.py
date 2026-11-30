"""Google Cloud Text-to-Speech via cle API (REST). Palier gratuit : 1 million de caracteres par mois."""

from __future__ import annotations

import base64

import httpx

from .base import TTSError, TTSProvider, Voice

API = "https://texttospeech.googleapis.com/v1"


class GoogleTTS(TTSProvider):
    name = "google"
    label = "Google Cloud (Chirp 3 HD)"
    max_chars = 2500
    default_voice = "fr-FR-Chirp3-HD-Aoede"

    def __init__(self, api_key: str, language: str = "fr-FR") -> None:
        self.api_key = api_key
        self.language = language
        self._voices: list[Voice] | None = None

    async def voices(self) -> list[Voice]:
        if self._voices is not None:
            return self._voices
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.get(f"{API}/voices", params={"languageCode": self.language, "key": self.api_key})
        if response.status_code != 200:
            raise TTSError(f"Google TTS : {response.status_code} {response.text[:200]}")
        voices: list[Voice] = []
        for item in response.json().get("voices", []):
            name = item["name"]
            family = "Chirp 3 HD" if "Chirp3-HD" in name else ("Neural2" if "Neural2" in name else (
                "Studio" if "Studio" in name else ("Wavenet" if "Wavenet" in name else "Standard")))
            voices.append(Voice(
                id=name, name=name.replace(f"{self.language}-", ""), provider=self.name,
                language=item["languageCodes"][0], gender=item.get("ssmlGender", "").lower(),
                description=family,
            ))
        rank = {"Chirp 3 HD": 0, "Neural2": 1, "Studio": 2, "Wavenet": 3, "Standard": 4}
        voices.sort(key=lambda v: (rank.get(v.description, 9), v.name))
        self._voices = voices
        return voices

    async def synthesize(self, text: str, voice_id: str) -> bytes:
        language = "-".join(voice_id.split("-")[:2]) if voice_id.count("-") >= 2 else self.language
        payload = {
            "input": {"text": text},
            "voice": {"languageCode": language, "name": voice_id},
            "audioConfig": {"audioEncoding": "MP3"},
        }
        async with httpx.AsyncClient(timeout=120) as client:
            response = await client.post(f"{API}/text:synthesize", params={"key": self.api_key}, json=payload)
        if response.status_code != 200:
            raise TTSError(f"Google TTS : {response.status_code} {response.text[:300]}")
        return base64.b64decode(response.json()["audioContent"])
