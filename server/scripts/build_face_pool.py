"""가상 얼굴 풀 만들기 (StyleGAN2 FFHQ로 미리 생성).

    python scripts/build_face_pool.py --count 120
    python scripts/build_face_pool.py --start 120 --count 780 --append   # 기존 풀에 추가

1) 시드 0..N-1로 얼굴 생성
2) 자동 필터: 얼굴 정확히 1개 · 정면 · 좌우 조명 균일 · 충분한 크기
3) face_pool/img/<seed>.jpg + face_pool/candidates.json(랜드마크·임베딩·조명 점수)
4) 사람이 보고 라벨을 다는 밀착 시트(face_pool/sheets/*.jpg)

라벨(성별·나이·사용 여부)은 face_pool/labels.json에 적는다. 서버는 labels.json에서
ok=true인 얼굴만 쓴다. 생성 얼굴은 실존 인물이 아니다.
"""
import argparse
import json
import pickle
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.config import FACE_POOL_DIR, STYLEGAN_CODE_DIR, STYLEGAN_PKL  # noqa: E402
from app.face_models import get_models  # noqa: E402
from app.face_synth import frontal_enough  # noqa: E402

SIZE = 512


def lighting_ratio(img: np.ndarray, lm: np.ndarray) -> float:
    """좌우 뺨 밝기 비(1에 가까울수록 고른 조명)."""
    L = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)[..., 0].astype(np.float32)
    le, re, nose, lmo, rmo = lm
    d = np.linalg.norm(re - le)
    r = int(d * 0.18)

    def patch(p):
        x, y = int(p[0]), int(p[1])
        return float(L[max(0, y - r):y + r, max(0, x - r):x + r].mean())

    left = patch((le + lmo) / 2 - [d * 0.15, 0])
    right = patch((re + rmo) / 2 + [d * 0.15, 0])
    return max(left, right) / max(min(left, right), 1.0)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", type=int, default=120)
    ap.add_argument("--start", type=int, default=0)
    ap.add_argument("--append", action="store_true", help="기존 candidates.json에 이어 붙이기")
    ap.add_argument("--psi", type=float, default=0.6)
    args = ap.parse_args()

    import torch

    sys.path.insert(0, str(STYLEGAN_CODE_DIR))
    with open(STYLEGAN_PKL, "rb") as f:
        G = pickle.load(f)["G_ema"].eval().float()

    img_dir = FACE_POOL_DIR / "img"
    sheet_dir = FACE_POOL_DIR / "sheets"
    img_dir.mkdir(parents=True, exist_ok=True)
    sheet_dir.mkdir(parents=True, exist_ok=True)
    models = get_models()

    cand_path = FACE_POOL_DIR / "candidates.json"
    cands = json.loads(cand_path.read_text()) if args.append and cand_path.exists() else []
    have = {c["seed"] for c in cands}
    new = []
    for seed in range(args.start, args.start + args.count):
        if seed in have:
            continue
        z = torch.from_numpy(np.random.RandomState(seed).randn(1, G.z_dim)).float()
        with torch.no_grad():
            out = G(z, None, truncation_psi=args.psi, noise_mode="const", force_fp32=True)
        rgb = (out.permute(0, 2, 3, 1) * 127.5 + 128).clamp(0, 255).to(torch.uint8)[0].numpy()
        img = cv2.resize(cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR), (SIZE, SIZE), interpolation=cv2.INTER_AREA)
        faces = models.detect(img)
        reason = None
        if len(faces) != 1:
            reason = f"faces={len(faces)}"
        else:
            lm = faces[0][4:14].reshape(5, 2)
            light = lighting_ratio(img, lm)
            if not frontal_enough(lm):
                reason = "not frontal"
            elif light > 1.25:
                reason = f"uneven light {light:.2f}"
        if reason:
            print(f"seed {seed}: 제외 ({reason})")
            continue
        cv2.imwrite(str(img_dir / f"{seed}.jpg"), img, [cv2.IMWRITE_JPEG_QUALITY, 92])
        new.append({
            "seed": seed,
            "face_row": faces[0].round(3).tolist(),
            "embedding": models.embed(img, faces[0]).round(5).tolist(),
            "light_ratio": round(light, 3),
        })
        print(f"seed {seed}: 후보 (조명 {light:.2f})")

        if len(new) % 50 == 0:  # 중간 저장
            cand_path.write_text(json.dumps(cands + new))
    cands += new
    cand_path.write_text(json.dumps(cands))

    # 라벨링용 밀착 시트(새로 만든 것만, 한 장에 20개, 번호 = 시드)
    first_sheet = len(list(sheet_dir.glob("sheet_*.jpg"))) if args.append else 0
    for s in range(0, len(new), 20):
        tiles = []
        for c in new[s:s + 20]:
            t = cv2.resize(cv2.imread(str(img_dir / f"{c['seed']}.jpg")), (180, 180))
            cv2.rectangle(t, (0, 0), (52, 24), (0, 0, 0), -1)
            cv2.putText(t, str(c["seed"]), (4, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1)
            tiles.append(t)
        while len(tiles) % 5:
            tiles.append(np.zeros_like(tiles[0]))
        rows = [np.hstack(tiles[i:i + 5]) for i in range(0, len(tiles), 5)]
        cv2.imwrite(str(sheet_dir / f"sheet_{first_sheet + s // 20}.jpg"), np.vstack(rows))
    print(f"새 후보 {len(new)}개 (전체 {len(cands)}개)")


if __name__ == "__main__":
    main()
