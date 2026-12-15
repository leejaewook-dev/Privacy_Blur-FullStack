"""연구용 평가셋(Privacy_Blur 실험 프레임 1,487장 + 수동 GT)으로 현재 파이프라인 정량 평가.

    python scripts/eval_research_set.py --data <privacy_blur_Expriments_final 폴더>

- 정답: labels_json/frame_N.json 의 사람별 bbox(기준 영상 좌표)와 label(1=가려야 함, 0=등록자·그대로)
- 등록: label 0 사람을 밝은 구간 프레임 5장에서 잘라 등록(나머지 1,482장으로 평가)
- 예측: 파이프라인(저조도 보정·YuNet·IoU 추적·SFace 판별)을 그대로 돌려, GT bbox 안에 중심이 있는
  얼굴이 '가림' 판정이면 1, 아니면 0(얼굴을 못 찾은 경우도 0 = 놓침)
- 밝기: 프레임 중앙 휘도 중앙값 < 90 이면 어두운 조건
결과는 표로 출력하고 data/eval_result.json 에 저장한다.
"""
import argparse
import json
import os
import sys
import tempfile
import time
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def frame_path(data: Path, i: int) -> Path:
    return data / "before_blur_frames" / f"frame_{i:03d}.jpg"


def metrics(y, p) -> dict:
    y, p = np.asarray(y), np.asarray(p)
    tp = int(((y == 1) & (p == 1)).sum()); tn = int(((y == 0) & (p == 0)).sum())
    fp = int(((y == 0) & (p == 1)).sum()); fn = int(((y == 1) & (p == 0)).sum())
    acc = (tp + tn) / max(len(y), 1)
    prec = tp / max(tp + fp, 1); rec = tp / max(tp + fn, 1)
    f1 = 2 * prec * rec / max(prec + rec, 1e-9)
    return {"n": int(len(y)), "accuracy": round(acc, 3), "precision": round(prec, 3),
            "recall": round(rec, 3), "f1": round(f1, 3), "tp": tp, "tn": tn, "fp": fp, "fn": fn}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--synthetic", action="store_true", help="가상 얼굴 합성까지 돌려 재식별률 측정(수 분 소요)")
    ap.add_argument("--enroll", default="", help="등록에 쓸 프레임 번호(기본: 등록자가 나오는 밝은 프레임 5장 자동 선택)")
    args = ap.parse_args()
    data = Path(args.data)

    tmp = tempfile.mkdtemp(prefix="pb_eval_")
    os.environ["PB_DATA_DIR"] = tmp
    from fastapi.testclient import TestClient

    from app import db, pipeline
    from app.config import UPLOAD_DIR, WORK_DIR
    from app.main import app

    n = len(list((data / "labels_json").glob("frame_*.json")))
    gts = [json.loads((data / "labels_json" / f"frame_{i:03d}.json").read_text()) for i in range(n)]
    h, w = cv2.imread(str(frame_path(data, 0))).shape[:2]
    sx, sy = w / 356.0, h / 360.0  # GT는 기준 영상(356x360) 좌표

    # 1) 평가 영상 만들기
    video = UPLOAD_DIR / "eval.mp4"
    vw = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"mp4v"), 30, (w, h))
    bright = []
    for i in range(n):
        img = cv2.imread(str(frame_path(data, i)))
        vw.write(img)
        roi = img[int(h * .1):int(h * .9), int(w * .1):int(w * .9)]
        bright.append(float(np.median(cv2.cvtColor(roi, cv2.COLOR_BGR2YCrCb)[:, :, 0])) >= 90)
    vw.release()

    if args.enroll:
        enroll = [int(x) for x in args.enroll.split(",")]
    else:
        cand = [i for i in range(n) if bright[i] and any(o.get("label") == 0 for o in gts[i]["objects"])]
        enroll = [cand[int(k)] for k in np.linspace(0, len(cand) - 1, 5)]
    print("등록 프레임:", enroll)
    with TestClient(app) as c:
        # 2) 등록: label 0 사람 영역을 잘라 사진으로
        files = []
        for i in enroll:
            obj = next(o for o in gts[i]["objects"] if o.get("label") == 0)
            x1, y1, x2, y2 = obj["bbox"]
            crop = cv2.imread(str(frame_path(data, i)))[int(y1 * sy):int(y2 * sy), int(x1 * sx):int(x2 * sx)]
            ok, buf = cv2.imencode(".jpg", crop)
            files.append(("photos", (f"enroll_{i}.jpg", buf.tobytes(), "image/jpeg")))
        person = c.post("/api/people", data={"name": "등록자"}, files=files).json()

        # 3) 파이프라인 실행(분석 단계까지: 판정만 필요)
        job = {"id": "eval", "file_name": "eval.mp4", "created_at": db.now_iso(), "duration_ms": 0,
               "options": {"keep_person_ids": [person["id"]], "face_mode": "mosaic", "text_types": [],
                           "low_light_auto": True},
               "status": "processing", "stage": "upload", "progress": 0, "skipped_stages": ["text"],
               "video_key": "eval.mp4", "review_items": [], "manual_masks": []}
        db.save_job(job)
        t0 = time.time()
        pipeline.analyze("eval")
        sec = time.time() - t0
        info = json.loads((WORK_DIR / "eval" / "tracks.json").read_text())  # 판별 지표는 이 분석 결과로
        synth = None
        if args.synthetic:
            # 앱은 가상 얼굴 모드로 분석해 사람마다 ArcFace(외모 매칭용)를 구한 뒤 합성한다 → 같은 경로로 다시 분석
            db.update_job("eval", options={**job["options"], "face_mode": "synthetic"})
            pipeline.analyze("eval")
            t1 = time.time()
            pipeline.compose("eval")
            rep = db.get_job("eval")["report"]
            synth = {"reid_rate": rep.get("reid_rate"), "reid_checks": rep.get("reid_checks"),
                     "swap_people": rep.get("swap_people"), "swap_blurred": rep.get("swap_blurred"),
                     "compose_sec": round(time.time() - t1, 1),
                     "compose_fps": round(n / (time.time() - t1), 2)}

    masked = {tid for tid, d in info["tracks"].items() if d["verdict"] in ("other", "review")}

    ys = {"all": ([], []), "bright": ([], []), "dark": ([], [])}
    for i in range(n):
        if i in enroll:
            continue
        rows = info["per_frame"][i] if i < len(info["per_frame"]) else []
        for o in gts[i]["objects"]:
            if o.get("label") not in (0, 1):
                continue
            x1, y1, x2, y2 = o["bbox"]
            pred = 0
            for r in rows:
                cx = (r[1] + r[3] / 2) / sx
                cy = (r[2] + r[4] / 2) / sy
                if x1 <= cx <= x2 and y1 <= cy <= y2:
                    pred = int(str(int(r[0])) in masked)
                    break
            for k in ("all", "bright" if bright[i] else "dark"):
                ys[k][0].append(o["label"]); ys[k][1].append(pred)

    res = {k: metrics(*v) for k, v in ys.items()}
    res["frames"] = n
    res["dark_frames"] = int(n - sum(bright))
    res["analyze_sec"] = round(sec, 1)
    res["analyze_fps"] = round(n / sec, 1)
    res["synthetic"] = synth
    out = ROOT / "data" / "eval_result.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(res, ensure_ascii=False, indent=2))
    print(f"{'조건':8}{'N':>6}{'Acc':>8}{'Prec':>8}{'Rec':>8}{'F1':>8}")
    for k in ("bright", "dark", "all"):
        m = res[k]
        print(f"{k:8}{m['n']:>6}{m['accuracy']:>8}{m['precision']:>8}{m['recall']:>8}{m['f1']:>8}")
    print(f"분석 {res['analyze_sec']}초 ({res['analyze_fps']} FPS), 어두운 프레임 {res['dark_frames']}/{n}")
    if synth:
        print(f"가상 얼굴: 재식별률 {synth['reid_rate']} (검사 {synth['reid_checks']}회), 합성 {synth['compose_fps']} FPS")


if __name__ == "__main__":
    main()
