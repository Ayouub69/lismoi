"""API HTTP et application web Lis-moi."""

from __future__ import annotations

import logging
import mimetypes
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import APIRouter, Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import auth
from .config import settings
from .db import Database
from .extract import SUPPORTED_EXTENSIONS
from .jobs import JobManager
from .llm import Claude
from .textprep import make_title
from .tts import TTSRegistry
from .tts.base import TTSError

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("lismoi")

STATIC_DIR = Path(__file__).parent / "static"

CONTENT_TYPE_EXTENSIONS = {
    "application/pdf": ".pdf",
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
    "image/heic": ".heic",
    "image/heif": ".heic",
    "text/plain": ".txt",
    "text/markdown": ".md",
    "text/html": ".html",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
    "application/epub+zip": ".epub",
}


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.ensure_dirs()
    app.state.db = Database(settings.db_path)
    app.state.llm = Claude(settings.anthropic_api_key, settings.claude_model)
    app.state.tts = TTSRegistry(settings)
    app.state.jobs = JobManager(app.state.db, settings, app.state.llm, app.state.tts)
    if not settings.app_password:
        log.warning("APP_PASSWORD n'est pas defini : l'application est accessible sans mot de passe.")
    requeued = app.state.jobs.requeue_unfinished()
    if requeued:
        log.info("%d document(s) relance(s) apres redemarrage", requeued)
    log.info("Voix par defaut : %s", app.state.tts.default_name)
    yield
    app.state.db.close()


app = FastAPI(title="Lis-moi", version="0.1.0", lifespan=lifespan, docs_url=None, redoc_url=None)
public = APIRouter()
protected = APIRouter(dependencies=[Depends(auth.require_auth)])


def _is_https(request: Request) -> bool:
    return request.headers.get("x-forwarded-proto", request.url.scheme) == "https"


def _doc_json(doc: dict) -> dict:
    data = dict(doc)
    ready = doc["status"] == "pret"
    data["audio_url"] = f"/media/{doc['id']}/audio.mp3" if ready else None
    data["text_url"] = f"/api/documents/{doc['id']}/text" if ready or doc["status"] == "synthese" else None
    data["summary_audio_url"] = f"/media/{doc['id']}/summary.mp3" if doc.get("summary_status") == "pret" else None
    return data


def _get_doc_or_404(request: Request, doc_id: str) -> dict:
    doc = request.app.state.db.get_document(doc_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="Document introuvable")
    return doc


# --- public -----------------------------------------------------------------
@public.get("/api/health")
async def health(request: Request) -> dict:
    return {"ok": True, "tts": request.app.state.tts.default_name, "ocr": request.app.state.llm.available}


@public.post("/api/login")
async def login(request: Request, payload: dict) -> Response:
    password = str(payload.get("password", ""))
    if not auth.check_password(password):
        raise HTTPException(status_code=401, detail="Mot de passe incorrect")
    response = JSONResponse({"ok": True})
    response.set_cookie(
        auth.COOKIE_NAME, auth.session_token(), max_age=auth.COOKIE_MAX_AGE,
        httponly=True, samesite="lax", secure=_is_https(request), path="/",
    )
    return response


@public.post("/api/logout")
async def logout() -> Response:
    response = JSONResponse({"ok": True})
    response.delete_cookie(auth.COOKIE_NAME, path="/")
    return response


@public.get("/api/me")
async def me(request: Request) -> dict:
    return {"authenticated": auth.is_authenticated(request), "password_required": bool(settings.app_password)}


# --- documents --------------------------------------------------------------
@protected.get("/api/documents")
async def list_documents(request: Request) -> list[dict]:
    return [_doc_json(d) for d in request.app.state.db.list_documents()]


@protected.post("/api/documents", status_code=201)
async def create_document(
    request: Request,
    file: UploadFile | None = File(None),
    text: str | None = Form(None),
    url: str | None = Form(None),
    title: str | None = Form(None),
    voice: str | None = Form(None),
) -> dict:
    jobs: JobManager = request.app.state.jobs
    db: Database = request.app.state.db
    provided = [x for x in (file, text and text.strip(), url and url.strip()) if x]
    if len(provided) != 1:
        raise HTTPException(status_code=400, detail="Envoyez un fichier, ou un texte, ou un lien (un seul).")

    doc_id = uuid.uuid4().hex[:12]
    folder = jobs.doc_dir(doc_id)
    folder.mkdir(parents=True, exist_ok=True)
    default_voice = db.get_setting("default_voice") or None
    record = {
        "id": doc_id, "status": "attente", "progress": 0, "voice": voice or default_voice,
        "title": make_title(title) if title else "Document",
    }

    if file is not None:
        original = file.filename or "document"
        ext = Path(original).suffix.lower()
        if ext not in SUPPORTED_EXTENSIONS:
            ext = CONTENT_TYPE_EXTENSIONS.get((file.content_type or "").split(";")[0].strip(), ext)
        if ext not in SUPPORTED_EXTENSIONS:
            raise HTTPException(status_code=415, detail=f"Format non pris en charge : {ext or file.content_type or 'inconnu'}")
        if not Path(original).suffix:
            original = f"{original}{ext}"
        limit = settings.max_upload_mb * 1024 * 1024
        written = 0
        target = folder / f"source{ext}"
        with target.open("wb") as handle:
            while chunk := await file.read(1024 * 1024):
                written += len(chunk)
                if written > limit:
                    handle.close()
                    jobs.delete_files(doc_id)
                    raise HTTPException(status_code=413, detail=f"Fichier trop volumineux (max {settings.max_upload_mb} Mo)")
                handle.write(chunk)
        record.update(source_type="fichier", source_name=original)
        if not title:
            record["title"] = make_title(Path(original).stem)
    elif url and url.strip():
        clean = url.strip()
        if not clean.lower().startswith(("http://", "https://")):
            raise HTTPException(status_code=400, detail="Le lien doit commencer par http:// ou https://")
        record.update(source_type="url", source_name=clean)
        if not title:
            record["title"] = make_title(clean)
    else:
        (folder / "source.txt").write_text(text or "", encoding="utf-8")
        record.update(source_type="texte", source_name="texte colle")
        if not title:
            record["title"] = make_title((text or "").strip().split("\n", 1)[0][:70], "Texte")

    db.insert_document(record)
    jobs.start_document(doc_id)
    doc = db.get_document(doc_id)
    payload = _doc_json(doc)
    payload["url"] = f"{settings.base_url}/#/doc/{doc_id}" if settings.base_url else f"/#/doc/{doc_id}"
    return payload


@protected.get("/api/documents/{doc_id}")
async def get_document(request: Request, doc_id: str) -> dict:
    return _doc_json(_get_doc_or_404(request, doc_id))


@protected.delete("/api/documents/{doc_id}")
async def delete_document(request: Request, doc_id: str) -> dict:
    _get_doc_or_404(request, doc_id)
    request.app.state.db.delete_document(doc_id)
    request.app.state.jobs.delete_files(doc_id)
    return {"ok": True}


@protected.post("/api/documents/{doc_id}/retry")
async def retry_document(request: Request, doc_id: str) -> dict:
    doc = _get_doc_or_404(request, doc_id)
    jobs: JobManager = request.app.state.jobs
    if jobs.is_running(doc_id):
        return _doc_json(doc)
    request.app.state.db.update_document(doc_id, status="attente", progress=0, error=None, step=None)
    jobs.start_document(doc_id)
    return _doc_json(request.app.state.db.get_document(doc_id))


@protected.post("/api/documents/{doc_id}/voice")
async def change_voice(request: Request, doc_id: str, payload: dict) -> dict:
    doc = _get_doc_or_404(request, doc_id)
    jobs: JobManager = request.app.state.jobs
    voice = str(payload.get("voice") or "")
    try:
        jobs.tts.resolve_voice(voice)
    except KeyError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if jobs.is_running(doc_id):
        raise HTTPException(status_code=409, detail="Le document est en cours de traitement.")
    jobs.audio_path(doc_id).unlink(missing_ok=True)
    jobs.summary_audio_path(doc_id).unlink(missing_ok=True)
    request.app.state.db.update_document(
        doc_id, voice=voice or None, status="attente", progress=0, error=None, step=None, position=0,
        summary_status=None, summary_error=None, summary_duration=0, summary_position=0,
    )
    jobs.start_document(doc_id)
    return _doc_json(request.app.state.db.get_document(doc_id))


@protected.post("/api/documents/{doc_id}/summary", status_code=202)
async def request_summary(request: Request, doc_id: str) -> dict:
    doc = _get_doc_or_404(request, doc_id)
    if doc["status"] != "pret":
        raise HTTPException(status_code=409, detail="Attendez que le document soit pret.")
    if doc.get("summary_status") in ("generation", "synthese"):
        return _doc_json(doc)
    request.app.state.db.update_document(doc_id, summary_status="generation", summary_error=None)
    request.app.state.jobs.start_summary(doc_id)
    return _doc_json(request.app.state.db.get_document(doc_id))


@protected.patch("/api/documents/{doc_id}/progress")
async def save_progress(request: Request, doc_id: str, payload: dict) -> dict:
    _get_doc_or_404(request, doc_id)
    try:
        position = max(0.0, float(payload.get("position", 0)))
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="Position invalide") from exc
    field = "summary_position" if payload.get("kind") == "summary" else "position"
    request.app.state.db.update_document(doc_id, **{field: position})
    return {"ok": True}


@protected.get("/api/documents/{doc_id}/text")
async def document_text(request: Request, doc_id: str) -> dict:
    _get_doc_or_404(request, doc_id)
    jobs: JobManager = request.app.state.jobs
    text_path = jobs.text_path(doc_id)
    summary_path = jobs.summary_text_path(doc_id)
    return {
        "text": text_path.read_text(encoding="utf-8") if text_path.exists() else "",
        "summary": summary_path.read_text(encoding="utf-8") if summary_path.exists() else "",
    }


@protected.get("/media/{doc_id}/{kind}")
async def media(request: Request, doc_id: str, kind: str) -> FileResponse:
    doc = _get_doc_or_404(request, doc_id)
    jobs: JobManager = request.app.state.jobs
    if kind == "audio.mp3":
        path = jobs.audio_path(doc_id)
    elif kind == "summary.mp3":
        path = jobs.summary_audio_path(doc_id)
    else:
        raise HTTPException(status_code=404, detail="Fichier inconnu")
    if not path.exists():
        raise HTTPException(status_code=404, detail="Audio pas encore disponible")
    safe_name = "".join(ch if ch.isalnum() or ch in " -_" else "_" for ch in doc["title"])[:60] or "lecture"
    return FileResponse(path, media_type="audio/mpeg", filename=f"{safe_name}.mp3", content_disposition_type="inline")


# --- voix et reglages ---------------------------------------------------------
@protected.get("/api/voices")
async def list_voices(request: Request) -> dict:
    registry: TTSRegistry = request.app.state.tts
    result = {"providers": registry.describe(), "voices": [], "errors": {}}
    for name, provider in registry.providers.items():
        try:
            result["voices"].extend(v.to_dict() for v in await provider.voices())
        except TTSError as exc:
            result["errors"][name] = str(exc)
        except Exception as exc:  # noqa: BLE001
            result["errors"][name] = f"{type(exc).__name__}: {exc}"
    return result


@protected.get("/api/voices/preview")
async def voice_preview(request: Request, voice: str) -> FileResponse:
    jobs: JobManager = request.app.state.jobs
    try:
        path = await jobs.voice_preview(voice)
    except KeyError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except TTSError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return FileResponse(path, media_type="audio/mpeg")


@protected.get("/api/settings")
async def get_settings(request: Request) -> dict:
    db: Database = request.app.state.db
    registry: TTSRegistry = request.app.state.tts
    return {
        "default_voice": db.get_setting("default_voice") or f"{registry.default_name}:{registry.default.default_voice}",
        "providers": registry.describe(),
        "ocr_available": request.app.state.llm.available,
        "claude_model": settings.claude_model,
        "shortcut_token": auth.session_token(),
        "base_url": settings.base_url,
        "password_required": bool(settings.app_password),
    }


@protected.put("/api/settings")
async def put_settings(request: Request, payload: dict) -> dict:
    db: Database = request.app.state.db
    if "default_voice" in payload:
        voice = str(payload["default_voice"] or "")
        try:
            request.app.state.tts.resolve_voice(voice)
        except KeyError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        db.set_setting("default_voice", voice)
    return await get_settings(request)


# --- application web ----------------------------------------------------------
@public.get("/")
async def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html", headers={"Cache-Control": "no-cache"})


@public.get("/sw.js")
async def service_worker() -> FileResponse:
    return FileResponse(STATIC_DIR / "sw.js", media_type="application/javascript",
                        headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"})


@public.get("/manifest.webmanifest")
async def manifest() -> FileResponse:
    return FileResponse(STATIC_DIR / "manifest.webmanifest", media_type="application/manifest+json")


app.include_router(public)
app.include_router(protected)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

mimetypes.add_type("application/manifest+json", ".webmanifest")
