"""Assemblage des morceaux MP3 et mesure de duree (ffmpeg / ffprobe)."""

from __future__ import annotations

import asyncio
import json
import shutil
from pathlib import Path

from .base import TTSError


def _ffmpeg(name: str) -> str:
    path = shutil.which(name)
    if not path:
        raise TTSError(f"{name} est introuvable sur le serveur.")
    return path


async def _run(*args: str) -> None:
    process = await asyncio.create_subprocess_exec(
        *args, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE
    )
    _, stderr = await process.communicate()
    if process.returncode != 0:
        raise TTSError(f"Echec de {args[0]} : {stderr.decode(errors='replace')[-400:]}")


async def concat_mp3(parts: list[Path], output: Path) -> None:
    """Concatene des MP3 de meme format sans reencodage ; reencode si ffmpeg refuse."""
    if not parts:
        raise TTSError("Aucun morceau audio a assembler.")
    ffmpeg = _ffmpeg("ffmpeg")
    list_file = output.with_suffix(".txt")
    list_file.write_text("".join(f"file '{p.as_posix()}'\n" for p in parts), encoding="utf-8")
    try:
        try:
            await _run(ffmpeg, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0",
                       "-i", str(list_file), "-c", "copy", str(output))
        except TTSError:
            await _run(ffmpeg, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0",
                       "-i", str(list_file), "-c:a", "libmp3lame", "-q:a", "4", str(output))
    finally:
        list_file.unlink(missing_ok=True)


async def duration_seconds(path: Path) -> float:
    ffprobe = _ffmpeg("ffprobe")
    process = await asyncio.create_subprocess_exec(
        ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path),
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
    )
    stdout, _ = await process.communicate()
    try:
        return float(json.loads(stdout)["format"]["duration"])
    except (KeyError, ValueError, json.JSONDecodeError):
        return 0.0


async def silence_mp3(seconds: float, output: Path) -> None:
    """MP3 silencieux (fournisseur de test)."""
    ffmpeg = _ffmpeg("ffmpeg")
    await _run(ffmpeg, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "anullsrc=r=22050:cl=mono",
               "-t", f"{max(seconds, 0.2):.2f}", "-c:a", "libmp3lame", "-q:a", "9", str(output))
