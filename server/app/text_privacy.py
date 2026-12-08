"""민감 텍스트(개인정보 글자) 찾기·가리기 — 선행 연구(Privacy_Blur improved.py)의 EasyOCR + 정규식 규칙을 옮김.

- OCR: 연구와 같은 EasyOCR(['ko','en']). CPU라 매 프레임 대신 OCR_EVERY 프레임마다 읽고
  (어두운 영상은 저조도 보정한 프레임으로 읽음), 찾은 글자 영역은 앞뒤 OCR_EVERY 프레임 동안 블러로 가린다.
- 판정: 연구 정규식을 앱의 6가지 유형(이름·주소·연락처·계좌번호·차량번호·주민등록번호)으로 나눴다.
  형식이 분명한 것(주민번호·휴대폰·이메일·계좌 형식·동호수 등)은 바로 가리고,
  넓게 걸리는 규칙(숫자-숫자, 9~14자리 숫자, '~동/~로'로 끝나는 말, 학교·회사)은
  일단 가린 뒤 "확인 필요"로 올려 사용자가 풀 수 있게 한다.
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
OCR_MAX_SIDE = int(os.getenv("PB_OCR_MAX_SIDE", "1280"))  # OCR 입력 긴 변(속도)
MIN_CONF_SURE = 0.10    # 형식이 분명한 규칙의 최소 OCR 신뢰도
MIN_CONF_MAYBE = 0.30   # 넓은 규칙은 잘못 읽은 글자를 줄이려고 더 높게
LLM_ON = os.getenv("PB_LLM_TEXT", "0").lower() in ("1", "true")
LLM_MODEL = os.getenv("PB_LLM_MODEL", "claude-opus-5-5")

TEXT_TYPES = ("name", "address", "phone", "account", "plate", "rrn")
TYPE_LABEL = {"name": "이름", "address": "주소", "phone": "연락처", "account": "계좌번호",
              "plate": "차량번호", "rrn": "주민등록번호"}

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


def normalize(text: str) -> str:
    """공백 제거 + OCR이 하이픈을 다른 기호로 읽은 경우 보정(010—1234—5678 → 010-1234-5678).
    점(.)은 날짜·소수와 헷갈려 바꾸지 않고, 휴대폰 3묶음일 때만 하이픈으로 본다."""
    s = text.replace(" ", "")
    s = re.sub(r"(?<=\d)[·‐–—_=](?=\d)", "-", s)  # 물결(~)은 범위(10:00~22:00)라 바꾸지 않음
    return re.sub(r"(01\d)\.(\d{3,4})\.(\d{4})", r"\1-\2-\3", s)


def classify(text: str) -> tuple[str, bool] | None:
    """(유형, 확실 여부). 개인정보로 보이지 않으면 None."""
    s = normalize(text)
    if _IGNORE.fullmatch(s):
        return None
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
    while cap.grab():
        if idx % OCR_EVERY == 0:
            ok, frame = cap.retrieve()
            if ok:
                det, _ = build_det_input(frame, dark)  # 어두우면 보정한 프레임으로 읽기(연구와 동일)
                scale = min(1.0, OCR_MAX_SIDE / max(det.shape[:2]))
                small = cv2.resize(det, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale < 1 else det
                for bbox, text, conf in reader.readtext(small):
                    hit = classify(text)
                    if hit is None or hit[0] not in wanted:
                        continue
                    typ, sure = hit
                    if conf < (MIN_CONF_SURE if sure else MIN_CONF_MAYBE):
                        continue
                    key = normalize(text)
                    poly = (np.asarray(bbox, np.float32) / scale).round(1).tolist()
                    # 같은 글자를 프레임마다 조금 다르게 읽은 경우는 하나로 묶는다
                    it = next((x for x in items if _same_text(x, key, typ)), None)
                    if it is None:
                        it = {"text": text, "key": key, "type": typ, "sure": sure, "conf": 0.0, "hits": []}
                        items.append(it)
                    if conf > it["conf"]:
                        it.update(text=text, conf=round(float(conf), 3))
                    it["sure"] = it["sure"] or sure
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


def plan_masks(items: list[dict], keep_ids: set[str], total_frames: int, every: int = OCR_EVERY):
    """가릴 글자 → (프레임별 다각형, 유형별 개수, 구간[프레임]). OCR 프레임 앞뒤 every 프레임까지 가린다."""
    by_frame: dict[int, list] = defaultdict(list)
    counts: dict[str, int] = defaultdict(int)
    spans: list[list[int]] = []
    for it in items:
        if it["id"] in keep_ids:
            continue
        counts[it["type"]] += 1
        frames = [f for f, _ in it["hits"]]
        spans.append([max(0, min(frames) - every), min(total_frames - 1, max(frames) + every)])
        for f, poly in it["hits"]:
            for g in range(max(0, f - every), min(total_frames, f + every + 1)):
                by_frame[g].append(poly)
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
