"""가상 얼굴 선택 평가: 바꾼 얼굴이 원래 사람의 나이·외모를 얼마나 유지하는지(그러면서 재식별은 안 되는지).

    python -X utf8 scripts/eval_face_match.py --data <privacy_blur_Expriments_final 폴더> [--step 2]

선행 연구 평가셋에서 "가려야 할 사람"(label 1) 얼굴마다 세 방식으로 가상 얼굴을 골라 실제로 교체한 뒤,
원래 얼굴과 바뀐 얼굴을 같은 모델로 다시 재서 비교한다(정면 얼굴만, 영상 처리와 같은 조건).
  A 기존: 얼굴 풀 90장 + 이전 선택(같은 성별 중 ArcFace 유사도 최대, 나이대가 맞으면 +0.05)
  B 새 선택: 얼굴 풀 90장 + 성별 → 외모(동아시아 여부) → 추정 나이 단계 선택
  C 새 선택 + 풀 보강: 동아시아 외모 8장을 더한 98장
지표: 나이 차이(바뀐 얼굴 추정 나이 − 원래 추정 나이의 절대값 평균), 외모 유지율(동아시아 외모 판단이 같음),
성별 유지율, 재식별률(바뀐 얼굴이 SFace로 원래 사람으로 인식됨, τ=0.40). 결과: data/face_match_eval.json
"""
import argparse
import json
import sys
import time
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.config import ARC_MAX_SIM, SYNTH_MAX_SIM, TAU  # noqa: E402
from app.face_models import get_models  # noqa: E402
from app.face_synth import FacePool, _lm, age_group, arcface_embed, frontal_enough, get_pool, make_swapper  # noqa: E402

NEW_SEEDS = {739, 516, 198, 361, 347, 155, 767, 746}  # 12/14 보강한 동아시아 외모 얼굴


def old_choose(pool: FacePool, gender, age, avoid, target_arc):
    """이전 선택 방식(비교용, 12/14 수정 전 FacePool.choose의 ArcFace 경로와 같음)."""
    def ok(it):
        if float(np.dot(it["arcface"], target_arc)) >= ARC_MAX_SIM:
            return False
        return all(float(np.dot(it["embedding"], a)) < SYNTH_MAX_SIM for a in avoid)

    grp = age_group(age)
    for tier in ([it for it in pool.items if it["gender"] == gender] if gender else [], pool.items):
        cand = [it for it in tier if ok(it)]
        if cand:
            return max(cand, key=lambda it: float(np.dot(it["arcface"], target_arc))
                       + (0.05 if it["age"] == grp else 0.0))
    return None


def center_in(face, box) -> bool:
    cx, cy = face[0] + face[2] / 2, face[1] + face[3] / 2
    return box[0] <= cx <= box[2] and box[1] <= cy <= box[3]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--step", type=int, default=2, help="가려야 할 얼굴을 몇 개마다 하나씩 쓸지(속도 조절)")
    ap.add_argument("--out", default=str(ROOT / "data" / "face_match_eval.json"))
    args = ap.parse_args()
    data = Path(args.data)

    m = get_models()
    full = get_pool()
    old = FacePool.__new__(FacePool)
    old.items = [it for it in full.items if it["seed"] not in NEW_SEEDS]
    old.ea_dir = None
    old._build_look()
    judge = full.look_of  # 외모 판단 기준은 98장 라벨로 만든 하나로 통일

    settings = {
        "A": lambda g, a, arc, sf: old_choose(old, g, a, [sf], arc),
        "B": lambda g, a, arc, sf: old.choose("eval", g, a, [sf], set(), SYNTH_MAX_SIM, arc, ARC_MAX_SIM),
        "C": lambda g, a, arc, sf: full.choose("eval", g, a, [sf], set(), SYNTH_MAX_SIM, arc, ARC_MAX_SIM),
    }
    swappers: dict = {}
    rows, seen, skipped = [], 0, 0
    t0 = time.time()
    n = len(list((data / "labels_json").glob("frame_*.json")))
    for i in range(n):
        gt = json.loads((data / "labels_json" / f"frame_{i:03d}.json").read_text())
        objs = [o for o in gt["objects"] if o.get("label") == 1]
        img = det = None
        for o in objs:
            seen += 1
            if (seen - 1) % args.step:
                continue
            if img is None:
                img = cv2.imread(str(data / "before_blur_frames" / f"frame_{i:03d}.jpg"))
                H, W = img.shape[:2]
                sx, sy = W / 356.0, H / 360.0  # GT는 기준 영상(356x360) 좌표
                det = m.detect(img)
            x1, y1, x2, y2 = o["bbox"]
            box = (x1 * sx, y1 * sy, x2 * sx, y2 * sy)
            inside = [f for f in det if center_in(f, box)]
            if not inside:
                skipped += 1
                continue
            fr = max(inside, key=lambda f: f[2])
            lm = _lm(fr[4:14])
            ga = m.genderage(img, fr)
            if fr[2] < 24 or not frontal_enough(lm) or ga is None:  # 영상 처리에서도 작은·옆 얼굴은 블러
                skipped += 1
                continue
            arc0, sf0 = arcface_embed(img, fr), m.embed(img, fr)
            rec = {"frame": i, "age": ga[1], "gender": "M" if ga[0] >= 0.5 else "F", "look": judge(arc0)}
            for name, pick in settings.items():
                it = pick(rec["gender"], rec["age"], arc0, sf0)
                if it is None:
                    continue
                if it["seed"] not in swappers:
                    swappers[it["seed"]] = make_swapper(cv2.imread(str(it["img"])), it["face_row"])
                out = img.copy()
                if not swappers[it["seed"]].apply(out, lm):
                    continue
                ga1 = m.genderage(out, fr)
                rec[name] = {"seed": it["seed"], "pool_age": it["age_est"], "pool_look": it.get("look") == "east_asian",
                             "age": ga1[1], "gender": "M" if ga1[0] >= 0.5 else "F",
                             "look": judge(arcface_embed(out, fr)),
                             "reid": float(np.dot(m.embed(out, fr), sf0)) >= TAU}
            rows.append(rec)

    def summary(name: str) -> dict:
        rs = [r for r in rows if name in r]
        s = [r[name] for r in rs]
        return {
            "n": len(rs),
            "age_gap": round(float(np.mean([abs(x["age"] - r["age"]) for x, r in zip(s, rs)])), 1),
            "pool_age_gap": round(float(np.mean([abs(x["pool_age"] - r["age"]) for x, r in zip(s, rs)])), 1),
            "look_kept": round(float(np.mean([x["look"] == r["look"] for x, r in zip(s, rs)])), 3),
            "pool_look_match": round(float(np.mean([x["pool_look"] == r["look"] for x, r in zip(s, rs)])), 3),
            "gender_kept": round(float(np.mean([x["gender"] == r["gender"] for x, r in zip(s, rs)])), 3),
            "reid_rate": round(float(np.mean([x["reid"] for x in s])), 4),
            "faces_used": len({x["seed"] for x in s}),
        }

    res = {
        "faces": len(rows), "skipped": skipped, "step": args.step, "sec": round(time.time() - t0, 1),
        "target_east_asian": round(float(np.mean([bool(r["look"]) for r in rows])), 3) if rows else None,
        "target_age_mean": round(float(np.mean([r["age"] for r in rows])), 1) if rows else None,
        **{k: summary(k) for k in settings},
    }
    Path(args.out).write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
