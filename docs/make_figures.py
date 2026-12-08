"""최종보고서 그림 생성(서비스 구성도·AI 파이프라인·앱 화면 보드).

    python docs/make_figures.py --shots <앱 캡처 폴더> --out docs/figures
"""
import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
FONT = ROOT / "app" / "assets" / "fonts"
INDIGO, VIOLET, NAVY, INK, SUB, LINE = (79, 70, 229), (139, 92, 246), (14, 18, 37), (17, 24, 39), (107, 114, 128), (226, 228, 240)
BG = (246, 247, 251)


def f(size: int, weight: str = "Bold") -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT / f"Pretendard-{weight}.otf"), size)


def box(d, xy, title, lines, fill=(255, 255, 255), edge=INDIGO, tcolor=INK):
    x1, y1, x2, y2 = xy
    d.rounded_rectangle(xy, radius=22, fill=fill, outline=edge, width=3)
    d.text(((x1 + x2) / 2, y1 + 34), title, font=f(30), fill=tcolor, anchor="mm")
    for i, t in enumerate(lines):
        d.text(((x1 + x2) / 2, y1 + 80 + i * 34), t, font=f(22, "Medium"), fill=SUB if tcolor == INK else (220, 220, 255), anchor="mm")


def arrow(d, a, b, label="", color=INDIGO, both=False):
    d.line([a, b], fill=color, width=4)
    import math
    def head(p, q):
        ang = math.atan2(q[1] - p[1], q[0] - p[0])
        for s in (-0.45, 0.45):
            d.line([q, (q[0] - 18 * math.cos(ang + s), q[1] - 18 * math.sin(ang + s))], fill=color, width=4)
    head(a, b)
    if both:
        head(b, a)
    if label:
        mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
        tw = d.textlength(label, font=f(20, "SemiBold"))
        d.rounded_rectangle((mx - tw / 2 - 10, my - 18, mx + tw / 2 + 10, my + 18), radius=10, fill=BG)
        d.text((mx, my), label, font=f(20, "SemiBold"), fill=INDIGO, anchor="mm")


def architecture(out: Path) -> None:
    W, H = 1800, 1020
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    d.text((60, 50), "PrivacyBlur 서비스 구성도", font=f(44, "ExtraBold"), fill=INK)
    # 앱
    box(d, (60, 180, 560, 820), "Android 앱 (Flutter)", [
        "얼굴 스캔 등록(ML Kit 각도 9구간)", "영상 선택·보호 설정", "촬영 미리보기(ML Kit 실시간)",
        "진행률·결과 비교·리포트", "확인 필요·직접 가리기", "저장·공유", "", "Riverpod · GoRouter · Dio"])
    # 서버
    d.rounded_rectangle((760, 140, 1440, 860), radius=26, fill=NAVY)
    d.text((1100, 185), "AI 서버 (FastAPI) · AWS EC2", font=f(30), fill=(255, 255, 255), anchor="mm")
    steps = [("REST API", "등록자·업로드·작업·리뷰"), ("저조도 판단·보정", "선행 연구 코드: 감마 + CLAHE + 샤픈"),
             ("얼굴 탐지·추적", "YuNet + IoU 추적"), ("등록자 판별", "SFace multi-centroid"),
             ("가상 얼굴 선택·교체", "얼굴 풀 + inswapper"), ("민감 텍스트", "EasyOCR + 정규식 → 글자 블러"),
             ("합성·검증", "재식별 검사 · H.264")]
    for i, (t, s) in enumerate(steps):
        y = 232 + i * 88
        d.rounded_rectangle((800, y, 1400, y + 76), radius=16, fill=(32, 38, 80))
        d.text((830, y + 20), t, font=f(26), fill=(255, 255, 255))
        d.text((830, y + 52), s, font=f(20, "Medium"), fill=(196, 190, 255))
    # 저장소
    box(d, (1560, 180, 1760, 470), "S3", ["영상 원본·결과", "presigned URL", "1일 자동 삭제"])
    box(d, (1610, 560, 1770, 820), "SQLite", ["작업 상태", "등록자 벡터", "(사진 미저장)"])
    arrow(d, (560, 420), (760, 420), "REST(JSON)", both=True)
    # 앱 → S3 직접 업로드/다운로드: 서버 아래로 돌아가는 경로
    d.line([(310, 820), (310, 910), (1585, 910)], fill=VIOLET, width=4)
    arrow(d, (1585, 910), (1585, 474), "", color=VIOLET)
    arrow(d, (310, 910), (310, 824), "", color=VIOLET)
    lbl = "앱 ↔ S3 직접 업로드·재생 (presigned PUT/GET)"
    tw = d.textlength(lbl, font=f(20, "SemiBold"))
    d.rounded_rectangle((1100 - tw / 2 - 12, 892, 1100 + tw / 2 + 12, 928), radius=10, fill=BG)
    d.text((1100, 910), lbl, font=f(20, "SemiBold"), fill=VIOLET, anchor="mm")
    arrow(d, (1440, 360), (1560, 360), "", both=True)
    arrow(d, (1440, 690), (1610, 690), "", both=True)
    d.text((60, 965), "※ EC2 → S3 권한은 IAM 역할(접근 키 없음) · 시연 기간에만 생성·삭제(deploy/aws_up.sh, aws_down.sh)",
           font=f(22, "Medium"), fill=SUB)
    im.save(out)


def pipeline(out: Path) -> None:
    W, H = 2000, 560
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    d.text((60, 40), "AI 처리 과정", font=f(44, "ExtraBold"), fill=INK)
    steps = [("① 업로드", ["presigned", "PUT"]), ("② 밝기·보정", ["연구 코드 이식", "감마·CLAHE·샤픈"]),
             ("③ 탐지·추적", ["YuNet", "IoU 추적"]), ("④ 등록자 판별", ["SFace 코사인", "τ 0.40/0.43"]),
             ("⑤ 성별·나이·외모", ["genderage", "ArcFace r50"]), ("⑥ 얼굴 교체", ["얼굴 풀 90장", "inswapper"]),
             ("⑦ 민감 텍스트", ["EasyOCR", "정규식 → 블러"]), ("⑧ 검증·인코딩", ["재식별 검사", "H.264+오디오"])]
    w, gap, y = 205, 33, 170
    for i, (t, s) in enumerate(steps):
        x = 60 + i * (w + gap)
        grad = i / (len(steps) - 1)
        col = tuple(int(INDIGO[k] + (VIOLET[k] - INDIGO[k]) * grad) for k in range(3))
        d.rounded_rectangle((x, y, x + w, y + 220), radius=22, fill=col)
        d.text((x + w / 2, y + 50), t, font=f(25), fill=(255, 255, 255), anchor="mm")
        for j, line in enumerate(s):
            d.text((x + w / 2, y + 115 + j * 36), line, font=f(21, "Medium"), fill=(232, 230, 255), anchor="mm")
        if i < len(steps) - 1:
            arrow(d, (x + w + 4, y + 110), (x + w + gap - 4, y + 110), color=INK)
    d.text((60, 440), "애매한 판정(얼굴 τ-0.06 ~ τ, 넓게 걸리는 글자 규칙)은 일단 가린 뒤 \"확인 필요\"로 묻고, 결정·직접 가리기를 반영해 "
           "합성만 다시 실행", font=f(23, "Medium"), fill=SUB)
    d.text((60, 480), "어두운 영상(중앙 휘도 중앙값 < 90, 75% < 120)만 보정본으로 판단하고 결과는 원본 색으로 합성 · "
           "(선택) 애매한 글자는 Claude로 재판단", font=f(23, "Medium"), fill=SUB)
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
    ap.add_argument("--shots", required=True)
    ap.add_argument("--out", default=str(ROOT / "docs" / "figures"))
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    sh = Path(a.shots)
    architecture(out / "fig_architecture.png")
    pipeline(out / "fig_pipeline.png")
    board(out / "fig_screens_1.jpg", [(sh / "intro_2.png", "① 인트로(스캔 라인)"), (sh / "intro_3.png", "② 인트로 완료"),
                                      (sh / "home2.png", "③ 홈"), (sh / "register.png", "④ 얼굴 등록")], "앱 화면 ① 시작·등록")
    board(out / "fig_screens_2.jpg", [(sh / "newjob_top.png", "⑤ 보호 설정"), (sh / "progress_2.png", "⑥ 처리 진행"),
                                      (sh / "res_a.png", "⑦ 결과(가상 얼굴)"), (sh / "result_report3.png", "⑧ 처리 리포트")],
          "앱 화면 ② 처리·결과")
    print("생성:", sorted(p.name for p in out.iterdir()))


if __name__ == "__main__":
    main()
