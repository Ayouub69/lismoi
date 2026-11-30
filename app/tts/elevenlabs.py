"""ElevenLabs (REST). 1 credit = 1 caractere avec eleven_multilingual_v2, 0,5 avec eleven_flash_v2_5."""

from __future__ import annotations

import httpx

from .base import TTSError, TTSProvider, Voice

API = "https://api.elevenlabs.io/v1"


class ElevenLabsTTS(TTSProvider):
    name = "elevenlabs"
    label = "ElevenLabs"
    max_chars = 2500
    default_voice = ""

    def __init__(self, api_key: str, model: str = "eleven_multilingual_v2") -> None:
        self.api_key = api_key
        self.model = model
        self._voices: list[Voice] | None = None

    async def voices(self) -> list[Voice]:
        if self._voices is not None:
            return self._voices
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.get(f"{API}/voices", headers={"xi-api-key": self.api_key})
        if response.status_code != 200:
            raise TTSError(f"ElevenLabs : {response.status_code} {response.text[:200]}")
        voices = []
        for item in response.json().get("voices", []):
            labels = item.get("labels") or {}
            voices.append(Voice(
                id=item["voice_id"], name=item["name"], provider=self.name,
                language=labels.get("language", ""), gender=labels.get("gender", ""),
                description=", ".join(v for k, v in labels.items() if k in ("accent", "description", "use_case") and v),
            ))
        self._voices = voices
        if voices and not self.default_voice:
            self.default_voice = voices[0].id
        return voices

    async def synthesize(self, text: str, voice_id: str) -> bytes:
        if not voice_id:
            await self.voices()
            voice_id = self.default_voice
        payload = {"text": text, "model_id": self.model}
        headers = {"xi-api-key": self.api_key, "Accept": "audio/mpeg"}
        async with httpx.AsyncClient(timeout=180) as client:
            response = await client.post(
                f"{API}/text-to-speech/{voice_id}", params={"output_format": "mp3_44100_128"},
                json=payload, headers=headers,
            )
        if response.status_code != 200:
            raise TTSError(f"ElevenLabs : {response.status_code} {response.text[:300]}")
        return response.content
