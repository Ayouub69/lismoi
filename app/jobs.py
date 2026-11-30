"""Pipeline en arriere-plan : extraction -> texte -> synthese vocale -> MP3 (et resume a la demande)."""

from __future__ import annotations

import asyncio
import logging
import shutil
from pathlib import Path
from typing import Callable

import httpx

from .config import Settings
from .db import Database
from .extract import ExtractionError, Extracted, extract_from_file, extract_from_text, extract_from_url
from .llm import Claude, LLMError
from .tts import TTSRegistry
from .tts.audio import concat_mp3, duration_seconds
from .tts.base import TTSError
from .tts.chunking import chunk_text

log = logging.getLogger("lismoi.jobs")

USER_ERRORS = (ExtractionError, LLMError, TTSError)


class JobManager:
    def __init__(self, db: Database, settings: Settings, llm: Claude | None, tts: TTSRegistry) -> None:
        self.db = db
        self.settings = settings
        self.llm = llm
        self.tts = tts
        self._tasks: dict[str, asyncio.Task] = {}
        self._documents_semaphore = asyncio.Semaphore(2)

    # --- chemins ---------------------------------------------------------
    def doc_dir(self, doc_id: str) -> Path:
        return self.settings.docs_dir / doc_id

    def text_path(self, doc_id: str) -> Path:
        return self.doc_dir(doc_id) / "text.txt"

    def audio_path(self, doc_id: str) -> Path:
        return self.doc_dir(doc_id) / "audio.mp3"

    def summary_text_path(self, doc_id: str) -> Path:
        return self.doc_dir(doc_id) / "summary.txt"

    def summary_audio_path(self, doc_id: str) -> Path:
        return self.doc_dir(doc_id) / "summary.mp3"

    def source_path(self, doc_id: str) -> Path | None:
        folder = self.doc_dir(doc_id)
        if not folder.exists():
            return None
        for candidate in folder.iterdir():
            if candidate.name.startswith("source"):
                return candidate
        return None

    # --- lancement -------------------------------------------------------
    def _spawn(self, key: str, coroutine) -> None:
        existing = self._tasks.get(key)
        if existing and not existing.done():
            return
        task = asyncio.create_task(coroutine)
        self._tasks[key] = task
        task.add_done_callback(lambda t: self._tasks.pop(key, None))

    def start_document(self, doc_id: str) -> None:
        self._spawn(f"doc:{doc_id}", self._run_document(doc_id))

    def start_summary(self, doc_id: str) -> None:
        self._spawn(f"sum:{doc_id}", self._run_summary(doc_id))

    def requeue_unfinished(self) -> int:
        docs = self.db.unfinished_documents()
        for doc in docs:
            self.start_document(doc["id"])
        return len(docs)

    def is_running(self, doc_id: str) -> bool:
        task = self._tasks.get(f"doc:{doc_id}")
        return bool(task and not task.done())

    def delete_files(self, doc_id: str) -> None:
        shutil.rmtree(self.doc_dir(doc_id), ignore_errors=True)

    # --- pipeline document ----------------------------------------------
    async def _extract(self, doc: dict) -> Extracted:
        source_type = doc["source_type"]
        if source_type == "url":
            return await extract_from_url(doc["source_name"])
        path = self.source_path(doc["id"])
        if path is None:
            raise ExtractionError("Fichier source introuvable.")
        if source_type == "texte":
            return extract_from_text(path.read_text(encoding="utf-8"), doc.get("title"))
        return await extract_from_file(path, doc["source_name"] or path.name, self.llm)

    async def _run_document(self, doc_id: str) -> None:
        async with self._documents_semaphore:
            doc = self.db.get_document(doc_id)
            if doc is None:
                return
            try:
                text_path = self.text_path(doc_id)
                if text_path.exists() and text_path.stat().st_size > 0:
                    text = text_path.read_text(encoding="utf-8")
                else:
                    self.db.update_document(doc_id, status="extraction", step="Extraction du texte", progress=3, error=None)
                    extracted = await self._extract(doc)
                    text = extracted.text
                    if not text.strip():
                        raise ExtractionError("Aucun texte lisible n'a ete trouve dans ce document.")
                    text_path.parent.mkdir(parents=True, exist_ok=True)
                    text_path.write_text(text, encoding="utf-8")
                    fields = {"chars": len(text)}
                    if not doc.get("title") or doc["title"] == "Document":
                        fields["title"] = extracted.title
                    self.db.update_document(doc_id, **fields)

                self.db.update_document(doc_id, status="synthese", step="Synthese vocale", progress=10, chars=len(text))

                def on_progress(done: int, total: int) -> None:
                    pct = 10 + int(88 * done / max(total, 1))
                    self.db.update_document(doc_id, progress=pct, step=f"Synthese vocale ({done}/{total})")

                duration = await self._synthesize(text, doc.get("voice"), self.audio_path(doc_id), on_progress)
                self.db.update_document(doc_id, status="pret", step=None, progress=100, duration=duration, error=None)
                log.info("Document %s pret (%.0f s)", doc_id, duration)
            except USER_ERRORS as exc:
                log.warning("Document %s en erreur : %s", doc_id, exc)
                self.db.update_document(doc_id, status="erreur", step=None, error=str(exc))
            except Exception as exc:  # noqa: BLE001
                log.exception("Document %s : erreur inattendue", doc_id)
                self.db.update_document(doc_id, status="erreur", step=None, error=f"Erreur inattendue : {exc}")

    async def _synthesize(
        self, text: str, voice: str | None, output: Path, on_progress: Callable[[int, int], None] | None = None
    ) -> float:
        provider, voice_id = self.tts.resolve_voice(voice)
        chunks = chunk_text(text, min(provider.max_chars, self.settings.chunk_chars))
        if not chunks:
            raise TTSError("Rien a lire.")
        parts_dir = output.parent / f"{output.stem}_parts"
        shutil.rmtree(parts_dir, ignore_errors=True)
        parts_dir.mkdir(parents=True, exist_ok=True)
        semaphore = asyncio.Semaphore(self.settings.tts_concurrency)
        done = 0
        total = len(chunks)

        async def work(index: int, chunk: str) -> Path:
            nonlocal done
            async with semaphore:
                data = await self._synthesize_with_retry(provider, chunk, voice_id)
            part = parts_dir / f"{index:05d}.mp3"
            part.write_bytes(data)
            done += 1
            if on_progress:
                on_progress(done, total)
            return part

        try:
            parts = await asyncio.gather(*(work(i, c) for i, c in enumerate(chunks)))
            await concat_mp3(list(parts), output)
            return await duration_seconds(output)
        finally:
            shutil.rmtree(parts_dir, ignore_errors=True)

    @staticmethod
    async def _synthesize_with_retry(provider, chunk: str, voice_id: str, attempts: int = 3) -> bytes:
        delay = 2.0
        for attempt in range(1, attempts + 1):
            try:
                return await provider.synthesize(chunk, voice_id)
            except (TTSError, httpx.HTTPError) as exc:
                if attempt == attempts:
                    if isinstance(exc, TTSError):
                        raise
                    raise TTSError(f"{provider.label} injoignable : {exc}") from exc
                log.warning("Synthese (%s) tentative %d echouee : %s", provider.name, attempt, exc)
                await asyncio.sleep(delay)
                delay *= 2
        raise TTSError("Synthese impossible.")  # pragma: no cover

    # --- resume ----------------------------------------------------------
    async def _run_summary(self, doc_id: str) -> None:
        doc = self.db.get_document(doc_id)
        if doc is None:
            return
        try:
            if self.llm is None or not self.llm.available:
                raise LLMError("Le resume demande une cle Anthropic (ANTHROPIC_API_KEY).")
            text_path = self.text_path(doc_id)
            if not text_path.exists():
                raise LLMError("Le texte du document n'est pas encore extrait.")
            self.db.update_document(doc_id, summary_status="generation", summary_error=None)
            summary = await self.llm.summarize(text_path.read_text(encoding="utf-8"), doc["title"])
            if not summary.strip():
                raise LLMError("Le resume est vide.")
            self.summary_text_path(doc_id).write_text(summary, encoding="utf-8")
            self.db.update_document(doc_id, summary_status="synthese")
            duration = await self._synthesize(summary, doc.get("voice"), self.summary_audio_path(doc_id))
            self.db.update_document(doc_id, summary_status="pret", summary_duration=duration, summary_position=0)
        except USER_ERRORS as exc:
            self.db.update_document(doc_id, summary_status="erreur", summary_error=str(exc))
        except Exception as exc:  # noqa: BLE001
            log.exception("Resume %s : erreur inattendue", doc_id)
            self.db.update_document(doc_id, summary_status="erreur", summary_error=f"Erreur inattendue : {exc}")

    # --- apercu de voix --------------------------------------------------
    async def voice_preview(self, voice: str) -> Path:
        provider, voice_id = self.tts.resolve_voice(voice)
        safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in f"{provider.name}_{voice_id}")
        path = self.settings.previews_dir / f"{safe}.mp3"
        if path.exists():
            return path
        sample = (
            "Bonjour, je suis la voix qui lira vos documents. Voici un exemple de lecture : "
            "claire, posee et agreable a ecouter, meme pour un long rapport."
        )
        data = await self._synthesize_with_retry(provider, sample, voice_id, attempts=2)
        path.write_bytes(data)
        return path
