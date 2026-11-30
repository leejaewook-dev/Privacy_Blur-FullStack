"""가상 얼굴 생성(StyleGAN2) + 얼굴 대체 합성.

1) FaceGenerator: StyleGAN2-ADA(FFHQ)로 실존하지 않는 얼굴을 만든다(시드 고정 → 재합성해도 같은 얼굴).
2) FaceSwapper: 생성 얼굴의 5점 랜드마크(눈·코·입꼬리)를 영상 속 얼굴 랜드마크에 맞춰
   닮음변환(회전·크기·이동)으로 붙이고, LAB 색 보정 + 가장자리 페더링으로 합성한다.
   표정·입 모양은 따라가지 않는 단순 방식(교체 모델 inswapper 등으로 업그레이드 가능).

모델: NVIDIA StyleGAN2-ADA FFHQ (NVIDIA Source Code License, 비상업·연구용).
"""
from __future__ import annotations

import hashlib
import logging
import pickle
import sys
import threading

import cv2
import numpy as np

from .config import STYLEGAN_CODE_DIR, STYLEGAN_PKL

log = logging.getLogger("face_synth")


# ---------------- 생성기 ----------------

class FaceGenerator:
    def __init__(self) -> None:
        self._G = None
        self._lock = threading.Lock()
        self._failed = False

    @property
    def available(self) -> bool:
        return STYLEGAN_PKL.exists() and STYLEGAN_CODE_DIR.exists() and not self._failed

    def _load(self):
        if self._G is not None or self._failed:
            return self._G
        try:
            import torch  # noqa: F401  (무거워서 필요할 때만 import)

            if str(STYLEGAN_CODE_DIR) not in sys.path:
                sys.path.insert(0, str(STYLEGAN_CODE_DIR))
            with open(STYLEGAN_PKL, "rb") as f:
                self._G = pickle.load(f)["G_ema"].eval().float()
            log.info("StyleGAN2 로드 완료")
        except Exception:  # noqa: BLE001
            log.exception("StyleGAN2 로드 실패 → 가상 얼굴 대신 블러 사용")
            self._failed = True
        return self._G

    def generate(self, seed: int, size: int = 512) -> np.ndarray | None:
        """BGR 얼굴 이미지(size x size). 실패 시 None."""
        with self._lock:
            G = self._load()
            if G is None:
                return None
            import torch

            z = torch.from_numpy(np.random.RandomState(seed % (2**32)).randn(1, G.z_dim)).float()
            with torch.no_grad():
                img = G(z, None, truncation_psi=0.6, noise_mode="const", force_fp32=True)
            rgb = (img.permute(0, 2, 3, 1) * 127.5 + 128).clamp(0, 255).to(torch.uint8)[0].numpy()
        return cv2.resize(cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR), (size, size), interpolation=cv2.INTER_AREA)


_gen = FaceGenerator()


def get_generator() -> FaceGenerator:
    return _gen


def track_seed(job_id: str, tid: str, attempt: int = 0) -> int:
    h = hashlib.sha256(f"{job_id}:{tid}:{attempt}".encode()).hexdigest()
    return int(h[:8], 16)


# ---------------- 합성 ----------------

def _lm(row) -> np.ndarray:
    return np.asarray(row, np.float32).reshape(5, 2)


def frontal_enough(lm5: np.ndarray) -> bool:
    """코가 두 눈 사이에 있는지로 대략적인 정면 여부 판단(옆얼굴은 대체가 어색해 블러)."""
    le, re, nose = lm5[0], lm5[1], lm5[2]
    span = re[0] - le[0]
    if abs(span) < 1e-3:
        return False
    r = (nose[0] - le[0]) / span
    return 0.22 <= r <= 0.78


class FaceSwapper:
    """한 사람(추적 ID)에 붙일 가상 얼굴 하나."""

    def __init__(self, src_bgr: np.ndarray, src_face_row: np.ndarray) -> None:
        self.src = src_bgr
        self.src_pts = _lm(src_face_row[4:14])
        h, w = src_bgr.shape[:2]
        # 얼굴 영역 마스크: 랜드마크 기준 타원(이마 아래~턱 위), 가장자리 흐리게
        le, re, nose, lm, rm = self.src_pts
        eye_c = (le + re) / 2
        mouth_c = (lm + rm) / 2
        center = (eye_c + mouth_c) / 2
        eye_dist = float(np.linalg.norm(re - le))
        axes = (int(eye_dist * 0.92), int(np.linalg.norm(mouth_c - eye_c) * 1.3))
        angle = float(np.degrees(np.arctan2(re[1] - le[1], re[0] - le[0])))
        mask = np.zeros((h, w), np.float32)
        cv2.ellipse(mask, (int(center[0]), int(center[1] + eye_dist * 0.05)), axes, angle, 0, 360, 1.0, -1)
        k = max(3, int(eye_dist * 0.55) | 1)
        self.mask = cv2.GaussianBlur(mask, (k, k), 0)

    def apply(self, frame: np.ndarray, dst_lm5: np.ndarray) -> bool:
        """frame을 제자리에서 수정. 성공하면 True."""
        # 완전 아핀(6자유도): 고개를 들거나 숙일 때 세로로 짧아지는 원근을 따라가게 한다.
        M, _ = cv2.estimateAffine2D(self.src_pts, dst_lm5, method=cv2.LMEDS)
        if M is None:
            return False
        # 과도한 찌그러짐(옆얼굴·랜드마크 오류)은 거부 → 호출부에서 블러
        sx, sy = np.linalg.norm(M[:, 0]), np.linalg.norm(M[:, 1])
        if not (0.55 <= sy / max(sx, 1e-6) <= 1.6):
            return False
        H, W = frame.shape[:2]
        # 작업 영역만 계산(속도)
        x, y, bw, bh = cv2.boundingRect(dst_lm5.astype(np.int32))
        pad = int(max(bw, bh) * 1.6) + 4
        x1, y1 = max(0, x - pad), max(0, y - pad)
        x2, y2 = min(W, x + bw + pad), min(H, y + bh + pad)
        if x2 - x1 < 8 or y2 - y1 < 8:
            return False
        M2 = M.copy()
        M2[0, 2] -= x1
        M2[1, 2] -= y1
        size = (x2 - x1, y2 - y1)
        warped = cv2.warpAffine(self.src, M2, size, flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        alpha = cv2.warpAffine(self.mask, M2, size, flags=cv2.INTER_LINEAR, borderValue=0)
        if alpha.max() < 0.5:
            return False
        roi = frame[y1:y2, x1:x2]

        # LAB 평균·표준편차를 영상 속 얼굴에 맞춰 조명·피부톤 차이 줄이기
        sel = alpha > 0.5
        src_lab = cv2.cvtColor(warped, cv2.COLOR_BGR2LAB).astype(np.float32)
        dst_lab = cv2.cvtColor(roi, cv2.COLOR_BGR2LAB).astype(np.float32)
        for c in range(3):
            s, d = src_lab[..., c][sel], dst_lab[..., c][sel]
            if s.size > 10:
                src_lab[..., c] = (src_lab[..., c] - s.mean()) * (d.std() + 1e-3) / (s.std() + 1e-3) + d.mean()
        warped = cv2.cvtColor(np.clip(src_lab, 0, 255).astype(np.uint8), cv2.COLOR_LAB2BGR)

        a = alpha[..., None]
        frame[y1:y2, x1:x2] = (warped.astype(np.float32) * a + roi.astype(np.float32) * (1 - a)).astype(np.uint8)
        return True


def draw_ai_label(frame: np.ndarray) -> None:
    """AI 생성물 표시(우하단)."""
    H, W = frame.shape[:2]
    text = "AI-generated face"
    scale = max(0.4, W / 1600)
    (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, scale, 1)
    x, y = W - tw - 12, H - 12
    cv2.rectangle(frame, (x - 6, y - th - 6), (x + tw + 6, y + 6), (0, 0, 0), -1)
    cv2.putText(frame, text, (x, y), cv2.FONT_HERSHEY_SIMPLEX, scale, (255, 255, 255), 1, cv2.LINE_AA)
