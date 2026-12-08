"""민감 텍스트 가리기 평가(합성 카드 영상).

가짜 개인정보·일반 글자를 카드에 그린 영상을 만들어(밝은/어두운 두 벌),
text_privacy.scan_video로 찾은 결과를 카드 단위로 채점한다.
어두운 영상은 저조도 보정(연구 코드) 켬/끔을 비교한다.

  python -X utf8 scripts/eval_text_privacy.py            # data/text_eval/ 에 영상·결과 저장
  python -X utf8 scripts/eval_text_privacy.py --quick    # 카드 일부만(빠른 확인)

결과: data/text_eval_result.json, 예시 이미지 data/text_eval/sample_*.jpg
모든 값은 지어낸 가짜 정보다.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import text_privacy as tp  # noqa: E402
from app.lowlight import video_brightness_probe  # noqa: E402

FONT = "C:/Windows/Fonts/malgun.ttf" if Path("C:/Windows/Fonts/malgun.ttf").exists() else None
W, H, FPS, SEC = 1280, 720, 30, 1.0

# (글자, 정답 유형 또는 None=개인정보 아님)
CARDS = [
    ("연락처 010-2345-6789", "phone"),
    ("010 9876 5432", "phone"),
    ("hong.gildong@example.com", "phone"),
    ("TEL 02-345-6789", "phone"),
    ("주민등록번호 900101-1234567", "rrn"),
    ("850315-2345678", "rrn"),
    ("국민은행 123-45-6789012", "account"),
    ("신한 110-234-567890", "account"),
    ("12가 3456", "plate"),
    ("123나 4567", "plate"),
    ("서울특별시 강남구 테헤란로 123", "address"),
    ("래미안아파트 101동 1203호", "address"),
    ("경기도 성남시 분당구", "address"),
    ("이름: 홍길동", "name"),
    ("성명 김민수", "name"),
    ("한국대학교 3학년", "name"),
    ("1234567890123", "account"),
    ("영업시간 10:00~22:00", None),
    ("가격 12,000원", None),
    ("OPEN", None),
    ("감사합니다", None),
    ("2026.12.08", None),
    ("WELCOME", None),
    ("할인 30%", None),
    ("카페 라떼", None),
    ("주차 금지", None),
    ("오늘의 메뉴", None),
    ("운동장 가는 길", None),
    ("자동차 정비", None),
    ("다시 오세요", None),
]


def render_card(text: str, rng: random.Random) -> tuple[np.ndarray, tuple[int, int]]:
    bg = np.zeros((H, W, 3), np.uint8)
    c1, c2 = np.array([rng.randint(60, 200) for _ in range(3)]), np.array([rng.randint(60, 200) for _ in range(3)])
    for y in range(H):
        bg[y] = (c1 * (1 - y / H) + c2 * (y / H)).astype(np.uint8)
    img = Image.fromarray(bg)
    d = ImageDraw.Draw(img)
    font = ImageFont.truetype(FONT, rng.randint(44, 64)) if FONT else ImageFont.load_default()
    tw, th = d.textbbox((0, 0), text, font=font)[2:]
    x, y = rng.randint(60, max(61, W - tw - 120)), rng.randint(80, H - th - 120)
    d.rounded_rectangle([x - 30, y - 24, x + tw + 30, y + th + 30], 14, fill=(246, 244, 238))
    d.text((x, y), text, font=font, fill=(25, 25, 30))
    return cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2BGR), (x, y)


def make_video(path: Path, cards, dark: bool, seed: int = 7) -> list[tuple[int, int]]:
    rng = random.Random(seed)
    nrng = np.random.default_rng(seed)
    vw = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), FPS, (W, H))
    spans, f = [], 0
    n = int(FPS * SEC)
    for text, _ in cards:
        base, _ = render_card(text, rng)
        dx, dy = rng.uniform(-1.5, 1.5), rng.uniform(-1, 1)  # 카메라가 조금 움직이는 느낌
        spans.append((f, f + n - 1))
        for i in range(n):
            M = np.float32([[1, 0, dx * i], [0, 1, dy * i]])
            fr = cv2.warpAffine(base, M, (W, H), borderMode=cv2.BORDER_REFLECT)
            if dark:  # 저조도: 노출 부족 + 센서 노이즈
                fr = fr.astype(np.float32) * 0.22 + nrng.normal(0, 3.0, fr.shape)
                fr = np.clip(fr, 0, 255).astype(np.uint8)
            vw.write(fr)
            f += 1
    vw.release()
    return spans


def score(items, cards, spans) -> dict:
    tp_ = fp = fn = tn = type_ok = sure_pos = 0
    rows = []
    for (text, gt), (a, b) in zip(cards, spans):
        found = [it for it in items if any(a <= f <= b for f, _ in it["hits"])]
        flagged = bool(found)
        types = sorted({it["type"] for it in found})
        if gt and flagged:
            tp_ += 1
            type_ok += int(gt in types)
            sure_pos += int(any(it["sure"] for it in found))
        elif gt:
            fn += 1
        elif flagged:
            fp += 1
        else:
            tn += 1
        rows.append({"text": text, "gt": gt, "flagged": flagged, "types": types,
                     "ocr": [it["text"] for it in found]})
    prec = tp_ / (tp_ + fp) if tp_ + fp else 0.0
    rec = tp_ / (tp_ + fn) if tp_ + fn else 0.0
    return {
        "tp": tp_, "fp": fp, "fn": fn, "tn": tn,
        "precision": round(prec, 3), "recall": round(rec, 3),
        "f1": round(2 * prec * rec / (prec + rec), 3) if prec + rec else 0.0,
        "type_accuracy": round(type_ok / tp_, 3) if tp_ else None,
        "auto_masked_share": round(sure_pos / tp_, 3) if tp_ else None,  # 확인 없이 바로 가린 비율
        "rows": rows,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    args = ap.parse_args()
    cards = CARDS[::3] if args.quick else CARDS
    out_dir = ROOT / "data" / "text_eval"
    out_dir.mkdir(parents=True, exist_ok=True)
    result: dict = {"cards": len(cards), "positives": sum(1 for _, g in cards if g),
                    "ocr_every": tp.OCR_EVERY, "fps": FPS, "sec_per_card": SEC}
    all_types = list(tp.TEXT_TYPES)
    tp.get_reader()  # 모델 로딩 시간은 빼고 잰다

    for name, dark, enh in [("bright", False, False), ("dark_raw", True, False), ("dark_enh", True, True)]:
        vid = out_dir / f"{'dark' if dark else 'bright'}.mp4"
        if not vid.exists() or name != "dark_enh":
            spans = make_video(vid, cards, dark)
        probe = video_brightness_probe(vid)
        t0 = time.time()
        items = tp.scan_video(vid, enh, all_types)
        sec = time.time() - t0
        r = score(items, cards, spans)
        r.update(scan_sec=round(sec, 1), video_sec=round(len(cards) * SEC, 1), probe=probe)
        result[name] = r
        print(f"{name:9s} P={r['precision']:.3f} R={r['recall']:.3f} F1={r['f1']:.3f} "
              f"type={r['type_accuracy']} auto={r['auto_masked_share']} probe_dark={probe['dark']} "
              f"{sec:.0f}s", flush=True)
        if name in ("bright", "dark_enh"):  # 보고서용 예시(전/후)
            cap = cv2.VideoCapture(str(vid))
            a, b = spans[0]
            cap.set(cv2.CAP_PROP_POS_FRAMES, a + 5)
            ok, fr = cap.read()
            cap.release()
            if ok:
                by_frame, _, _ = tp.plan_masks(items, set(), spans[-1][1] + 1)
                after = fr.copy()
                for poly in by_frame.get(a + 5, ()):
                    tp.blur_polygon(after, poly)
                cv2.imwrite(str(out_dir / f"sample_{name}.jpg"), np.hstack([fr, after]))

    (ROOT / "data" / "text_eval_result.json").write_text(json.dumps(result, ensure_ascii=False, indent=1),
                                                         encoding="utf-8")
    print("saved", ROOT / "data" / "text_eval_result.json")


if __name__ == "__main__":
    main()
