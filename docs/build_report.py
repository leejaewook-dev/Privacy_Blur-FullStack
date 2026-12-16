"""최종보고서(서식3) 채우기: 양식 docx의 파란 안내 문구를 내용으로 바꾸고 그림·표를 넣는다.

    python docs/build_report.py --template <서식3 양식.docx> --out <결과.docx>

노란 형광 표시 = 제출 전에 직접 확인·입력할 부분(시연 영상 링크 등).
"""
import argparse
import copy
import json
import os
import re
from pathlib import Path

import docx
from docx.enum.text import WD_COLOR_INDEX, WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from docx.table import Table
from docx.text.paragraph import Paragraph

ROOT = Path(__file__).resolve().parent.parent
FIG = ROOT / "docs" / "figures"
FONT = "맑은 고딕"
BLACK = RGBColor(0, 0, 0)
LINK = RGBColor(0x1A, 0x4F, 0xD6)

REPO = "https://github.com/leejaewook-dev/Privacy_Blur-FullStack"
APK = REPO + "/releases/latest"
RESEARCH = "https://github.com/leejaewook-dev/Privacy_Blur"

# PB_EVAL_JSON: 다른 평가 결과 파일로 미리 보기(기본은 server/data/eval_result.json)
EVAL = json.loads(Path(os.getenv("PB_EVAL_JSON") or ROOT / "server" / "data" / "eval_result.json").read_text(encoding="utf-8"))
TEXT = json.loads((ROOT / "server" / "data" / "text_eval_result.json").read_text(encoding="utf-8"))
LL = json.loads((ROOT / "server" / "data" / "lowlight_eval_result.json").read_text(encoding="utf-8"))
_FM = ROOT / "server" / "data" / "face_match_eval.json"   # scripts/eval_face_match.py 결과(없으면 해당 표 생략)
FM = json.loads(_FM.read_text(encoding="utf-8")) if _FM.exists() else None
_NV = ROOT / "server" / "data" / "eval_result_noverify.json"  # 교체 후 검증을 끈 같은 평가(비교용, 없으면 생략)
NV = (json.loads(_NV.read_text(encoding="utf-8")).get("synthetic") or {}) if _NV.exists() else {}
FM_NOTES = [  # 가상 얼굴 선택 비교 표 아래 해석(한 줄에 한 가지)
    "    · 해석: 새 선택은 고른 얼굴의 나이 차이를 {A[pool_age_gap]}세 → {C[pool_age_gap]}세로 줄였고, 교체 뒤에도 외모(동아시아 "
    "여부)가 원래와 같게 판정되는 비율을 {A[look_kept]:.1%} → {C[look_kept]:.1%}로 높였다.",
    "    · 교체 뒤 나이 차이({A[age_gap]} → {C[age_gap]}세)가 고른 얼굴의 나이 차이보다 작은 것은 inswapper가 원래 얼굴의 "
    "윤곽·표정을 유지해 나이 단서가 일부 남기 때문이다.",
    "    · 성별 유지율은 거의 같고, 평가 대상이 대부분 20대 동아시아인({F[target_east_asian]:.0%})이라 쓰인 얼굴 수는 "
    "{A[faces_used]} → {C[faces_used]}개로 줄었다(한 영상 안에서는 사람마다 다른 얼굴을 쓴다).",
    "    · \"같은 프레임 재식별\"은 바뀐 얼굴을 같은 프레임의 원래 얼굴과 SFace로 비교해 0.40 이상인 비율로, 자세·조명·표정까지 "
    "같아 실제 상황보다 엄격한 조건이다. 비슷한 얼굴을 고르면 이 값이 {A[reid_rate]:.1%} → {C[reid_rate]:.1%}로 조금 올라, "
    "자연스러움과 익명성 사이에 trade-off가 있다.",
    "    · 이 표는 얼굴을 고르는 방식만 비교한 것이고, 앱은 여기에 교체 후 검증을 더해 원래 사람으로 인식되는 얼굴을 걸러 낸다. "
    "교체 후 검증을 거친 실제 처리의 재식별률은 {V:.1%}다(아래 목표 표).",
]


# ---------------- 도우미 ----------------

def style_run(r, size=None, bold=False, color=BLACK, highlight=False):
    r.font.name = FONT
    rpr = r._element.get_or_add_rPr()
    fonts = rpr.find(qn("w:rFonts"))
    if fonts is None:
        fonts = OxmlElement("w:rFonts")
        rpr.insert(0, fonts)
    for a in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
        fonts.set(qn(a), FONT)
    if size:
        r.font.size = Pt(size)
    r.font.bold = bold
    r.font.color.rgb = color
    if highlight:
        r.font.highlight_color = WD_COLOR_INDEX.YELLOW
    return r


def clear(p: Paragraph) -> None:
    for r in list(p.runs):
        r._element.getparent().remove(r._element)
    for h in p._element.findall(qn("w:hyperlink")):
        p._element.remove(h)


def add_link(p: Paragraph, text: str, url: str, size=None) -> None:
    rid = p.part.relate_to(url, "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink",
                           is_external=True)
    h = OxmlElement("w:hyperlink")
    h.set(qn("r:id"), rid)
    r = OxmlElement("w:r")
    rpr = OxmlElement("w:rPr")
    fonts = OxmlElement("w:rFonts")
    for a in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
        fonts.set(qn(a), FONT)
    rpr.append(fonts)
    c = OxmlElement("w:color"); c.set(qn("w:val"), "1A4FD6"); rpr.append(c)
    u = OxmlElement("w:u"); u.set(qn("w:val"), "single"); rpr.append(u)
    if size:
        sz = OxmlElement("w:sz"); sz.set(qn("w:val"), str(int(size * 2))); rpr.append(sz)
    r.append(rpr)
    t = OxmlElement("w:t"); t.text = text; t.set(qn("xml:space"), "preserve"); r.append(t)
    h.append(r)
    p._element.append(h)


def write(p: Paragraph, parts, size=None) -> Paragraph:
    """parts: 문자열 또는 (텍스트, 옵션dict) 목록. 옵션: bold, link, hl(형광)."""
    clear(p)
    if isinstance(parts, str):
        parts = [parts]
    for part in parts:
        text, opt = (part, {}) if isinstance(part, str) else part
        if opt.get("link"):
            add_link(p, text, opt["link"], size)
        else:
            style_run(p.add_run(text), size=size, bold=opt.get("bold", False), highlight=opt.get("hl", False))
    return p


def after(p, parts=None, size=None, like=None) -> Paragraph:
    """p 다음에 새 문단(서식은 like 또는 p 복사)."""
    src = like if like is not None else p
    new = copy.deepcopy(src._element)
    for child in list(new):
        if child.tag != qn("w:pPr"):
            new.remove(child)
    p._element.addnext(new)
    np_ = Paragraph(new, p._parent)
    if parts is not None:
        write(np_, parts, size)
    return np_


def bullets(anchor: Paragraph, lines, size=13, first_replaces=True, like=None):
    """anchor(안내 문단)를 첫 줄로 바꾸고, 나머지 줄을 뒤에 이어 붙인다."""
    like = like or anchor
    cur = anchor
    for i, line in enumerate(lines):
        parts = line if isinstance(line, list) else [line]
        if i == 0 and first_replaces:
            write(anchor, parts, size)
            cur = anchor
        else:
            cur = after(cur, parts, size, like=like)
    return cur


def picture_after(p: Paragraph, path: Path, width_cm=16.5, caption=None) -> Paragraph:
    pic = after(p, like=p)
    clear(pic)
    pic.paragraph_format.left_indent = Cm(0)
    pic.paragraph_format.first_line_indent = Cm(0)
    pic.alignment = WD_ALIGN_PARAGRAPH.CENTER
    pic.paragraph_format.keep_with_next = bool(caption)   # 그림과 캡션은 같은 쪽에
    pic.add_run().add_picture(str(path), width=Cm(width_cm))
    last = pic
    if caption:
        cap = after(pic, [caption], size=10, like=p)
        cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
        cap.paragraph_format.left_indent = Cm(0)
        last = cap
    return last


def cell(c, lines, size=10, bold_first=False, align=WD_ALIGN_PARAGRAPH.LEFT):
    ps = c.paragraphs
    base = ps[0]
    for extra in ps[1:]:
        extra._element.getparent().remove(extra._element)
    # 표 안 문단: 양쪽 정렬로 글자 사이가 벌어지지 않게 왼쪽 정렬, 문단 사이 여백 없음
    if align is not None:
        base.alignment = align
    base.paragraph_format.space_before = Pt(0)
    base.paragraph_format.space_after = Pt(0)
    cur = base
    for i, line in enumerate(lines):
        parts = line if isinstance(line, list) else [line]
        if bold_first and i == 0 and isinstance(parts[0], str):
            parts = [(parts[0], {"bold": True})] + parts[1:]
        if i == 0:
            write(base, parts, size)
        else:
            cur = after(cur, parts, size, like=base)


DOC = None  # main()에서 설정


def table_after(p: Paragraph, rows, widths_cm, style_from: Table, header=True, size=9.5, like=None) -> Paragraph:
    """p 다음에 표를 넣고, 표 바로 뒤의 빈 문단(like 서식)을 돌려준다(이어서 글을 쓰기 위해)."""
    t = DOC.add_table(rows=len(rows), cols=len(rows[0]))
    t.style = style_from.style
    tbl = t._tbl
    # 테두리(양식 표와 같은 실선)
    borders = OxmlElement("w:tblBorders")
    for b in ("top", "left", "bottom", "right", "insideH", "insideV"):
        e = OxmlElement(f"w:{b}"); e.set(qn("w:val"), "single"); e.set(qn("w:sz"), "4"); e.set(qn("w:color"), "808080")
        borders.append(e)
    tbl.tblPr.append(borders)
    for ri, row in enumerate(rows):
        trpr = t.rows[ri]._tr.get_or_add_trPr()
        trpr.append(OxmlElement("w:cantSplit"))      # 한 행이 두 쪽으로 잘리지 않게
        if header and ri == 0:
            trpr.append(OxmlElement("w:tblHeader"))  # 표가 다음 쪽으로 넘어가면 머리줄 다시 표시
        for ci, val in enumerate(row):
            c = t.cell(ri, ci)
            c.width = Cm(widths_cm[ci])
            cell(c, val if isinstance(val, list) else [val], size=size)
            if header and ri == 0:
                for r in c.paragraphs[0].runs:
                    r.font.bold = True
                shd = OxmlElement("w:shd"); shd.set(qn("w:val"), "clear"); shd.set(qn("w:fill"), "E8E6FB")
                c._tc.get_or_add_tcPr().append(shd)
    p._element.addnext(tbl)
    tail = after(p, [""], 13, like=like or p)   # p 바로 뒤에 생김 → 표 뒤로 옮긴다
    tbl.addnext(tail._element)
    return tail


def find(doc, text, style=None):
    for p in doc.paragraphs:
        if text in p.text and (style is None or p.style.name == style):
            return p
    raise KeyError(text)


def para_after_table(tbl: Table) -> Paragraph:
    nxt = tbl._tbl.getnext()
    return Paragraph(nxt, tbl._parent)


# ---------------- 내용 ----------------

def fill(doc) -> None:
    T = doc.tables
    b, d, a = EVAL["bright"], EVAL["dark"], EVAL["all"]
    syn = EVAL.get("synthetic") or {}
    nv_reid = NV.get("reid_rate")
    nv_txt = f"검증 없이 {nv_reid*100:.1f}%" if nv_reid is not None else ""
    n_blur, n_people = syn.get("swap_blurred") or 0, syn.get("swap_people") or 0
    keep_rate = d["tn"] / max(d["tn"] + d["fp"], 1)
    tb, tr, te = TEXT["bright"], TEXT["dark_raw"], TEXT["dark_enh"]
    nf, nn = LL["night"]["off"], LL["night"]["on"]
    dm_off, dm_on = LL["dim"]["off"], LL["dim"]["on"]

    # ===== 1. 프로젝트 요약 (1쪽 안에) =====
    s = T[0]
    S = 9.5
    cell(s.rows[0].cells[1], [[("(PrivacyBlur) ", {"bold": True}),
                                "내 얼굴은 그대로, 다른 사람은 실존하지 않는 가상 얼굴로 바꿔 주는 AI 영상 비식별화 앱"]], S)
    cell(s.rows[1].cells[1], [
        "영상을 공유하기 전에 쓰는 Android 앱. 얼굴 스캔으로 등록한 사람은 그대로 두고, 다른 사람의 얼굴은 실존하지 않는 "
        "가상 인물로 바꾼다(표정·시선·고개 각도 유지). 화면 속 개인정보 글자는 자동 블러, 어두운 영상은 자동 보정한다."], S)
    cell(s.rows[2].cells[1], [
        "딥러닝 얼굴 탐지·인식·성별/나이 추정, 생성형 AI(StyleGAN2·inswapper), 객체 추적, OCR, 저조도 보정, "
        "온디바이스 AI(ML Kit) / "
        "Flutter · FastAPI · AWS"], S)
    cell(s.rows[3].cells[1], ["■ 생활 □ 업무 □ 공공/교통 □ 금융/핀테크 □ 의료 □ 교육 □ 유통/쇼핑", "□ 엔터테인먼트 □ 기타"], S)
    r4 = []
    for c_ in s.rows[4].cells:
        if c_._tc not in [x._tc for x in r4]:
            r4.append(c_)
    cell(r4[1], ["개인 프로젝트 (PrivacyBlur)"], S, align=None)
    cell(r4[3], ["이재욱 (인공지능학과, 23013480)"], S, align=None)
    cell(s.rows[5].cells[1], [
        "· 동의 없이 퍼진 얼굴은 초상권 침해·사생활 유출로, 화면에 찍힌 주민번호·전화번호·주소 같은 글자는 개인정보 유출로 "
        "이어진다.",
        "· 직접 모자이크는 시간이 많이 들고 일괄 블러는 본인까지 가린다. 어두운 영상에서는 자동 도구도 얼굴을 놓친다.",
        "· 목표: \"가려야 할 사람과 글자만, 영상은 자연스럽게\" 보호한다."], S)
    cell(s.rows[6].cells[1], [
        "· 핵심: ① 등록자 제외 가상 얼굴 교체 ② 민감 텍스트 자동 블러 ③ 저조도 자동 보정",
        "· 차별화: 외모·나이대가 비슷한 가상 인물로 교체(표정 유지), 교체 후 검증으로 재식별 차단",
        "· 그 밖에: 얼굴 스캔 등록, 결과 비교·리포트, 확인 필요·직접 가리기, 진행 알림"], S)
    cell(s.rows[7].cells[1], [
        "· Flutter Android 앱 + FastAPI AI 서버를 AWS(EC2·S3)에 실제 배포해 운영(12/31까지)",
        "· 가상 얼굴 풀 98장 구축(StyleGAN2 900장 생성 → 자동 필터 → 직접 검수·라벨링)",
        f"· 자체 평가셋(1,487프레임, 수동 정답) 정량 평가: 정확도 {a['accuracy']*100:.1f}%, F1 {a['f1']:.3f}"], S)
    cell(s.rows[8].cells[1], [
        ["· 소스코드: ", (REPO, {"link": REPO})],
        ["· 앱(APK): ", (APK, {"link": APK})],
        "   AWS 서버에 연결된 실제 처리 앱(PrivacyBlur-server.apk), 로그인 없음",
        "· 시연 영상: 별도 파일로 첨부"], S)
    cell(s.rows[9].cells[1], [
        f"· 판별 F1 0.746(논문 방법) → {b['f1']:.3f}, 재식별률 "
        + (f"{nv_reid*100:.1f}% → " if nv_reid is not None else "") + f"{syn.get('reid_rate', 0)*100:.1f}%(교체 후 검증)",
        f"· 민감 텍스트 F1 {tb['f1']:.3f}·{te['f1']:.3f}(어두운), 야간 얼굴 탐지 {nf['detect_rate']*100:.1f} → "
        f"{nn['detect_rate']*100:.1f}%(저조도 보정)"], S)
    cell(s.rows[10].cells[1], [
        "· 활용: SNS·메신저 공유 전 일반 사용자, 크리에이터, 교육기관·기관의 영상 공개 전 비식별 처리",
        "· 기대효과: 초상권 침해·사생활 유출 예방, 개인정보 노출 차단, 편집 시간 단축"], S)
    write(find(doc, "* 작성 시 파란색 안내 문구는"), [""])

    # ===== 2. 목적 및 필요성 =====
    p = find(doc, "사용자가 직면한 문제나 기존 시스템의 한계점")
    bullets(p, [
        "  - 영상 촬영·공유의 일상화: 스마트폰으로 찍은 영상을 숏폼·브이로그·단체 채팅방에 바로 올리면서, 촬영자가 의도하지 "
        "않은 사람의 얼굴과 개인정보가 함께 공유되는 일이 늘고 있다.",
        "  - 영상 공유로 생기는 피해",
        "     · 초상권 침해: 촬영에 동의하지 않은 행인·지인의 얼굴이 그대로 공개된다.",
        "     · 사생활 유출: 얼굴과 함께 언제, 어디서, 누구와 있었는지가 드러나고, 한 번 퍼진 영상은 지우기 어렵다.",
        "     · 개인정보 노출: 화면에 찍힌 택배 송장·명함·서류·번호판의 주민번호·전화번호·계좌·주소·차량번호·이름이 그대로 "
        "읽힌다.",
        "  - 대상 사용자",
        "     · 가족·친구 모임, 여행 영상을 SNS·단체 채팅방에 올리는 일반 사용자(편집 경험이 적음)",
        "     · 거리·카페에서 브이로그·숏폼을 찍는 1인 크리에이터(행인이 자주 찍히고 편집 시간이 부족함)",
        "  - 기존 방식의 한계",
        "     · 수동 편집: 대상을 하나씩 지정하고 움직임을 따라가야 한다. 30fps 영상은 1분만 해도 1,800프레임이라 시간이 많이 "
        "들고, 잠깐 지나가는 얼굴은 놓치기 쉽다.",
        "     · 일괄 자동 블러: 본인과 함께 찍은 친구까지 모두 가려 콘텐츠의 가치가 떨어진다.",
        "     · 모자이크 자체의 한계: 가린 부분이 시선을 끌어 영상이 부자연스럽고, 브이로그·홍보 영상에서는 사용을 꺼리게 된다.",
        "     · 글자 속 개인정보: 얼굴 블러 도구는 화면 속 글자를 다루지 않아, 주민번호·전화번호 같은 글자는 따로 찾아 가려야 한다.",
        "     · 저조도 환경: 실내·야간 영상에서는 얼굴 탐지율이 떨어져 자동화 도구도 얼굴을 놓치고, 놓친 얼굴은 그대로 공개된다.",
        "  - 핵심 문제: \"누구를 남기고 누구를 가릴지\"는 촬영자만 알지만, 가리는 작업은 프레임마다 반복된다. 판단은 한 번만 하고, "
        "얼굴과 글자를 찾아 가리는 반복 작업은 어두운 영상에서도 자동으로 처리하는 방법이 필요하다.",
    ])
    p = find(doc, "문제를 해결하기 위한 방향성과")
    bullets(p, [
        "  - 방향성: \"모든 것을 가리는 도구\"가 아니라 \"가려야 할 사람과 글자만, 영상은 자연스럽게\" 보호하는 도구를 만든다.",
        "  - AI가 필요한 이유",
        "     · 등록한 사람인지는 얼굴 인식(특징 벡터 비교)으로만 가릴 수 있고, 색·위치 같은 규칙으로는 구분할 수 없다.",
        "     · 가린 티 없이 바꾸려면 실존하지 않는 얼굴을 만들고(StyleGAN2) 원래 표정·각도에 맞춰 입히는(inswapper) 생성 "
        "모델이 필요하다.",
        "     · 화면 속 글자가 개인정보인지 판단하려면 OCR로 읽고 형식을 따져야 한다.",
        "     · 어두운 영상에서 얼굴·글자를 놓치지 않으려면 밝기를 판단해 보정한 뒤 찾아야 한다.",
        "  - 기획서 대비 변경: 기획 단계에서는 모자이크·블러를 중심으로 했으나, 개발 중 모자이크가 영상 품질을 크게 해친다는 점에 "
        "주목해 생성형 AI로 실존하지 않는 가상 인물의 얼굴로 바꾸는 방식을 핵심 기능으로 삼았다(모자이크·블러는 선택 모드로 유지).",
        "  - 설계 원칙",
        "     · 선택적 보호: 등록한 사람은 그대로 두고 나머지만 가린다.",
        "     · 자연스러운 비식별화: 표정·각도는 유지하고, 바뀐 얼굴이 원래 사람으로 다시 인식되지 않는지 검사한다.",
        "     · 빈틈없는 보호: 얼굴뿐 아니라 화면 속 개인정보 글자까지, 어두운 영상에서도 찾아 가린다.",
        "     · 사람의 최종 확인: 애매한 경우만 \"확인 필요\"로 묻는다.",
        "     · 개인정보 최소 수집·보관: 회원가입 없음, 사진 대신 특징 벡터만 저장, 영상은 1일 뒤 자동 삭제.",
        "  - 추진 배경: 사전학습된 얼굴 인식·생성 모델의 성능이 실용 수준에 도달해 대규모 학습 없이 파이프라인 설계와 임계값 조정만으로 "
        "서비스 품질을 낼 수 있게 되었다.",
    ])

    # ===== 프로젝트 개요 =====
    p = find(doc, "프로젝트의 목적과 개념, 전체적인 서비스 방향 요약")
    bullets(p, [
        "  - 목적: 영상을 공유하기 전에, 촬영에 동의하지 않은 사람의 얼굴과 화면 속 개인정보 글자를 손쉽게 비식별화해 초상권 "
        "침해와 사생활 유출을 막는다.",
        "  - 개념: 처음 한 번 본인(및 지인)의 얼굴을 스캔해 두면, 이후에는 영상을 고르기만 해도 AI가 등록자를 제외한 사람의 얼굴을 "
        "실존하지 않는 가상 인물의 얼굴로 바꾸고 개인정보 글자는 블러로 가린 영상을 만들어 준다. 어두운 영상은 자동으로 보정해서 "
        "찾는다.",
        "  - 서비스 구조: 무거운 AI 처리는 FastAPI 서버(AWS EC2)가, 얼굴 스캔·촬영 미리보기·결과 확인 같은 사용자 경험은 Flutter "
        "Android 앱이 담당한다. 영상은 S3에 presigned URL로 직접 올리고 받으며, 회원가입 없이 앱이 만든 기기 고유번호로 "
        "사용자별 데이터를 나눈다.",
        "  - 기능 우선순위",
        "     · 1순위(없으면 서비스가 성립하지 않음): 얼굴 등록·등록자 판별·가상 얼굴 교체·결과 확인",
        "     · 2순위(보호 범위와 품질을 결정하는 핵심 기능): 민감 텍스트 자동 블러·저조도 자동 보정·확인 필요·직접 가리기",
        "     · 3순위(편의·운영): 촬영 미리보기·진행 알림·기기별 분리·AWS 배포",
        "     · 1순위가 처음부터 끝까지 동작하게 만든 뒤 2·3순위를 더했다.",
    ])
    f = T[3]
    cell(f.rows[0].cells[0], ["주요 기능1", "얼굴 스캔 등록·", "선택적 판별"], bold_first=True, align=None)
    cell(f.rows[0].cells[1], [
        "· Face ID처럼 고개를 돌리면 ML Kit가 고개 각도(정면+8방향)를 재고, 각 구간에서 눈을 뜬 선명한 프레임만 자동 촬영(9장)",
        "· 서버는 사진에서 얼굴 특징 벡터(SFace)만 뽑아 저장하고 사진은 버림. 등록자는 등록한 기기에서만 보이고 판별에 쓰임",
        "· 영상 속 얼굴을 YuNet으로 찾고 추적한 뒤, 사진별 벡터와의 최대 코사인 유사도로 등록자 여부 판별(multi-centroid), "
        "애매한 구간은 \"확인 필요\"로 표시"])
    cell(f.rows[1].cells[0], ["주요 기능2", "가상 얼굴·민감 텍스트", "비식별화·저조도"], bold_first=True, align=None)
    cell(f.rows[1].cells[1], [
        "· 등록하지 않은 사람마다 성별·나이·외모를 추정하고, StyleGAN2로 만든 가상 얼굴 풀(98장)에서 성별·외모·나이대가 "
        "맞으면서 다른 사람인 얼굴을 선택",
        "· inswapper로 원본의 표정·시선·고개 각도·조명은 유지하고 신원만 교체, 같은 사람은 영상 끝까지 같은 얼굴 사용",
        "· 고른 얼굴을 표본 프레임에서 먼저 바꿔 보고 원래 사람으로 인식되면 다른 후보나 블러로 대체(교체 후 검증), "
        "결과 영상에서 다시 재식별률을 재고 \"AI-generated face\" 표시",
        "· 민감 텍스트 자동 블러: 영상 속 주민번호·전화번호·이메일·계좌·주소·차량번호·이름 글자를 OCR로 읽어, 형식이 분명하면 "
        "바로, 애매하면 \"확인 필요\"로 블러(가격·날짜·안내문은 그대로)",
        "· 저조도 자동 보정: 어두운 영상인지 스스로 판단해 탐지·인식·OCR 입력만 밝게 보정(결과 영상은 원본 색 유지)",
        "· 모자이크·블러 모드도 선택 가능"])
    cell(f.rows[2].cells[0], ["주요 기능3", "결과 확인·", "보정·공유"], bold_first=True, align=None)
    cell(f.rows[2].cells[1], [
        "· 결과/원본/나란히 비교 재생, 처리 리포트(가린 수·등장 구간·처리 속도·재식별률)",
        "· \"확인 필요\" 항목을 사용자가 결정, 화면 터치로 놓친 부분 직접 가리기 → 서버가 다시 합성",
        "· 처리 중에는 단계마다 바뀌는 그림으로 진행을 보여 주고, 앱을 나가도 알림으로 진행률·완료를 알림(누르면 결과 화면)",
        "· 갤러리 저장·공유, 촬영 중 가려질 얼굴을 실시간 표시하는 촬영 미리보기(온디바이스)"])

    p = find(doc, "기존 유사 서비스, 시장 동향 및 규모")
    nxt = find(doc, "개발 타당성 등")
    cur = bullets(p, [
        "  - 시장 동향: 숏폼·브이로그 확산으로 영상 제작 주체가 일반 사용자로 넓어졌고, 초상권·개인정보 인식이 높아지면서 편집 지식 "
        "없이 쓸 수 있는 보호 도구의 필요성이 커지고 있다. 2026년 시행된 AI 기본법은 생성형 AI 결과물 표시를 요구해, 가상 얼굴 "
        "방식에서도 표시가 필요하다.",
        "  - 유사 서비스 비교",
    ])
    write(nxt, [""])
    comp = [
        ["구분", "일반 영상 편집 앱", "플랫폼 내장 블러", "GAN 비식별화(DeepPrivacy2 등)", "PrivacyBlur"],
        ["처리 방식", "대상 직접 지정·추적", "업로드 후 자동 탐지", "모든 얼굴을 생성 얼굴로", "자동 탐지·추적 + 등록자 제외 + 가상 얼굴"],
        ["등록자 제외", "수동", "수동 선택", "미지원", "자동(얼굴 스캔)"],
        ["화면 속 개인정보 글자", "직접 지정", "직접 지정", "미지원(얼굴·몸만)", "자동 탐지·블러(6유형)"],
        ["영상 자연스러움", "모자이크", "블러", "높음(프레임별 깜빡임 有)", "높음(표정 유지, 사람별 고정)"],
        ["사용 시점·부담", "편집 단계·높음", "업로드 후·중간", "연구용·GPU 필요", "공유 전 앱에서·낮음"],
    ]
    tail = table_after(cur, comp, [2.6, 3.0, 3.0, 3.6, 4.4], T[10], like=p)
    bullets(tail, [
        "  - 차별화 요소",
        "     · 등록자를 자동으로 제외하는 선택적 비식별화",
        "     · 모자이크 대신 표정을 유지하고, 원래 사람과 성별·외모·나이대가 비슷한 가상 얼굴(교체 후 검증으로 재식별 차단)",
        "     · 얼굴과 화면 속 개인정보 글자를 한 번에 처리하고, 어두운 영상은 자동으로 보정",
        "     · 재식별률로 비식별 품질을 수치화",
        "     · 공유 전에 처리하므로 메신저·SNS 어디에 올리든 사용 가능",
        "     · 비교한 서비스 중 \"등록자 자동 제외\"와 \"표정을 유지하는 가상 얼굴 교체\"를 함께 제공하는 곳은 없었다.",
        "  - 개발 타당성: 검증된 오픈소스 사전학습 모델(OpenCV YuNet·SFace, InsightFace, StyleGAN2)을 활용해 대규모 학습 없이 "
        "구현했고, 서버는 GPU 없이 CPU로 동작해 운영 비용이 낮다. 실제로 AWS 무료 플랜 크레딧 안에서 서버를 운영하고 있다.",
    ])

    p = find(doc, "서비스의 구조 및 구성 요소간의 관계를")
    bullets(p, [
        "  - Android 앱(Flutter): 얼굴 스캔, 영상 선택·보호 설정, 진행 화면·알림, 결과 비교·리포트, 확인 필요·직접 가리기, 촬영 미리보기",
        "  - AI 서버(FastAPI, AWS EC2 시드니 리전): 등록자·업로드·작업·리뷰 API와 처리 파이프라인(백그라운드 작업 1개씩). "
        "요청마다 기기 고유번호(X-Device-Id)를 확인해 그 기기의 등록자·작업만 다룬다",
        "  - 저장소: 영상은 S3(퍼블릭 차단·1일 뒤 자동 삭제), 작업 상태·등록자 벡터는 SQLite. EC2의 S3 권한은 IAM 역할로 부여(접근 키 미사용)",
        "  - 처리 흐름: 앱이 업로드 주소 요청 → S3에 영상 직접 업로드 → 작업 생성 → 서버가 분석·합성(백그라운드) → 앱이 진행 상황을 "
        "조회해 화면·알림에 표시 → \"확인 필요\" 결정·직접 가리기 → 재합성 → 결과를 임시 주소(presigned URL)로 재생·저장. 무거운 AI는 "
        "서버에서, 바로 반응해야 하는 얼굴 스캔·촬영 미리보기는 기기(ML Kit)에서 처리하도록 나눴다.",
    ])
    c4 = T[4].rows[0].cells[0]
    cp = c4.paragraphs[0]
    clear(cp)
    cp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    cp.add_run().add_picture(str(FIG / "fig_architecture.png"), width=Cm(16))
    # 구성도 표 바로 뒤 빈 문단 다음에 앱 전체 처리 흐름(처음 실행부터 결과까지)
    gap_p = Paragraph(T[4]._tbl.getnext(), p._parent)
    picture_after(gap_p, FIG / "fig_app_flow.png", 14.2, "그림 1. 앱 전체 처리 흐름(처음 실행부터 결과 저장까지)")

    env = T[5]
    def env_row(i, item, detail):
        cells_ = []
        for c_ in env.rows[i].cells:
            if c_._tc not in [x._tc for x in cells_]:
                cells_.append(c_)
        cell(cells_[-2], item, align=None)
        cell(cells_[-1], detail)
    env_row(1, ["Windows 11 / Android 10+ / Ubuntu 24.04"], ["· 개발: Windows 11, 실행: Android 10 이상(갤럭시 Z 폴드·S23 실기기 테스트)",
                                                           "· 배포 서버: AWS EC2 m7i-flex.large(2vCPU·8GB), Ubuntu 24.04(시드니 리전)"])
    env_row(2, ["VS Code, Android Studio, Git/GitHub, Claude Code"], ["· Flutter 빌드·에뮬레이터·실기기 디버깅, 형상관리(GitHub)",
                                                                    "· AWS CloudShell(배포 스크립트 실행), SSH(서버 코드 업데이트)"])
    env_row(3, ["Dart, Python"], ["· Dart: Flutter 3.38(Riverpod 3, GoRouter, Dio, ML Kit, camera, video_player, 로컬 알림·포그라운드 서비스)",
                                  "· Python 3.10~3.12: FastAPI, OpenCV, ONNX Runtime, boto3, EasyOCR·PyTorch(CPU, OCR·얼굴 풀 생성)"])
    env_row(4, ["YuNet, SFace, ArcFace r50, genderage, inswapper_128, StyleGAN2-ADA, ML Kit"],
            ["· 얼굴 탐지 YuNet / 인식 SFace(판별)·ArcFace(외모 매칭) / 성별·나이 genderage",
             "· 생성: StyleGAN2-ADA(FFHQ) 얼굴 풀, 교체: inswapper_128 / 온디바이스: ML Kit Face Detection"])
    env_row(5, ["사전학습 모델 추론 + 파이프라인 설계 + 임계값 조정"],
            ["· 대규모 학습 없이 사전학습 가중치 사용, 자체 평가셋으로 판별 임계값·재인식 간격·보정 조건·가상 얼굴 선택 규칙 조정",
             "· 가상 얼굴은 미리 생성한 풀을 사람이 검수(품질·성별·나이·외모)해 사용"])
    oth = []
    for c_ in env.rows[6].cells:
        if c_._tc not in [x._tc for x in oth]:
            oth.append(c_)
    cell(oth[1], ["클라우드·테스트·평가"], align=None)
    cell(oth[-1], ["· AWS: EC2 m7i-flex.large·고정 IP, S3, IAM 역할(무료 플랜 크레딧, 12/31까지 운영)",
                   "· 테스트: pytest 52개(S3는 moto로 흉내, 민감 텍스트·기기별 분리·가상 얼굴 선택·교체 후 검증) / 평가: 수동 정답 1,487프레임"])

    # ===== 추진 일정 =====
    sch = T[7]
    weeks = ["1주\n(10/20)", "2주", "3주", "4주", "5주", "6주", "7주\n(12/8)"]
    hdr = []
    for c_ in sch.rows[1].cells:
        if c_._tc not in [x._tc for x in hdr]:
            hdr.append(c_)
    for k, w in enumerate(weeks):
        cell(hdr[3 + k], w.split("\n"), size=9)
    plan = {
        2: ("요구사항·페르소나·기획서 작성", [1, 2]), 3: ("기존 방법 분석·모델 후보 비교", [2, 3]),
        4: ("파이프라인·API 설계", [3, 4]), 5: ("FastAPI 서버·판별·저조도·추적 구현", [4, 5, 6]),
        6: ("평가셋 정량 평가(F1·FPS)", [6, 7]), 7: ("가상 얼굴 생성·교체, 성능 개선", [6, 7]),
        8: ("앱 화면 흐름·와이어프레임", [1, 2]), 9: ("사용자 시나리오·얼굴 등록 방식 분석", [2, 3]),
        10: ("디자인·브랜드·API 계약", [4, 5]), 11: ("Flutter 앱·얼굴 스캔·AWS 배포 구성", [5, 6, 7]),
        12: ("실기기·에뮬레이터 테스트", [6, 7]), 13: ("AWS 배포·APK·보고서·시연 영상", [7]),
    }
    for ri, (txt, ws) in plan.items():
        row = []
        for c_ in sch.rows[ri].cells:
            if c_._tc not in [x._tc for x in row]:
                row.append(c_)
        cell(row[2], [txt], size=9)
        for w in ws:
            c_ = row[2 + w]
            cell(c_, ["→"], size=9, align=WD_ALIGN_PARAGRAPH.CENTER)
            shd = OxmlElement("w:shd"); shd.set(qn("w:val"), "clear"); shd.set(qn("w:fill"), "B9B2F5")
            c_._tc.get_or_add_tcPr().append(shd)
    first = []
    for c_ in sch.rows[2].cells:
        if c_._tc not in [x._tc for x in first]:
            first.append(c_)
    cell(first[0], ["주요", "기능", "(1)", "AI 서버"], size=9, align=None)
    second = []
    for c_ in sch.rows[8].cells:
        if c_._tc not in [x._tc for x in second]:
            second.append(c_)
    cell(second[0], ["주요", "기능", "(2)", "앱·배포"], size=9, align=None)
    anchor = find(doc, "적용하려는 AI에 대한 설명")   # 같은 본문 서식을 빌려 만든 뒤 일정 표 바로 뒤로 옮긴다
    role = after(anchor, ["  - 역할·일정: 1인 개발로 \"AI 서버\"와 \"앱·배포\"를 병행했다. API 계약을 먼저 정해 앱은 Mock 모드로 "
                          "만들었고, 판별 구현(4~6주)을 정량 평가(6~7주)보다 앞에 두었다. 7주 이후(12/9~12/16)에는 실기기 피드백 반영(교체 후 검증, "
                          "신분증 처리), AWS 운영, 보고서 정리를 했다."], 13)
    sch._tbl.addnext(role._element)
    # 표 뒤 여백용 빈 문단이 밀려 쪽 나눔만 남은 빈 쪽이 생기지 않게, 쪽 나눔이 없는 빈 문단 2개를 지운다
    nxt = role._element.getnext()
    for _ in range(2):
        if (nxt is None or nxt.tag != qn("w:p") or "".join(t.text or "" for t in nxt.iter(qn("w:t"))).strip()
                or nxt.findall(".//" + qn("w:br"))):
            break
        gone, nxt = nxt, nxt.getnext()
        gone.getparent().remove(gone)

    # ===== AI 적용 방법 =====
    p = find(doc, "적용하려는 AI에 대한 설명")
    p2_ = find(doc, "AI 활용 목적, AI 처리과정, 기대효과 등")
    write(p2_, [""])
    cur = bullets(p, [
        "- 적용 AI",
        "     · 얼굴 탐지 YuNet(OpenCV Zoo): 작은 얼굴·옆모습까지 빠르게 찾는 경량 모델, 5점 랜드마크(눈·코·입꼬리) 제공",
        "     · 얼굴 인식 SFace(128차원): 등록자 판별과 재식별 검사, ArcFace w600k_r50(512차원): 가상 얼굴 외모 매칭·외모(동아시아 여부) "
        "판단·교체 신원 벡터",
        "     · 성별·나이 추정 InsightFace genderage: 영상 속 사람과 풀 얼굴을 같은 모델로 재서 성별·나이를 맞춤(풀 얼굴 89장 기준 성별 "
        "정확도 97%)",
        "     · 생성형 AI: StyleGAN2-ADA(FFHQ)로 실존하지 않는 얼굴을 생성해 풀을 만들고, inswapper_128로 표정을 유지한 채 신원만 교체",
        "     · OCR EasyOCR(한국어·영어): 영상 속 글자를 읽고 정규식으로 개인정보 6유형 판정, "
        "(선택 기능) 애매한 글자만 Claude API로 문맥 재판단(평가·배포 서버에서는 끔)",
        "     · 온디바이스 ML Kit: 얼굴 스캔 등록의 고개 각도 측정, 촬영 미리보기 실시간 얼굴 표시",
        "- AI 활용 목적: 사람이 프레임마다 하던 \"찾기 → 판단하기 → 가리기\"를 자동화하고, 규칙으로는 할 수 없는 \"이 사람이 "
        "등록자인가\", \"누구로 바꿔야 자연스러운가\"를 AI가 판단한다.",
        "- AI 처리 과정",
        "     ① 업로드: 앱이 presigned URL로 영상을 S3에 직접 업로드",
        "     ② 밝기 판단·보정: 프레임 60장의 중앙 80% 휘도 중앙값 < 90이고 75퍼센타일 < 120이면 어두운 영상 → "
        "탐지·인식·OCR 입력만 전역 감마(목표 휘도 130) + CLAHE, 흐리면 언샤프 마스크. 결과 영상은 원본 색 유지, 보정본에서 못 찾으면 원본 재탐지",
        "     ③ 탐지·추적: YuNet 탐지 → IoU 추적으로 사람마다 ID 유지(잠깐 놓쳐도 20프레임까지 유지)",
        "     ④ 등록자 판별: 새 ID와 15프레임마다 SFace 벡터를 구해 등록자 벡터들과의 최대 유사도 s 계산. "
        "s ≥ τ(원본 0.40, 보정본 0.43)면 등록자, s < τ−0.06이면 비등록자, 그 사이는 일단 가리고 \"확인 필요\"",
        "     ⑤ 성별·나이·외모: genderage(ID별로 성별은 다수결, 나이는 중앙값)와 ArcFace 평균 벡터 계산, 끊긴 ID는 같은 프레임에 함께 나오지 않고 유사도 0.5 "
        "이상이면 같은 사람으로 묶음",
        "     ⑥ 가상 얼굴 고르기: 원래 사람과 다른 사람(ArcFace < 0.3, SFace < 0.25)인 풀 얼굴 중에서 성별 → 외모(사람이 단 동아시아 "
        "외모 라벨로 만든 ArcFace 방향) → 추정 나이(±8세, ±15세) 순으로 맞는 후보를 먼저 보고, 그 안에서 인상이 비슷한 순서로 후보 6개를 뽑음",
        "     ⑦ 교체 후 검증·교체: 후보마다 그 사람의 표본 3프레임을 실제로 바꿔 SFace로 원래 사람과 비교해, 0.30 미만인 첫 후보를 쓴다"
        "(없으면 0.40 미만 중 가장 낮은 후보). 6개 모두 0.40 이상이면 그 사람은 블러로 가린다. 고른 얼굴은 inswapper로 프레임마다 "
        "교체(랜드마크 이동평균으로 떨림 완화)",
        "     ⑧ 민감 텍스트: 10프레임마다 EasyOCR로 글자를 읽어 주민번호·휴대폰·계좌·차량번호·동호수 등 형식이 분명하면 바로, "
        "긴 숫자·지명·소속처럼 넓은 규칙에만 걸리면 \"확인 필요\"로 가림 → 앞뒤 10프레임 동안 글자 영역 블러",
        "     ⑨ 재식별 검사·인코딩: 15프레임마다(교체 후 검증과 겹치지 않는 프레임) 바뀐 얼굴을 다시 인식해 재식별률 계산, "
        "\"AI-generated face\" 표시, H.264 + 원본 오디오",
        "- 데이터 구성: ① 판별 평가셋 1,487프레임(기존에 직접 촬영·수동 라벨링한 데이터, 사람 2,028명분) ② 가상 얼굴 풀(StyleGAN2 "
        "900장 생성 → 자동 필터 780장 → 직접 검수 98장, 성별·나이대·외모·안경 라벨) ③ 민감 텍스트 평가 영상(지어낸 개인정보 카드, "
        "밝은/어두운 두 벌) ④ 밤 수준 저조도 조건(평가셋 프레임을 어둡게 합성). 모델을 새로 학습하는 대신 이 데이터로 임계값과 "
        "선택 규칙을 정하고 검증했다.",
        "- 기대효과: 모자이크 없이 자연스러운 영상을 유지하면서 비동의자의 신원을 보호하고, 판별·재식별을 수치로 확인할 수 있다.",
    ])
    picture_after(cur, FIG / "fig_pipeline.png", 16.5, "그림 2. AI 모델 처리 파이프라인")

    # ===== 기술 개발 방법 =====
    p = find(doc, "추진방식(UI/UX 및 디자인 수행 방식")
    bullets(p, [
        "   - 추진 방식: 기능 단위로 \"구현 → 실기기 확인 → 문제 발견 → 개선\"을 짧게 반복했다. 모든 변경은 GitHub에 커밋으로 기록했다.",
        "   - UI/UX: \"세 번 이내 터치로 처리 시작\", \"결과 확인에 집중\"을 원칙으로 화면 흐름을 설계하고, 브랜드 로고·인트로 "
        "애니메이션·그라데이션 테마, 처리 단계별 그림과 진행·완료 알림으로 완성도를 높였다.",
        "   - 사용자 피드백: 실기기 시연에서 나온 피드백(합성이 어색함, 외국인 얼굴만 나옴, 다른 폰의 등록자가 보임, 처리 중 앱을 "
        "나가면 진행을 알 수 없음 등)을 바로 개선에 반영했다.",
    ])
    dev = T[9]
    def dev_cell(ri, lines):
        row = []
        for c_ in dev.rows[ri].cells:
            if c_._tc not in [x._tc for x in row]:
                row.append(c_)
        cell(row[-1], lines)
    for ri, label in ((2, ["주요 기능 1", "얼굴 스캔·판별"]), (3, ["주요 기능 2", "가상 얼굴"]), (4, ["주요 기능 3", "앱·결과 확인"])):
        row = []
        for c_ in dev.rows[ri].cells:
            if c_._tc not in [x._tc for x in row]:
                row.append(c_)
        cell(row[-2], label, size=10, bold_first=True, align=None)
    dev_cell(1, ["· 기획서의 시장 조사·경쟁 서비스 비교, 기존 방법(YOLO + FaceNet)의 밝은/어두운 조건 결과 분석",
                 "· 페르소나(1인 크리에이터·일반 공유자)와 사용 시나리오 정의"])
    dev_cell(2, ["· 얼굴 스캔: ML Kit 고개 각도로 9구간 자동 촬영, 카메라 프레임(NV21)을 JPEG로 변환하는 처리를 별도 isolate로 구현",
                 "· 판별: OpenCV YuNet·SFace(오픈소스, MIT·Apache-2.0) 활용, 임계값은 평가셋으로 조정",
                 "· 저조도: 밝기 판단·감마+CLAHE·적응형 샤픈 보정을 서버 모듈로 넣어 탐지·OCR 입력에만 적용"])
    dev_cell(3, ["· StyleGAN2로 얼굴 900장 생성 → 자동 필터(얼굴 1개·정면·조명) → 직접 검수·라벨링(성별·나이·외모) → 98장",
                 "· 2D 붙이기 방식이 어색해 InsightFace inswapper로 교체, genderage·ArcFace로 성별·외모·나이 단계 선택(직접 구현 + 오픈소스 모델)",
                 "· 민감 텍스트: EasyOCR + 기존 정규식을 앱 유형 6가지로 나누고 확실/애매 판정, 날짜·시각 제외(직접 구현)"])
    dev_cell(4, ["· Flutter 앱: Riverpod·GoRouter·Dio, 서버 없이 동작하는 Mock 모드와 서버 모드를 같은 인터페이스로 구현",
                 "· 서버 주소 설정, 원본/결과 독립 재생(HDR 원본 대응) 등 실기기 문제를 반영",
                 "· 처리 진행: 단계별 애니메이션(이미지 파일 없이 코드로 그림), 포그라운드 서비스로 앱 밖 진행률·완료 알림(직접 구현)"])
    dev_cell(5, ["· 디자인: 사람 실루엣(왼쪽 선명·오른쪽 모자이크) 로고, 스캔 라인 인트로 애니메이션, Pretendard 폰트",
                 "· 배포: CloudShell 스크립트로 EC2·S3·IAM·고정 IP를 만들고 서버를 자동 설치, 평가 기간 뒤 자동 중지·일괄 삭제",
                 "· 기기별 분리: 로그인 없이 앱이 만든 무작위 기기 번호로 서버 데이터를 나눔(자동 테스트 5개로 검증)"])

    # ===== 문제점 및 해결방법 =====
    pb = T[10]
    fm_gain = (f" → 바뀐 얼굴 나이 차이 {FM['A']['age_gap']:.1f}→{FM['C']['age_gap']:.1f}세, 외모 유지 "
               f"{FM['A']['look_kept']*100:.1f}→{FM['C']['look_kept']*100:.1f}%") if FM else ""
    cell(pb.rows[1].cells[1], [
        "· 얼굴 사진을 2D로 붙이는 방식은 표정·각도가 맞지 않아 매우 어색함",
        "· 가상 얼굴의 성별·외모·나이대가 원본과 달라 이질감(FFHQ는 서양인·젊은 얼굴 위주, 나이대 구간이 넓음)",
        "· 원본과 닮은 가상 얼굴을 고를수록 바뀐 얼굴이 원래 사람으로 다시 인식될 위험이 커짐"
        + (f"(재식별률 {nv_reid*100:.1f}%)" if nv_reid is not None else ""),
        "· 추적이 끊기면 같은 사람에게 다른 가상 얼굴이 붙음",
        "· 기존 정규식의 지명 규칙이 '영업시간·자동차' 같은 일반 단어까지 가림",
        "· 신분증을 눕혀 찍으면 글자를 못 읽고, 글자 블러가 카드를 크게 덮어 어색함",
        "· 삼성 HDR(HEVC 10bit) 원본을 일부 기기에서 재생 못 해 결과까지 안 보임",
        "· 처리 중 앱을 나가면 진행 상황을 알 수 없음"])
    cell(pb.rows[1].cells[2], [
        f"· inswapper로 교체해 표정·시선·각도·조명 유지(재식별률 {syn.get('reid_rate', 0)*100:.1f}%)",
        "· 성별 → 외모(동아시아 여부) → 추정 나이 순 단계 선택, 동아시아 외모 얼굴 보강(32장)" + fm_gain,
        "· 평가를 앱과 같은 경로로 고친 뒤 교체 후 검증 추가: 후보 6개를 표본 3프레임에서 실제로 바꿔 원래 사람으로 인식되지 "
        f"않는 얼굴만 쓰고, 모두 인식되면 블러 → 재식별률 {syn.get('reid_rate', 0)*100:.1f}%",
        "· 같은 프레임에 함께 나오지 않고 유사도가 높은 ID를 같은 사람으로 묶음",
        "· 어절 끝(강남구·역삼동)에서만 보도록 좁히고 날짜·시각 제외, 애매한 글자는 \"확인 필요\"로 사용자에게 확인",
        "· 제목(주민등록증 등)으로 신분증을 알아보고 90°·270° 돌려서도 읽음, 이름·주민번호·주소 줄만 얇게 모자이크",
        "· 원본·결과 플레이어를 분리해 결과는 항상 재생, 원본만 안내",
        "· 포그라운드 서비스로 앱 밖에서도 진행률 알림, 끝나면 완료 알림(누르면 결과 화면)"])
    cell(pb.rows[2].cells[1], [
        "· 1인 개발로 앱·서버·AI를 짧은 기간에 동시에 진행",
        "· 실기기 USB 연결이 수시로 끊겨 업로드 실패",
        "· AWS 새 계정(프로젝트 계정)은 시드니 리전만 허용하고, 무료 플랜에서는 t3.large를 쓸 수 없어 배포 실패"])
    cell(pb.rows[2].cells[2], [
        "· API 계약을 먼저 정하고 Mock 모드로 앱 화면을 먼저 완성한 뒤 서버 연결",
        "· 와이파이 연결 + 앱 안에서 서버 주소 변경 기능, 에뮬레이터로 화면 검증",
        "· 리전별 권한 조회로 원인을 찾아 시드니에 배포, 무료 플랜 대상인 m7i-flex.large로 바꾸고 시작 전 확인 단계 추가 → 12/31까지 운영"])
    cell(pb.rows[3].cells[1], [
        "· inswapper·genderage·StyleGAN2 가중치는 비상업·연구용 라이선스",
        "· CPU에서 가상 얼굴 합성이 느림(1080p 약 1.3 FPS)",
        "· 서버 운영 비용"])
    cell(pb.rows[3].cells[2], [
        "· 상용화 시 상업 이용 가능한 모델로 교체하거나 라이선스 확보",
        "· GPU 인스턴스·모델 경량화, 사람 수만큼만 합성",
        "· 무료 플랜 크레딧으로 운영, 평가 기간(12/31)이 끝나면 자동 중지 후 일괄 삭제(시연용은 60분 무요청 시 자동 중지)"])
    cell(pb.rows[4].cells[1], ["· 얼굴 교체는 딥페이크 기술로 오용 우려", "· 얼굴·영상 데이터 유출 우려",
                               "· 여러 사람이 한 서버를 쓰면 서로의 등록자·작업이 보임", "· 시연 서버는 HTTPS 없이 HTTP로 통신"])
    cell(pb.rows[4].cells[2], ["· 실존 인물이 아닌 GAN 가상 인물만 사용, 원래 사람·등록자와 닮은 얼굴 제외, \"AI-generated face\" 표시",
                               "· 사진 대신 벡터만 저장, S3 퍼블릭 차단·1일 자동 삭제, 접근 키 없이 IAM 역할 사용",
                               "· 기기 고유번호로 데이터 분리(다른 기기의 것은 조회·삭제 불가). 비밀번호가 평문으로 오가지 않게 로그인 대신 선택",
                               "· 영상은 S3 HTTPS 링크로 오가고 등록 사진은 벡터로 바꾼 뒤 버림. 상용화 시 도메인·HTTPS 적용"])

    # ===== 개발 결과물 =====
    p = find(doc, "앱(Google Play, App Store) 다운로드 링크")
    q1 = find(doc, "직접 사용해 볼 수 있는 결과물 링크가 존재하는 경우는 하이퍼링크")
    q2 = find(doc, "테스트 가능한 아이디 / 비밀번호")
    q3 = find(doc, "소스코드 다운로드 가능한 깃허브")
    q4 = find(doc, "페이지 연결안됨, 다운로드 불가")
    for q in (q1, q2, q3, q4):
        write(q, [""])
    bullets(p, [
        ["- 앱 다운로드(APK, Android): ", (APK, {"link": APK})],
        "    · Google Play 대신 GitHub Release로 설치 파일(PrivacyBlur-server.apk)을 제공한다. 앱이 AWS 서버에 연결되어 얼굴 스캔 "
        "등록부터 가상 얼굴 합성까지 실제 AI 처리를 해 볼 수 있고, 회원가입·로그인 없이 바로 쓸 수 있다.",
        "    · 서버는 2026년 12월 31일까지 운영하며, 데이터는 기기별로 나뉘어 다른 사람의 등록자·작업은 보이지 않는다.",
        "    · 설치: 안드로이드 폰에서 링크 열기 → APK 다운로드 → \"출처를 알 수 없는 앱 설치\" 허용 → 설치",
        "    · 사용 순서: ① 본인 얼굴 등록(얼굴 스캔 — 고개를 천천히 돌리면 9장 자동 촬영) ② \"영상 골라서 보호하기\" → 보호 설정"
        "(가상 얼굴 기본, 그대로 둘 사람 선택) → \"처리 시작\" ③ 진행 화면이나 알림으로 완료 확인 → 결과/원본/나란히 비교와 "
        "리포트 확인 ④ 필요하면 \"확인 필요\" 결정·직접 가리기 ⑤ 저장·공유",
        "    · 사용 팁: 10~20초 길이의 짧은 영상을 권장한다(서버가 CPU로 처리해 1분 영상은 몇 분 걸림). 처리 중 앱을 나가도 "
        "알림으로 진행률과 완료를 알려 준다.",
        "- 시연 영상: 별도 파일로 첨부(실기기 촬영·처리 과정 시연)",
        ["- 소스코드(GitHub): ", (REPO, {"link": REPO})],
        "    · app/ (Flutter 앱), server/ (FastAPI AI 서버), deploy/ (AWS 배포 스크립트), docs/ (보고서 그림·평가)",
    ])
    p = find(doc, "산출물 유형(앱, 웹, 플랫폼, 게임 등)")
    bullets(p, [
        "  - ① PrivacyBlur Android 앱(Flutter, AWS 서버 연결 APK) ② AI 처리 서버(FastAPI, AWS에서 운영) "
        "③ AWS 배포 스크립트(EC2·S3·IAM 생성, 자동 설치, 삭제) ④ 가상 얼굴 풀(98장)·평가 스크립트 ⑤ 시연 영상 ⑥ 최종 보고서",
    ])

    p = find(doc, "기능별 설명, 동작의 정확성 등 상세내용")
    cur = bullets(p, ["  - 구현 현황(기획 대비): 기획한 핵심 기능은 모두 동작하고, 사용성 설문(SUS)과 GPU 가속은 남은 과제다."])
    cur = table_after(cur, [
        ["기능", "우선순위", "상태", "확인 방법"],
        ["얼굴 스캔 등록·등록자 판별", "1", "완료", f"평가셋 F1 {b['f1']:.3f}(밝은 장면), 실기기"],
        ["가상 얼굴 교체(표정 유지)·교체 후 검증·재식별 검사", "1", "완료", f"재식별률 {syn.get('reid_rate', 0)*100:.1f}%, 실기기"],
        ["결과 비교·처리 리포트·저장/공유", "1", "완료", "실기기"],
        ["확인 필요·직접 가리기 → 재합성", "2", "완료", "실기기"],
        ["민감 텍스트 블러", "2", "완료(LLM 재판단은 선택 기능)", f"카드 영상 F1 {tb['f1']:.3f}(밝은 영상)"],
        ["저조도 보정", "2", "완료", f"밤 수준 얼굴 탐지 {nf['detect_rate']*100:.1f}→{nn['detect_rate']*100:.1f}%"],
        ["촬영 미리보기(온디바이스)", "3", "완료", "실기기"],
        ["진행 화면 그림·진행/완료 알림", "3", "완료", "실기기"],
        ["기기별 데이터 분리(로그인 없음)", "3", "완료", "자동 테스트 5개"],
        ["AWS 배포·운영", "3", "완료(12/31까지)", "실제 영상 처리"],
        ["사용성 설문(SUS)", "-", "미실시", "지인 시연 피드백으로 대체"],
        ["GPU 가속·HTTPS", "-", "향후 과제", "-"],
    ], [5.8, 1.6, 4.2, 5.0], T[10], like=p)
    write(cur, ["  - 품질 확인: 서버 자동 테스트 52개(S3 저장·민감 텍스트·저조도·기기별 분리·가상 얼굴 선택·교체 후 검증) 통과, 실기기 2대"
                "(갤럭시 Z 폴드·S23)에서 등록 → 처리 → 결과 확인, AWS 서버에서 실제 영상 처리 확인"], 13)
    cur = after(cur, [
        "  - 앱 화면: 인트로(사람 실루엣 위로 스캔 라인이 지나가며 모자이크가 선명해지는 애니메이션) → 홈(핵심 문구·주요 버튼·등록자 "
        "요약·최근 작업) → 얼굴 스캔 등록 → 보호 설정(가상 얼굴/모자이크/블러, 그대로 둘 사람, 저조도 보정) → 처리 진행(진행 링 안에서 "
        "단계마다 그림이 바뀌고, 앱 밖에서는 알림으로 진행률·완료 표시) → 결과(결과/원본/나란히 비교, 처리 리포트, 저장·공유)",
    ], 13, like=p)
    cur = picture_after(cur, FIG / "fig_screens_1.jpg", 16.5, "그림 3. 앱 화면 ① 시작·등록")
    cur = picture_after(cur, FIG / "fig_screens_2.jpg", 16.5, "그림 4. 앱 화면 ② 처리·결과")
    cur = after(cur, ["  - 가상 얼굴 결과: 등록한 사람은 그대로 두고, 등록하지 않은 사람은 같은 성별에 외모·나이대가 비슷한 가상 인물로 바뀌며 "
                      "표정·시선·고개 각도는 원본을 따른다. 결과 영상 오른쪽 아래에 \"AI-generated face\"가 표시된다."], 13, like=p)
    cur = picture_after(cur, FIG / "fig_result_compare.jpg", 15.5, "그림 5. 원본과 결과 비교(실기기 촬영 영상)")
    cur = picture_after(cur, FIG / "fig_result_faces.jpg", 16.5, "그림 6. 얼굴 확대 비교")
    cur = after(cur, ["  - 가상 얼굴 풀: StyleGAN2로 900장을 생성해 자동 필터(얼굴 1개·정면·좌우 조명 균일)를 통과한 780장 중 사람이 "
                      "검수한 98장(남 38·여 60, 동아시아인 외모 32)을 사용한다. 아이·모자·가림·생성 오류가 있는 얼굴은 제외했다. "
                      "안경 얼굴은 inswapper가 신원만 옮겨 결과에 안경이 생기지 않는 것을 확인하고 포함했다(2D 붙이기 방식일 때만 제외). "
                      "동아시아 외모의 중년 얼굴이 부족해(여성 0장) 검수하지 않은 후보 656장에서 외모·추정 나이로 후보를 추린 뒤 "
                      "직접 보고 8장을 더했다."], 13, like=p)
    cur = picture_after(cur, FIG / "fig_face_pool.jpg", 16.5, "그림 7. 가상 얼굴 풀 예시(실존하지 않는 인물)")
    cur = after(cur, ["  - 민감 텍스트 결과: 전화번호·주민번호·계좌·주소 같은 글자는 그 영역만 블러로 가리고, 가격·날짜·안내 문구는 그대로 "
                      "둔다. 어두운 영상은 저조도 보정본으로 글자를 읽는다. 신분증은 제목(주민등록증 등)을 찾으면 카드 위 이름·주민번호·주소 "
                      "줄만 얇게 모자이크하고, 카드를 옆으로 눕혀 찍어도 돌려서 읽는다. 처리 리포트에 유형별 개수가 표시된다."], 13, like=p)
    cur = picture_after(cur, FIG / "fig_text_blur.jpg", 15.5, "그림 8. 민감 텍스트 블러(위: 밝은·어두운 영상 · 지어낸 정보, 아래: 신분증 앱 결과 화면)")
    cur = after(cur, ["  - 저조도 보정: 어두운 영상에서는 판단용 프레임만 밝기·대비를 끌어올려 얼굴과 글자를 찾고, 결과 영상은 원본 색 그대로 "
                      "만든다."], 13, like=p)
    cur = picture_after(cur, FIG / "fig_lowlight.jpg", 14.0, "그림 9. 저조도 보정 예시(왼쪽: 밤 수준 프레임, 오른쪽: 판단용 보정본)")
    cur = after(cur, [("  - 정량 평가", {"bold": True})], 13, like=p)
    cur = after(cur, ["    · 성능 개선 한눈에 보기: 개선 전과 후를 같은 평가 데이터·같은 정답으로 비교했다. 측정 조건과 자세한 표는 "
                      "아래에 이어진다."], 13, like=p)
    gain = [
        ["항목", "개선 전", "개선 후", "무엇을 바꿨나"],
        ["등록자 판별 F1(밝은 장면)", "0.746(논문 방법)", f"{b['f1']:.3f}",
         "얼굴 직접 탐지(YuNet) + 추적 ID 단위 판정 + 사진별 벡터"],
        ["등록자를 잘못 가림(정밀도)", "0.845(논문 방법)", f"{b['precision']:.3f}(오가림 {b['fp']}건)",
         "등록 사진마다 벡터를 두고 최대 유사도로 판별"],
        ["가상 얼굴 재식별률", f"{nv_reid*100:.1f}%(검증 없음)" if nv_reid is not None else "-",
         f"{syn.get('reid_rate', 0)*100:.1f}%", "교체 후 검증: 바꿔 보고 다시 인식되면 다른 얼굴·블러"],
    ]
    if FM:
        gain += [
            ["가상 얼굴 나이 차이", f"{FM['A']['pool_age_gap']:.1f}세", f"{FM['C']['pool_age_gap']:.1f}세",
             "성별 → 외모 → 추정 나이 순 단계 선택"],
            ["외모(동아시아 여부) 유지", f"{FM['A']['look_kept']*100:.1f}%", f"{FM['C']['look_kept']*100:.1f}%",
             "외모 방향 매칭 + 동아시아 얼굴 보강"],
        ]
    gain += [
        ["밤 수준 얼굴 탐지(저조도)", f"{nf['detect_rate']*100:.1f}%(놓침 {nf['people']-nf['detected']}명)",
         f"{nn['detect_rate']*100:.1f}%(놓침 {nn['people']-nn['detected']}명)", "밝기 판단 후 감마·CLAHE·샤픈 보정"],
        ["민감 텍스트 F1(밝은 / 어두운)", "-", f"{tb['f1']:.3f} / {te['f1']:.3f}",
         "OCR + 정규식 6유형, 애매한 글자는 확인 필요"],
        ["일반 글자를 잘못 가림", "지명 규칙이 일반 단어까지 가림", f"{tb['fp'] + tr['fp'] + te['fp']}건",
         "어절 끝에서만 지명 판정, 날짜·시각 제외"],
    ]
    cur = table_after(cur, gain, [4.0, 3.2, 2.9, 6.5], T[10], like=p)
    write(cur, ["    · 평가셋: 기존에 직접 촬영·수동 라벨링한 1,487프레임(사람 2,028명분, \"가려야 함\" 843 / \"등록자\" 1,195). "
                f"휘도 중앙값 90 미만인 {EVAL['dark_frames']}프레임을 어두운 조건으로 분류했다."], 13)
    cur = after(cur, ["    · 방법: 등록자를 밝은 프레임 5장으로 등록하고 나머지 프레임으로 평가했다. 정답 상자 안의 얼굴이 \"가림\" 판정이면 1, "
                      "얼굴을 못 찾거나 \"그대로\"면 0으로 보고 정확도·정밀도·재현율·F1을 계산했다(scripts/eval_research_set.py)."], 13, like=p)
    ev = [
        ["조건", "인원(N)", "정확도", "정밀도", "재현율", "F1", "비고"],
        ["밝은 장면", str(b["n"]), f"{b['accuracy']:.3f}", f"{b['precision']:.3f}", f"{b['recall']:.3f}", f"{b['f1']:.3f}",
         f"등록자 오가림 {b['fp']}건, 놓침 {b['fn']}건"],
        ["어두운 장면", str(d["n"]), f"{d['accuracy']:.3f}", "-", "-", "-",
         f"가려야 할 사람이 {d['tp']+d['fn']}명뿐이라 F1 산출 불가. 등록자 유지율 {keep_rate*100:.1f}%"],
        ["전체", str(a["n"]), f"{a['accuracy']:.3f}", f"{a['precision']:.3f}", f"{a['recall']:.3f}", f"{a['f1']:.3f}", ""],
    ]
    cur = table_after(cur, ev, [2.2, 1.6, 1.6, 1.6, 1.6, 1.4, 6.6], T[10], like=p)
    write(cur, [("  - 성능 개선(논문 방법 대비)", {"bold": True})], 13)
    cur = after(cur, ["    · 논문 방법: YOLOv8 사람 탐지 → MTCNN 얼굴 탐지 → FaceNet(InceptionResnetV1) 임베딩을 등록자 평균 벡터 "
                      "1개와 비교(임계값 0.40)하고, 어두운 영상에서만 조건부 보정·폴백을 더했다."], 13, like=p)
    cur = after(cur, ["    · 논문 결과: 밝은 조건 F1 0.707 → 0.746, 어두운 조건 F1 0.480 → 0.581(정확도 +17.5%p)."], 13, like=p)
    cur = after(cur, ["    · 이번 프로젝트는 논문 결과에서 남은 문제를 아래처럼 개선했다. 효과는 논문과 같은 1,487프레임·같은 정답으로 잰 "
                      "밝은 조건 값이다(어두운 영상은 별도 조건으로 평가)."], 13, like=p)
    imp = [
        ["논문 결과에서 남은 문제", "이번 개선", "지표 변화"],
        ["가려야 할 사람을 놓침(재현율 0.667)",
         "얼굴을 바로 찾는 YuNet(5점 랜드마크) + IoU 추적(잠깐 놓쳐도 20프레임 유지)",
         f"재현율 0.667 → {b['recall']:.3f}"],
        ["등록자 평균 벡터 1개라 고개 각도가 바뀌면 유사도가 떨어짐",
         "등록 사진마다 벡터를 두고 최대 유사도로 판별(앱은 9각도 스캔, 평가는 5장)",
         f"정밀도 0.845 → {b['precision']:.3f}(등록자 오가림 {b['fp']}건)"],
        ["프레임마다 따로 판정해 같은 사람이 가려졌다 풀렸다 함",
         "추적 ID 단위로 15프레임마다 다시 인식해 판정을 모으고, 애매한 구간은 \"확인 필요\"로 사용자 확인",
         f"정확도 0.811 → {b['accuracy']:.3f}, F1 0.746 → {b['f1']:.3f}"],
        ["어두운 영상에서 탐지·인식 실패",
         "조건부 보정·폴백을 서버 파이프라인에 넣고, 보정본 전용 임계값 0.43 추가",
         f"밤 수준 얼굴 탐지 {nf['detect_rate']*100:.1f} → {nn['detect_rate']*100:.1f}%"],
        ["모자이크가 영상 품질을 떨어뜨림",
         "표정을 유지하는 가상 얼굴 교체(성별·외모·나이 단계 선택) + 교체 후 검증(원래 사람으로 인식되면 다른 후보·블러)",
         f"재식별률 {syn.get('reid_rate', 0)*100:.1f}%" + (f"({nv_txt})" if nv_txt else "")
         + (f", 바뀐 얼굴 나이 차이 {FM['A']['age_gap']:.1f} → {FM['C']['age_gap']:.1f}세" if FM else "")],
    ]
    cur = table_after(cur, imp, [4.4, 7.6, 4.6], T[10], like=p)
    write(cur, ["    · 해석: 등록 방식과 탐지기가 달라 모델끼리의 순수 비교는 아니며, 개선은 탐지·추적·판별 방식을 포함한 파이프라인 "
                "전체의 차이다."], 13)
    cur = after(cur, ["    · 이번 평가셋의 어두운 프레임에는 가려야 할 사람이 1명뿐이라 논문의 어두운 조건 F1과는 직접 비교하지 않고, 같은 "
                      "프레임을 밤 수준으로 어둡게 만든 조건에서 보정 효과를 따로 확인했다(아래)."], 13, like=p)
    cur = after(cur, ["    · 저조도 보정 효과: 평가셋의 어두운 프레임 645장(사람 653명)으로 보정 켬/끔을 비교했다(scripts/eval_lowlight.py). "
                      f"이 프레임들은 휘도 중앙값 {LL['dim']['probe']['y_median']:.0f}·75퍼센타일 {LL['dim']['probe']['y_p75']:.0f}로 "
                      "'조금 어두운' 수준이라, 같은 프레임을 밝기 ×0.3 + 센서 노이즈로 밤 수준"
                      f"(중앙값 {LL['night']['probe']['y_median']:.0f})까지 어둡게 한 조건도 만들었다."], 13, like=p)

    def ll_row(cond, judge, on, r):
        return [cond, judge, on, f"{r['detect_rate']*100:.1f}% ({r['detected']}/{r['people']})",
                f"{r['recognize_rate']*100:.1f}%", f"{r['mean_sim']:.3f}"]
    ll = [
        ["조건", "밝기 판단", "보정", "얼굴 탐지율", "등록자 인식률", "등록자 평균 유사도"],
        ll_row("조금 어두움", "보정 안 함" if not LL["dim"]["probe"]["dark"] else "보정", "끔", dm_off),
        ll_row("", "", "켬(강제)", dm_on),
        ll_row("밤 수준", "보정" if LL["night"]["probe"]["dark"] else "보정 안 함", "끔", nf),
        ll_row("", "", "켬", nn),
    ]
    cur = table_after(cur, ll, [2.4, 3.0, 1.8, 3.4, 2.8, 3.2], T[10], like=p)
    miss_off, miss_on = nf['people'] - nf['detected'], nn['people'] - nn['detected']
    write(cur, [f"    · 해석: 밤 수준 영상에서 보정으로 놓친 얼굴이 {miss_off}명 → {miss_on}명으로 약 "
                f"{round((1 - miss_on / max(1, miss_off)) * 100)}% 줄어, 가려야 할 사람을 놓칠 위험이 낮아졌다."], 13)
    cur = after(cur, ["    · 등록자 유사도는 그대로였다(보정본에는 더 엄격한 임계값 0.43을 써서 인식률은 비슷)."], 13, like=p)
    cur = after(cur, [f"    · 조금 어두운 프레임에 억지로 보정하면 인식률이 {dm_off['recognize_rate']*100:.1f}% → "
                      f"{dm_on['recognize_rate']*100:.1f}%로 떨어져, \"정말 어두울 때만 보정\"하는 판단이 필요함을 확인했다."], 13, like=p)
    cur = after(cur, ["    · 민감 텍스트: 지어낸 개인정보 카드 "
                      f"{TEXT['positives']}장과 일반 글자 카드 {TEXT['cards'] - TEXT['positives']}장(가격·날짜·영업시간·안내문 등)을 "
                      f"1초씩 보여 주는 영상을 밝은/어두운 두 벌로 만들어 카드 단위로 채점했다(scripts/eval_text_privacy.py, "
                      f"OCR {TEXT['ocr_every']}프레임마다)."], 13, like=p)

    def tx_row(name, r):
        return [name, f"{r['precision']:.3f}", f"{r['recall']:.3f}", f"{r['f1']:.3f}",
                f"{(r['type_accuracy'] or 0)*100:.0f}%", f"{(r['auto_masked_share'] or 0)*100:.0f}%",
                f"{r['scan_sec'] / r['video_sec']:.1f}초"]
    tx = [
        ["조건", "정밀도", "재현율", "F1", "유형 정확도", "바로 가림 비율", "영상 1초당 처리"],
        tx_row("밝은 영상", tb),
        tx_row("어두운 영상 · 보정 끔", tr),
        tx_row("어두운 영상 · 보정 켬", te),
    ]
    cur = table_after(cur, tx, [3.6, 1.8, 1.8, 1.6, 2.2, 2.6, 3.0], T[10], like=p)
    missed = sorted({r["text"] for k in ("bright", "dark_raw", "dark_enh") for r in TEXT[k]["rows"]
                     if r["gt"] and not r["flagged"]})
    fps_ = sum(1 for k in ("bright", "dark_raw", "dark_enh") for r in TEXT[k]["rows"] if not r["gt"] and r["flagged"])
    write(cur, [f"    · 해석: 개인정보 카드를 밝은 영상에서 {tb['tp']}/{tb['tp'] + tb['fn']}장, 어두운 영상(보정)에서 "
                f"{te['tp']}/{te['tp'] + te['fn']}장 찾아 가렸고(유형 정확도 {(tb['type_accuracy'] or 0)*100:.0f}%), 일반 글자를 "
                "개인정보로 잘못 가린 경우는 " + (f"{fps_}건이었다." if fps_ else "없었다.")], 13)
    if missed:
        cur = after(cur, [f"    · 놓친 카드: {', '.join(missed)}(OCR이 글자를 잘못 읽음)"], 13, like=p)
    cur = after(cur, ["    · \"바로 가림 비율\"은 형식이 분명해 확인 없이 가린 비율이고, 나머지는 가린 채 \"확인 필요\"로 올라간다."],
                13, like=p)
    cur = after(cur, ["    · OCR이 CPU에서 느려(720p 프레임당 약 2.5초) 10프레임마다 읽고, 앞뒤 10프레임을 함께 가린다."], 13, like=p)
    if FM:
        A_, B_, C_ = FM["A"], FM["B"], FM["C"]
        cur = after(cur, [f"    · 가상 얼굴 선택: 평가셋에서 가려야 할 정면 얼굴 {FM['faces']}개(프레임 {FM['step']}장 중 1장, "
                          f"추정 평균 {FM['target_age_mean']:.0f}세)마다 세 방식으로 가상 얼굴을 골라 실제로 교체하고, 원래 얼굴과 "
                          "바뀐 얼굴을 같은 모델(genderage·ArcFace·SFace)로 다시 재서 비교했다(scripts/eval_face_match.py)."],
                    13, like=p)

        def fm_row(name, r):
            return [name, f"{r['pool_age_gap']:.1f}세", f"{r['age_gap']:.1f}세", f"{r['look_kept']*100:.1f}%",
                    f"{r['gender_kept']*100:.1f}%", f"{r['reid_rate']*100:.1f}%", f"{r['faces_used']}개"]
        fm = [
            ["방식", "고른 얼굴 나이 차이", "교체 뒤 나이 차이", "외모 유지", "성별 유지", "같은 프레임 재식별", "쓰인 얼굴"],
            fm_row("기존(풀 90장, 같은 성별 중 ArcFace 최대 + 나이대 가점)", A_),
            fm_row("새 선택(풀 90장, 성별→외모→나이 단계)", B_),
            fm_row("새 선택 + 동아시아 얼굴 8장 보강(98장)", C_),
        ]
        cur = table_after(cur, fm, [4.6, 2.0, 2.0, 1.7, 1.7, 1.7, 1.6], T[10], like=p)
        notes = [n.format(A=A_, B=B_, C=C_, F=FM, V=syn.get("reid_rate") or 0) for n in FM_NOTES]
        write(cur, [notes[0]], 13)
        for n in notes[1:]:
            cur = after(cur, [n], 13, like=p)
    tg = [
        ["지표(기획서)", "목표", "결과", "달성"],
        ["얼굴 판별 F1", "보정 미적용 대비 향상", f"밝은 장면 {b['f1']:.3f}, 전체 {a['f1']:.3f} (논문 방법 0.746)", "달성"],
        ["재식별률", "1% 미만", f"시연 영상 0% / 평가셋 {syn.get('reid_rate',0)*100:.1f}% ({syn.get('reid_checks',0)}회 중 "
                              f"{round(syn.get('reid_rate',0)*syn.get('reid_checks',0))}회"
                              + (f", {n_people}명 중 {n_blur}명은 검증에서 걸러져 블러" if n_blur else "") + ")", "일부 미달"],
        ["처리 속도", "15 FPS 이상", f"분석 {EVAL['analyze_fps']} FPS(736×720, CPU), 모자이크 합성 약 46 FPS, "
                                f"가상 얼굴 합성 {syn.get('compose_fps','-')} FPS", "모자이크 달성 / 가상 얼굴 미달"],
        ["민감 텍스트 F1", "정규식 대비 향상",
         f"정규식(기존 규칙 개선) F1 밝은 {tb['f1']:.3f} / 어두운 {te['f1']:.3f}(보정). LLM 재판단은 선택 기능으로 구현, "
         "비교 평가는 미실시", "일부 달성"],
        ["사용성(SUS)", "68점 이상", "정식 설문 미실시(지인 시연 피드백으로 대체)", "미실시"],
    ]
    cur = table_after(cur, tg, [2.8, 3.0, 8.0, 2.8], T[10], like=p)
    reid_note = (f"재식별률은 교체 후 검증으로 {nv_reid*100:.1f}% → {syn.get('reid_rate', 0)*100:.1f}%까지 낮췄지만"
                 if nv_reid is not None else f"재식별률은 교체 후 검증으로 {syn.get('reid_rate', 0)*100:.1f}%까지 낮췄지만")
    reid_note += (f"(어떤 후보로 바꿔도 원래 사람으로 인식된 {n_blur}명은 블러로 가림)" if n_blur else "")
    write(cur, ["    · 해석: 등록자 판별은 목표를 충분히 넘었고, 오류는 대부분 \"더 가리는\" 쪽이라 개인정보 측면에서 안전하다."], 13)
    cur = after(cur, ["    · " + reid_note + " 목표(1% 미만)에는 못 미쳐, 얼굴 교체 해상도 향상(128px → 얼굴 복원 모델)과 검증 "
                      "프레임 확대로 더 낮출 계획이다."], 13, like=p)
    cur = after(cur, ["    · 가상 얼굴 합성 속도는 GPU 인스턴스로 개선할 수 있다."], 13, like=p)

    # ===== 활용방안·기대효과 =====
    p = find(doc, "실제 사용자, 활용처, 적용방안 등(수익모델")
    nxt = find(doc, "등재, 기술 제휴 등)")
    write(nxt, [""])
    bullets(p, [
        "  - 실제 사용자: 가족·친구 모임·여행 영상을 SNS나 단체 채팅방에 올리기 전의 일반 사용자, 브이로그·숏폼을 만드는 1인 크리에이터",
        "  - 활용처: 교육기관(수업·행사 영상 공개 시 학생 얼굴 비식별, 교사만 유지), 기업·기관(홍보 영상, CCTV 영상 외부 제공 시 "
        "비식별 API), 언론·방송(취재 영상의 일반인 비식별)",
        "  - 적용 방안: 1단계 시연·사용자 테스트(현재 AWS 서버에서 운영 중) → 2단계 HTTPS·선택적 계정 연동, LLM 문맥 판단 고도화, "
        "GPU 가속, 상업용 모델 교체 → 3단계 Google Play 출시, 기관용 비식별 API·라이브 스트리밍 필터로 확장",
        "  - 수익 모델: 무료(월 처리 시간 제한) + 프리미엄 구독(고화질·긴 영상·우선 처리), 기관용 API 사용량 과금",
    ])
    ex = T[12]
    cell(ex.rows[0].cells[1], ["· 프레임마다 직접 가리던 편집이 \"AI 결과를 확인하고 승인\"하는 수준으로 줄어든다.",
                               "· 화면 속 개인정보 글자와 어두운 장면의 얼굴까지 자동으로 찾아 가려, 놓치는 부분이 줄어든다.",
                               "· 모자이크 없이 자연스러운 영상을 유지해 콘텐츠 품질을 지킨다."])
    cell(ex.rows[1].cells[1], ["· 크리에이터 구독·기관 API로 수익화 가능, 영상 비식별 수요(언론·교육·CCTV)에 대응",
                               "· 개인정보 보호 규제 강화에 맞춘 B2B 솔루션으로 확장 가능"])
    cell(ex.rows[2].cells[1], ["· 촬영에 동의하지 않은 사람의 초상권 침해와 사생활 유출을 막고, 화면 속 개인정보 노출을 차단한다.",
                               "· 생성형 AI 결과물 표시로 책임 있는 AI 활용 사례를 제시한다."])

    p = find(doc, "요구사항 정의서, 개발 설계서 및 개발 산출물")
    bullets(p, [
        "- 소스코드 압축파일(프로젝트소스코드_23013480이재욱.zip) 및 GitHub 저장소",
        ["- API 명세: app/API_CONTRACT.md (", ("링크", {"link": REPO + "/blob/main/app/API_CONTRACT.md"}), ")"],
        ["- 서버·파이프라인 설계: server/README.md (", ("링크", {"link": REPO + "/blob/main/server/README.md"}), ")"],
        ["- AWS 배포 설계·절차: deploy/README.md (", ("링크", {"link": REPO + "/blob/main/deploy/README.md"}), ")"],
        "- 정량 평가 스크립트: server/scripts/eval_research_set.py·eval_text_privacy.py·eval_lowlight.py·eval_face_match.py",
        "- 자동 테스트(52개): server/tests/ (S3 저장·민감 텍스트·저조도 보정·기기별 분리·가상 얼굴 선택·교체 후 검증)",
        "- 가상 얼굴 풀·라벨: server/face_pool/ (labels.json, sheets/), 보고서 그림 생성: docs/make_figures.py",
        "- 외부 모델·자료 출처: YuNet·SFace(OpenCV Zoo, MIT·Apache-2.0), ArcFace w600k_r50·genderage·inswapper_128(InsightFace, "
        "비상업·연구용), StyleGAN2-ADA FFHQ(NVIDIA Source Code License, 비상업), EasyOCR(Apache-2.0), Google ML Kit, "
        "Pretendard 폰트(SIL OFL 1.1)",
        ["- 기존 코드·데이터 출처(", ("Privacy_Blur", {"link": RESEARCH}), " 저장소): "
         "저조도 판단·보정 코드, 민감 텍스트 "
         "정규식(유형 분류·확인 필요 판정은 새로 구현), 평가셋 1,487프레임과 정답 라벨. 앱·서버·가상 얼굴 교체·배포는 이번 "
         "프로젝트에서 새로 개발했다."],
        "- 생성형 AI 활용: 코드 작성·디버깅에 Claude Code를 보조 도구로 사용했고, 결과는 실기기 테스트와 정량 평가로 직접 확인했다.",
    ], size=12)


BULLET_RE = re.compile(r"^( *)([-·]|[①-⑳])( +)(?=\S)")
CONT_RE = re.compile(r"^( {2,})(?=\S)")


def hang_indent(p: Paragraph, in_table: bool) -> None:
    """글머리(- · ①)로 시작하는 문단을 내어쓰기로 바꾼다. 둘째 줄부터 글머리 뒤 글자 위치에 맞춰 줄이 바뀌어 읽기 쉽다.
    본문은 앞 공백 수로 단계를 나누고(0~3칸 = 1단계, 4칸 이상 = 2단계), 표 안은 칸 왼쪽에서 시작한다."""
    if p.style is not None and p.style.name.startswith("Heading"):
        return
    runs = p.runs
    if not runs or not runs[0].text:
        return
    t0 = runs[0].text
    m = BULLET_RE.match(t0)
    if m:
        spaces, mark = len(m.group(1)), m.group(2)
        circled = mark not in "-·"
        if in_table:
            base, hang = 0.0, (0.45 if circled else 0.3)
        else:
            base, hang = (0.3 if spaces < 4 else 0.8), (0.55 if circled else 0.35)
        runs[0].text = mark + "\t" + t0[m.end():]
    else:
        c = CONT_RE.match(t0)  # 글머리 없이 들여쓴 이어지는 줄 → 윗줄 글자에 맞춘다
        if not c:
            return
        spaces = len(c.group(1))
        base, hang = (0.0, 0.3) if in_table else ((0.3 if spaces < 4 else 0.8), 0.35)
        runs[0].text = t0[c.end():]
        pf = p.paragraph_format
        pf.left_indent, pf.first_line_indent = Cm(base + hang), Cm(0)
        return
    pf = p.paragraph_format
    pf.left_indent = Cm(base + hang)
    pf.first_line_indent = Cm(-hang)
    pf.tab_stops.add_tab_stop(Cm(base + hang))
    if not in_table:  # 큰 항목 사이를 조금 띄워 덩어리가 보이게
        pf.space_before = Pt(4 if base < 0.5 else 1)


def page_break_before(p: Paragraph) -> None:
    """글자 없이 쪽 나눔만 있는 문단 → '앞에서 쪽 나눔' 문단으로. 이미 쪽 맨 위면 다시 나누지 않아 빈 쪽이 생기지 않는다."""
    brs = [b for b in p._element.iter(qn("w:br")) if b.get(qn("w:type")) == "page"]
    if not brs or "".join(t.text or "" for t in p._element.iter(qn("w:t"))).strip():
        return
    for b in brs:
        b.getparent().remove(b)
    pf = p.paragraph_format
    pf.page_break_before = True
    pf.space_before = pf.space_after = Pt(0)
    ppr = p._element.get_or_add_pPr()
    rpr = ppr.find(qn("w:rPr"))
    if rpr is None:
        rpr = OxmlElement("w:rPr")
        ppr.append(rpr)
    for tag in ("w:sz", "w:szCs"):  # 빈 줄 높이를 작게(1pt)
        e = rpr.find(qn(tag))
        if e is None:
            e = OxmlElement(tag)
            rpr.append(e)
        e.set(qn("w:val"), "2")


BODY_PT, LIST_PT = 11, 10.5   # 본문·별첨 목록 글자 크기(양식 안내 문구 13pt·12pt를 줄임, 소제목 13pt와 구분)


def body_size(p: Paragraph) -> None:
    """본문 문단의 13pt → 11pt, 12pt → 10.5pt(문단 기호 크기까지 바꿔 줄 높이도 함께 줄어든다)."""
    if p.style is not None and p.style.name.startswith("Heading"):
        return
    m = {26: BODY_PT, 24: LIST_PT}
    for rpr in p._element.iter(qn("w:rPr")):
        for tag in ("w:sz", "w:szCs"):
            e = rpr.find(qn(tag))
            if e is not None and int(e.get(qn("w:val"))) in m:
                e.set(qn("w:val"), str(int(m[int(e.get(qn("w:val")))] * 2)))


def tidy(doc) -> None:
    for p in doc.paragraphs:
        page_break_before(p)
        hang_indent(p, False)
        body_size(p)
    for t in doc.tables:
        for row in t.rows:
            for c in row.cells:
                for p in c.paragraphs:
                    hang_indent(p, True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--template", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    global DOC
    doc = docx.Document(a.template)
    DOC = doc
    fill(doc)
    tidy(doc)
    doc.save(a.out)
    print("저장:", a.out)


if __name__ == "__main__":
    main()
