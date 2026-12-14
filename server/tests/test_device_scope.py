"""기기별 분리 검증(로그인 없이 X-Device-Id로 등록자·작업을 나눈다).

    cd server
    .venv\\Scripts\\python -m pytest tests -q
"""
import os
import sys
import tempfile
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("PB_DATA_DIR", tempfile.mkdtemp(prefix="pb_dev_"))

A = "deviceAAAA1111"
B = "deviceBBBB2222"


@pytest.fixture(scope="module")
def env():
    # 다른 테스트 모듈과 같은 데이터 폴더를 쓰도록 실행 시점에 불러온다.
    from fastapi.testclient import TestClient

    from app import db, main

    db.init()
    client = TestClient(main.app)
    pa = db.insert_person(str(uuid.uuid4()), "A의 등록자", [[0.1, 0.2]], A)["id"]
    pb = db.insert_person(str(uuid.uuid4()), "B의 등록자", [[0.3, 0.4]], B)["id"]
    ja = uuid.uuid4().hex
    db.save_job({
        "id": ja, "owner": A, "file_name": "a.mp4", "created_at": db.now_iso(), "duration_ms": 1000,
        "options": {}, "status": "done", "stage": "compose", "progress": 1.0, "skipped_stages": [],
        "video_key": "a.mp4", "review_items": [], "manual_masks": [],
    })
    return client, db, pa, pb, ja


def h(dev: str) -> dict:
    return {"X-Device-Id": dev}


def test_people_are_per_device(env):
    client, _, pa, pb, _ = env
    a = {p["id"] for p in client.get("/api/people", headers=h(A)).json()["items"]}
    b = {p["id"] for p in client.get("/api/people", headers=h(B)).json()["items"]}
    assert pa in a and pb not in a
    assert pb in b and pa not in b


def test_cannot_delete_other_device_person(env):
    client, db, _, pb, _ = env
    assert client.delete(f"/api/people/{pb}", headers=h(A)).status_code == 404
    assert pb in {p["id"] for p in db.list_people(B)}


def test_jobs_are_per_device(env):
    client, _, _, _, ja = env
    assert ja in {j["id"] for j in client.get("/api/jobs", headers=h(A)).json()["items"]}
    assert ja not in {j["id"] for j in client.get("/api/jobs", headers=h(B)).json()["items"]}
    assert client.get(f"/api/jobs/{ja}", headers=h(A)).status_code == 200
    assert "owner" not in client.get(f"/api/jobs/{ja}", headers=h(A)).json()
    assert client.get(f"/api/jobs/{ja}", headers=h(B)).status_code == 404
    assert client.delete(f"/api/jobs/{ja}", headers=h(B)).status_code == 404


def test_keep_ids_only_from_own_device(env):
    _, db, pa, pb, _ = env
    assert db.owned_person_ids([pa, pb], A) == [pa]
    assert db.owned_person_ids([pa, pb], B) == [pb]


def test_bad_device_id_rejected(env):
    client = env[0]
    assert client.get("/api/people", headers=h("x")).status_code == 400
    assert client.get("/api/people", headers=h("bad id with spaces!")).status_code == 400
