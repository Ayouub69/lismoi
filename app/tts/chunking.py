"""Decoupage du texte en morceaux adaptes aux limites des API de synthese vocale."""

from __future__ import annotations

import re

_SENTENCE_SPLIT = re.compile(r"(?<=[.!?…])\s+(?=[^\s])")


def _split_long(piece: str, limit: int) -> list[str]:
    """Coupe un morceau trop long sur des espaces (dernier recours)."""
    out: list[str] = []
    while len(piece) > limit:
        cut = piece.rfind(" ", 0, limit)
        if cut <= 0:
            cut = limit
        out.append(piece[:cut].strip())
        piece = piece[cut:].strip()
    if piece:
        out.append(piece)
    return out


def chunk_text(text: str, limit: int = 2500) -> list[str]:
    """Retourne des morceaux <= limit caracteres, en coupant d'abord entre paragraphes,
    puis entre phrases, puis sur des espaces. Les paragraphes d'un meme morceau sont
    separes par une ligne vide pour conserver les pauses."""
    chunks: list[str] = []
    current = ""

    def push(piece: str) -> None:
        nonlocal current
        if not piece:
            return
        candidate = f"{current}\n\n{piece}" if current else piece
        if len(candidate) <= limit:
            current = candidate
            return
        if current:
            chunks.append(current)
            current = ""
        if len(piece) <= limit:
            current = piece
            return
        sentences = _SENTENCE_SPLIT.split(piece)
        buffer = ""
        for sentence in sentences:
            for part in _split_long(sentence, limit):
                candidate = f"{buffer} {part}".strip() if buffer else part
                if len(candidate) <= limit:
                    buffer = candidate
                else:
                    if buffer:
                        chunks.append(buffer)
                    buffer = part
        current = buffer

    for paragraph in re.split(r"\n\s*\n", text.strip()):
        push(paragraph.strip())
    if current:
        chunks.append(current)
    return [c for c in chunks if c.strip()]
