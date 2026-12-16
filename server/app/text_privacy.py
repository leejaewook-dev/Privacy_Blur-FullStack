"""민감 텍스트(개인정보 글자) 찾기·가리기 — 선행 연구(Privacy_Blur improved.py)의 EasyOCR + 정규식 규칙을 옮김.

- OCR: 연구와 같은 EasyOCR(['ko','en']). CPU라 매 프레임 대신 OCR_EVERY 프레임마다 읽고
  (어두운 영상은 저조도 보정한 프레임으로 읽음), 찾은 글자 영역은 앞뒤 OCR_EVERY 프레임 동안 블러로 가린다.
- 판정: 연구 정규식을 앱의 6가지 유형(이름·주소·연락처·계좌번호·차량번호·주민등록번호)으로 나눴다.
  형식이 분명한 것(주민번호·휴대폰·이메일·계좌 형식·동호수 등)은 바로 가리고,
  넓게 걸리는 규칙(숫자-숫자, 9~14자리 숫자, '~동/~로'로 끝나는 말, 학교·회사)은
  일단 가린 뒤 "확인 필요"로 올려 사용자가 풀 수 있게 한다.
- 신분증: '주민등록증·운전면허증…' 제목이 보이면 그 카드 위의 글자(이름·주민번호·주소 등)는
  형식과 상관없이 모두 가린다(이름 줄에는 '이름:' 같은 표시가 없어 규칙만으로는 못 찾기 때문).
  신분증 사진(카드 안의 작은 얼굴)도 함께 가린다(카드를 옆으로 들면 얼굴 단계가 못 찾고, 본인 신분증이면 등록자로 남기 때문).
- 주민번호는 OCR이 숫자를 비슷한 영문자로 읽어도(9→g, 0→O·u, 1→l·I) 앞 6자리-뒤 7자리 모양이면 찾고,
  같은 줄에서 따로 읽힌 조각('900101-' + '1234567')은 합쳐서도 본다.
- 글자 상자가 대부분 세로로 길면(카드를 옆으로 들고 찍음) 프레임을 90도씩 돌려 읽어 보고 잘 읽히는 방향을 쓴다.
- (선택) PB_LLM_TEXT=1 이고 Claude API 자격 증명이 있으면 애매한 글자만 Claude에 보내 한 번 더 판단한다
  (영상·이미지는 보내지 않고 OCR 글자만).
"""
from __future__ import annotations

import difflib
import logging
import os
import re
import threading
from collections import defaultdict
from pathlib import Path
from typing import Callable, Literal

import cv2
import numpy as np
from pydantic import BaseModel

from .lowlight import build_det_input

log = logging.getLogger("text_privacy")

OCR_EVERY = int(os.getenv("PB_OCR_EVERY", "10"))          # 몇 프레임마다 OCR 할지
OCR_MAX_SIDE = int(os.getenv("PB_OCR_MAX_SIDE", "1280"))  # 글자 '찾기' 입력 긴 변(속도). '읽기'는 원본 해상도로
MIN_CONF_SURE = 0.10    # 형식이 분명한 규칙의 최소 OCR 신뢰도
MIN_CONF_MAYBE = 0.30   # 넓은 규칙은 잘못 읽은 글자를 줄이려고 더 높게
LLM_ON = os.getenv("PB_LLM_TEXT", "0").lower() in ("1", "true")
LLM_MODEL = os.getenv("PB_LLM_MODEL", "claude-opus-5-5")

TEXT_TYPES = ("name", "address", "phone", "account", "plate", "rrn")
TYPE_LABEL = {"name": "이름", "address": "주소", "phone": "연락처", "account": "계좌번호",
              "plate": "차량번호", "rrn": "주민등록번호", "photo": "신분증 사진"}
PHOTO_MAX = 10  # 신분증 사진으로 볼 얼굴 높이 상한(제목 글자 높이 × 이 값). 카드를 든 사람의 실제 얼굴은 훨씬 커서 빠진다

# 자동차 번호판에 쓰는 한글(동·호처럼 주소 글자와 헷갈리지 않게)
_PLATE = "가나다라마거너더러머버서어저고노도로모보소오조구누두루무부수우주아바사자배하허호"

# (유형, 정규식, 확실 여부) — 공백을 뺀 글자에 적용하고, 위에서부터 먼저 걸린 규칙을 쓴다.
# 연구 코드 규칙 11개를 모두 포함하고, 휴대폰(구분자 없음)·유선전화·차량번호·도로명은 추가했다.
_RULES = [
    ("rrn", r"\d{6}-\d{7}", True),                                          # 연구: 주민등록번호
    ("phone", r"01[0-9]-?\d{3,4}-?\d{4}", True),                            # 연구: 휴대폰(+구분자 없음)
    ("phone", r"[a-zA-Z0-9_.+-]{2,}@[a-zA-Z0-9-]{2,}(\.[a-zA-Z0-9-.]+)?", True),  # 연구: 이메일(OCR이 점을 자주 빠뜨려 점은 선택)
    ("phone", r"0\d{1,2}-\d{3,4}-\d{4}", True),                             # 유선전화
    ("account", r"\d{2,4}-\d{2,4}-\d{4,7}", True),                          # 연구: 계좌번호 형식
    ("address", r"\d{1,4}동\d{1,4}호", True),                                # 동·호수
    ("plate", r"\d{2,3}[" + _PLATE + r"]\d{4}", True),                        # 차량번호
    ("address", r"[가-힣]{2,20}(아파트|빌라|주택|맨션|오피스텔|연립)", True),  # 연구: 건물명
    ("address", r"[가-힣]+(로|길)\d{1,4}", True),                            # 도로명 + 건물번호
    ("name", r"(이름|성명)[:：]?[가-힣]{2,4}", True),                         # 연구: 이름 표기
    # ---- 넓게 걸리는 연구 규칙: 일단 가리고 확인 필요 ----
    ("account", r"\d{9,14}", False),                                         # 연구: 긴 숫자
    ("address", r"\d{1,4}동|\d{1,4}호", False),                              # 연구: 동/호
    ("address", r"\d{1,4}-\d{1,4}", False),                                  # 연구: 번지
    ("address", "PLACE", False),                                             # 연구: 지명(아래 _PLACE)
    ("name", r"(대학교|중학교|고등학교|회사|직장|소속)", False),                # 연구: 소속
]
_COMPILED = [(t, None if p == "PLACE" else re.compile(p), s) for t, p, s in _RULES]

# 연구 지명 규칙([가-힣]+[시군구동읍면로길])은 공백을 빼고 아무 데서나 찾으면 '영업시간·자동차'처럼
# 일반 단어에 너무 많이 걸려서, 어절이 그 글자로 끝날 때만(강남구·역삼동·테헤란로) 본다.
_PLACE = re.compile(r"[가-힣]{1,10}(시|군|구|동|읍|면|로|길)")
_PLACE_STOP = {"다시", "그대로", "마음대로", "운동", "자동", "수동", "활동", "행동", "이동", "감동",
               "입구", "출구", "친구", "연구", "도구", "가구", "요구", "기구", "필수", "거리", "자리", "요리",
               "소리", "관리", "처리", "정리", "우리", "머리", "유리", "오리", "도로", "앞으로", "뒤로", "새로"}


def _has_place(text: str) -> bool:
    return any(_PLACE.fullmatch(w) and w not in _PLACE_STOP for w in re.split(r"[\s,.:/()·]+", text))


# 개인정보가 아닌데 숫자 규칙에 걸리기 쉬운 것(날짜·시각)은 통째로 제외
_IGNORE = re.compile(r"\d{2,4}[-./]\d{1,2}[-./]\d{1,2}\.?|\d{1,2}:\d{2}(:\d{2})?")

# OCR이 하이픈으로 읽기 쉬운 기호들(한글 'ㅡ', 한자 '一', 긴 줄표 등)
_DASH = "·‐‑‒–—―−_=ㅡ一ー"


def normalize(text: str) -> str:
    """공백 제거 + OCR이 하이픈을 다른 기호로 읽은 경우 보정(010—1234—5678 → 010-1234-5678).
    점(.)은 날짜·소수와 헷갈려 바꾸지 않고, 휴대폰 3묶음일 때만 하이픈으로 본다."""
    s = text.replace(" ", "")
    s = re.sub(r"(?<=\d)[" + _DASH + r"](?=\d)", "-", s)  # 물결(~)은 범위(10:00~22:00)라 바꾸지 않음
    return re.sub(r"(01\d)\.(\d{3,4})\.(\d{4})", r"\1-\2-\3", s)


# OCR이 숫자를 비슷한 영문자로 읽는 경우(9→g, 0→O·u, 1→l·I …) — 주민번호 모양 확인에만 쓴다
_DIGIT_LIKE = str.maketrans({"O": "0", "o": "0", "Q": "0", "D": "0", "U": "0", "u": "0",
                             "I": "1", "l": "1", "i": "1", "L": "1", "|": "1", "!": "1",
                             "Z": "2", "z": "2", "S": "5", "s": "5", "B": "8", "G": "6", "b": "6",
                             "g": "9", "q": "9", "T": "7"})
_RRN_LOOSE = re.compile(r"(?<![0-9A-Za-z|!])([0-9A-Za-z|!]{6})([-~" + _DASH + r"]?)([0-9A-Za-z|!]{7})(?![0-9A-Za-z|!])")


def _birth_ok(d6: str) -> bool:
    return 1 <= int(d6[2:4]) <= 12 and 1 <= int(d6[4:6]) <= 31


def _rrn_like(s: str) -> tuple[str, bool] | None:
    """주민등록번호 모양(앞 6자리-뒤 7자리). 숫자 몇 개를 영문자로 잘못 읽어도 찾는다.
    구분 기호가 있으면 확실, 없는 13자리 숫자는 생년월일·성별 자리가 맞을 때만 '확인 필요'."""
    for m in _RRN_LOOSE.finditer(s):
        a, dash, b = m.groups()
        da, db = a.translate(_DIGIT_LIKE), b.translate(_DIGIT_LIKE)
        if not (da + db).isdigit():
            continue
        real = sum(ch.isdigit() for ch in a + b)
        if dash and real >= 7 and sum(ch.isdigit() for ch in b) >= 5:
            return "rrn", True
        if not dash and real == 13 and _birth_ok(da) and db[0] in "12345678":
            return "rrn", False
    return None


def classify(text: str) -> tuple[str, bool] | None:
    """(유형, 확실 여부). 개인정보로 보이지 않으면 None."""
    s = normalize(text)
    if _IGNORE.fullmatch(s):
        return None
    rrn = _rrn_like(s)
    if rrn:
        return rrn
    for typ, pat, sure in _COMPILED:
        if (_has_place(text) if pat is None else pat.search(s)):
            return typ, sure
    return None


def is_sensitive_text(text: str) -> bool:
    """연구 코드와 같은 이름의 판정 함수."""
    return classify(text) is not None


def display(text: str) -> str:
    """확인 화면용: 숫자는 뒤쪽 절반을 *로 가린다(010-12**-56**)."""
    t = re.sub(r"\d+", lambda m: m.group()[: (len(m.group()) + 1) // 2] + "*" * (len(m.group()) // 2), text)
    t = re.sub(r"([A-Za-z0-9._%+-]{2})[A-Za-z0-9._%+-]*@", r"\1***@", t)  # 이메일 앞부분
    return t if len(t) <= 24 else t[:23] + "…"


# ---------------- OCR ----------------

_reader = None
_lock = threading.Lock()


def get_reader():
    global _reader
    with _lock:
        if _reader is None:
            import easyocr  # torch를 불러와 무거우므로 글자 가리기를 켠 작업에서만 불러온다

            _reader = easyocr.Reader(["ko", "en"], gpu=False, verbose=False)
    return _reader


def _same_text(a: dict, b_key: str, b_type: str) -> bool:
    return a["type"] == b_type and difflib.SequenceMatcher(None, a["key"], b_key).ratio() >= 0.8


def _box(poly) -> tuple[float, float, float, float]:
    p = np.asarray(poly, np.float32).reshape(-1, 2)
    return float(p[:, 0].min()), float(p[:, 1].min()), float(p[:, 0].max()), float(p[:, 1].max())


def _iou(a, b) -> float:
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    inter = w * h
    return inter / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter)


def _same_place(a: dict, b_type: str, poly, idx: int) -> bool:
    """같은 자리에서 이어서 보이는 글자 — OCR이 프레임마다 조금씩 다르게 읽어도 하나로 묶는다."""
    if a["type"] != b_type or not a["hits"]:
        return False
    f, p = a["hits"][-1]
    return idx - f <= 3 * OCR_EVERY and _iou(_box(p), _box(poly)) >= 0.3


# ---------------- 신분증 문맥·줄 합치기 ----------------

# 이 제목이 보이면 그 카드 위의 글자는 형식과 상관없이 모두 가린다
_ID_TITLES = ("주민등록증", "운전면허증", "외국인등록증", "장애인등록증", "국가유공자증", "청소년증",
              "학생증", "사원증", "공무원증", "여권", "PASSPORT")
_DATE = re.compile(r"\d{2,4}[-./]\d{1,2}[-./]\d{1,2}\.?")


def _is_id_title(text: str) -> bool:
    s = re.sub(r"[^가-힣A-Za-z]", "", text).upper()
    for t in _ID_TITLES:
        if s == t:
            return True
        if len(t) >= 4 and ((t in s and len(s) <= len(t) + 4)
                            or difflib.SequenceMatcher(None, s, t).ratio() >= 0.8):
            return True
    return False


def _id_field_type(text: str, allow_name: bool) -> str | None:
    """신분증 위 글자 한 줄의 유형. 발급일·기호 조각은 None(가리지 않음)."""
    s = normalize(text)
    hangul = re.search(r"[가-힣]", s)
    digits = sum(ch.isdigit() for ch in s)
    if not re.search(r"[0-9가-힣A-Za-z]", s) or _DATE.fullmatch(s) or (not hangul and digits <= 4 and not allow_name):
        return None
    if not hangul and digits <= 8 and re.match(r"(19|20)\d{2}", s):
        return None  # 발급일을 잘못 읽은 것('2015 S10', '2015 810')
    hit = classify(text)
    if hit and hit[1] and hit[0] != "name":
        return hit[0]  # 형식으로 알 수 있는 것(주민번호·동호수·도로명 등)
    if not hangul and digits >= 6 and len(re.sub(r"[^0-9A-Za-z]", "", s)) >= 11:
        return "rrn"  # 주민번호·면허번호 같은 긴 번호(OCR이 망가뜨려 형식이 안 맞아도)
    if allow_name and (hangul or re.search(r"[A-Za-z]", s)):
        return "name"  # 이름 줄('홍길동'처럼 '~동'으로 끝나 지명 규칙에 걸려도 이름으로)
    return "address"  # 그 밖의 카드 글자(주소 줄, 발급 기관)


def _inside(box, region) -> bool:
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    return region[0] <= cx <= region[2] and region[1] <= cy <= region[3]


def _lines(boxes: list[dict]) -> list[list[dict]]:
    """같은 줄에 가깝게 붙은 조각끼리 묶는다(조각이 2개 이상인 줄만)."""
    lines: list[list[dict]] = []
    for b in sorted(boxes, key=lambda b: b["box"][0]):
        x1, y1, x2, y2 = b["box"]
        for ln in lines:
            px1, py1, px2, py2 = ln[-1]["box"]
            h, ph = y2 - y1, py2 - py1
            if abs((y1 + y2) / 2 - (py1 + py2) / 2) <= 0.5 * min(h, ph) and \
                    -0.5 * max(h, ph) <= x1 - px2 <= 1.5 * max(h, ph):
                ln.append(b)
                break
        else:
            lines.append([b])
    return [ln for ln in lines if len(ln) > 1]


def _union_poly(boxes: list[dict]) -> list[list[float]]:
    x1, y1 = min(b["box"][0] for b in boxes), min(b["box"][1] for b in boxes)
    x2, y2 = max(b["box"][2] for b in boxes), max(b["box"][3] for b in boxes)
    return [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]


def _boxes(results) -> list[dict]:
    return [{"poly": np.asarray(bb, np.float32).reshape(-1, 2).tolist(), "text": t, "conf": float(c),
             "box": _box(bb)} for bb, t, c in results]


def _id_cards(boxes: list[dict]) -> list[tuple[dict, tuple, float]]:
    """신분증 제목 상자마다 (제목 상자, 카드가 있을 범위, 제목 글자 높이). 범위는 제목 아래·옆으로 카드 크기만큼 넉넉히."""
    out = []
    for t in boxes:
        if _is_id_title(t["text"]):
            x1, y1, x2, y2 = t["box"]
            h, cx = max(1.0, y2 - y1), (x1 + x2) / 2
            out.append((t, (cx - 15 * h, y1 - 2 * h, cx + 22 * h, y1 + 15 * h), h))
    return out


def frame_candidates(results) -> list[dict]:
    """한 프레임의 OCR 결과 [(bbox, 글자, 신뢰도)] → 가릴 후보 [{type, sure, text, conf, poly, ctx}].
    ctx=True는 신분증 문맥으로 찾은 글자(신뢰도가 낮아도 가림)."""
    boxes = _boxes(results)
    out: list[dict] = []
    used: set[int] = set()
    # 1) 신분증: 제목 아래·옆으로 카드 크기만큼(제목 글자 높이 기준) 넉넉히 본다
    cards = _id_cards(boxes)
    titles = [t for t, _, _ in cards]
    for t, region, _ in cards:
        y1 = t["box"][1]
        on_card = sorted((b for b in boxes if b not in titles and id(b) not in used and _inside(b["box"], region)),
                         key=lambda b: b["box"][1])
        # 이름은 제목 아래, 주민번호 줄보다 위에 있는 첫 글자 줄(주민번호를 못 읽었으면 제목 아래 첫 줄)
        rrn_top = min((b["box"][1] for b in on_card if _id_field_type(b["text"], False) == "rrn"), default=float("inf"))
        name_done = False
        for b in on_card:
            typ = _id_field_type(b["text"], allow_name=not name_done and y1 <= b["box"][1] < rrn_top)
            if typ is None:
                continue
            name_done = name_done or typ == "name"
            used.add(id(b))
            out.append({"type": typ, "sure": True, "text": b["text"], "conf": b["conf"], "poly": b["poly"], "ctx": True})
    rest = [b for b in boxes if id(b) not in used]
    # 2) 글자 조각 하나하나
    for b in rest:
        hit = classify(b["text"])
        if hit:
            out.append({"type": hit[0], "sure": hit[1], "text": b["text"], "conf": b["conf"], "poly": b["poly"], "ctx": False})
    # 3) 같은 줄에서 따로 읽힌 조각을 합쳐야만 걸리는 확실한 형식(예: '900101-' + '1234567')
    for line in _lines(rest):
        text = " ".join(b["text"] for b in line)
        hit = classify(text)
        if hit and hit[1] and not any(classify(b["text"]) == hit for b in line):
            out.append({"type": hit[0], "sure": True, "text": text, "conf": min(b["conf"] for b in line),
                        "poly": _union_poly(line), "ctx": False})
    return out


def id_photo_candidates(img: np.ndarray, results) -> list[dict]:
    """신분증 제목이 보이면 그 카드 범위 안의 작은 얼굴(신분증 사진)도 가릴 후보로 낸다.
    카드를 옆으로 들고 찍으면 얼굴 단계가 사진을 못 찾고, 본인 신분증이면 등록자로 보고 남길 수 있어서."""
    cards = _id_cards(_boxes(results))
    if not cards:
        return []
    from .face_models import get_models  # 얼굴 탐지(YuNet)는 신분증이 보일 때만

    out = []
    for f in get_models().detect(img):
        x, y, w, h = (float(v) for v in f[:4])
        cx, cy = x + w / 2, y + h / 2
        if any(r[0] <= cx <= r[2] and r[1] <= cy <= r[3] and h <= PHOTO_MAX * th for _, r, th in cards):
            # 증명사진 칸 크기(머리 위·어깨까지). 예전 0.45씩은 카드 밖까지 덮였다
            l, r, t, b = 0.32 * w, 0.32 * w, 0.40 * h, 0.55 * h
            out.append({"type": "photo", "sure": True, "text": "(신분증 사진)", "conf": float(f[14]), "ctx": True,
                        "poly": [[x - l, y - t], [x + w + r, y - t], [x + w + r, y + h + b], [x - l, y + h + b]]})
    return out


# ---------------- 누운 글자(카드를 옆으로 들고 찍음) ----------------

_ROTATE = {90: cv2.ROTATE_90_CLOCKWISE, 270: cv2.ROTATE_90_COUNTERCLOCKWISE}


def _rotated(img: np.ndarray, rot: int) -> np.ndarray:
    return img if rot == 0 else cv2.rotate(img, _ROTATE[rot])


def _looks_vertical(results) -> bool:
    """세로로 긴 글자 상자가 가로로 긴 상자보다 많으면(글자가 누워 있음) True."""
    tall = wide = 0
    for bb, _, _ in results:
        x1, y1, x2, y2 = _box(bb)
        tall += (y2 - y1) >= 1.5 * (x2 - x1)
        wide += (x2 - x1) >= 1.5 * (y2 - y1)
    return tall >= 3 and tall > wide


def _read_score(results) -> float:
    """잘 읽힌 정도(신뢰도 × 글자 수)."""
    return sum(float(c) * len(t.replace(" ", "")) for _, t, c in results)


def _unrotate(poly, rot: int, w: int, h: int) -> list[list[float]]:
    """돌린 이미지의 좌표 → 원래 이미지(가로 w, 세로 h)의 좌표."""
    p = np.asarray(poly, np.float32).reshape(-1, 2)
    if rot == 90:     # 시계 방향으로 돌렸으면 원래 (x, y)가 (h-1-y, x)에 있다
        p = np.stack([p[:, 1], h - 1 - p[:, 0]], 1)
    elif rot == 270:  # 반시계 방향이면 (y, w-1-x)
        p = np.stack([w - 1 - p[:, 1], p[:, 0]], 1)
    return p.round(1).tolist()


def scan_video(src: Path | str, dark: bool, text_types: list[str],
               progress: Callable[[float], None] | None = None) -> list[dict]:
    """영상에서 민감 텍스트를 찾아 [{id, text, key, type, sure, conf, hits:[[frame, poly]]}]로 돌려준다."""
    wanted = set(text_types) & set(TEXT_TYPES)
    if not wanted:
        return []
    reader = get_reader()
    cap = cv2.VideoCapture(str(src))
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 1
    items: list[dict] = []
    idx = 0
    rot, recheck = 0, 0  # 지금 읽는 방향(0·90·270도)과, 방향을 다시 따져 보기 전까지 남은 OCR 횟수
    while cap.grab():
        if idx % OCR_EVERY == 0:
            ok, frame = cap.retrieve()
            if ok:
                det, _ = build_det_input(frame, dark)  # 어두우면 보정한 프레임으로 읽기(연구와 동일)
                H, W = det.shape[:2]
                # 글자 '찾기'는 긴 변 OCR_MAX_SIDE로 줄여서(속도), '읽기'는 원본 해상도 조각으로 한다
                # (예전처럼 프레임째 줄이면 신분증의 작은 숫자를 영문자로 잘못 읽었다)
                img = _rotated(det, rot)
                res = reader.readtext(img, canvas_size=OCR_MAX_SIDE)
                if recheck > 0:
                    recheck -= 1
                elif _looks_vertical(res):
                    # 글자가 누워 있으면(카드를 옆으로 들고 찍음) 90도씩 돌려 읽어 보고 가장 잘 읽히는 방향을 쓴다
                    tries = {rot: (img, res)}
                    for r in (0, 90, 270):
                        if r not in tries:
                            im = _rotated(det, r)
                            tries[r] = (im, reader.readtext(im, canvas_size=OCR_MAX_SIDE))
                    best = max(tries, key=lambda r: _read_score(tries[r][1]))
                    if best == rot:
                        recheck = 3  # 돌려도 나아지지 않으면(세로 간판 등) 한동안 다시 해 보지 않는다
                    rot = best
                    img, res = tries[rot]
                cands = frame_candidates(res)
                if wanted & {"name", "rrn"}:
                    cands += id_photo_candidates(img, res)
                for c in cands:
                    typ, sure, text, conf = c["type"], c["sure"], c["text"], c["conf"]
                    if typ not in wanted and typ != "photo":
                        continue
                    if not c["ctx"] and conf < (MIN_CONF_SURE if sure else MIN_CONF_MAYBE):
                        continue
                    key = normalize(text)
                    poly = _unrotate(c["poly"], rot, W, H)
                    # 같은 글자를 프레임마다 조금 다르게 읽거나, 같은 자리에서 계속 보이면 하나로 묶는다
                    it = next((x for x in items if _same_text(x, key, typ) or _same_place(x, typ, poly, idx)), None)
                    if it is None:
                        it = {"text": text, "key": key, "type": typ, "sure": sure, "conf": 0.0, "hits": []}
                        items.append(it)
                    if conf > it["conf"]:
                        it.update(text=text, conf=round(float(conf), 3))
                    it["sure"] = it["sure"] or sure
                    it["card"] = it.get("card", False) or bool(c["ctx"])  # 신분증 위 글자면 ●표시로 덮는다
                    it["rot"] = rot  # 글자가 놓인 방향(●표시를 같은 방향으로 그림)
                    it["hits"].append([idx, poly])
            if progress:
                progress(idx / total)
        idx += 1
    cap.release()
    _llm_refine(items)
    items.sort(key=lambda x: x["hits"][0][0])
    for k, it in enumerate(items, 1):
        it["id"] = f"text_{k}"
    return items


# ---------------- (선택) Claude로 애매한 글자 재판단 ----------------

class _Verdict(BaseModel):
    index: int
    personal: bool
    type: Literal["name", "address", "phone", "account", "plate", "rrn", "none"]


class _Verdicts(BaseModel):
    items: list[_Verdict]


_LLM_SYSTEM = (
    "영상에서 OCR로 읽은 글자 목록을 보고, 각 글자가 특정 개인을 알아볼 수 있는 개인정보인지 판단합니다.\n"
    "유형: name(사람 이름, 소속 학교·회사), address(주소, 동·호수, 번지), phone(전화번호, 이메일), "
    "account(계좌·카드번호), plate(차량번호), rrn(주민등록번호).\n"
    "가격, 날짜, 시간, 가게 이름, 일반 단어, 안내문처럼 특정 개인과 이어지지 않는 글자는 personal=false, type=none.\n"
    "OCR 결과라 글자가 조금 틀렸을 수 있습니다. 목록의 모든 번호에 대해 답하세요."
)


def _llm_refine(items: list[dict]) -> None:
    maybe = [it for it in items if not it["sure"]]
    if not (LLM_ON and maybe):
        return
    try:
        import anthropic

        listing = "\n".join(f"{i}. {it['text']}" for i, it in enumerate(maybe))
        resp = anthropic.Anthropic().messages.parse(
            model=LLM_MODEL,
            max_tokens=4000,
            system=_LLM_SYSTEM,
            messages=[{"role": "user", "content": listing}],
            output_format=_Verdicts,
        )
        if resp.stop_reason == "refusal" or resp.parsed_output is None:
            log.warning("LLM이 판단하지 않음(%s) → 정규식 결과 유지", resp.stop_reason)
            return
        for v in resp.parsed_output.items:
            if 0 <= v.index < len(maybe):
                it = maybe[v.index]
                if v.personal and v.type != "none":
                    it.update(type=v.type, sure=True, judge="llm")
                else:
                    it["drop"] = True
        items[:] = [it for it in items if not it.get("drop")]
        log.info("LLM 재판단: 애매 %d건 중 %d건 개인정보", len(maybe), sum(1 for it in maybe if not it.get("drop")))
    except Exception as e:  # noqa: BLE001 - 키가 없거나 네트워크 문제면 정규식 결과 그대로
        log.warning("LLM 판단 실패 → 정규식 결과 유지: %s", e)


# ---------------- 확인 항목·합성 ----------------

def review_items(items: list[dict], fps: float) -> list[dict]:
    """넓은 규칙으로만 걸린 글자 → 확인 필요 항목(기본은 가림)."""
    return [{
        "id": it["id"],
        "kind": "text",
        "time_ms": int(it["hits"][0][0] / fps * 1000),
        "title": display(it["text"]),
        "detail": f"{TYPE_LABEL[it['type']]}일 수도, 일반 글자일 수도 있어요. 일단 가려 두었어요.",
        "text_type": it["type"],
        "decision": "mask",
        "resolved": False,
    } for it in items if not it["sure"]]


GAP_FILL = 4  # 같은 글자를 OCR 몇 번 연속 못 읽어도(흔들림·초점) 그 사이를 이어서 가릴지


def plan_masks(items: list[dict], keep_ids: set[str], total_frames: int, every: int = OCR_EVERY):
    """가릴 글자 → (프레임별 다각형, 유형별 개수, 구간[프레임]). 자세한 정보가 필요하면 plan_covers."""
    by_frame, counts, spans = plan_covers(items, keep_ids, total_frames, every)
    return {f: [c["poly"] for c in cs] for f, cs in by_frame.items()}, counts, spans


def plan_covers(items: list[dict], keep_ids: set[str], total_frames: int, every: int = OCR_EVERY):
    """가릴 글자 → (프레임별 [{poly, type, card, rot}], 유형별 개수, 구간[프레임]). OCR 프레임 앞뒤 every 프레임까지
    가리고, 중간에 몇 번 못 읽은 구간은 앞뒤 위치를 이어서(선형 보간) 가린다."""
    by_frame: dict[int, list] = defaultdict(list)
    counts: dict[str, int] = defaultdict(int)
    spans: list[list[int]] = []
    for it in items:
        if it["id"] in keep_ids:
            continue
        counts[it["type"]] += 1
        hits = sorted(it["hits"], key=lambda h: h[0])
        frames = [f for f, _ in hits]
        spans.append([max(0, min(frames) - every), min(total_frames - 1, max(frames) + every)])
        meta = {"type": it["type"], "card": bool(it.get("card")), "rot": int(it.get("rot", 0))}
        for f, poly in hits:
            for g in range(max(0, f - every), min(total_frames, f + every + 1)):
                by_frame[g].append({"poly": poly, **meta})
        for (f1, p1), (f2, p2) in zip(hits, hits[1:]):
            if 2 * every < f2 - f1 <= GAP_FILL * every:
                a, b = np.asarray(_box(p1), np.float32), np.asarray(_box(p2), np.float32)
                for g in range(f1 + every + 1, min(total_frames, f2 - every)):
                    x1, y1, x2, y2 = (a + (b - a) * (g - f1) / (f2 - f1)).round(1).tolist()
                    by_frame[g].append({"poly": [[x1, y1], [x2, y1], [x2, y2], [x1, y2]], **meta})
    return by_frame, dict(counts), spans


def blur_polygon(img: np.ndarray, polygon, ksize: int = 51) -> None:
    """연구 코드 blur_polygon과 같은 방식(다각형 마스크 + 가우시안 블러)을 글자 주변만 잘라 빠르게."""
    pts = np.asarray(polygon, np.float32).reshape(-1, 2)
    H, W = img.shape[:2]
    x, y, w, h = cv2.boundingRect(pts.astype(np.int32))
    pad = int(max(4, 0.3 * min(w, h)))  # 앞뒤 프레임에서 조금 움직여도 덮이게
    x1, y1, x2, y2 = max(0, x - pad), max(0, y - pad), min(W, x + w + pad), min(H, y + h + pad)
    if x2 <= x1 or y2 <= y1:
        return
    roi = img[y1:y2, x1:x2]
    k = max(ksize, (2 * min(w, h)) | 1)  # 큰 글자도 읽히지 않게 커널을 키움
    blurred = cv2.GaussianBlur(roi, (k, k), 0)
    mask = np.zeros(roi.shape[:2], np.uint8)
    cv2.fillPoly(mask, [(pts - [x1, y1]).astype(np.int32)], 255)
    mask = cv2.dilate(mask, np.ones((2 * pad + 1, 2 * pad + 1), np.uint8))
    roi[mask > 0] = blurred[mask > 0]


# ---------------- 신분증 글자: 모자이크 대신 ●표시 ----------------
# 신분증 위 글자를 크게 흐리면 보기 싫어서, 글자 줄만 카드 바탕색으로 덮고 그 자리에 가림 표시를 그린다.
# 그럴듯한 가짜 번호는 넣지 않는다(결과가 위조 신분증처럼 보이면 안 되므로). 글꼴 없이 원으로 그림.
_DOTS = {"rrn": "●●●●●●-●●●●●●●", "name": "○○○"}
DOT = 0.42  # ● 지름(글자 높이 대비)


def _dot_pattern(typ: str, length: float, thick: float) -> str:
    if typ in _DOTS:
        return _DOTS[typ]
    n = int(max(3, min(24, 0.8 * length / (DOT * 1.5 * thick))))  # 주소 등: 줄 길이의 80%만큼 ●
    return "●" * n


def _draw_dots(patch: np.ndarray, pattern: str, color) -> None:
    """가로로 놓인 patch(높이=글자 높이)에 ●/○/- 를 왼쪽부터 그린다. 길면 줄여서 맞춘다."""
    h, w = patch.shape[:2]
    d = DOT * h                       # 원 지름
    step = 1.5 * d
    need = sum(step if ch != "-" else 0.9 * d for ch in pattern)
    if need > 0.94 * w:
        k = 0.94 * w / need
        d, step = d * k, step * k
    x = max(0.03 * w, 0.06 * h)
    cy = h / 2
    r = max(1.0, d / 2)
    for ch in pattern:
        if ch == "-":
            cv2.line(patch, (int(x + 0.1 * d), int(cy)), (int(x + 0.7 * d), int(cy)), color,
                     max(1, int(0.18 * d)), cv2.LINE_AA)
            x += 0.9 * d
            continue
        c = (int(x + step / 2), int(cy))
        cv2.circle(patch, c, int(round(r)), color, -1 if ch == "●" else max(1, int(0.2 * d)), cv2.LINE_AA)
        x += step


def cover_text(img: np.ndarray, cover: dict) -> None:
    """가릴 글자 하나를 덮는다. 신분증 글자는 바탕색 + ●표시, 그 밖(신분증 사진·거리 글자)은 블러."""
    poly, typ = cover["poly"], cover.get("type")
    if not cover.get("card"):
        blur_polygon(img, poly)
        return
    if typ == "photo":
        _cover_photo(img, poly, int(cover.get("rot", 0)))
        return
    H, W = img.shape[:2]
    x, y, w, h = cv2.boundingRect(np.asarray(poly, np.float32).reshape(-1, 2).astype(np.int32))
    rot = int(cover.get("rot", 0))
    thick = w if rot in (90, 270) else h          # 글자 높이(누운 글자는 가로 폭)
    pad = int(max(3, 0.25 * thick))               # 앞뒤 프레임에서 조금 움직여도 덮이게
    x1, y1, x2, y2 = max(0, x - pad), max(0, y - pad), min(W, x + w + pad), min(H, y + h + pad)
    if x2 - x1 < 4 or y2 - y1 < 4:
        return
    # 바탕색: 상자 바깥 테두리 띠의 중앙값(카드 바탕)
    m = max(2, pad)
    ox1, oy1, ox2, oy2 = max(0, x1 - m), max(0, y1 - m), min(W, x2 + m), min(H, y2 + m)
    ring = img[oy1:oy2, ox1:ox2].reshape(-1, 3)
    inner = np.zeros((oy2 - oy1, ox2 - ox1), bool)
    inner[y1 - oy1:y2 - oy1, x1 - ox1:x2 - ox1] = True
    bg = np.median(ring[~inner.reshape(-1)] if (~inner).any() else ring, axis=0)
    lum = float(bg @ [0.114, 0.587, 0.299])
    ink = (70, 70, 70) if lum > 110 else (225, 225, 225)
    roi = img[y1:y2, x1:x2]
    # 가로로 눕힌 패치에 그리고, 글자 방향대로 돌려 붙인다(_unrotate와 같은 방향 약속)
    ph, pw = (x2 - x1, y2 - y1) if rot in (90, 270) else (y2 - y1, x2 - x1)
    patch = np.empty((ph, pw, 3), np.uint8)
    patch[:] = bg.astype(np.uint8)
    _draw_dots(patch, _dot_pattern(typ, pw, ph), ink)
    if rot == 90:      # 읽을 때 시계 방향으로 돌렸으니 반시계로 되돌림
        patch = cv2.rotate(patch, cv2.ROTATE_90_COUNTERCLOCKWISE)
    elif rot == 270:
        patch = cv2.rotate(patch, cv2.ROTATE_90_CLOCKWISE)
    # 바깥 여백만 살짝 섞어 경계가 덜 튀게, 글자 상자 자리는 완전히 덮음
    q = max(1, pad // 2)
    a = np.zeros(roi.shape[:2], np.float32)
    a[q:roi.shape[0] - q, q:roi.shape[1] - q] = 1.0
    a = cv2.GaussianBlur(a, (2 * q + 1, 2 * q + 1), 0)
    a[max(0, y - y1):y + h - y1, max(0, x - x1):x + w - x1] = 1.0
    a = a[..., None]
    roi[:] = (patch * a + roi * (1 - a)).astype(np.uint8)


def _cover_photo(img: np.ndarray, poly, rot: int) -> None:
    """신분증 사진 자리를 회색 칸 + 사람 모양으로 덮는다(크게 흐린 덩어리 대신)."""
    H, W = img.shape[:2]
    x, y, w, h = cv2.boundingRect(np.asarray(poly, np.float32).reshape(-1, 2).astype(np.int32))
    x1, y1, x2, y2 = max(0, x), max(0, y), min(W, x + w), min(H, y + h)
    if x2 - x1 < 6 or y2 - y1 < 6:
        return
    ph, pw = (x2 - x1, y2 - y1) if rot in (90, 270) else (y2 - y1, x2 - x1)
    patch = np.empty((ph, pw, 3), np.uint8)
    patch[:] = (205, 205, 205)
    s = min(pw, ph * 0.8)
    cx = pw / 2
    cv2.circle(patch, (int(cx), int(ph * 0.42)), int(s * 0.21), (165, 165, 165), -1, cv2.LINE_AA)       # 머리
    cv2.ellipse(patch, (int(cx), int(ph * 1.02)), (int(s * 0.44), int(ph * 0.34)), 0, 180, 360,
                (165, 165, 165), -1, cv2.LINE_AA)                                                          # 어깨
    if rot == 90:
        patch = cv2.rotate(patch, cv2.ROTATE_90_COUNTERCLOCKWISE)
    elif rot == 270:
        patch = cv2.rotate(patch, cv2.ROTATE_90_CLOCKWISE)
    img[y1:y2, x1:x2] = patch
