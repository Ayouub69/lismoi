import os
import time

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    from app import config

    config.settings = config.Settings()
    import app.main as main_module
    import importlib

    importlib.reload(main_module)
    with TestClient(main_module.app) as test_client:
        yield test_client


def login(client):
    response = client.post("/api/login", json={"password": "test-secret"})
    assert response.status_code == 200
    return response


def wait_ready(client, doc_id, timeout=30):
    deadline = time.time() + timeout
    while time.time() < deadline:
        doc = client.get(f"/api/documents/{doc_id}").json()
        if doc["status"] in ("pret", "erreur"):
            return doc
        time.sleep(0.2)
    raise AssertionError("document jamais pret")


def test_requires_password(client):
    assert client.get("/api/documents").status_code == 401
    assert client.post("/api/login", json={"password": "faux"}).status_code == 401
    login(client)
    assert client.get("/api/documents").status_code == 200


def test_bearer_token_for_shortcut(client):
    login(client)
    token = client.get("/api/settings").json()["shortcut_token"]
    assert token
    fresh = TestClient(client.app)
    assert fresh.get("/api/documents").status_code == 401
    assert fresh.get("/api/documents", headers={"Authorization": f"Bearer {token}"}).status_code == 200


def test_text_document_pipeline_with_mock_tts(client):
    login(client)
    text = "Bonjour. " + "Ceci est une phrase de test qui sera lue. " * 40
    response = client.post("/api/documents", data={"text": text, "title": "Essai"})
    assert response.status_code == 201, response.text
    doc_id = response.json()["id"]
    doc = wait_ready(client, doc_id)
    assert doc["status"] == "pret", doc.get("error")
    assert doc["duration"] > 1
    assert doc["audio_url"] == f"/media/{doc_id}/audio.mp3"

    media = client.get(doc["audio_url"])
    assert media.status_code == 200 and media.headers["content-type"] == "audio/mpeg"
    partial = client.get(doc["audio_url"], headers={"Range": "bytes=0-99"})
    assert partial.status_code == 206 and len(partial.content) == 100

    body = client.get(f"/api/documents/{doc_id}/text").json()
    assert body["text"].startswith("Bonjour.")

    assert client.patch(f"/api/documents/{doc_id}/progress", json={"position": 12.5}).status_code == 200
    assert client.get(f"/api/documents/{doc_id}").json()["position"] == 12.5

    assert client.delete(f"/api/documents/{doc_id}").status_code == 200
    assert client.get(f"/api/documents/{doc_id}").status_code == 404


def test_pdf_upload(client, tmp_path):
    import pymupdf

    pdf = tmp_path / "courrier.pdf"
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "Courrier important a lire.", fontsize=12)
    doc.save(str(pdf))
    login(client)
    with pdf.open("rb") as handle:
        response = client.post("/api/documents", files={"file": ("courrier.pdf", handle, "application/pdf")})
    assert response.status_code == 201
    ready = wait_ready(client, response.json()["id"])
    assert ready["status"] == "pret" and ready["title"] == "courrier"


def test_summary_needs_anthropic_key(client):
    login(client)
    response = client.post("/api/documents", data={"text": "Texte court. " * 20})
    doc_id = response.json()["id"]
    wait_ready(client, doc_id)
    assert client.post(f"/api/documents/{doc_id}/summary").status_code == 202
    deadline = time.time() + 10
    while time.time() < deadline:
        doc = client.get(f"/api/documents/{doc_id}").json()
        if doc["summary_status"] == "erreur":
            break
        time.sleep(0.2)
    assert doc["summary_status"] == "erreur" and "Anthropic" in doc["summary_error"]


def test_rejects_unknown_format_and_bad_input(client):
    login(client)
    response = client.post("/api/documents", files={"file": ("virus.exe", b"xx", "application/octet-stream")})
    assert response.status_code == 415
    assert client.post("/api/documents", data={}).status_code == 400


def test_voices_and_settings(client):
    login(client)
    voices = client.get("/api/voices").json()
    assert voices["providers"][0]["name"] == "mock"
    assert voices["voices"][0]["key"] == "mock:silence"
    preview = client.get("/api/voices/preview", params={"voice": "mock:silence"})
    assert preview.status_code == 200 and preview.headers["content-type"] == "audio/mpeg"
    assert client.put("/api/settings", json={"default_voice": "inconnu:x"}).status_code == 400
    assert client.put("/api/settings", json={"default_voice": "mock:silence"}).json()["default_voice"] == "mock:silence"


def test_static_shell(client):
    assert client.get("/").status_code == 200
    assert "Lis-moi" in client.get("/").text
    assert client.get("/sw.js").status_code == 200
    assert client.get("/manifest.webmanifest").status_code == 200
    assert client.get("/static/icons/icon-192.png").status_code == 200
