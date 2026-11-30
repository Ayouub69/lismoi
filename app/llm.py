"""Appels a Claude : OCR (images, PDF scannes) et resume. Rien d'autre ne passe par le modele."""

from __future__ import annotations

import base64
import logging

import anthropic

from .textprep import word_count

log = logging.getLogger("lismoi.llm")

OCR_SYSTEM = (
    "Tu es un outil de transcription (OCR). Tu transcris mot pour mot tout le texte lisible "
    "du document fourni, dans l'ordre naturel de lecture, dans sa langue d'origine, sans traduire, "
    "sans resumer, sans corriger et sans commenter. Regles : conserve les paragraphes (une ligne vide "
    "entre deux paragraphes) ; n'utilise aucune mise en forme Markdown ni symbole decoratif ; ignore "
    "les elements d'interface (barre d'etat, boutons, icones, menus), les en-tetes et pieds de page "
    "repetes et les numeros de page ; pour un tableau, enonce chaque ligne en phrase simple avec les "
    "intitules de colonnes. Reponds uniquement avec le texte transcrit. Si le document ne contient "
    "aucun texte lisible, reponds exactement : [AUCUN TEXTE]"
)

SUMMARY_SYSTEM = (
    "Tu rediges des resumes fideles, en francais, destines a etre ecoutes et non lus. Ecris un texte "
    "fluide en paragraphes, sans liste, sans titre, sans Markdown, sans symbole, sans abreviation "
    "obscure, sans introduction du type 'Voici le resume'. Commence par une phrase qui dit de quoi "
    "il s'agit (nature du document, auteur ou expediteur si connu), puis donne les points essentiels "
    "dans l'ordre du document, en citant les chiffres, dates, montants, noms et echeances importants, "
    "puis termine par les conclusions, decisions ou actions attendues du lecteur, s'il y en a. "
    "Ne complete pas avec des informations absentes du document."
)

NO_TEXT_MARKER = "[AUCUN TEXTE]"
FALLBACK_BETA = "server-side-fallback-2026-07-01"


class LLMError(Exception):
    """Erreur lisible par l'utilisateur."""


class Claude:
    def __init__(self, api_key: str, model: str) -> None:
        self.model = model
        self._client = anthropic.AsyncAnthropic(api_key=api_key) if api_key else None

    @property
    def available(self) -> bool:
        return self._client is not None

    async def _complete(self, system: str, content: list[dict], *, max_tokens: int, effort: str) -> str:
        if self._client is None:
            raise LLMError("Cle Anthropic absente (ANTHROPIC_API_KEY).")
        try:
            async with self._client.beta.messages.stream(
                model=self.model,
                max_tokens=max_tokens,
                system=system,
                messages=[{"role": "user", "content": content}],
                output_config={"effort": effort},
                betas=[FALLBACK_BETA],
                fallbacks="default",
            ) as stream:
                message = await stream.get_final_message()
        except anthropic.AuthenticationError as exc:
            raise LLMError("Cle Anthropic invalide.") from exc
        except anthropic.RateLimitError as exc:
            raise LLMError("Limite de debit Anthropic atteinte, reessayez dans une minute.") from exc
        except anthropic.APIStatusError as exc:
            raise LLMError(f"Erreur Anthropic ({exc.status_code}) : {exc.message}") from exc
        except anthropic.APIConnectionError as exc:
            raise LLMError("Impossible de joindre l'API Anthropic.") from exc

        if message.stop_reason == "refusal":
            raise LLMError("Le modele a refuse de traiter ce document.")
        text = "".join(block.text for block in message.content if block.type == "text").strip()
        if message.stop_reason == "max_tokens":
            log.warning("Reponse tronquee (max_tokens=%d)", max_tokens)
        return text

    async def ocr_image(self, data: bytes, media_type: str) -> str:
        content = [
            {
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": media_type,
                    "data": base64.standard_b64encode(data).decode("ascii"),
                },
            },
            {"type": "text", "text": "Transcris le texte de cette image."},
        ]
        text = await self._complete(OCR_SYSTEM, content, max_tokens=16000, effort="medium")
        return "" if text == NO_TEXT_MARKER else text

    async def ocr_pdf(self, pdf_bytes: bytes) -> str:
        content = [
            {
                "type": "document",
                "source": {
                    "type": "base64",
                    "media_type": "application/pdf",
                    "data": base64.standard_b64encode(pdf_bytes).decode("ascii"),
                },
            },
            {"type": "text", "text": "Transcris le texte de ces pages, dans l'ordre."},
        ]
        text = await self._complete(OCR_SYSTEM, content, max_tokens=64000, effort="medium")
        return "" if text == NO_TEXT_MARKER else text

    async def summarize(self, text: str, title: str) -> str:
        words = word_count(text)
        target = max(120, min(700, int(words * 0.12)))
        prompt = (
            f"Document : « {title} » ({words} mots).\n"
            f"Redige le resume en environ {target} mots.\n\n"
            f"<document>\n{text}\n</document>"
        )
        return await self._complete(
            SUMMARY_SYSTEM, [{"type": "text", "text": prompt}], max_tokens=8000, effort="high"
        )
