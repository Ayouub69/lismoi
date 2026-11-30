"""Authentification mono-utilisateur : mot de passe -> cookie signe ou jeton Bearer."""

from __future__ import annotations

import hashlib
import hmac
import secrets

from fastapi import HTTPException, Request

from .config import settings

COOKIE_NAME = "lismoi_session"
COOKIE_MAX_AGE = 365 * 24 * 3600


def session_token() -> str:
    """Jeton stable derive du secret et du mot de passe (change si l'un des deux change)."""
    if not settings.secret_key or not settings.app_password:
        return ""
    msg = f"session-v1:{settings.app_password}".encode()
    return hmac.new(settings.secret_key.encode(), msg, hashlib.sha256).hexdigest()


def check_password(candidate: str) -> bool:
    return bool(settings.app_password) and secrets.compare_digest(candidate, settings.app_password)


def _token_from_request(request: Request) -> str | None:
    header = request.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        return header[7:].strip()
    return request.cookies.get(COOKIE_NAME)


def is_authenticated(request: Request) -> bool:
    expected = session_token()
    if not expected:
        # Aucun mot de passe configure : acces libre (usage local uniquement).
        return not settings.app_password
    token = _token_from_request(request)
    return bool(token) and secrets.compare_digest(token, expected)


def require_auth(request: Request) -> None:
    if not is_authenticated(request):
        raise HTTPException(status_code=401, detail="Connexion requise")
