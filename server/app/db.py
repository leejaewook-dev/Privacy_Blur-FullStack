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
        # 기기별 분리(로그인 없음): 등록자에 기기 고유번호. 예전 DB에는 칸을 추가한다.
        cols = {r["name"] for r in c.execute("PRAGMA table_info(people)")}
        if "owner" not in cols:
            c.execute("ALTER TABLE people ADD COLUMN owner TEXT NOT NULL DEFAULT ''")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# ---------------- people ----------------

def insert_person(pid: str, name: str, embeddings: list[list[float]], owner: str) -> dict:
    created = now_iso()
    with _lock, _conn() as c:
        c.execute(
            "INSERT INTO people (id, name, created_at, embeddings, owner) VALUES (?,?,?,?,?)",
            (pid, name, created, json.dumps(embeddings), owner),
        )
    return {"id": pid, "name": name, "created_at": created, "photo_count": len(embeddings)}


def list_people(owner: str) -> list[dict]:
    with _lock, _conn() as c:
        rows = c.execute("SELECT * FROM people WHERE owner=? ORDER BY created_at", (owner,)).fetchall()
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


def owned_person_ids(ids: list[str], owner: str) -> list[str]:
    """ids 중 이 기기가 등록한 것만(다른 기기의 등록자를 '등록자'로 쓰지 못하게)."""
    if not ids:
        return []
    q = ",".join("?" * len(ids))
    with _lock, _conn() as c:
        rows = c.execute(f"SELECT id FROM people WHERE owner=? AND id IN ({q})", [owner, *ids]).fetchall()
    found = {r["id"] for r in rows}
    return [i for i in ids if i in found]


def delete_person(pid: str, owner: str) -> bool:
    with _lock, _conn() as c:
        return c.execute("DELETE FROM people WHERE id=? AND owner=?", (pid, owner)).rowcount > 0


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


def list_jobs(owner: str | None = None) -> list[dict]:
    """owner를 주면 그 기기의 작업만. None이면 전체(서버 내부용)."""
    with _lock, _conn() as c:
        rows = c.execute("SELECT doc FROM jobs ORDER BY created_at DESC").fetchall()
    docs = [json.loads(r["doc"]) for r in rows]
    return docs if owner is None else [d for d in docs if d.get("owner", "") == owner]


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
