"""라벨링 도우미: 아직 라벨이 없는 풀 후보를 '기준 얼굴'과의 ArcFace 외모 유사도 순으로 정렬해
밀착 시트(face_pool/review/*.jpg, 한 장에 48개)를 만든다.

    python scripts/rank_pool_candidates.py --ref-video <영상> --top 192

기준 얼굴: --ref-video 영상 속 얼굴들의 ArcFace 평균(예: 한국인 시연 영상 → 동아시아인 외모 후보가 위로).
영상 대신 --ref-seeds 35,38 처럼 풀 시드를 줄 수도 있다. 라벨은 사람이 보고 labels.json에 적는다.
"""
import argparse
import json
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.config import FACE_POOL_DIR  # noqa: E402
from app.face_models import get_models  # noqa: E402
from app.face_synth import arcface_embed  # noqa: E402


def _img(seed) -> Path:
    """라벨 전 후보는 face_pool/unlabeled/, 라벨된 얼굴은 face_pool/img/."""
    p = FACE_POOL_DIR / "img" / f"{seed}.jpg"
    return p if p.exists() else FACE_POOL_DIR / "unlabeled" / f"{seed}.jpg"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ref-video")
    ap.add_argument("--ref-seeds", default="")
    ap.add_argument("--top", type=int, default=192)
    args = ap.parse_args()

    cands = {c["seed"]: c for c in json.loads((FACE_POOL_DIR / "candidates.json").read_text())}
    labeled = {lab["seed"] for lab in json.loads((FACE_POOL_DIR / "labels.json").read_text())}
    models = get_models()

    refs = []
    if args.ref_video:
        cap = cv2.VideoCapture(args.ref_video)
        n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 1
        for i in np.linspace(0, n - 1, 12).astype(int):
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(i))
            ok, f = cap.read()
            if ok:
                refs += [arcface_embed(f, r) for r in models.detect(f)]
    for s in filter(None, args.ref_seeds.split(",")):
        img = cv2.imread(str(_img(s)))
        refs.append(arcface_embed(img, np.asarray(cands[int(s)]["face_row"], np.float32)))
    refs = [r for r in refs if r is not None]
    if not refs:
        sys.exit("기준 얼굴을 찾지 못했어요(--ref-video 또는 --ref-seeds).")
    ref = np.mean(refs, axis=0)
    ref /= np.linalg.norm(ref)

    scored = []
    for seed, c in cands.items():
        if seed in labeled:
            continue
        img = cv2.imread(str(_img(seed)))
        e = arcface_embed(img, np.asarray(c["face_row"], np.float32))
        scored.append((float(np.dot(e, ref)), seed))
    scored.sort(reverse=True)
    top = scored[: args.top]
    print(f"미라벨 {len(scored)}개 중 상위 {len(top)}개 (유사도 {top[0][0]:.2f} ~ {top[-1][0]:.2f})")

    out = FACE_POOL_DIR / "review"
    out.mkdir(exist_ok=True)
    for old in out.glob("*.jpg"):
        old.unlink()
    per = 48
    for p in range(0, len(top), per):
        tiles = []
        for _, seed in top[p:p + per]:
            t = cv2.resize(cv2.imread(str(_img(seed))), (150, 150))
            cv2.rectangle(t, (0, 0), (46, 20), (0, 0, 0), -1)
            cv2.putText(t, str(seed), (3, 15), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
            tiles.append(t)
        while len(tiles) % 8:
            tiles.append(np.zeros_like(tiles[0]))
        rows = [np.hstack(tiles[i:i + 8]) for i in range(0, len(tiles), 8)]
        cv2.imwrite(str(out / f"review_{p // per}.jpg"), np.vstack(rows))
    print("시트:", sorted(x.name for x in out.glob("*.jpg")))


if __name__ == "__main__":
    main()
