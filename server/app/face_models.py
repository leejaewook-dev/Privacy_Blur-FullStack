"""얼굴 탐지(YuNet)·인식(SFace) 래퍼.

기획서의 SCRFD·ArcFace 자리를 OpenCV 내장 모델로 먼저 채웠다(설치가 가볍고 Windows에서 바로 동작).
인터페이스(detect / embed / similarity)만 맞추면 InsightFace로 교체할 수 있다.
"""
import threading

import cv2
import numpy as np

from .config import DET_MAX_SIDE, DET_SCORE, SFACE_PATH, YUNET_PATH


class FaceModels:
    def __init__(self) -> None:
        if not YUNET_PATH.exists() or not SFACE_PATH.exists():
            raise RuntimeError(
                "얼굴 모델 파일이 없습니다. `python scripts/download_models.py`를 먼저 실행하세요."
            )
        self._det = cv2.FaceDetectorYN.create(str(YUNET_PATH), "", (320, 320), DET_SCORE, 0.3, 5000)
        self._rec = cv2.FaceRecognizerSF.create(str(SFACE_PATH), "")
        self._lock = threading.Lock()

    def detect(self, bgr: np.ndarray) -> np.ndarray:
        """얼굴 행렬(N x 15) 반환: x, y, w, h, 랜드마크 10개, score. 원본 좌표계."""
        h, w = bgr.shape[:2]
        scale = min(1.0, DET_MAX_SIDE / max(h, w))
        img = cv2.resize(bgr, (int(w * scale), int(h * scale))) if scale < 1 else bgr
        with self._lock:
            self._det.setInputSize((img.shape[1], img.shape[0]))
            _, faces = self._det.detect(img)
        if faces is None:
            return np.zeros((0, 15), np.float32)
        faces = faces.copy()
        faces[:, :14] /= scale
        return faces

    def embed(self, bgr: np.ndarray, face_row: np.ndarray) -> np.ndarray:
        with self._lock:
            aligned = self._rec.alignCrop(bgr, face_row)
            feat = self._rec.feature(aligned)
        v = feat.flatten().astype(np.float32)
        return v / (np.linalg.norm(v) + 1e-9)

    @staticmethod
    def similarity(a: np.ndarray, b: np.ndarray) -> float:
        return float(np.dot(a, b))


_models: FaceModels | None = None


def get_models() -> FaceModels:
    global _models
    if _models is None:
        _models = FaceModels()
    return _models
