"""Preparation du texte extrait pour la lecture a voix haute (mot a mot, sans reecriture)."""

from __future__ import annotations

import re

_PAGE_NUMBER = re.compile(r"^\s*(page\s+)?\d{1,4}(\s*/\s*\d{1,4})?\s*$", re.IGNORECASE)
_SENTENCE_END = re.compile(r"[.!?…:;»\"”)\]]\s*$")
_BULLET = re.compile(r"^\s*([-–•*·]|\d+[.)]|[a-z][.)])\s+")
_HYPHEN_BREAK = re.compile(r"(\w)-\n(?=[a-zà-ÿ])")


def normalize_text(raw: str) -> str:
    """Nettoie les retours a la ligne d'un texte extrait (PDF, OCR) sans en changer les mots.

    - coupe les mots coupes en fin de ligne (ex : "docu-\\nment" -> "document") ;
    - supprime les lignes qui ne contiennent qu'un numero de page ;
    - regroupe les lignes d'un meme paragraphe ;
    - conserve une ligne vide entre les paragraphes.
    """
    text = raw.replace("\r\n", "\n").replace("\r", "\n").replace("\f", "\n\n")
    text = text.replace(" ", " ").replace(" ", "\n")
    text = _HYPHEN_BREAK.sub(r"\1", text)

    paragraphs: list[str] = []
    current: list[str] = []

    def flush() -> None:
        if current:
            paragraphs.append(" ".join(current))
            current.clear()

    for line in text.split("\n"):
        stripped = re.sub(r"[ \t]+", " ", line).strip()
        if not stripped or _PAGE_NUMBER.match(stripped):
            flush()
            continue
        if current:
            previous = current[-1]
            starts_new = _BULLET.match(stripped) is not None or (
                _SENTENCE_END.search(previous) and stripped[:1].isupper() and len(previous) < 60
            )
            if starts_new:
                flush()
        current.append(stripped)
    flush()

    return "\n\n".join(paragraphs).strip()


def make_title(candidate: str | None, fallback: str = "Document") -> str:
    """Titre court et propre a partir d'un nom de fichier, d'un titre de page ou d'un debut de texte."""
    if not candidate:
        return fallback
    title = candidate.strip()
    title = re.sub(r"\.(pdf|docx?|txt|md|html?|png|jpe?g|heic|webp|gif|epub)$", "", title, flags=re.I)
    title = re.sub(r"[_]+", " ", title)
    title = re.sub(r"\s+", " ", title).strip(" -–—:\n\t")
    if len(title) > 80:
        title = title[:77].rstrip() + "…"
    return title or fallback


def word_count(text: str) -> int:
    return len(re.findall(r"\S+", text))
