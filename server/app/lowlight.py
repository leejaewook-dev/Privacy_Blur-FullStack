"""저조도(어두운 영상) 판단·보정 — 선행 연구(Privacy_Blur improved.py, Patch B)를 그대로 옮김.

1) video_brightness_probe: 영상에서 프레임 60장을 고르게 뽑아 중앙 80% 영역의 휘도를 재고,
   중앙값 < 90 이면서 75퍼센타일 < 120 이면 "어두운 영상"(과노출 비율 3% 초과면 제외)
2) build_det_input: 어두운 영상이면 탐지·인식·OCR 입력 프레임을
   (화이트밸런스) → 전역 감마(목표 Y 130) + CLAHE → (저선명이면 언샤프) → (하이라이트 압축) 으로 보정.
   연구 기본값대로 화이트밸런스·하이라이트 압축은 끄고, 적응형 샤픈만 켠다.
보정은 판단용 입력에만 쓰고 결과 영상은 원본 프레임에 합성한다.
"""
from __future__ import annotations

import os
from pathlib import Path

import cv2
import numpy as np

VIDEO_Y_MEAN_THR = float(os.getenv("PB_DARK_Y", "90"))   # 진짜 어두울 때만 보정
ROI_BORDER = 0.10                                         # 중앙 80%만 측정(레터박스 무시)
_force = os.getenv("PB_FORCE_ENH", "").lower()
FORCE_GLOBAL_ENH = True if _force in ("1", "true") else False if _force in ("0", "false") else None
GLOBAL_TARGET_Y = 130                                     # 과노출·노이즈 확대 방지

USE_WB = False                  # Gray-World 화이트밸런스
USE_ADAPTIVE_SHARPEN = True     # 저선명 프레임 샤픈
USE_HIGHLIGHT_COMPRESS = False  # 하이라이트 압축
SHARP_THR = 120.0               # Laplacian 분산 임계값
HI_CLIP_THR = 0.02              # Y>=250 비율 2% 초과면 하이라이트 압축


def central_roi(bgr: np.ndarray, border: float = ROI_BORDER) -> np.ndarray:
    h, w = bgr.shape[:2]
    y0, x0 = int(h * border), int(w * border)
    return bgr[y0:h - y0, x0:w - x0]


def measure_metrics(bgr: np.ndarray):
    roi = central_roi(bgr)
    y = cv2.cvtColor(roi, cv2.COLOR_BGR2YCrCb)[:, :, 0].astype(np.float32)
    y_mean = float(y.mean())
    hi_clip = float((y >= 250).mean())
    sharp = float(cv2.Laplacian(cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var())
    b, g, r = roi.mean(axis=(0, 1))
    return y_mean, hi_clip, sharp, float(r / (g + 1e-6)), float(b / (g + 1e-6))


def gray_world_wb(bgr: np.ndarray) -> np.ndarray:
    b, g, r = [bgr[:, :, i].astype(np.float32) for i in range(3)]
    gray = (b.mean() + g.mean() + r.mean()) / 3.0
    out = np.empty_like(bgr, dtype=np.float32)
    out[:, :, 0] = np.clip(b * gray / (b.mean() + 1e-6), 0, 255)
    out[:, :, 1] = np.clip(g * gray / (g.mean() + 1e-6), 0, 255)
    out[:, :, 2] = np.clip(r * gray / (r.mean() + 1e-6), 0, 255)
    return out.astype(np.uint8)


def unsharp_mask(bgr: np.ndarray, sigma: float = 1.0, amount: float = 0.6) -> np.ndarray:
    blur = cv2.GaussianBlur(bgr, (0, 0), sigmaX=sigma, sigmaY=sigma)
    return cv2.addWeighted(bgr, 1 + amount, blur, -amount, 0)


def highlight_compress(bgr: np.ndarray) -> np.ndarray:
    x = bgr.astype(np.float32) / 255.0
    knee, roll = 0.85, 0.10
    y = np.where(x < knee, x, knee + (1 - np.exp(-(x - knee) / roll)) * (1 - knee))
    return np.clip(y * 255.0, 0, 255).astype(np.uint8)


def global_enhance(bgr: np.ndarray, target_y: float = GLOBAL_TARGET_Y) -> np.ndarray:
    """전역 감마(평균 휘도를 target_y로) + CLAHE."""
    ycrcb = cv2.cvtColor(bgr, cv2.COLOR_BGR2YCrCb)
    y0 = ycrcb[:, :, 0].astype(np.uint8)
    m = max(1.0, float(y0.mean()))
    gamma = float(np.clip(np.log(target_y / 255.0) / np.log(m / 255.0), 0.6, 1.6))
    table = np.array([(i / 255.0) ** gamma * 255 for i in range(256)], dtype=np.uint8)
    y2 = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(cv2.LUT(y0, table))
    ycrcb[:, :, 0] = y2
    return cv2.cvtColor(ycrcb, cv2.COLOR_YCrCb2BGR)


def build_det_input(bgr: np.ndarray, global_enh: bool):
    """탐지·인식·OCR용 입력 프레임과 적용한 보정 목록."""
    used = {"wb": False, "enh": False, "sharpen": False, "hicomp": False}
    out = bgr
    if global_enh:
        if USE_WB:
            out = gray_world_wb(out); used["wb"] = True
        out = global_enhance(out); used["enh"] = True
        _, _, sharp, _, _ = measure_metrics(out)
        if USE_ADAPTIVE_SHARPEN and sharp < SHARP_THR:
            out = unsharp_mask(out); used["sharpen"] = True
        _, hi_clip, _, _, _ = measure_metrics(out)
        if USE_HIGHLIGHT_COMPRESS and hi_clip > HI_CLIP_THR:
            out = highlight_compress(out); used["hicomp"] = True
    return out, used


def video_brightness_probe(path: Path | str, sample_frames: int = 60, y_thr: float = VIDEO_Y_MEAN_THR) -> dict:
    cap = cv2.VideoCapture(str(path))
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    idxs = np.linspace(0, max(0, total - 1), num=min(sample_frames, max(1, total)), dtype=int)
    ys, p75s, his = [], [], []
    for i in idxs:
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(i))
        ok, frame = cap.read()
        if not ok:
            continue
        y = cv2.cvtColor(central_roi(frame), cv2.COLOR_BGR2YCrCb)[:, :, 0].astype(np.float32)
        ys.append(float(np.mean(y)))
        p75s.append(float(np.percentile(y, 75)))
        his.append(float((y >= 250).mean()))
    cap.release()
    if not ys:
        return {"dark": False, "y_mean": None, "y_median": None, "y_p75": None, "hi_clip": None}
    y_median, y_p75, hi = float(np.median(ys)), float(np.median(p75s)), float(np.mean(his))
    dark = y_median < y_thr and y_p75 < y_thr + 30
    if hi > 0.03:  # 과노출이 많으면 어둡다고 보지 않음
        dark = False
    if FORCE_GLOBAL_ENH is not None:
        dark = FORCE_GLOBAL_ENH
    return {"dark": dark, "y_mean": round(float(np.mean(ys)), 1), "y_median": round(y_median, 1),
            "y_p75": round(y_p75, 1), "hi_clip": round(hi, 4)}
