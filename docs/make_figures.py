"""최종보고서 그림 생성(전체 아키텍처·앱 처리 흐름·AI 모델 파이프라인·앱 화면 보드).

    python docs/make_figures.py --diagrams-only              # 구성도 3장만
    python docs/make_figures.py --shots <앱 캡처 폴더>        # 구성도 + 앱 화면 보드
"""
import argparse
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
FONT = ROOT / "app" / "assets" / "fonts"
INDIGO, VIOLET, NAVY, INK, SUB, LINE = (79, 70, 229), (139, 92, 246), (14, 18, 37), (17, 24, 39), (107, 114, 128), (226, 228, 240)
BG = (246, 247, 251)
LAV = (237, 235, 254)      # 연한 보라(앱 안 칸)
NAVY2 = (32, 38, 80)       # 남색 안 칸
PALE = (196, 190, 255)     # 남색 위 보조 글자
TEAL, TEAL_BG = (13, 148, 136), (224, 247, 244)
AMBER, AMBER_BG = (180, 83, 9), (254, 243, 199)


def f(size: int, weight: str = "Bold") -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT / f"Pretendard-{weight}.otf"), size)


def head(d, p, q, color, size=16, width=4):
    ang = math.atan2(q[1] - p[1], q[0] - p[0])
    for s in (-0.45, 0.45):
        d.line([q, (q[0] - size * math.cos(ang + s), q[1] - size * math.sin(ang + s))], fill=color, width=width)


def arrow(d, a, b, label="", color=INDIGO, both=False, width=4, dashed=False, lsize=19):
    if dashed:
        dash_line(d, a, b, color, width)
    else:
        d.line([a, b], fill=color, width=width)
    head(d, a, b, color, width=width)
    if both:
        head(d, b, a, color, width=width)
    if label:
        mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
        tag(d, (mx, my), label, color, lsize)


def tag(d, xy, label, color, size=19, bg=BG):
    mx, my = xy
    tw = d.textlength(label, font=f(size, "SemiBold"))
    d.rounded_rectangle((mx - tw / 2 - 10, my - size * 0.9, mx + tw / 2 + 10, my + size * 0.9), radius=10, fill=bg)
    d.text((mx, my), label, font=f(size, "SemiBold"), fill=color, anchor="mm")


def dash_line(d, a, b, color, width=3, dash=14, gap=9):
    (x1, y1), (x2, y2) = a, b
    n = math.hypot(x2 - x1, y2 - y1)
    if n == 0:
        return
    ux, uy = (x2 - x1) / n, (y2 - y1) / n
    t = 0.0
    while t < n:
        e = min(t + dash, n)
        d.line([(x1 + ux * t, y1 + uy * t), (x1 + ux * e, y1 + uy * e)], fill=color, width=width)
        t += dash + gap


def dash_rect(d, xy, color, width=3):
    x1, y1, x2, y2 = xy
    for a, b in (((x1, y1), (x2, y1)), ((x2, y1), (x2, y2)), ((x2, y2), (x1, y2)), ((x1, y2), (x1, y1))):
        dash_line(d, a, b, color, width)


def path_arrow(d, pts, color, width=4, label="", at=0):
    d.line(pts, fill=color, width=width, joint="curve")
    head(d, pts[-2], pts[-1], color, width=width)
    if label:
        (ax, ay), (bx, by) = pts[at], pts[at + 1]
        tag(d, ((ax + bx) / 2, (ay + by) / 2), label, color)


# ---------------- 1) 전체 아키텍처 ----------------

def architecture(out: Path) -> None:
    W, H = 1800, 1190
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    d.text((50, 36), "PrivacyBlur 전체 아키텍처", font=f(44, "ExtraBold"), fill=INK)
    d.text((52, 98), "프론트엔드(앱) · 백엔드(API) · DB·저장소 · AI 엔진", font=f(24, "Medium"), fill=SUB)

    # 프론트엔드
    d.rounded_rectangle((40, 160, 460, 1050), radius=26, fill=(255, 255, 255), outline=INDIGO, width=3)
    d.text((250, 205), "프론트엔드 · Android 앱", font=f(30), fill=INK, anchor="mm")
    d.text((250, 243), "Flutter", font=f(22, "Medium"), fill=SUB, anchor="mm")
    secs = [("화면", ["인트로·홈 · 얼굴 스캔 등록", "보호 설정 · 진행(단계 그림)", "결과 비교·리포트", "확인 필요 · 직접 가리기"]),
            ("상태·화면 이동", ["Riverpod · GoRouter"]),
            ("서버 통신", ["Dio(REST) + 기기 고유번호 헤더"]),
            ("기기 안 AI", ["ML Kit 얼굴 각도 → 9장 자동 촬영"]),
            ("알림", ["진행 알림(포그라운드 서비스)", "완료 알림(누르면 결과)"]),
            ("재생·저장", ["video_player · 저장·공유"])]
    y = 280
    for title, lines in secs:
        h = 44 + 28 * len(lines)
        d.rounded_rectangle((64, y, 436, y + h), radius=14, fill=LAV)
        d.text((86, y + 12), title, font=f(21), fill=INDIGO)
        for i, t in enumerate(lines):
            d.text((86, y + 42 + i * 28), t, font=f(19, "Medium"), fill=INK)
        y += h + 14

    # AWS 경계
    dash_rect(d, (548, 150, 1772, 1074), (148, 163, 184))
    d.text((568, 160), "AWS 클라우드 · 시드니 리전", font=f(21), fill=SUB)
    d.rounded_rectangle((572, 200, 1470, 1052), radius=22, outline=(148, 163, 184), width=2)
    d.text((592, 212), "EC2 m7i-flex.large (2 vCPU · 8 GB) · 고정 IP", font=f(20, "SemiBold"), fill=SUB)

    # 백엔드
    d.rounded_rectangle((596, 270, 1150, 678), radius=22, fill=NAVY)
    d.text((873, 310), "백엔드 · FastAPI", font=f(30), fill=(255, 255, 255), anchor="mm")
    blocks = [("REST API", ["/api/people — 등록자 등록·목록·삭제", "/api/uploads/presign — 업로드 주소",
                            "/api/jobs — 작업 생성·상태·결과", "/api/jobs/{id}/review — 확인 필요 결정"]),
              ("기기별 분리", ["X-Device-Id 헤더 → 그 기기 데이터만"]),
              ("작업 워커(1개씩 차례로)", ["분석 → 민감 텍스트 → 합성, 결정 후 재합성"])]
    y = 348
    for title, lines in blocks:
        h = 40 + 27 * len(lines)
        d.rounded_rectangle((620, y, 1126, y + h), radius=14, fill=NAVY2)
        d.text((640, y + 10), title, font=f(20), fill=(255, 255, 255))
        for i, t in enumerate(lines):
            d.text((640, y + 38 + i * 27), t, font=f(18, "Medium"), fill=PALE)
        y += h + 10

    # DB
    d.rounded_rectangle((1196, 270, 1446, 678), radius=22, fill=(255, 255, 255), outline=TEAL, width=3)
    d.text((1321, 310), "DB · SQLite", font=f(28), fill=INK, anchor="mm")
    for i, t in enumerate(["people", "이름 · SFace 벡터", "기기 번호", "(사진은 저장 안 함)", "", "jobs",
                           "상태 · 보호 설정", "확인 필요 · 리포트"]):
        bold = t in ("people", "jobs")
        d.text((1321, 363 + i * 34), t, font=f(21 if bold else 19, "Bold" if bold else "Medium"),
               fill=TEAL if bold else SUB, anchor="mm")

    # S3
    d.rounded_rectangle((1500, 270, 1748, 678), radius=22, fill=(255, 255, 255), outline=VIOLET, width=3)
    d.text((1624, 310), "저장소 · S3", font=f(28), fill=INK, anchor="mm")
    for i, t in enumerate(["uploads/ 원본 영상", "results/ 결과 영상", "", "presigned", "PUT · GET",
                           "퍼블릭 차단", "1일 뒤 자동 삭제"]):
        d.text((1624, 363 + i * 34), t, font=f(19, "Medium"), fill=SUB, anchor="mm")

    # AI 엔진
    d.rounded_rectangle((596, 734, 1446, 1032), radius=22, fill=(255, 255, 255), outline=INDIGO, width=3)
    d.text((620, 748), "AI 엔진 · CPU (onnxruntime · OpenCV)", font=f(24), fill=INDIGO)
    chips = [("YuNet", "얼굴 탐지·랜드마크"), ("SFace", "등록자 판별·재식별"), ("genderage", "성별·나이 추정"),
             ("ArcFace r50", "외모 매칭·교체 신원"), ("inswapper_128", "얼굴 교체"), ("가상 얼굴 풀", "StyleGAN2 98장"),
             ("EasyOCR + 정규식", "민감 텍스트"), ("저조도 보정", "감마·CLAHE·샤픈"), ("ffmpeg", "H.264 + 오디오")]
    cw, ch, gx, gy = 264, 68, 14, 10
    for k, (name, role) in enumerate(chips):
        r, c = divmod(k, 3)
        x, y = 620 + c * (cw + gx), 792 + r * (ch + gy)
        col = tuple(int(INDIGO[i] + (VIOLET[i] - INDIGO[i]) * (k / 8)) for i in range(3))
        d.rounded_rectangle((x, y, x + cw, y + ch), radius=14, fill=col)
        d.text((x + cw / 2, y + 22), name, font=f(21), fill=(255, 255, 255), anchor="mm")
        d.text((x + cw / 2, y + 49), role, font=f(18, "Medium"), fill=(232, 230, 255), anchor="mm")

    # 연결
    arrow(d, (460, 470), (596, 470), "", both=True)
    d.text((504, 436), "REST", font=f(19, "SemiBold"), fill=INDIGO, anchor="mm")
    d.text((504, 506), "기기 번호", font=f(17, "SemiBold"), fill=INDIGO, anchor="mm")
    arrow(d, (1150, 470), (1196, 470), "", color=TEAL, both=True)
    arrow(d, (873, 678), (873, 734), "", color=INDIGO)
    tag(d, (990, 706), "분석·합성 호출", INDIGO, 18)
    path_arrow(d, [(1000, 270), (1000, 242), (1624, 242), (1624, 270)], VIOLET, width=3)
    tag(d, (1322, 242), "IAM 역할(접근 키 없음)로 읽기·쓰기", VIOLET, 17)
    path_arrow(d, [(250, 1050), (250, 1112), (1624, 1112), (1624, 682)], VIOLET, label="앱 ↔ S3 직접 업로드·재생 (presigned PUT / GET)", at=1)
    d.text((50, 1156), "※ 무거운 AI는 서버에서, 바로 반응해야 하는 얼굴 스캔은 기기(ML Kit)에서 처리 · 서버는 2026-12-31 자동 중지",
           font=f(20, "Medium"), fill=SUB, anchor="lm")
    im.save(out)


# ---------------- 2) 앱 전체 처리 흐름(처음부터 끝까지) ----------------

def app_flow(out: Path) -> None:
    lanes = [("앱", "Flutter"), ("백엔드", "FastAPI"), ("AI 엔진", "모델"), ("DB", "SQLite"), ("저장소", "S3")]
    X = [210, 600, 990, 1330, 1620]
    rows = [
        ("sec", "① 시작 · 본인 얼굴 등록"),
        ("self", 0, "앱 첫 실행: 기기 고유번호 생성·저장"),
        ("self", 0, "얼굴 스캔: ML Kit로 각도 확인, 9장 자동 촬영"),
        ("msg", 0, 1, "POST /api/people (사진 9장)"),
        ("msg", 1, 2, "YuNet 탐지 → SFace 벡터"),
        ("msg", 1, 3, "벡터만 저장(사진은 버림)"),
        ("sec", "② 영상 보호 요청"),
        ("self", 0, "영상 선택 · 보호 설정(가상 얼굴, 그대로 둘 사람, 민감 텍스트)"),
        ("msg", 0, 1, "POST /api/uploads/presign"),
        ("ret", 1, 0, "업로드 주소(presigned PUT)"),
        ("msg", 0, 4, "원본 영상 직접 업로드"),
        ("msg", 0, 1, "POST /api/jobs (보호 설정) → 작업 워커"),
        ("sec", "③ AI 처리(분석 → 합성)"),
        ("ret", 4, 2, "원본 영상 받기"),
        ("self", 2, "분석: 밝기 판단 → 탐지·추적 → 등록자 판별 → 성별·나이·외모"),
        ("self", 2, "민감 텍스트: 10프레임마다 OCR → 정규식 판정"),
        ("self", 2, "합성: 가상 얼굴 고르기 → 교체 후 검증 → 교체·블러 → 재식별 검사 → H.264"),
        ("msg", 2, 4, "결과 영상 저장"),
        ("msg", 2, 3, "상태 · 확인 필요 · 리포트"),
        ("msg", 0, 1, "GET /api/jobs/{id} 반복 조회 → 진행 화면 · 알림"),
        ("sec", "④ 결과 확인"),
        ("ret", 1, 0, "완료 · 리포트 · 결과 주소(presigned GET)"),
        ("ret", 4, 0, "결과 영상 재생 · 원본과 나란히 비교"),
        ("msg", 0, 1, "POST /api/jobs/{id}/review (결정 · 직접 가리기)"),
        ("msg", 1, 2, "합성만 다시 실행 → 새 결과"),
        ("self", 0, "갤러리 저장 · 공유"),
        ("self", 4, "1일 뒤 자동 삭제"),
    ]
    top, rh, sh = 230, 50, 58
    H = top + sum(sh if r[0] == "sec" else rh for r in rows) + 70
    W = 1800
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    d.text((50, 36), "앱 전체 처리 흐름", font=f(44, "ExtraBold"), fill=INK)
    d.text((52, 98), "처음 실행부터 결과 저장까지 · 실선: 요청, 점선: 응답·데이터", font=f(24, "Medium"), fill=SUB)
    for (name, sub), x in zip(lanes, X):
        d.rounded_rectangle((x - 120, 140, x + 120, 210), radius=16, fill=NAVY if name in ("백엔드", "AI 엔진") else INDIGO)
        d.text((x, 162), name, font=f(26), fill=(255, 255, 255), anchor="mm")
        d.text((x, 193), sub, font=f(18, "Medium"), fill=PALE, anchor="mm")
        dash_line(d, (x, 212), (x, H - 40), (203, 208, 225), 3)
    y = top
    for r in rows:
        if r[0] == "sec":
            d.rounded_rectangle((40, y + 8, W - 40, y + sh - 10), radius=12, fill=LAV)
            d.text((60, y + sh / 2 - 1), r[1], font=f(23), fill=INDIGO, anchor="lm")
            y += sh
            continue
        cy = y + rh / 2
        if r[0] == "self":
            _, a, label = r
            tw = d.textlength(label, font=f(19, "Medium"))
            x1 = X[a] - 14
            if X[a] + tw + 40 > W - 30:  # 오른쪽이 넘치면 왼쪽으로
                x1 = X[a] + 14 - (tw + 28)
            d.rounded_rectangle((x1, cy - 17, x1 + tw + 28, cy + 17), radius=10, fill=(255, 255, 255), outline=INDIGO, width=2)
            d.text((x1 + 14, cy), label, font=f(19, "Medium"), fill=INK, anchor="lm")
        else:
            kind, a, b, label = r
            col = VIOLET if kind == "ret" else INDIGO
            xa, xb = X[a], X[b]
            arrow(d, (xa + (8 if xb > xa else -8), cy + 8), (xb + (-8 if xb > xa else 8), cy + 8), "", color=col,
                  width=3, dashed=(kind == "ret"))
            tw = d.textlength(label, font=f(18, "SemiBold"))
            lx = (xa + xb) / 2
            lx = min(max(lx, 40 + tw / 2 + 10), W - 40 - tw / 2 - 10)
            d.rounded_rectangle((lx - tw / 2 - 8, cy - 18, lx + tw / 2 + 8, cy + 2), radius=8, fill=BG)
            d.text((lx, cy - 8), label, font=f(18, "SemiBold"), fill=col, anchor="mm")
        y += rh
    im.save(out)


# ---------------- 3) AI 모델 파이프라인 ----------------

def _stage(d, x, y, w, h, title, lines, col, tsize=22, lsize=18):
    d.rounded_rectangle((x, y, x + w, y + h), radius=18, fill=col)
    d.text((x + w / 2, y + 30), title, font=f(tsize), fill=(255, 255, 255), anchor="mm")
    for j, t in enumerate(lines):
        d.text((x + w / 2, y + 70 + j * 27), t, font=f(lsize, "Medium"), fill=(234, 232, 255), anchor="mm")


def pipeline(out: Path) -> None:
    W, H = 2000, 1250
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    d.text((50, 36), "AI 모델 처리 파이프라인", font=f(44, "ExtraBold"), fill=INK)
    d.text((52, 98), "분석에서 사람·글자마다 판정하고, 합성에서 가상 얼굴·블러를 입힌다 · 숫자는 실제 설정값",
           font=f(24, "Medium"), fill=SUB)
    w, gap = 240, 30
    xs = [72 + i * (w + gap) for i in range(7)]
    RX, LX = W - 34, 38            # 오른쪽·왼쪽 연결선 위치

    def grad(i, n):
        return tuple(int(INDIGO[k] + (VIOLET[k] - INDIGO[k]) * (i / max(1, n - 1))) for k in range(3))

    def chain(y, h, n):
        for i in range(1, n):
            arrow(d, (xs[i] - gap + 3, y + h / 2), (xs[i] - 3, y + h / 2), color=INK, width=3)

    # ① 분석 — 얼굴
    d.text((72, 160), "① 분석 — 얼굴 (영상을 한 번 훑기)", font=f(26), fill=INK)
    row1 = [("프레임 읽기", ["원본 프레임", "60장 표본으로", "밝기 측정"]),
            ("밝기 판단·보정", ["중앙 80% 영역 휘도", "중앙값 < 90 이고", "75% 값 < 120 → 어두움", "판단용만 감마·CLAHE"]),
            ("얼굴 탐지", ["YuNet", "긴 변 640 · 점수 ≥ 0.6", "5점 랜드마크"]),
            ("추적", ["IoU ≥ 0.3 매칭", "놓쳐도 20프레임", "같은 ID 유지"]),
            ("등록자 판별", ["SFace · 15프레임마다", "등록 벡터와 최대 유사도", "τ 0.40 (보정본 0.43)", "τ−0.06~τ → 확인 필요"]),
            ("성별·나이·외모", ["genderage(성별·나이)", "ArcFace r50(외모)", "ID별로 모아 판정"])]
    y1, h1 = 200, 220
    for i, (t, ls) in enumerate(row1):
        _stage(d, xs[i], y1, w, h1, t, ls, grad(i, 6))
    d.rounded_rectangle((xs[6], y1, xs[6] + w, y1 + h1), radius=18, fill=(255, 255, 255), outline=INDIGO, width=3)
    d.text((xs[6] + w / 2, y1 + 30), "판정 결과", font=f(22), fill=INDIGO, anchor="mm")
    for j, t in enumerate(["ID마다 등록자 /", "가림 / 확인 필요", "+ 성별·나이·외모", "+ 글자 위치·유형"]):
        d.text((xs[6] + w / 2, y1 + 70 + j * 27), t, font=f(18, "Medium"), fill=INK, anchor="mm")
    chain(y1, h1, 7)

    # ① 분석 — 민감 텍스트
    d.text((72, 450), "① 분석 — 민감 텍스트", font=f(26), fill=INK)
    y2, h2, w2 = 490, 150, w + 150
    _stage(d, xs[1], y2, w, h2, "글자 읽기", ["EasyOCR(한국어·영어)", "10프레임마다"], TEAL)
    _stage(d, xs[2], y2, w2, h2, "개인정보 판정", ["정규식 6유형(주민번호·전화·계좌 등)", "형식이 분명하면 → 바로 가림",
                                                "넓은 규칙만 맞으면 → 확인 필요"], TEAL)
    arrow(d, (xs[1] + w / 2, y1 + h1 + 4), (xs[1] + w / 2, y2 - 4), color=TEAL, width=3)
    tag(d, (xs[1] + w / 2 + 104, (y1 + h1 + y2) / 2), "어두우면 보정본으로", TEAL, 17)
    arrow(d, (xs[1] + w + 3, y2 + h2 / 2), (xs[2] - 3, y2 + h2 / 2), color=INK, width=3)
    path_arrow(d, [(xs[2] + w2, y2 + h2 / 2), (xs[6] + w / 2, y2 + h2 / 2), (xs[6] + w / 2, y1 + h1 + 4)], TEAL, width=3)
    tag(d, ((xs[2] + w2 + xs[6] + w / 2) / 2, y2 + h2 / 2), "가릴 글자 · 확인 필요 글자", TEAL, 18)

    # ② 합성
    y3, h3 = 730, 220
    path_arrow(d, [(xs[6] + w + 3, y1 + h1 / 2), (RX, y1 + h1 / 2), (RX, 668), (LX, 668), (LX, y3 + h3 / 2),
                   (xs[0] - 4, y3 + h3 / 2)], INK, width=3)
    d.text((72, 690), "② 합성 (영상을 다시 쓰기)", font=f(26), fill=INK)
    row3 = [("사람 묶기", ["끊긴 ID 합치기", "같은 프레임에 없고", "유사도 ≥ 0.5"]),
            ("가상 얼굴 후보", ["풀 98장 중 다른 사람만", "ArcFace < 0.3", "SFace < 0.25", "성별 → 외모 → 나이 순"]),
            ("교체 후 검증", ["후보를 차례로 시험", "표본 3프레임 실제 교체", "SFace < 0.30 → 채택", "모두 ≥ 0.40 → 블러"]),
            ("얼굴 교체", ["inswapper_128", "표정·각도·조명 유지", "랜드마크 이동평균", "AI-generated 표시"]),
            ("텍스트 블러", ["가릴 글자 영역", "OCR 프레임 앞뒤", "10프레임까지"]),
            ("재식별 검사", ["15프레임마다", "바뀐 얼굴을 SFace로", "≥ 0.40 비율 기록"]),
            ("인코딩", ["H.264", "+ 원본 오디오", "S3에 결과 저장"])]
    for i, (t, ls) in enumerate(row3):
        _stage(d, xs[i], y3, w, h3, t, ls, grad(6 - i, 7))
    chain(y3, h3, 7)

    # 사용자 확인 → 합성만 다시
    by1, by2 = 985, 1055
    d.rounded_rectangle((xs[2], by1, xs[5] + w, by2), radius=16, fill=AMBER_BG, outline=AMBER, width=2)
    d.text(((xs[2] + xs[5] + w) / 2, (by1 + by2) / 2),
           "사용자 확인(앱) · 확인 필요 사람·글자 결정, 직접 가리기 → 합성만 다시 실행",
           font=f(21, "SemiBold"), fill=AMBER, anchor="mm")
    my = (by1 + by2) / 2
    path_arrow(d, [(xs[6] + w / 2, y3 + h3 + 4), (xs[6] + w / 2, my), (xs[5] + w + 4, my)], AMBER, width=3)
    path_arrow(d, [(xs[2] - 4, my), (xs[0] + w / 2, my), (xs[0] + w / 2, y3 + h3 + 4)], AMBER, width=3)

    notes = ["· 어두운 영상은 판단(탐지·인식·OCR)에만 보정본을 쓰고, 결과 영상은 원본 색으로 만든다.",
             "· 등록자 판별에는 SFace, 가상 얼굴의 외모 매칭·신원 주입에는 ArcFace를 써서 역할을 나눴다.",
             "· 교체 후 검증은 재식별 검사와 겹치지 않는 프레임(15의 배수가 아닌 프레임)으로 한다.",
             "· 가상 얼굴 풀은 StyleGAN2로 만든 실존하지 않는 인물이며, 결과 영상에 \"AI-generated face\"를 표시한다."]
    for j, t in enumerate(notes):
        d.text((50, 1088 + j * 38), t, font=f(22, "Medium"), fill=SUB)
    im.save(out)


def board(out: Path, items, title) -> None:
    """앱 화면 여러 장을 한 줄로(캡션 포함)."""
    tw, th = 400, 889
    W = 60 + len(items) * (tw + 40)
    im = Image.new("RGB", (W, th + 230), BG)
    d = ImageDraw.Draw(im)
    d.text((60, 40), title, font=f(40, "ExtraBold"), fill=INK)
    for i, (path, cap) in enumerate(items):
        x = 60 + i * (tw + 40)
        s = Image.open(path).convert("RGB").resize((tw, th))
        mask = Image.new("L", (tw, th), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, tw, th), radius=36, fill=255)
        d.rounded_rectangle((x - 4, 116, x + tw + 4, 120 + th + 4), radius=40, fill=LINE)
        im.paste(s, (x, 120), mask)
        d.text((x + tw / 2, 120 + th + 50), cap, font=f(26), fill=INK, anchor="mm")
    im.save(out, quality=92)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--shots", help="앱 캡처 폴더(앱 화면 보드용)")
    ap.add_argument("--diagrams-only", action="store_true", help="구성도 3장만 만들기")
    ap.add_argument("--out", default=str(ROOT / "docs" / "figures"))
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    architecture(out / "fig_architecture.png")
    app_flow(out / "fig_app_flow.png")
    pipeline(out / "fig_pipeline.png")
    if not a.diagrams_only:
        if not a.shots:
            ap.error("--shots가 필요합니다(또는 --diagrams-only)")
        sh = Path(a.shots)
        board(out / "fig_screens_1.jpg", [(sh / "intro_2.png", "① 인트로(스캔 라인)"), (sh / "intro_3.png", "② 인트로 완료"),
                                          (sh / "home2.png", "③ 홈"), (sh / "register.png", "④ 얼굴 등록")], "앱 화면 ① 시작·등록")
        board(out / "fig_screens_2.jpg", [(sh / "newjob_top.png", "⑤ 보호 설정"), (sh / "progress_2.png", "⑥ 처리 진행"),
                                          (sh / "res_a.png", "⑦ 결과(가상 얼굴)"), (sh / "result_report3.png", "⑧ 처리 리포트")],
              "앱 화면 ② 처리·결과")
    print("생성:", sorted(p.name for p in out.iterdir()))


if __name__ == "__main__":
    main()
