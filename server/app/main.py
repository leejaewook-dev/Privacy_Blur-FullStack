"""PrivacyBlur API 서버 (앱 계약: app/API_CONTRACT.md)."""
import logging
import re
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from . import db, pipeline
from .config import MAX_UPLOAD_BYTES, RESULT_DIR, UPLOAD_DIR, WORK_DIR
from .face_models import get_models
from .storage import get_storage

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("api")

app = FastAPI(title="PrivacyBlur API", version="0.1.0")
# 무거운 영상 처리는 한 번에 하나씩(기획서: 서버 한 대, 큐 없이 백그라운드 작업)
worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="pipeline")


@app.on_event("startup")
def _startup() -> None:
    db.init()
    get_models()  # 모델 미리 로드(없으면 여기서 바로 에러)
    # 서버가 꺼지며 멈춘 작업은 실패로 정리
    for j in db.list_jobs():
        if j.get("status") == "processing":
            db.update_job(j["id"], status="failed", error_message="서버가 재시작되어 처리가 중단됐어요.")


_last_activity = time.time()


@app.middleware("http")
async def _track_activity(request: Request, call_next):
    """마지막 요청 시각 기록(EC2 자동 꺼짐 판단용, /api/activity 자신은 제외)."""
    global _last_activity
    if request.url.path != "/api/activity":
        _last_activity = time.time()
    return await call_next(request)


@app.get("/api/health")
def health() -> dict:
    return {"ok": True, "storage": get_storage().name}


@app.get("/api/activity")
def activity() -> dict:
    """deploy/idle_shutdown.sh가 5분마다 확인: 처리 중인 작업이 없고 오래 요청이 없으면 서버를 끈다."""
    processing = sum(1 for j in db.list_jobs() if j.get("status") == "processing")
    return {"idle_seconds": int(time.time() - _last_activity), "processing": processing}


# ---------------- 등록자 ----------------

def _decode(data: bytes) -> np.ndarray | None:
    arr = np.frombuffer(data, np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        return None
    h, w = img.shape[:2]
    s = min(1.0, 1280 / max(h, w))
    return cv2.resize(img, (int(w * s), int(h * s))) if s < 1 else img


# ---------------- 기기별 분리(로그인 없음) ----------------
_DEVICE_RE = re.compile(r"[A-Za-z0-9_-]{8,64}")


def device_id(x_device_id: str | None = Header(default=None)) -> str:
    """앱이 처음 실행할 때 만든 기기 고유번호(X-Device-Id). 등록자·작업은 이 번호별로만 보인다.
    헤더가 없는 예전 앱은 빈 문자열(공용) 취급."""
    if x_device_id is None:
        return ""
    if not _DEVICE_RE.fullmatch(x_device_id):
        raise HTTPException(400, "기기 번호 형식이 올바르지 않아요.")
    return x_device_id


def _own_job(jid: str, owner: str) -> dict:
    job = db.get_job(jid)
    if not job or job.get("owner", "") != owner:
        raise HTTPException(404, "작업을 찾을 수 없어요.")
    return job


@app.get("/api/people")
def list_people(owner: str = Depends(device_id)) -> dict:
    return {"items": db.list_people(owner)}


@app.post("/api/people")
async def register_person(name: str = Form(...), photos: list[UploadFile] = File(...),
                          owner: str = Depends(device_id)) -> dict:
    """사진에서 얼굴 임베딩만 뽑아 저장(사진 원본은 저장하지 않음)."""
    if not name.strip():
        raise HTTPException(400, "이름을 입력해 주세요.")
    models = get_models()
    embeddings, failed = [], 0
    for f in photos:
        img = _decode(await f.read())
        if img is None:
            failed += 1
            continue
        faces = models.detect(img)
        if len(faces) == 0:
            failed += 1
            continue
        biggest = max(faces, key=lambda r: r[2] * r[3])
        embeddings.append(models.embed(img, biggest).tolist())
    if not embeddings:
        raise HTTPException(400, "사진에서 얼굴을 찾지 못했어요. 얼굴이 잘 보이는 사진으로 다시 시도해 주세요.")
    person = db.insert_person(str(uuid.uuid4()), name.strip(), embeddings, owner)
    person["failed_photos"] = failed
    log.info("등록자 %s: 임베딩 %d개(실패 %d)", person["name"], len(embeddings), failed)
    return person


@app.delete("/api/people/{pid}", status_code=204)
def delete_person(pid: str, owner: str = Depends(device_id)) -> Response:
    if not db.delete_person(pid, owner):
        raise HTTPException(404, "등록자를 찾을 수 없어요.")
    return Response(status_code=204)


# ---------------- 업로드 (로컬 개발용 presigned 흉내) ----------------

class PresignReq(BaseModel):
    file_name: str
    content_type: str = "video/mp4"
    size: int = 0


@app.post("/api/uploads/presign")
def presign(req: PresignReq, request: Request) -> dict:
    if req.size > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "영상이 너무 커요.")
    ext = Path(req.file_name).suffix.lower() or ".mp4"
    if not re.fullmatch(r"\.[a-z0-9]{1,5}", ext):
        ext = ".mp4"
    key = f"{uuid.uuid4().hex}{ext}"
    # local: 이 서버로 PUT / s3: S3 presigned URL로 앱이 직접 PUT(PB_STORAGE)
    url = get_storage().presign_upload(key, req.content_type or "video/mp4", request)
    return {"key": key, "upload_url": url, "storage": get_storage().name}


@app.put("/api/uploads/local/{key}")
async def upload_local(key: str, request: Request) -> dict:
    if get_storage().name != "local":
        raise HTTPException(404, "S3 저장소를 쓰는 중이에요.")
    if not re.fullmatch(r"[0-9a-f]{32}\.[a-z0-9]{1,5}", key):
        raise HTTPException(400, "잘못된 키")
    dst = UPLOAD_DIR / key
    size = 0
    with dst.open("wb") as f:
        async for chunk in request.stream():
            size += len(chunk)
            if size > MAX_UPLOAD_BYTES:
                f.close()
                dst.unlink(missing_ok=True)
                raise HTTPException(413, "영상이 너무 커요.")
            f.write(chunk)
    return {"key": key, "size": size}


@app.get("/files/uploads/{key}")
def get_upload(key: str) -> FileResponse:
    p = UPLOAD_DIR / Path(key).name
    if not p.exists():
        raise HTTPException(404)
    return FileResponse(p, media_type="video/mp4")


@app.get("/files/results/{name}")
def get_result(name: str) -> FileResponse:
    p = RESULT_DIR / Path(name).name
    if not p.exists():
        raise HTTPException(404)
    return FileResponse(p, media_type="video/mp4")


# ---------------- 작업 ----------------

class JobOptions(BaseModel):
    keep_person_ids: list[str] = Field(default_factory=list)
    face_mode: str = "mosaic"
    text_types: list[str] = Field(default_factory=list)
    low_light_auto: bool = True


class CreateJobReq(BaseModel):
    video_key: str
    file_name: str = "video.mp4"
    duration_ms: int = 0
    options: JobOptions = Field(default_factory=JobOptions)


def _public(job: dict, request: Request) -> dict:
    st = get_storage()
    out = {k: v for k, v in job.items() if k not in ("video_key", "result_key", "owner")}
    out["original_url"] = st.upload_url(job["video_key"], request)
    if job.get("result_key"):
        # 재합성하면 버전(로컬) 또는 새 서명(S3)으로 앱이 새 영상을 받는다.
        out["result_url"] = st.result_url(job["result_key"], job.get("result_version", 0), request)
    return out


@app.get("/api/jobs")
def list_jobs(request: Request, owner: str = Depends(device_id)) -> dict:
    return {"items": [_public(j, request) for j in db.list_jobs(owner)]}


@app.post("/api/jobs")
def create_job(req: CreateJobReq, request: Request, owner: str = Depends(device_id)) -> dict:
    if not get_storage().exists_upload(Path(req.video_key).name):
        raise HTTPException(400, "업로드된 영상을 찾을 수 없어요.")
    skipped = [] if req.options.text_types else ["text"]  # 가릴 글자 유형이 없으면 OCR 단계 생략
    if not req.options.low_light_auto:
        skipped.append("enhance")
    options = req.options.model_dump()
    # 다른 기기의 등록자 id가 섞여 와도 이 기기 것만 등록자로 인정
    options["keep_person_ids"] = db.owned_person_ids(options.get("keep_person_ids", []), owner)
    job = {
        "id": uuid.uuid4().hex,
        "owner": owner,
        "file_name": req.file_name,
        "created_at": db.now_iso(),
        "duration_ms": req.duration_ms,
        "options": options,
        "status": "processing",
        "stage": "upload",
        "progress": 0.05,
        "skipped_stages": skipped,
        "video_key": Path(req.video_key).name,
        "review_items": [],
        "manual_masks": [],
    }
    db.save_job(job)
    worker.submit(pipeline.run_job, job["id"])
    return _public(job, request)


@app.get("/api/jobs/{jid}")
def get_job(jid: str, request: Request, owner: str = Depends(device_id)) -> dict:
    return _public(_own_job(jid, owner), request)


class Decision(BaseModel):
    item_id: str
    decision: str


class ReviewReq(BaseModel):
    decisions: list[Decision] = Field(default_factory=list)
    manual_masks: list[dict] = Field(default_factory=list)


@app.post("/api/jobs/{jid}/review")
def submit_review(jid: str, req: ReviewReq, request: Request, owner: str = Depends(device_id)) -> dict:
    job = _own_job(jid, owner)
    if job["status"] == "processing":
        raise HTTPException(409, "아직 처리 중이에요.")
    dec = {d.item_id: d.decision for d in req.decisions}
    items = [
        {**it, "decision": dec[it["id"]], "resolved": True} if it["id"] in dec else it
        for it in job.get("review_items", [])
    ]
    job = db.update_job(jid, review_items=items, manual_masks=req.manual_masks,
                        status="processing", stage="compose", progress=0.75)
    worker.submit(pipeline.rerender, jid)
    return _public(job, request)


@app.delete("/api/jobs/{jid}", status_code=204)
def delete_job(jid: str, owner: str = Depends(device_id)) -> Response:
    job = _own_job(jid, owner)
    db.delete_job(jid)
    get_storage().delete(job["video_key"], job.get("result_key"))
    work = WORK_DIR / jid
    if work.exists():
        for f in work.iterdir():
            f.unlink(missing_ok=True)
        work.rmdir()
    return Response(status_code=204)
