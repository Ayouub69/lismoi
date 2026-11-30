"""OpenAI Text-to-Speech (REST). Environ 0,015 $ par minute d'audio."""

from __future__ import annotations

import httpx

from .base import TTSError, TTSProvider, Voice

API = "https://api.openai.com/v1/audio/speech"
VOICES = ["alloy", "ash", "ballad", "coral", "echo", "fable", "nova", "onyx", "sage", "shimmer", "verse"]


class OpenAITTS(TTSProvider):
    name = "openai"
    label = "OpenAI"
    max_chars = 2500
    default_voice = "nova"

    def __init__(self, api_key: str, model: str = "gpt-4o-mini-tts") -> None:
        self.api_key = api_key
        self.model = model

    async def voices(self) -> list[Voice]:
        return [Voice(id=v, name=v.capitalize(), provider=self.name, language="multi") for v in VOICES]

    async def synthesize(self, text: str, voice_id: str) -> bytes:
        payload = {
            "model": self.model,
            "voice": voice_id,
            "input": text,
            "response_format": "mp3",
        }
        if self.model.startswith("gpt-4o"):
            payload["instructions"] = "Lis ce texte en francais, d'une voix naturelle, claire et posee."
        headers = {"Authorization": f"Bearer {self.api_key}"}
        async with httpx.AsyncClient(timeout=180) as client:
            response = await client.post(API, json=payload, headers=headers)
        if response.status_code != 200:
            raise TTSError(f"OpenAI TTS : {response.status_code} {response.text[:300]}")
        return response.content
