"""저조도 보정(선행 연구 코드 이식) 켬/끔 비교 — 선행 연구 평가셋의 어두운 프레임만 사용.

  python -X utf8 scripts/eval_lowlight.py --data <Privacy_Blur>/privacy_blur_Expriments_final

측정(정답 상자 기준):
- 얼굴 탐지율: 정답 사람 상자 안에 얼굴을 찾은 비율
- 등록자 인식률: 등록자(label 0) 중 얼굴을 찾고 SFace 유사도가 임계값 이상인 비율
  (끔: 원본 프레임 + τ 0.40 / 켬: 보정 프레임 + τ_enh 0.43, 보정본에서 못 찾으면 원본 재탐지 — 파이프라인과 동일)
- 밝기 판단: 프레임을 모은 영상을 video_brightness_probe가 "어둡다"고 보는지
조건: dim(평가셋의 어두운 프레임 그대로), night(같은 프레임을 ×0.3 + 노이즈로 밤 수준까지 어둡게)
결과: data/lowlight_eval_result.json
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import TAU, TAU_ENH  # noqa: E402
from app.face_models import get_models  # noqa: E402
from app.lowlight import build_det_input, video_brightness_probe  # noqa: E402


def frame_path(data: Path, i: int) -> Path:
    return data / "before_blur_frames" / f"frame_{i:03d}.jpg"


def center_y(img) -> float:
    h, w = img.shape[:2]
    roi = img[int(h * .1):int(h * .9), int(w * .1):int(w * .9)]
    return float(np.median(cv2.cvtColor(roi, cv2.COLOR_BGR2YCrCb)[:, :, 0]))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    args = ap.parse_args()
    data = Path(args.data)
    n = len(list((data / "labels_json").glob("frame_*.json")))
    gts = [json.loads((data / "labels_json" / f"frame_{i:03d}.json").read_text()) for i in range(n)]
    h, w = cv2.imread(str(frame_path(data, 0))).shape[:2]
    sx, sy = w / 356.0, h / 360.0
    m = get_models()

    imgs = {i: cv2.imread(str(frame_path(data, i))) for i in range(n)}
    bright = {i: center_y(imgs[i]) >= 90 for i in range(n)}
    dark_idx = [i for i in range(n) if not bright[i]]

    # 등록: eval_research_set.py와 같은 방식(등록자가 나오는 밝은 프레임 5장)
    cand = [i for i in range(n) if bright[i] and any(o.get("label") == 0 for o in gts[i]["objects"])]
    enroll = [cand[int(k)] for k in np.linspace(0, len(cand) - 1, 5)]
    refs = []
    for i in enroll:
        o = next(o for o in gts[i]["objects"] if o.get("label") == 0)
        faces = m.detect(imgs[i])
        for f in faces:
            cx, cy = (f[0] + f[2] / 2) / sx, (f[1] + f[3] / 2) / sy
            if o["bbox"][0] <= cx <= o["bbox"][2] and o["bbox"][1] <= cy <= o["bbox"][3]:
                refs.append(m.embed(imgs[i], f))
                break
    refs = np.stack(refs)
    print("등록 프레임", enroll, "벡터", len(refs), "어두운 프레임", len(dark_idx))

    # 조건 1) dim: 평가셋의 어두운 프레임 그대로(휘도 중앙값 < 90)
    # 조건 2) night: 같은 프레임을 밤 수준으로 더 어둡게(×0.3 + 센서 노이즈) — 실제 야간 촬영 흉내
    rng = np.random.default_rng(0)
    night = {i: np.clip(imgs[i].astype(np.float32) * 0.3 + rng.normal(0, 3.0, imgs[i].shape), 0, 255).astype(np.uint8)
             for i in dark_idx}
    res = {"dark_frames": len(dark_idx), "enroll": enroll}
    for cond, src in (("dim", imgs), ("night", night)):
        tmp = Path(tempfile.mkdtemp(prefix="pb_ll_")) / f"{cond}.mp4"
        vw = cv2.VideoWriter(str(tmp), cv2.VideoWriter_fourcc(*"mp4v"), 30, (w, h))
        for i in dark_idx:
            vw.write(src[i])
        vw.release()
        probe = video_brightness_probe(tmp)  # 연구 코드의 영상 단위 밝기 판단
        res[cond] = {"probe": probe}
        print(cond, "probe", probe, flush=True)
        for name, enh in (("off", False), ("on", True)):
            det = tot = reg_tot = reg_ok = 0
            sims = []
            for i in dark_idx:
                img = src[i]
                det_img, _ = build_det_input(img, enh)
                faces = m.detect(det_img)
                used_enh = enh
                if enh and len(faces) == 0:  # 파이프라인과 같은 원본 재탐지
                    faces, det_img, used_enh = m.detect(img), img, False
                for o in gts[i]["objects"]:
                    if o.get("label") not in (0, 1):
                        continue
                    tot += 1
                    x1, y1, x2, y2 = o["bbox"]
                    hit = None
                    for f in faces:
                        cx, cy = (f[0] + f[2] / 2) / sx, (f[1] + f[3] / 2) / sy
                        if x1 <= cx <= x2 and y1 <= cy <= y2:
                            hit = f
                            break
                    det += int(hit is not None)
                    if o["label"] == 0:
                        reg_tot += 1
                        if hit is not None:
                            s_ = float(np.max(refs @ m.embed(det_img, hit)))
                            sims.append(s_)
                            reg_ok += int(s_ >= (TAU_ENH if used_enh else TAU))
            res[cond][name] = {"people": tot, "detected": det, "detect_rate": round(det / max(tot, 1), 3),
                               "registered": reg_tot, "recognized": reg_ok,
                               "recognize_rate": round(reg_ok / max(reg_tot, 1), 3),
                               "mean_sim": round(float(np.mean(sims)), 3) if sims else None}
            print(cond, name, res[cond][name], flush=True)

    # 보고서용 예시: 어두운 프레임 원본 / 판단용 보정본
    i = dark_idx[len(dark_idx) // 2]
    enh_img, used = build_det_input(night[i], True)
    out_dir = ROOT / "data" / "text_eval"
    out_dir.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out_dir / "lowlight_example.jpg"), np.hstack([night[i], enh_img]))
    res["example_frame"], res["example_used"] = i, used
    (ROOT / "data" / "lowlight_eval_result.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
