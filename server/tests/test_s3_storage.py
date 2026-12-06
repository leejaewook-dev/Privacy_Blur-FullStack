"""S3 저장소 검증(실제 AWS 없이 moto로 S3를 흉내).

    cd server
    .venv\\Scripts\\python -m pytest tests -q

1) presigned PUT으로 올린 영상을 서버가 받아 처리용 사본을 만들 수 있는지
2) 결과를 S3에 올리고 presigned GET으로 내려받을 수 있는지
3) API 전체 흐름(presign → 앱처럼 PUT → 작업 생성 → 처리 → 결과 URL)이 S3 모드로 끝나는지
"""
import os
import sys
import tempfile
import time
from pathlib import Path

import cv2
import numpy as np
import pytest
import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# 테스트용 데이터 폴더·가짜 자격 증명(moto)
_tmp = tempfile.mkdtemp(prefix="pb_test_")
os.environ["PB_DATA_DIR"] = _tmp
os.environ.setdefault("AWS_ACCESS_KEY_ID", "testing")
os.environ.setdefault("AWS_SECRET_ACCESS_KEY", "testing")
os.environ["AWS_DEFAULT_REGION"] = "ap-northeast-2"

from moto import mock_aws  # noqa: E402

BUCKET = "pb-test-bucket"
REGION = "ap-northeast-2"


def _video(path: Path, frames: int = 20) -> None:
    w = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 10, (320, 240))
    for i in range(frames):
        img = np.full((240, 320, 3), 40 + i * 5, np.uint8)
        w.write(img)
    w.release()


@pytest.fixture()
def s3():
    with mock_aws():
        import boto3

        from app import storage

        client = boto3.client("s3", region_name=REGION)
        client.create_bucket(Bucket=BUCKET, CreateBucketConfiguration={"LocationConstraint": REGION})
        st = storage.S3Storage(BUCKET, REGION)
        storage.set_storage(st)
        yield st
        storage.set_storage(None)


def test_presigned_upload_and_result(s3, tmp_path):
    from app.config import RESULT_DIR

    src = tmp_path / "in.mp4"
    _video(src)
    url = s3.presign_upload("abc.mp4", "video/mp4", None)
    r = requests.put(url, data=src.read_bytes(), headers={"Content-Type": "video/mp4"})
    assert r.status_code == 200
    assert s3.exists_upload("abc.mp4")

    local = s3.local_upload_path("abc.mp4")
    assert local.exists() and local.read_bytes() == src.read_bytes()

    out = RESULT_DIR / "job1.mp4"
    out.write_bytes(b"result-bytes")
    s3.save_result(out, "job1.mp4")
    got = requests.get(s3.result_url("job1.mp4", 0, None))
    assert got.status_code == 200 and got.content == b"result-bytes"

    s3.delete("abc.mp4", "job1.mp4")
    assert not s3.exists_upload("abc.mp4")


def test_api_flow_s3(s3, tmp_path):
    from fastapi.testclient import TestClient

    from app.main import app

    src = tmp_path / "clip.mp4"
    _video(src, frames=30)
    with TestClient(app) as c:
        pr = c.post("/api/uploads/presign",
                    json={"file_name": "clip.mp4", "content_type": "video/mp4", "size": src.stat().st_size}).json()
        assert pr["storage"] == "s3" and "amazonaws.com" in pr["upload_url"]
        # 앱처럼 S3로 직접 PUT
        r = requests.put(pr["upload_url"], data=src.read_bytes(), headers={"Content-Type": "video/mp4"})
        assert r.status_code == 200

        job = c.post("/api/jobs", json={
            "video_key": pr["key"], "file_name": "clip.mp4", "duration_ms": 3000,
            "options": {"keep_person_ids": [], "face_mode": "mosaic", "text_types": [], "low_light_auto": True},
        }).json()
        for _ in range(120):
            job = c.get(f"/api/jobs/{job['id']}").json()
            if job["status"] != "processing":
                break
            time.sleep(0.5)
        assert job["status"] == "done", job.get("error_message")
        assert "amazonaws.com" in job["result_url"] and "amazonaws.com" in job["original_url"]
        res = requests.get(job["result_url"])
        assert res.status_code == 200 and len(res.content) > 1000  # 실제 mp4가 S3에 있음

        assert c.delete(f"/api/jobs/{job['id']}").status_code == 204
