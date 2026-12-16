"""가상 얼굴 선택 단위 테스트(모델·이미지 없이 작은 벡터로).

성별 → 외모(동아시아 여부) → 추정 나이 순으로 맞는 얼굴을 고르는지,
원래 사람과 닮은 얼굴·이미 쓴 얼굴·(2D 붙이기일 때) 안경 얼굴을 빼는지 확인한다.
"""
import numpy as np
import pytest

from app import face_synth
from app.face_synth import FacePool

D = 8  # ArcFace 대신 쓰는 작은 벡터 차원


def unit(v) -> np.ndarray:
    v = np.asarray(v, np.float32)
    return v / np.linalg.norm(v)


def vec(base: int, extra: int, w: float = 0.6) -> np.ndarray:
    """base축(0=동아시아 쪽, 1=그 밖)에 개인차(extra축)를 조금 더한 벡터."""
    v = np.zeros(D, np.float32)
    v[base], v[extra] = 1.0, w
    return unit(v)


def item(seed, gender, age_est, east_asian, extra, glasses=False):
    it = {"seed": seed, "gender": gender, "age": "young", "age_est": age_est,
          "arcface": vec(0 if east_asian else 1, extra), "embedding": unit(np.eye(4, dtype=np.float32)[seed % 4])}
    if east_asian:
        it["look"] = "east_asian"
    if glasses:
        it["glasses"] = True
    return it


@pytest.fixture
def pool(monkeypatch):
    monkeypatch.setattr(face_synth, "uses_inswapper", lambda: True)
    p = FacePool.__new__(FacePool)
    p.ea_dir = None
    p.items = [
        item(1, "F", 25, True, 2),   # 동아시아 여성 20대
        item(2, "F", 46, True, 3),   # 동아시아 여성 40대
        item(3, "M", 45, True, 4),   # 동아시아 남성 40대
        item(4, "F", 45, False, 5),  # 그 밖 여성 40대
        item(5, "F", 24, False, 6),  # 그 밖 여성 20대
        item(6, "M", 30, False, 7),  # 그 밖 남성 30대
    ]
    p._build_look()
    return p


def pick(pool, gender, age, east_asian, extra=2, used=(), arc_max_sim=0.99):
    target = vec(0 if east_asian else 1, extra, 0.3)
    it = pool.choose("job:1", gender, age, [], set(used), 0.25, target, arc_max_sim)
    return it and it["seed"]


def test_look_direction(pool):
    assert pool.look_of(vec(0, 2, 0.3)) is True
    assert pool.look_of(vec(1, 2, 0.3)) is False
    assert pool.look_of(None) is None


def test_look_threshold_for_real_video_faces(pool):
    # 실제 영상 속 얼굴은 점수가 풀보다 낮게 나와, 0보다 조금 낮은 정도는 동아시아로 본다
    pool.ea_dir = np.eye(D, dtype=np.float32)[0]
    assert pool.look_score(unit([-0.1, 1, 0, 0, 0, 0, 0, 0])) == pytest.approx(-0.0995, abs=1e-3)
    assert pool.look_of(unit([-0.1, 1, 0, 0, 0, 0, 0, 0])) is True
    assert pool.look_of(unit([-0.5, 1, 0, 0, 0, 0, 0, 0])) is False


def test_age_beats_appearance_similarity(pool):
    # 대상(동아시아 여성 44세)의 개인차 축이 20대 얼굴(1번)과 같아도, 나이가 맞는 2번을 고른다
    assert pick(pool, "F", 44, True, extra=2) == 2
    assert pick(pool, "F", 24, True, extra=3) == 1


def test_look_beats_age(pool):
    # 그 밖 외모의 여성 44세 → 같은 나이의 동아시아 얼굴(2번)보다 외모가 같은 4번
    assert pick(pool, "F", 44, False) == 4
    # 동아시아 여성 44세인데 2번을 이미 썼으면 → 나이가 먼 같은 외모(1번)를 그 밖 외모(4번)보다 먼저
    assert pick(pool, "F", 44, True, used=[2]) == 1


def test_gender_first(pool):
    assert pick(pool, "M", 44, True) == 3
    assert pick(pool, "M", 30, False) == 6


def test_excludes_lookalike_of_original(pool):
    # 원래 사람과 ArcFace로 너무 닮은 얼굴은 빠진다(2번이 대상과 거의 같은 벡터)
    target = pool.items[1]["arcface"]
    it = pool.choose("job:1", "F", 46, [], set(), 0.25, target, 0.3)
    assert it["seed"] != 2


def test_glasses_only_with_inswapper(pool, monkeypatch):
    pool.items[1]["glasses"] = True
    assert pick(pool, "F", 44, True) == 2
    monkeypatch.setattr(face_synth, "uses_inswapper", lambda: False)  # 2D 붙이기면 안경 얼굴 제외
    assert pick(pool, "F", 44, True) == 1


def test_without_arcface_uses_age_then_hash(pool):
    it = pool.choose("job:1", "F", 44, [], set(), 0.25, None, 0.3)
    assert it["seed"] in (2, 4)  # 외모를 모르면 나이가 가까운 여성 중에서 고정 선택
    assert pool.choose("job:1", "F", 44, [], set(), 0.25, None, 0.3)["seed"] == it["seed"]


def test_candidates_start_with_choose_and_follow_tiers(pool):
    """후보 목록의 첫 번째는 choose와 같고, 같은 얼굴 없이 알맞은 순서(같은 성별 먼저)로 이어진다."""
    target = vec(0, 5)
    cands = pool.candidates("job:1", "F", 44, [], set(), 0.25, target, 0.3, k=4)
    assert cands[0]["seed"] == pool.choose("job:1", "F", 44, [], set(), 0.25, target, 0.3)["seed"]
    seeds = [c["seed"] for c in cands]
    assert len(seeds) == len(set(seeds))
    genders = [c["gender"] for c in cands]
    assert genders == sorted(genders, key=lambda g: g != "F")  # 여성 후보가 남성 후보보다 앞


def test_pick_verified_rules():
    """교체 후 검증: 여유 기준 미만 첫 후보 → 없으면 기준 미만 중 가장 덜 닮은 후보 → 없으면 블러."""
    a, b, c = {"seed": 1}, {"seed": 2}, {"seed": 3}
    pick = face_synth.pick_verified
    scores = {1: 0.35, 2: 0.25, 3: 0.10}
    assert pick([a, b, c], lambda it: scores[it["seed"]], 0.30, 0.40) == (b, 0.25)       # 알맞은 순서상 먼저 통과한 후보
    scores = {1: 0.38, 2: 0.36, 3: 0.39}
    assert pick([a, b, c], lambda it: scores[it["seed"]], 0.30, 0.40) == (b, 0.36)       # 모두 여유 기준 위 → 가장 덜 닮은 후보
    scores = {1: 0.55, 2: 0.47, 3: 0.61}
    assert pick([a, b, c], lambda it: scores[it["seed"]], 0.30, 0.40) == (None, 0.47)    # 모두 인식됨 → 블러
    assert pick([a, b], lambda it: None, 0.30, 0.40) == (a, None)                        # 검증할 프레임 없음 → 첫 후보
    assert pick([], lambda it: 0.0, 0.30, 0.40) == (None, None)                          # 후보 없음 → 블러
