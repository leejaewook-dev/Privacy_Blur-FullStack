"""가상 얼굴 선택(미리 만든 얼굴 풀) + 얼굴 대체 합성.

1) FacePool: StyleGAN2-ADA(FFHQ)로 미리 생성하고 사람이 라벨(성별·나이·외모·사용 여부)을 단
   face_pool/ 의 얼굴 중에서, 원래 사람·등록자와는 닮지 않았으면서 성별 → 외모(동아시아 여부)
   → 추정 나이 순으로 맞는 얼굴을 고른다(scripts/build_face_pool.py로 풀 재생성). 서버 실행에 PyTorch 불필요.
2) InSwapper: InsightFace inswapper_128로 원본 얼굴의 표정·각도·조명은 그대로 두고
   신원만 풀 얼굴(가상 인물)로 바꾼다. 신원 벡터는 ArcFace(w600k_r50).
   모델이 없으면 PasteSwapper(풀 얼굴을 2D로 붙이기)로 대체.

모델: StyleGAN2-ADA FFHQ(NVIDIA Source Code License), inswapper_128·ArcFace(InsightFace) — 모두 비상업·연구용.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import threading

import cv2
import numpy as np

from .config import (
    ARCFACE_R50_PATH,
    FACE_POOL_DIR,
    INSWAPPER_EMAP_PATH,
    INSWAPPER_PATH,
)

log = logging.getLogger("face_synth")


# ---------------- 얼굴 풀 ----------------

def age_group(age: int | None) -> str | None:
    if age is None:
        return None
    return "young" if age <= 35 else "middle" if age <= 55 else "senior"


# 추정 나이가 없을 때 라벨(나이대)로 대신 쓰는 값
AGE_OF_GROUP = {"young": 28, "middle": 45, "senior": 65}
AGE_NEAR, AGE_FAR = 8, 15   # 나이 차이 허용 단계(세)
AGE_WEIGHT = 0.01           # 같은 단계 안에서 나이 1세 차이 = ArcFace 유사도 0.01

# 외모(동아시아 여부) 판단 기준점. 풀(고화질 생성 얼굴)로 만든 방향은 풀 안에서는 0을 기준으로 잘 나뉘지만,
# 앱 시험 영상 3개 속 한국인 얼굴 6건은 점수가 -0.09~+0.11(평균 +0.03)로 풀의 동아시아 얼굴(평균 +0.19)보다
# 0.15쯤 낮게 나왔다. 0으로 자르면 한국인을 '그 밖'으로 보고 서양인 가상 얼굴을 고르는 일이 생겨,
# 실제 영상에 맞게 기준점을 그만큼 내렸다(점수가 이보다 낮을 때만 '그 밖').
LOOK_THRESHOLD = float(os.getenv("PB_LOOK_THRESHOLD", "-0.15"))


class FacePool:
    def __init__(self) -> None:
        self.items: list[dict] = []
        self.ea_dir: np.ndarray | None = None
        cand_p, label_p = FACE_POOL_DIR / "candidates.json", FACE_POOL_DIR / "labels.json"
        if not cand_p.exists() or not label_p.exists():
            log.warning("얼굴 풀이 없어 가상 얼굴 대신 블러를 씁니다(scripts/build_face_pool.py).")
            return
        cands = {c["seed"]: c for c in json.loads(cand_p.read_text())}
        for lab in json.loads(label_p.read_text()):
            c = cands.get(lab["seed"])
            img = FACE_POOL_DIR / "img" / f"{lab['seed']}.jpg"
            if lab.get("ok") and c and img.exists():
                self.items.append({
                    **lab,
                    "img": img,
                    "face_row": np.asarray(c["face_row"], np.float32),
                    "embedding": np.asarray(c["embedding"], np.float32),
                })
        self._load_arcface()
        self._load_ages()
        self._build_look()
        log.info("얼굴 풀 %d개 로드(ArcFace 외모 매칭 %s, 동아시아 외모 판단 %s)", len(self.items),
                 "사용" if all("arcface" in it for it in self.items) else "없음",
                 "사용" if self.ea_dir is not None else "없음")

    def _load_arcface(self) -> None:
        """풀 얼굴의 ArcFace 벡터(외모 매칭용). face_pool/arcface_r50.json에 캐시."""
        m = _get_inswap()
        if m is None:
            return
        cache_p = FACE_POOL_DIR / "arcface_r50.json"
        cache = json.loads(cache_p.read_text()) if cache_p.exists() else {}
        changed = False
        for it in self.items:
            k = str(it["seed"])
            if k not in cache:
                img = cv2.imread(str(it["img"]))
                cache[k] = m.arcface(img, _lm(it["face_row"][4:14])).round(5).tolist()
                changed = True
            it["arcface"] = np.asarray(cache[k], np.float32)
        if changed:
            cache_p.write_text(json.dumps(cache))

    def _load_ages(self) -> None:
        """풀 얼굴의 추정 나이. 영상 속 사람과 같은 모델(genderage)로 재야 서로 비교할 수 있다.
        face_pool/ages.json에 캐시, 모델이 없으면 라벨 나이대로 대신한다."""
        cache_p = FACE_POOL_DIR / "ages.json"
        cache = json.loads(cache_p.read_text()) if cache_p.exists() else {}
        missing = [it for it in self.items if str(it["seed"]) not in cache]
        if missing:
            try:
                from .face_models import get_models
                m = get_models()
            except Exception:  # noqa: BLE001 — 모델이 없으면 라벨로 대신
                m = None
            if m is not None and m.has_genderage:
                for it in missing:
                    ga = m.genderage(cv2.imread(str(it["img"])), it["face_row"])
                    if ga is not None:
                        cache[str(it["seed"])] = ga[1]
                cache_p.write_text(json.dumps(cache, sort_keys=True))
        for it in self.items:
            it["age_est"] = int(cache.get(str(it["seed"]), AGE_OF_GROUP.get(it["age"], 30)))

    def _build_look(self) -> None:
        """사람이 단 외모 라벨(동아시아 / 그 밖)로 ArcFace 공간의 '동아시아 외모 방향'을 만든다.
        영상 속 사람의 ArcFace 벡터를 이 방향에 비춰 외모가 같은 쪽 얼굴을 먼저 고른다(풀 라벨 기준 정확도 약 96%,
        실제 영상 얼굴은 점수가 낮게 나와 기준점을 LOOK_THRESHOLD로 맞춤)."""
        ea = [it["arcface"] for it in self.items if "arcface" in it and it.get("look") == "east_asian"]
        other = [it["arcface"] for it in self.items if "arcface" in it and it.get("look") != "east_asian"]
        if len(ea) >= 3 and len(other) >= 3:
            a = np.mean(ea, 0)
            b = np.mean(other, 0)
            self.ea_dir = (a / np.linalg.norm(a) - b / np.linalg.norm(b)).astype(np.float32)

    def look_score(self, arc: np.ndarray | None) -> float | None:
        """'동아시아 외모 방향'에 비춘 점수(클수록 동아시아 쪽). 판단할 수 없으면 None."""
        if arc is None or self.ea_dir is None:
            return None
        return float(np.dot(arc, self.ea_dir))

    def look_of(self, arc: np.ndarray | None) -> bool | None:
        """동아시아 외모면 True, 아니면 False, 판단할 수 없으면 None(기준점은 LOOK_THRESHOLD 참고)."""
        s = self.look_score(arc)
        return None if s is None else s > LOOK_THRESHOLD

    @property
    def available(self) -> bool:
        return bool(self.items)

    def choose(self, key: str, gender: str | None, age: int | None,
               avoid: list[np.ndarray], used: set[int], max_sim: float,
               target_arc: np.ndarray | None = None, arc_max_sim: float = 0.3) -> dict | None:
        """가장 알맞은 가상 얼굴 하나(candidates의 첫 후보)."""
        c = self.candidates(key, gender, age, avoid, used, max_sim, target_arc, arc_max_sim, k=1)
        return c[0] if c else None

    def candidates(self, key: str, gender: str | None, age: int | None,
                   avoid: list[np.ndarray], used: set[int], max_sim: float,
                   target_arc: np.ndarray | None = None, arc_max_sim: float = 0.3, k: int = 1) -> list[dict]:
        """가상 얼굴 후보를 알맞은 순서대로 최대 k개(작업·사람 기준 고정 → 재합성해도 같은 순서).

        먼저 "다른 사람"만 남긴다: 원래 사람과 ArcFace 유사도 < arc_max_sim, 원래 사람·등록자와 SFace 유사도 < max_sim.
        그다음 성별 → 외모(동아시아 여부) → 추정 나이(±8세, ±15세) 순으로 맞는 후보부터 보고,
        그 안에서 ArcFace 외모 유사도가 높고 나이 차이가 작은 얼굴을 고른다.
        맞는 후보가 없으면 나이 → 외모 → 성별 순으로 조건을 하나씩 푼다.
        """
        swap_ok = uses_inswapper()

        def ok(it):
            if it["seed"] in used:
                return False
            if it.get("glasses") and not swap_ok:  # 2D 붙이기는 안경까지 붙여 버려 제외(inswapper는 신원만 옮김)
                return False
            if target_arc is not None and "arcface" in it and float(np.dot(it["arcface"], target_arc)) >= arc_max_sim:
                return False
            return all(float(np.dot(it["embedding"], a)) < max_sim for a in avoid)

        look = self.look_of(target_arc)

        def gap(it) -> int:
            return abs(it["age_est"] - age) if age is not None else 0

        def same_g(it) -> bool:
            return gender is None or it["gender"] == gender

        def same_l(it) -> bool:
            return look is None or (it.get("look") == "east_asian") == look

        tiers = (
            lambda it: same_g(it) and same_l(it) and gap(it) <= AGE_NEAR,
            lambda it: same_g(it) and same_l(it) and gap(it) <= AGE_FAR,
            lambda it: same_g(it) and same_l(it),
            lambda it: same_g(it) and gap(it) <= AGE_NEAR,
            same_g,
            lambda it: True,
        )
        use_arc = target_arc is not None and all("arcface" in it for it in self.items)
        h = int(hashlib.sha256(key.encode()).hexdigest()[:8], 16)
        out: list[dict] = []
        taken: set[int] = set()
        for cond in tiers:
            pool = [it for it in self.items if it["seed"] not in taken and cond(it) and ok(it)]
            if not pool:
                continue
            if use_arc:  # 외모가 비슷하고 나이 차이가 작은 순(같으면 원래 순서)
                pool.sort(key=lambda it: -(float(np.dot(it["arcface"], target_arc)) - AGE_WEIGHT * gap(it)))
            else:  # 나이가 가장 가까운 무리에서 해시로 시작점을 정해 고정하되 고르게 쓰이게
                pool.sort(key=lambda it: (gap(it), it["seed"]))
                near = [it for it in pool if gap(it) <= gap(pool[0]) + 3]
                s = h % len(near)
                pool = near[s:] + near[:s] + pool[len(near):]
            for it in pool[:k - len(out)]:
                out.append(it)
                taken.add(it["seed"])
            if len(out) >= k:
                break
        return out


def pick_verified(cands: list[dict], score, safe: float, limit: float) -> tuple[dict | None, float | None]:
    """교체 후 검증으로 후보 고르기. score(후보) = 그 얼굴로 실제로 바꾼 표본 프레임들이 원래 사람과 닮은 정도(SFace 최대값,
    검증할 프레임이 없으면 None). 알맞은 순서대로 보며 safe 미만인 첫 후보를 고르고, 없으면 가장 덜 닮은 후보를 limit 미만일
    때만 고른다. 어떤 후보로 바꿔도 원래 사람으로 인식되면 (None, 점수) → 가상 얼굴 대신 블러.
    """
    best: tuple[dict, float] | None = None
    for it in cands:
        s = score(it)
        if s is None or s < safe:
            return it, s
        if best is None or s < best[1]:
            best = (it, s)
    if best is not None and best[1] < limit:
        return best
    return None, (best[1] if best else None)


_pool: FacePool | None = None


def get_pool() -> FacePool:
    global _pool
    if _pool is None:
        _pool = FacePool()
    return _pool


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


class PasteSwapper:
    """(대체용) 풀 얼굴 사진을 2D로 붙이는 방식. inswapper 모델이 없을 때만 쓴다."""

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
        axes = (int(eye_dist * 0.82), int(np.linalg.norm(mouth_c - eye_c) * 1.3))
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
        if not (0.8 <= sy / max(sx, 1e-6) <= 1.4):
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


# ---------------- inswapper (표정·각도·조명은 원본, 신원만 가상 인물) ----------------

# ArcFace 5점 정렬 기준 좌표(112x112)
_ARCFACE_DST = np.array([[38.2946, 51.6963], [73.5318, 51.5014], [56.0252, 71.7366],
                         [41.5493, 92.3655], [70.7299, 92.2041]], np.float32)


def _align(lm5: np.ndarray, size: int) -> np.ndarray:
    """InsightFace estimate_norm과 같은 닮음변환(112는 그대로, 128은 x+8)."""
    dst = _ARCFACE_DST.copy()
    if size % 112 != 0:
        dst[:, 0] += 8.0 * size / 128
        dst *= size / 128
    else:
        dst *= size / 112
    M, _ = cv2.estimateAffinePartial2D(lm5.astype(np.float32), dst, method=cv2.LMEDS)
    return M


class _InswapModels:
    def __init__(self) -> None:
        import onnxruntime as ort  # 필요할 때만

        opts = ort.SessionOptions()
        opts.log_severity_level = 3
        prov = ["CPUExecutionProvider"]
        self.swap = ort.InferenceSession(str(INSWAPPER_PATH), opts, providers=prov)
        self.arc = ort.InferenceSession(str(ARCFACE_R50_PATH), opts, providers=prov)
        self.emap = np.load(INSWAPPER_EMAP_PATH).astype(np.float32)
        self.lock = threading.Lock()

    def arcface(self, bgr: np.ndarray, lm5: np.ndarray) -> np.ndarray:
        """ArcFace r50 신원 벡터(정규화, 512차원)."""
        M = _align(lm5, 112)
        crop = cv2.warpAffine(bgr, M, (112, 112), borderValue=0)
        x = (crop[:, :, ::-1].astype(np.float32) / 127.5 - 1.0).transpose(2, 0, 1)[None]
        with self.lock:
            e = self.arc.run(None, {self.arc.get_inputs()[0].name: x})[0][0]
        return (e / (np.linalg.norm(e) + 1e-9)).astype(np.float32)

    def identity(self, bgr: np.ndarray, lm5: np.ndarray) -> np.ndarray:
        """ArcFace r50 신원 벡터 → inswapper 입력(latent)."""
        e = self.arcface(bgr, lm5)
        lat = e.reshape(1, -1) @ self.emap
        return (lat / (np.linalg.norm(lat) + 1e-9)).astype(np.float32)

    def swap_crop(self, crop128: np.ndarray, latent: np.ndarray) -> np.ndarray:
        x = (crop128[:, :, ::-1].astype(np.float32) / 255.0).transpose(2, 0, 1)[None]
        with self.lock:
            y = self.swap.run(None, {"target": x, "source": latent})[0][0]
        return np.clip(y.transpose(1, 2, 0) * 255, 0, 255).astype(np.uint8)[:, :, ::-1]


_insw: _InswapModels | None = None
_insw_failed = False


def _get_inswap() -> _InswapModels | None:
    global _insw, _insw_failed
    if _insw is None and not _insw_failed:
        if INSWAPPER_PATH.exists() and ARCFACE_R50_PATH.exists() and INSWAPPER_EMAP_PATH.exists():
            try:
                _insw = _InswapModels()
                log.info("inswapper 로드 완료")
            except Exception:  # noqa: BLE001
                log.exception("inswapper 로드 실패 → 2D 붙이기 방식 사용")
                _insw_failed = True
        else:
            _insw_failed = True
    return _insw


class InSwapper:
    """원본 얼굴의 표정·각도·조명은 두고 신원만 풀 얼굴(가상 인물)로 바꾼다."""

    SIZE = 128

    def __init__(self, models: _InswapModels, src_bgr: np.ndarray, src_face_row: np.ndarray) -> None:
        self.m = models
        self.latent = models.identity(src_bgr, _lm(src_face_row[4:14]))
        # 붙일 때 쓸 마스크: 가장자리 10% 깎고 흐리게(턱·이마 경계 자연스럽게)
        s = self.SIZE
        mask = np.zeros((s, s), np.float32)
        b = int(s * 0.1)
        mask[b:s - b, b:s - b] = 1.0
        self.mask = cv2.GaussianBlur(mask, (0, 0), s * 0.06)

    def apply(self, frame: np.ndarray, dst_lm5: np.ndarray) -> bool:
        M = _align(dst_lm5, self.SIZE)
        if M is None:
            return False
        H, W = frame.shape[:2]
        crop = cv2.warpAffine(frame, M, (self.SIZE, self.SIZE), borderValue=0)
        fake = self.m.swap_crop(crop, self.latent)
        IM = cv2.invertAffineTransform(M)
        # 얼굴 주변 영역만 계산(속도)
        corners = np.array([[0, 0, 1], [self.SIZE, 0, 1], [0, self.SIZE, 1], [self.SIZE, self.SIZE, 1]],
                           np.float32) @ IM.T
        x1, y1 = np.floor(corners.min(0)).astype(int)
        x2, y2 = np.ceil(corners.max(0)).astype(int)
        x1, y1, x2, y2 = max(0, x1), max(0, y1), min(W, x2), min(H, y2)
        if x2 - x1 < 8 or y2 - y1 < 8:
            return False
        IM2 = IM.copy()
        IM2[0, 2] -= x1
        IM2[1, 2] -= y1
        size = (x2 - x1, y2 - y1)
        fake_w = cv2.warpAffine(fake, IM2, size, flags=cv2.INTER_LINEAR, borderValue=0)
        a = cv2.warpAffine(self.mask, IM2, size, flags=cv2.INTER_LINEAR, borderValue=0)[..., None]
        roi = frame[y1:y2, x1:x2].astype(np.float32)
        frame[y1:y2, x1:x2] = (fake_w.astype(np.float32) * a + roi * (1 - a)).astype(np.uint8)
        return True


def arcface_embed(bgr: np.ndarray, face_row: np.ndarray) -> np.ndarray | None:
    """영상 속 얼굴의 ArcFace 벡터(외모 매칭용). 모델이 없으면 None."""
    m = _get_inswap()
    return None if m is None else m.arcface(bgr, _lm(face_row[4:14]))


def make_swapper(src_bgr: np.ndarray, src_face_row: np.ndarray):
    """inswapper가 있으면 InSwapper, 없으면 2D 붙이기(PasteSwapper)."""
    m = _get_inswap()
    if m is not None:
        return InSwapper(m, src_bgr, src_face_row)
    return PasteSwapper(src_bgr, src_face_row)


def uses_inswapper() -> bool:
    return _get_inswap() is not None


def draw_ai_label(frame: np.ndarray) -> None:
    """AI 생성물 표시(우하단)."""
    H, W = frame.shape[:2]
    text = "AI-generated face"
    scale = max(0.4, W / 1600)
    (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, scale, 1)
    x, y = W - tw - 12, H - 12
    cv2.rectangle(frame, (x - 6, y - th - 6), (x + tw + 6, y + 6), (0, 0, 0), -1)
    cv2.putText(frame, text, (x, y), cv2.FONT_HERSHEY_SIMPLEX, scale, (255, 255, 255), 1, cv2.LINE_AA)
