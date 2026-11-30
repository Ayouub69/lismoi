"""Acces SQLite minimal (un seul utilisateur, un seul processus)."""

from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    source_type TEXT NOT NULL,
    source_name TEXT,
    status TEXT NOT NULL,
    step TEXT,
    progress INTEGER NOT NULL DEFAULT 0,
    error TEXT,
    chars INTEGER NOT NULL DEFAULT 0,
    duration REAL NOT NULL DEFAULT 0,
    voice TEXT,
    position REAL NOT NULL DEFAULT 0,
    summary_status TEXT,
    summary_error TEXT,
    summary_duration REAL NOT NULL DEFAULT 0,
    summary_position REAL NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Database:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.executescript(SCHEMA)

    @contextmanager
    def cursor(self) -> Iterator[sqlite3.Cursor]:
        with self._lock:
            cur = self._conn.cursor()
            try:
                yield cur
                self._conn.commit()
            finally:
                cur.close()

    # --- documents -------------------------------------------------------
    def insert_document(self, doc: dict[str, Any]) -> None:
        doc = dict(doc)
        doc.setdefault("created_at", now_iso())
        doc.setdefault("updated_at", doc["created_at"])
        cols = ", ".join(doc.keys())
        marks = ", ".join("?" for _ in doc)
        with self.cursor() as cur:
            cur.execute(f"INSERT INTO documents ({cols}) VALUES ({marks})", list(doc.values()))

    def update_document(self, doc_id: str, **fields: Any) -> None:
        if not fields:
            return
        fields["updated_at"] = now_iso()
        assignments = ", ".join(f"{k} = ?" for k in fields)
        with self.cursor() as cur:
            cur.execute(
                f"UPDATE documents SET {assignments} WHERE id = ?",
                [*fields.values(), doc_id],
            )

    def get_document(self, doc_id: str) -> dict[str, Any] | None:
        with self.cursor() as cur:
            row = cur.execute("SELECT * FROM documents WHERE id = ?", (doc_id,)).fetchone()
        return dict(row) if row else None

    def list_documents(self) -> list[dict[str, Any]]:
        with self.cursor() as cur:
            rows = cur.execute("SELECT * FROM documents ORDER BY created_at DESC").fetchall()
        return [dict(r) for r in rows]

    def delete_document(self, doc_id: str) -> None:
        with self.cursor() as cur:
            cur.execute("DELETE FROM documents WHERE id = ?", (doc_id,))

    def unfinished_documents(self) -> list[dict[str, Any]]:
        with self.cursor() as cur:
            rows = cur.execute(
                "SELECT * FROM documents WHERE status IN ('attente', 'extraction', 'synthese')"
            ).fetchall()
        return [dict(r) for r in rows]

    # --- settings --------------------------------------------------------
    def get_setting(self, key: str, default: Any = None) -> Any:
        with self.cursor() as cur:
            row = cur.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return json.loads(row["value"]) if row else default

    def set_setting(self, key: str, value: Any) -> None:
        with self.cursor() as cur:
            cur.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, json.dumps(value)),
            )

    def close(self) -> None:
        self._conn.close()
