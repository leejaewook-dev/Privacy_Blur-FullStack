"""SQLite 저장소(기획서: 별도 DB 서버 없이 파일 하나). 작업은 JSON 문서로 저장한다."""
import json
import sqlite3
import threading
from datetime import datetime, timezone
from typing import Any

from .config import DB_PATH

_lock = threading.Lock()


def _conn() -> sqlite3.Connection:
    c = sqlite3.connect(DB_PATH, check_same_thread=False)
    c.row_factory = sqlite3.Row
    return c


def init() -> None:
    with _lock, _conn() as c:
        c.execute(
            "CREATE TABLE IF NOT EXISTS people ("
            " id TEXT PRIMARY KEY, name TEXT NOT NULL, created_at TEXT NOT NULL,"
            " embeddings TEXT NOT NULL)"
        )
        c.execute(
            "CREATE TABLE IF NOT EXISTS jobs ("
            " id TEXT PRIMARY KEY, created_at TEXT NOT NULL, doc TEXT NOT NULL)"
        )


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# ---------------- people ----------------

def insert_person(pid: str, name: str, embeddings: list[list[float]]) -> dict:
    created = now_iso()
    with _lock, _conn() as c:
        c.execute(
            "INSERT INTO people VALUES (?,?,?,?)",
            (pid, name, created, json.dumps(embeddings)),
        )
    return {"id": pid, "name": name, "created_at": created, "photo_count": len(embeddings)}


def list_people() -> list[dict]:
    with _lock, _conn() as c:
        rows = c.execute("SELECT * FROM people ORDER BY created_at").fetchall()
    return [
        {
            "id": r["id"],
            "name": r["name"],
            "created_at": r["created_at"],
            "photo_count": len(json.loads(r["embeddings"])),
        }
        for r in rows
    ]


def person_embeddings(ids: list[str]) -> dict[str, list[list[float]]]:
    if not ids:
        return {}
    q = ",".join("?" * len(ids))
    with _lock, _conn() as c:
        rows = c.execute(f"SELECT id, embeddings FROM people WHERE id IN ({q})", ids).fetchall()
    return {r["id"]: json.loads(r["embeddings"]) for r in rows}


def delete_person(pid: str) -> bool:
    with _lock, _conn() as c:
        return c.execute("DELETE FROM people WHERE id=?", (pid,)).rowcount > 0


# ---------------- jobs ----------------

def save_job(doc: dict[str, Any]) -> None:
    with _lock, _conn() as c:
        c.execute(
            "INSERT OR REPLACE INTO jobs VALUES (?,?,?)",
            (doc["id"], doc["created_at"], json.dumps(doc, ensure_ascii=False)),
        )


def get_job(jid: str) -> dict | None:
    with _lock, _conn() as c:
        r = c.execute("SELECT doc FROM jobs WHERE id=?", (jid,)).fetchone()
    return json.loads(r["doc"]) if r else None


def list_jobs() -> list[dict]:
    with _lock, _conn() as c:
        rows = c.execute("SELECT doc FROM jobs ORDER BY created_at DESC").fetchall()
    return [json.loads(r["doc"]) for r in rows]


def update_job(jid: str, **fields: Any) -> dict | None:
    with _lock, _conn() as c:
        r = c.execute("SELECT doc FROM jobs WHERE id=?", (jid,)).fetchone()
        if not r:
            return None
        doc = json.loads(r["doc"])
        doc.update(fields)
        c.execute("UPDATE jobs SET doc=? WHERE id=?", (json.dumps(doc, ensure_ascii=False), jid))
    return doc


def delete_job(jid: str) -> bool:
    with _lock, _conn() as c:
        return c.execute("DELETE FROM jobs WHERE id=?", (jid,)).rowcount > 0
