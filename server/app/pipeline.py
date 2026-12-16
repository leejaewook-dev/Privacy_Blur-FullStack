"""영상 처리 파이프라인.

  업로드 → 밝기 분석·저조도 보정 → 얼굴 탐지·추적 → 등록자 판별 → (민감 텍스트) → 합성

- 탐지·추적·임베딩 결과는 work/<job_id>/tracks.json에 저장해 두고,
  "확인 필요" 결정이나 직접 가리기가 바뀌면 합성 단계만 다시 돌린다.
- 가상 얼굴 모드: 가릴 사람마다 얼굴 풀(StyleGAN2로 미리 생성·라벨링)에서 성별·나이대가 맞는 얼굴을 골라 랜드마크 정렬로 대체한다
  (face_synth.py). 옆얼굴·작은 얼굴·풀 없음은 블러로 대체.
- 저조도: 선행 연구(Privacy_Blur)의 밝기 판단·전역 감마+CLAHE·적응형 샤픈을 그대로 사용(lowlight.py).
  보정 프레임은 탐지·인식·OCR 입력에만 쓰고, 결과 영상은 원본 프레임에 합성한다.
- 민감 텍스트: EasyOCR + 연구 정규식(+선택적으로 Claude 재판단)으로 찾아 블러(text_privacy.py).
"""
from __future__ import annotations

import json
import logging
import shutil
import subprocess
import time
import traceback
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import imageio_ffmpeg
import numpy as np

from . import db
from .config import (
    DELTA,
    MANUAL_MASK_MS,
    REID_INTERVAL,
    RESULT_DIR,
    ARC_MAX_SIM,
    SAME_PERSON_SIM,
    SWAP_VERIFY_K,
    SWAP_VERIFY_SAFE,
    SWAP_VERIFY_SAMPLES,
    SYNTH_MAX_SIM,
    TAU,
    TAU_ENH,
    UPLOAD_DIR,
    WORK_DIR,
)
from .face_models import get_models
from .storage import get_storage
from .face_synth import (InSwapper, arcface_embed, draw_ai_label, frontal_enough, get_pool, make_swapper,
                         pick_verified)
from .lowlight import build_det_input, video_brightness_probe
from . import text_privacy

log = logging.getLogger("pipeline")

STAGES = ["upload", "enhance", "detect", "identify", "text", "compose"]
# 진행률 구간(시작, 끝)
SPAN = {
    "upload": (0.0, 0.05),
    "enhance": (0.05, 0.08),
    "detect": (0.08, 0.55),
    "identify": (0.55, 0.57),
    "text": (0.57, 0.75),
    "compose": (0.75, 1.0),
}


def _progress(job_id: str, stage: str, frac: float) -> None:
    a, b = SPAN[stage]
    db.update_job(job_id, stage=stage, progress=round(a + (b - a) * min(max(frac, 0), 1), 4))


# ---------------- 저조도 ----------------
# 밝기 판단·보정 함수는 lowlight.py(선행 연구 코드 이식)에 있다.


# ---------------- 추적(IoU) ----------------

def _iou(a, b) -> float:
    ax2, ay2, bx2, by2 = a[0] + a[2], a[1] + a[3], b[0] + b[2], b[1] + b[3]
    iw = max(0.0, min(ax2, bx2) - max(a[0], b[0]))
    ih = max(0.0, min(ay2, by2) - max(a[1], b[1]))
    inter = iw * ih
    union = a[2] * a[3] + b[2] * b[3] - inter
    return inter / union if union > 0 else 0.0


@dataclass
class Track:
    tid: int
    box: list[float]
    last_frame: int
    first_frame: int
    frames: int = 0
    sims: list[tuple[float, bool]] = field(default_factory=list)  # (유사도, 보정프레임 여부)
    last_embed_frame: int = -10**9


class IouTracker:
    """간단한 IoU 매칭 추적기(ByteTrack 자리). 잠깐 놓쳐도 max_age 프레임까지 ID 유지."""

    def __init__(self, iou_thr: float = 0.3, max_age: int = 20) -> None:
        self.iou_thr, self.max_age = iou_thr, max_age
        self.tracks: dict[int, Track] = {}
        self._next = 1

    def update(self, boxes: list[list[float]], frame: int) -> list[tuple[int, int]]:
        """반환: [(box_index, track_id)]"""
        live = [t for t in self.tracks.values() if frame - t.last_frame <= self.max_age]
        pairs = sorted(
            ((_iou(t.box, b), t.tid, i) for t in live for i, b in enumerate(boxes)), reverse=True
        )
        used_t, used_b, out = set(), set(), []
        for iou, tid, i in pairs:
            if iou < self.iou_thr or tid in used_t or i in used_b:
                continue
            used_t.add(tid)
            used_b.add(i)
            out.append((i, tid))
        for i, b in enumerate(boxes):
            if i not in used_b:
                tid = self._next
                self._next += 1
                self.tracks[tid] = Track(tid, b, frame, frame)
                out.append((i, tid))
        for i, tid in out:
            t = self.tracks[tid]
            t.box, t.last_frame = boxes[i], frame
            t.frames += 1
        return out


# ---------------- 1차: 탐지·추적·판별 ----------------

def analyze(job_id: str) -> None:
    job = db.get_job(job_id)
    opts = job["options"]
    src = get_storage().local_upload_path(job["video_key"])
    work = WORK_DIR / job_id
    work.mkdir(parents=True, exist_ok=True)
    models = get_models()
    t0 = time.time()

    # 등록자 기준 벡터(사진별 multi-centroid)
    refs = []
    for vecs in db.person_embeddings(opts.get("keep_person_ids", [])).values():
        refs += [np.asarray(v, np.float32) for v in vecs]
    refs_m = np.stack(refs) if refs else None

    # 밝기 판단(연구 코드: 중앙 80% 휘도 중앙값 < 90 이고 75퍼센타일 < 120 이면 어두운 영상)
    _progress(job_id, "enhance", 0)
    probe = {"dark": False, "y_median": None}
    if opts.get("low_light_auto", True):
        probe = video_brightness_probe(src)
    low = bool(probe["dark"])
    enh_used = {"enh": 0, "sharpen": 0}
    _progress(job_id, "enhance", 1)

    cap = cv2.VideoCapture(str(src))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 1
    tracker = IouTracker()
    per_frame: list[list[list[float]]] = []  # 프레임별 [tid, x, y, w, h, lm*10]
    emb_sum: dict[int, np.ndarray] = {}      # 추적 ID별 임베딩 합(가상 얼굴 재식별 검사용)
    ga_votes: dict[int, list[tuple[float, int]]] = {}  # 추적 ID별 (남성 확률, 나이) 표본
    arc_sum: dict[int, np.ndarray] = {}      # 추적 ID별 ArcFace 합(가상 얼굴 외모 매칭용)
    idx = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        det_img, used = build_det_input(frame, low)
        enh_used["enh"] += int(used["enh"])
        enh_used["sharpen"] += int(used["sharpen"])
        faces = models.detect(det_img)
        used_enh = low
        if low and len(faces) == 0:  # 보정본에서 못 찾으면 원본으로 재시도(fallback)
            faces = models.detect(frame)
            det_img, used_enh = frame, False
        boxes = [f[:4].tolist() for f in faces]
        matches = tracker.update(boxes, idx)
        row = []
        for bi, tid in matches:
            t = tracker.tracks[tid]
            # [tid, x, y, w, h, 랜드마크 10개(눈·눈·코·입꼬리·입꼬리)]
            row.append([tid, *boxes[bi], *faces[bi][4:14].tolist()])
            need = idx - t.last_embed_frame >= REID_INTERVAL
            if need and faces[bi][2] >= 24:
                try:
                    e = models.embed(det_img, faces[bi])
                    t.last_embed_frame = idx
                    emb_sum.setdefault(tid, np.zeros_like(e))
                    emb_sum[tid] += e
                    ga = models.genderage(frame, faces[bi])  # 가상 얼굴 성별·나이 맞춤용
                    if ga is not None:
                        ga_votes.setdefault(tid, []).append(ga)
                    if opts.get("face_mode") == "synthetic":  # 가상 얼굴 외모 매칭용
                        a = arcface_embed(frame, faces[bi])
                        if a is not None:
                            arc_sum[tid] = arc_sum.get(tid, 0) + a
                    if refs_m is not None:
                        t.sims.append((float(np.max(refs_m @ e)), used_enh))
                except cv2.error:
                    pass
        per_frame.append(row)
        idx += 1
        if idx % 10 == 0:
            _progress(job_id, "detect", idx / total)
    cap.release()
    _progress(job_id, "detect", 1)

    # 등록자 판별: 표본별 (유사도 - 임계값) 평균으로 결정
    _progress(job_id, "identify", 0)
    decisions: dict[str, dict] = {}
    review_items = []
    for t in tracker.tracks.values():
        if t.sims:
            margins = [s - (TAU_ENH if enh else TAU) for s, enh in t.sims]
            margin = float(np.mean(margins))
            best = max(s for s, _ in t.sims)
        else:
            margin, best = -1.0, None  # 인식 못 한 얼굴은 보수적으로 가림
        if margin >= 0:
            verdict = "registered"
        elif margin < -DELTA or t.frames < 3:
            verdict = "other"
        else:
            verdict = "review"
            review_items.append({
                "id": f"face_{t.tid}",
                "kind": "face",
                "time_ms": int(t.first_frame / fps * 1000),
                "title": "등록자와 비슷한 얼굴",
                "detail": "등록자인지 확신하기 어려워 일단 가려 두었어요.",
                "similarity": round(best, 3) if best is not None else None,
                "decision": "mask",
                "resolved": False,
            })
        emb = emb_sum.get(t.tid)
        if emb is not None:
            emb = (emb / (np.linalg.norm(emb) + 1e-9)).round(5).tolist()
        decisions[str(t.tid)] = {
            "verdict": verdict,
            "first": t.first_frame,
            "last": t.last_frame,
            "frames": t.frames,
            "best_sim": best,
            "embedding": emb,
            # 표본 평균으로 성별(프레임별 오판을 다수결로 흡수), 나이는 중앙값
            "gender": (("M" if np.mean([g for g, _ in ga_votes[t.tid]]) >= 0.5 else "F")
                       if t.tid in ga_votes else None),
            "age": int(np.median([a for _, a in ga_votes[t.tid]])) if t.tid in ga_votes else None,
            "arcface": ((arc_sum[t.tid] / (np.linalg.norm(arc_sum[t.tid]) + 1e-9)).round(5).tolist()
                        if t.tid in arc_sum else None),
        }
    _progress(job_id, "identify", 1)

    (work / "tracks.json").write_text(json.dumps({
        "fps": fps,
        "frames": idx,
        "low_light": low,
        "y_median": probe.get("y_median"),
        "brightness": probe,
        "enhanced_frames": enh_used,
        "per_frame": per_frame,
        "tracks": decisions,
        "refs": [r.round(5).tolist() for r in refs],
        "analyze_sec": time.time() - t0,
    }))
    db.update_job(job_id, review_items=review_items)


# ---------------- 민감 텍스트 ----------------

def scan_texts(job_id: str) -> None:
    """OCR로 민감 텍스트를 찾아 work/<job_id>/texts.json에 저장하고, 애매한 글자는 확인 항목으로 올린다."""
    job = db.get_job(job_id)
    types = job["options"].get("text_types") or []
    if not types:
        _progress(job_id, "text", 1)
        return
    work = WORK_DIR / job_id
    info = json.loads((work / "tracks.json").read_text())
    t0 = time.time()
    _progress(job_id, "text", 0)
    items = text_privacy.scan_video(
        get_storage().local_upload_path(job["video_key"]), bool(info["low_light"]), types,
        progress=lambda f: _progress(job_id, "text", f))
    (work / "texts.json").write_text(json.dumps({
        "every": text_privacy.OCR_EVERY,
        "items": items,
        "scan_sec": round(time.time() - t0, 2),
    }, ensure_ascii=False), encoding="utf-8")
    faces = [r for r in job.get("review_items", []) if r.get("kind") != "text"]
    db.update_job(job_id, review_items=faces + text_privacy.review_items(items, info["fps"]))
    _progress(job_id, "text", 1)


# ---------------- 2차: 합성 ----------------

def _mosaic(img: np.ndarray, x1, y1, x2, y2) -> None:
    roi = img[y1:y2, x1:x2]
    if roi.size == 0:
        return
    h, w = roi.shape[:2]
    small = cv2.resize(roi, (max(1, w // 12), max(1, h // 12)), interpolation=cv2.INTER_LINEAR)
    img[y1:y2, x1:x2] = cv2.resize(small, (w, h), interpolation=cv2.INTER_NEAREST)


def _blur(img: np.ndarray, x1, y1, x2, y2) -> None:
    roi = img[y1:y2, x1:x2]
    if roi.size == 0:
        return
    k = max(31, (max(roi.shape[:2]) // 2) | 1)
    img[y1:y2, x1:x2] = cv2.GaussianBlur(roi, (k, k), 0)


def _lm5(r) -> np.ndarray:
    return np.asarray(r[5:15], np.float32).reshape(5, 2)


def _prepare_swappers(job_id: str, info: dict, masked: set[str], src) -> tuple[dict, dict]:
    """가릴 사람마다 얼굴 풀에서 성별·외모·나이가 맞고 원래 사람·등록자와 닮지 않은 얼굴을 고른다.
    알맞은 후보 몇 개로 그 사람의 표본 프레임을 실제로 바꿔 보고(교체 후 검증), 바뀐 얼굴이 원래 사람으로
    인식되지 않는 후보를 쓴다. 어떤 후보로도 인식되면 그 사람은 블러로 가린다.
    같은 영상 안에서는 서로 다른 얼굴을 쓰고, 작업·ID로 고정해 재합성해도 같은 얼굴이 나온다."""
    stats = {"people": 0, "blurred": 0}
    pool = get_pool()
    if not pool.available:
        return {}, stats
    refs = [np.asarray(r, np.float32) for r in info.get("refs", [])]
    tracks = info["tracks"]
    tids = sorted((t for t in masked if tracks[t]["frames"] >= 3), key=int)

    # 추적이 끊겨 ID가 바뀐 같은 사람은 하나로 묶는다(시간이 겹치지 않고 임베딩이 충분히 비슷하면).
    group = {t: t for t in tids}

    def root(t):
        while group[t] != t:
            t = group[t]
        return t

    seen: dict[str, set[int]] = {t: set() for t in tids}  # ID별 등장 프레임
    for fi, rows in enumerate(info["per_frame"]):
        for r in rows:
            k = str(int(r[0]))
            if k in seen:
                seen[k].add(fi)
    for i, a in enumerate(tids):
        for b in tids[i + 1:]:
            ta, tb = tracks[a], tracks[b]
            if ta.get("embedding") is None or tb.get("embedding") is None:
                continue
            overlap = bool(seen[a] & seen[b])  # 같은 프레임에 함께 나오면 다른 사람
            sim = float(np.dot(np.asarray(ta["embedding"]), np.asarray(tb["embedding"])))
            if not overlap and sim >= SAME_PERSON_SIM:
                group[root(b)] = root(a)

    # 교체 후 검증용 표본: 사람마다 크고 정면인 프레임 몇 장(재식별 검사 프레임과 겹치지 않게, 10프레임 이상 간격)
    member_of = {t: root(t) for t in tids}
    rows_by_g: dict[str, list] = {}
    for fi, rows in enumerate(info["per_frame"]):
        if fi % REID_INTERVAL == 0:
            continue
        for r in rows:
            t = str(int(r[0]))
            if (t in member_of and len(r) >= 15 and r[3] >= 28 and tracks[t].get("embedding") is not None
                    and frontal_enough(_lm5(r))):
                rows_by_g.setdefault(member_of[t], []).append((r[3], fi, r))
    samples: dict[str, list] = {}
    for g, lst in rows_by_g.items():
        chosen: list = []
        for _, fi, r in sorted(lst, key=lambda x: (-x[0], x[1])):
            if all(abs(fi - c[0]) >= 10 for c in chosen):
                chosen.append((fi, r))
            if len(chosen) >= SWAP_VERIFY_SAMPLES:
                break
        samples[g] = chosen
    need = {fi for ch in samples.values() for fi, _ in ch}
    frames: dict[int, np.ndarray] = {}
    if need:
        cap = cv2.VideoCapture(str(src))
        fi = 0
        while fi <= max(need):
            ok, fr = cap.read()
            if not ok:
                break
            if fi in need:
                frames[fi] = fr
            fi += 1
        cap.release()
    models = get_models()

    out: dict = {}
    by_group: dict = {}
    used: set[int] = set()
    for tid in tids:
        g = root(tid)
        if g not in by_group:
            members = [t for t in tids if root(t) == g]
            embs = [np.asarray(tracks[t]["embedding"], np.float32) for t in members
                    if tracks[t].get("embedding") is not None]
            votes = [t for t in members if tracks[t].get("gender")]
            gender = None
            if votes:  # 묶음 안에서 프레임 수가 많은 쪽 판정을 따른다
                gender = max(votes, key=lambda t: tracks[t]["frames"])
                gender = tracks[gender]["gender"]
            ages = [tracks[t]["age"] for t in members if tracks[t].get("age") is not None]
            arcs = [np.asarray(tracks[t]["arcface"], np.float32) for t in members if tracks[t].get("arcface")]
            target_arc = None
            if arcs:
                target_arc = np.mean(arcs, axis=0)
                target_arc /= np.linalg.norm(target_arc) + 1e-9
            cands = pool.candidates(f"{job_id}:{g}", gender, int(np.median(ages)) if ages else None,
                                    refs + embs, used, SYNTH_MAX_SIM, target_arc, ARC_MAX_SIM, k=SWAP_VERIFY_K)
            built: dict[int, object] = {}

            def score(it, g=g, built=built):
                """이 후보로 표본 프레임을 바꿨을 때 원래 사람과 가장 닮은 정도(SFace)."""
                sw = built.get(it["seed"])
                if sw is None:
                    sw = built[it["seed"]] = make_swapper(cv2.imread(str(it["img"])), it["face_row"])
                sims = []
                for fi, r in samples.get(g, []):
                    if fi not in frames:
                        continue
                    f2 = frames[fi].copy()
                    try:
                        if sw.apply(f2, _lm5(r)):
                            e = models.embed(f2, np.asarray([*r[1:15], 1.0], np.float32))
                            sims.append(float(np.dot(e, np.asarray(tracks[str(int(r[0]))]["embedding"], np.float32))))
                    except cv2.error:
                        pass
                return max(sims) if sims else None

            it, s = pick_verified(cands, score, SWAP_VERIFY_SAFE, TAU)
            stats["people"] += 1
            ls = pool.look_score(target_arc)
            look = {True: "동아시아", False: "기타", None: "-"}[pool.look_of(target_arc)] + (f" {ls:+.2f}" if ls is not None else "")
            if it is None:
                by_group[g] = None
                stats["blurred"] += 1
                log.info("job %s 사람 %s(ID %s, %s, %s세, %s) → 후보 %d개 %s → 블러", job_id, g, members, gender,
                         ages and int(np.median(ages)), look, len(cands),
                         f"모두 바꾼 뒤에도 원래 사람으로 인식(최소 {s:.2f})" if s is not None else "없음")
            else:
                used.add(it["seed"])
                by_group[g] = built.get(it["seed"]) or make_swapper(cv2.imread(str(it["img"])), it["face_row"])
                log.info("job %s 사람 %s(ID %s, %s, %s세, %s) → 풀 얼굴 %d(%s, 추정 %d세, %s), 교체 후 유사도 %s(후보 %d/%d)",
                         job_id, g, members, gender, ages and int(np.median(ages)), look, it["seed"], it["gender"],
                         it["age_est"], "동아시아" if it.get("look") == "east_asian" else "기타",
                         f"{s:.2f}" if s is not None else "-", cands.index(it) + 1, len(cands))
        if by_group[g] is not None:
            out[tid] = by_group[g]
    return out, stats


_FFMPEG: str | None = None


def _ffmpeg_exe() -> str | None:
    """ffmpeg 경로(처음 찾은 값을 계속 씀). 긴 작업 끝에서 찾다 실패하는 일이 없게 합성 시작 때 미리 찾는다."""
    global _FFMPEG
    if _FFMPEG is None:
        try:
            _FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
        except RuntimeError:
            _FFMPEG = shutil.which("ffmpeg")
    return _FFMPEG


def _merge(segs: list[list[int]]) -> list[list[int]]:
    out: list[list[int]] = []
    for s, e in sorted(segs):
        if out and s <= out[-1][1] + 500:
            out[-1][1] = max(out[-1][1], e)
        else:
            out.append([s, e])
    return out


def compose(job_id: str) -> None:
    job = db.get_job(job_id)
    opts = job["options"]
    src = get_storage().local_upload_path(job["video_key"])
    work = WORK_DIR / job_id
    info = json.loads((work / "tracks.json").read_text())
    fps = info["fps"]
    t0 = time.time()
    ffmpeg = _ffmpeg_exe()

    # 사용자 결정 반영(얼굴 face_<추적ID>, 글자 text_<번호>)
    keep_ids = {r["id"] for r in job.get("review_items", []) if r.get("decision") == "keep"}
    keep_by_review = {i.split("_", 1)[1] for i in keep_ids if i.startswith("face_")}
    masked = {
        tid
        for tid, d in info["tracks"].items()
        if d["verdict"] == "other" or (d["verdict"] == "review" and tid not in keep_by_review)
    }
    manual = job.get("manual_masks", [])
    mode = opts.get("face_mode", "mosaic")
    apply = _mosaic if mode == "mosaic" else _blur
    swappers, swap_stats = (_prepare_swappers(job_id, info, masked, src) if mode == "synthetic"
                            else ({}, {"people": 0, "blurred": 0}))
    smooth: dict[str, np.ndarray] = {}   # 추적 ID별 랜드마크 EMA(떨림 줄이기)
    texts_path = work / "texts.json"
    text_info = json.loads(texts_path.read_text(encoding="utf-8")) if texts_path.exists() and opts.get("text_types") else None
    text_by_frame, text_counts, text_spans = ({}, {}, [])
    if text_info:
        text_by_frame, text_counts, text_spans = text_privacy.plan_covers(
            text_info["items"], keep_ids, info["frames"] or 1, text_info.get("every", text_privacy.OCR_EVERY))
    reid_checks = reid_hits = 0
    models = get_models()

    cap = cv2.VideoCapture(str(src))
    tmp = work / "render_tmp.mp4"
    writer = None
    total = info["frames"] or 1
    idx = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        H, W = frame.shape[:2]
        if writer is None:
            writer = cv2.VideoWriter(str(tmp), cv2.VideoWriter_fourcc(*"mp4v"), fps, (W, H))
        rows = info["per_frame"][idx] if idx < len(info["per_frame"]) else []
        for r in rows:
            tid, (x, y, w, h) = str(int(r[0])), r[1:5]
            if tid not in masked:
                continue
            sw = swappers.get(tid)
            if sw is not None and len(r) >= 15:
                lm = np.asarray(r[5:15], np.float32).reshape(5, 2)
                prev = smooth.get(tid)
                lm = lm if prev is None else 0.6 * lm + 0.4 * prev
                smooth[tid] = lm
                # inswapper는 표정·각도를 따라가므로 정면 검사 없이 적용(얼굴↔블러 깜빡임 방지)
                pose_ok = isinstance(sw, InSwapper) or frontal_enough(lm)
                if w >= 28 and pose_ok and sw.apply(frame, lm):
                    # 재식별 검사: 바뀐 얼굴이 원래 사람으로 인식되는지
                    emb = info["tracks"][tid].get("embedding")
                    if emb is not None and idx % 15 == 0:
                        try:
                            e = models.embed(frame, np.asarray([*r[1:15], 1.0], np.float32))
                            reid_checks += 1
                            reid_hits += int(float(np.dot(e, np.asarray(emb, np.float32))) >= TAU)
                        except cv2.error:
                            pass
                    continue
            px, py = w * 0.15, h * 0.2  # 머리카락·턱까지 넉넉히
            x1, y1 = int(max(0, x - px)), int(max(0, y - py))
            x2, y2 = int(min(W, x + w + px)), int(min(H, y + h + py))
            (_blur if sw is not None else apply)(frame, x1, y1, x2, y2)
        for cover in text_by_frame.get(idx, ()):  # 민감 텍스트(신분증 글자는 ●표시, 그 밖은 블러)
            text_privacy.cover_text(frame, cover)
        now_ms = idx / fps * 1000
        for m in manual:
            if m["time_ms"] <= now_ms <= m["time_ms"] + MANUAL_MASK_MS:
                half = m["size"] * W / 2
                cx, cy = m["x"] * W, m["y"] * H
                _mosaic(frame, int(max(0, cx - half)), int(max(0, cy - half)),
                        int(min(W, cx + half)), int(min(H, cy + half)))
        if swappers:
            draw_ai_label(frame)
        writer.write(frame)
        idx += 1
        if idx % 15 == 0:
            _progress(job_id, "compose", 0.9 * idx / total)
    cap.release()
    if writer is not None:
        writer.release()

    # H.264로 변환 + 원본 오디오 붙이기(안드로이드 재생 호환)
    out = RESULT_DIR / f"{job_id}.mp4"
    cmd = [
        ffmpeg or "ffmpeg", "-y", "-loglevel", "error",
        "-i", str(tmp), "-i", str(src),
        "-map", "0:v:0", "-map", "1:a:0?",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-shortest", "-movflags", "+faststart", str(out),
    ]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, stdin=subprocess.DEVNULL)
        err = r.stderr[-500:] if r.returncode != 0 else None
    except OSError as e:  # ffmpeg 실행 자체가 안 될 때도 결과는 남긴다
        err = repr(e)
    if err is not None:
        log.warning("ffmpeg 실패, mp4v 그대로 사용: %s", err)
        shutil.copy(tmp, out)
    tmp.unlink(missing_ok=True)

    # 리포트
    segs = [
        [int(d["first"] / fps * 1000), int(d["last"] / fps * 1000)]
        for tid, d in info["tracks"].items()
        if tid in masked and d["frames"] >= 3
    ]
    kept = sum(1 for tid, d in info["tracks"].items() if tid not in masked and d["frames"] >= 3)
    elapsed = info["analyze_sec"] + (text_info or {}).get("scan_sec", 0) + (time.time() - t0)
    report = {
        "masked_faces": sum(1 for tid in masked if info["tracks"][tid]["frames"] >= 3),
        "kept_registered": kept,
        "text_counts": text_counts,
        "segments": (
            [{"start_ms": s, "end_ms": e, "kind": "face"} for s, e in _merge(segs)]
            + [{"start_ms": s, "end_ms": e, "kind": "text"} for s, e in
               _merge([[int(a / fps * 1000), int(b / fps * 1000)] for a, b in text_spans])]
        ),
        "processing_sec": round(elapsed, 2),
        "fps": round(info["frames"] / elapsed, 2) if elapsed > 0 else 0,
        "low_light_applied": bool(info["low_light"]),
        "brightness": info.get("brightness"),
        "synthetic_faces": bool(swappers),
        # 가상 얼굴로 바꾼 뒤에도 원래 사람으로 인식된 비율(기획서 목표: 1% 미만)
        "reid_rate": round(reid_hits / reid_checks, 4) if reid_checks else None,
        "reid_checks": reid_checks,
        # 교체 후 검증: 가상 얼굴로 바꿀 사람 수와, 어떤 후보로도 원래 사람으로 인식돼 블러로 가린 사람 수
        "swap_people": swap_stats["people"],
        "swap_blurred": swap_stats["blurred"],
    }
    get_storage().save_result(out, out.name)
    db.update_job(job_id, report=report, result_key=out.name, result_version=int(time.time()),
                  stage="compose", progress=1.0, status="done")


# ---------------- 실행 진입점 ----------------

def run_job(job_id: str) -> None:
    try:
        db.update_job(job_id, status="processing", stage="upload", progress=0.05)
        analyze(job_id)
        scan_texts(job_id)
        compose(job_id)
    except Exception as e:  # noqa: BLE001
        log.error("job %s 실패\n%s", job_id, traceback.format_exc())
        db.update_job(job_id, status="failed", error_message=f"처리 중 오류: {e}")


def rerender(job_id: str) -> None:
    try:
        db.update_job(job_id, status="processing", stage="compose", progress=0.75)
        compose(job_id)
    except Exception as e:  # noqa: BLE001
        log.error("job %s 재합성 실패\n%s", job_id, traceback.format_exc())
        db.update_job(job_id, status="failed", error_message=f"재합성 중 오류: {e}")
