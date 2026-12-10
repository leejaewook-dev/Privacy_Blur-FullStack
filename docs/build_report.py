"""최종보고서(서식3) 채우기: 양식 docx의 파란 안내 문구를 내용으로 바꾸고 그림·표를 넣는다.

    python docs/build_report.py --template <서식3 양식.docx> --out <결과.docx>

노란 형광 표시 = 제출 전에 직접 확인·입력할 부분(시연 영상 링크 등).
"""
import argparse
import copy
import json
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

EVAL = json.loads((ROOT / "server" / "data" / "eval_result.json").read_text(encoding="utf-8"))
TEXT = json.loads((ROOT / "server" / "data" / "text_eval_result.json").read_text(encoding="utf-8"))
LL = json.loads((ROOT / "server" / "data" / "lowlight_eval_result.json").read_text(encoding="utf-8"))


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
        "영상을 공유하는 사용자를 위한 Android 앱. 얼굴 스캔으로 등록한 사람은 그대로 두고, 다른 사람의 얼굴은 AI가 실존하지 않는 "
        "가상 인물로 바꾸며 표정·시선·고개 각도는 원본을 유지한다."], S)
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
        "비동의자의 얼굴이 숏폼·브이로그로 그대로 공유되지만, 직접 모자이크는 시간이 들고 일괄 블러는 본인까지 가리며 영상 품질을 "
        "떨어뜨린다. \"가려야 할 사람만, 영상은 자연스럽게\" 보호하는 것이 목표다."], S)
    cell(s.rows[6].cells[1], [
        "· 기능: ① 얼굴 스캔 등록 ② 등록자 제외 가상 얼굴/모자이크/블러 ③ 민감 텍스트 블러 "
        "④ 결과 비교·리포트·확인 필요·공유 ⑤ 촬영 미리보기",
        "· 차별화: 비슷한 인상의 가상 인물로 교체(표정 유지), 재식별률로 품질 수치화, 선행 연구의 저조도 보정 적용"], S)
    cell(s.rows[7].cells[1], [
        "· Flutter Android 앱 + FastAPI AI 서버 + AWS 배포 구성(EC2·S3 생성·삭제 스크립트)",
        "· 가상 얼굴 풀 90장 구축(StyleGAN2 900장 생성 → 자동 필터 → 직접 검수·라벨링)",
        f"· 자체 평가셋(1,487프레임, 수동 정답) 정량 평가: 정확도 {a['accuracy']*100:.1f}%, F1 {a['f1']:.3f}"], S)
    cell(s.rows[8].cells[1], [
        ["· 소스코드: ", (REPO, {"link": REPO})],
        ["· 앱(APK): ", (APK, {"link": APK})],
        "   체험판: 서버 없이 전체 화면·흐름 확인 가능, 로그인 없음",
        ["· 시연 영상: ", ("[제출 전 시연 영상 링크 입력]", {"hl": True})]], S)
    cell(s.rows[9].cells[1], [
        f"· 판별(밝은 장면) 정확도 {b['accuracy']*100:.1f}%·F1 {b['f1']:.3f}, 민감 텍스트 F1 {tb['f1']:.3f}",
        f"· 재식별률 {syn.get('reid_rate', 0)*100:.1f}%, 야간 얼굴 탐지 {nf['detect_rate']*100:.1f}→{nn['detect_rate']*100:.1f}%(보정), "
        f"분석 {EVAL['analyze_fps']:.0f} FPS(CPU)"], S)
    cell(s.rows[10].cells[1], [
        "· 활용: SNS·메신저 공유 전 일반 사용자, 크리에이터 편집, 교육기관·기관 영상 공개 시 비식별 처리",
        "· 기대효과: 편집 시간 단축, 비동의자 초상권·개인정보 보호, 모자이크 없는 자연스러운 영상"], S)
    write(find(doc, "* 작성 시 파란색 안내 문구는"), [""])

    # ===== 2. 목적 및 필요성 =====
    p = find(doc, "사용자가 직면한 문제나 기존 시스템의 한계점")
    bullets(p, [
        "  - 영상 촬영·공유의 일상화: 스마트폰으로 찍은 영상을 숏폼·브이로그·단체 채팅방에 바로 올리면서, 촬영자가 의도하지 "
        "않은 사람의 얼굴이 함께 공유되는 일이 늘고 있다.",
        "  - 기존 방식의 한계",
        "     · 수동 편집: 대상을 하나씩 지정하고 움직임을 따라가야 한다. 30fps 기준 1분 영상만 1,800프레임이라 시간이 많이 들고 "
        "잠깐 지나가는 얼굴은 놓치기 쉽다.",
        "     · 일괄 자동 블러: 본인과 함께 찍은 친구까지 모두 가려 콘텐츠의 가치가 떨어진다.",
        "     · 모자이크 자체의 한계: 가린 부분이 시선을 끌어 영상이 부자연스럽고, 브이로그·홍보 영상에서는 사용을 꺼리게 된다.",
        "     · 저조도 환경: 실내·야간 영상에서는 얼굴 탐지율이 떨어져 자동화 도구도 누락이 많다.",
    ])
    p = find(doc, "문제를 해결하기 위한 방향성과")
    bullets(p, [
        "  - 방향성: \"모든 것을 가리는 도구\"가 아니라 \"가려야 할 사람만, 영상은 자연스럽게\" 보호하는 도구를 만든다.",
        "  - 기획서 대비 변경: 기획 단계에서는 모자이크·블러를 중심으로 했으나, 개발 중 모자이크가 영상 품질을 크게 해친다는 점에 "
        "주목해 생성형 AI로 실존하지 않는 가상 인물의 얼굴로 바꾸는 방식을 핵심 기능으로 삼았다(모자이크·블러는 선택 모드로 유지).",
        "  - 설계 원칙: ① 선택적 보호(등록자 제외) ② 자연스러운 비식별화(표정·각도 유지 + 재식별 검사) "
        "③ 사람의 최종 확인(애매한 경우만 질문) ④ 개인정보 최소 보관(사진 대신 특징 벡터, 영상 자동 삭제)",
        "  - 추진 배경: 사전학습된 얼굴 인식·생성 모델의 성능이 실용 수준에 도달해 대규모 학습 없이 파이프라인 설계와 임계값 조정만으로 "
        "서비스 품질을 낼 수 있게 되었다. 선행 연구(Privacy_Blur, 저조도 강건 모자이크)를 앱 서비스로 확장했다.",
    ])

    # ===== 프로젝트 개요 =====
    p = find(doc, "프로젝트의 목적과 개념, 전체적인 서비스 방향 요약")
    bullets(p, [
        "  - 목적: 영상을 공유하기 전에 촬영에 동의하지 않은 사람의 얼굴을 손쉽게 비식별화한다.",
        "  - 개념: 처음 한 번 본인(및 지인)의 얼굴을 스캔해 두면, 이후에는 영상을 고르기만 해도 AI가 등록자를 제외한 사람의 얼굴을 "
        "실존하지 않는 가상 인물의 얼굴로 바꾼 영상을 만들어 준다.",
        "  - 서비스 구조: 무거운 AI 처리는 FastAPI 서버(AWS EC2)가, 얼굴 스캔·촬영 미리보기·결과 확인 같은 사용자 경험은 Flutter "
        "Android 앱이 담당한다. 영상은 S3에 presigned URL로 직접 올리고 받는다.",
    ])
    f = T[3]
    cell(f.rows[0].cells[0], ["주요 기능1", "얼굴 스캔 등록·", "선택적 판별"], bold_first=True, align=None)
    cell(f.rows[0].cells[1], [
        "· Face ID처럼 고개를 돌리면 ML Kit가 고개 각도(정면+8방향)를 재고, 각 구간에서 눈을 뜬 선명한 프레임만 자동 촬영(9장)",
        "· 서버는 사진에서 얼굴 특징 벡터(SFace)만 만들어 저장하고 사진은 저장하지 않음",
        "· 영상 속 얼굴을 YuNet으로 찾고 추적한 뒤, 사진별 벡터와의 최대 코사인 유사도로 등록자 여부 판별(multi-centroid), "
        "애매한 구간은 \"확인 필요\"로 표시"])
    cell(f.rows[1].cells[0], ["주요 기능2", "가상 얼굴·텍스트", "비식별화"], bold_first=True, align=None)
    cell(f.rows[1].cells[1], [
        "· 등록하지 않은 사람마다 성별·나이를 추정하고, StyleGAN2로 만든 가상 얼굴 풀(90장)에서 같은 성별·비슷한 인상이지만 "
        "다른 사람인 얼굴을 선택",
        "· inswapper로 원본의 표정·시선·고개 각도·조명은 유지하고 신원만 교체, 같은 사람은 영상 끝까지 같은 얼굴 사용",
        "· 바뀐 얼굴이 원래 사람으로 다시 인식되는지 검사(재식별률), 결과 영상에 \"AI-generated face\" 표시",
        "· 영상 속 전화번호·주민번호·계좌·주소·차량번호·이름 글자를 OCR로 찾아 블러(애매한 글자는 \"확인 필요\")",
        "· 모자이크·블러 모드도 선택 가능, 어두운 영상은 선행 연구의 저조도 보정을 자동 적용"])
    cell(f.rows[2].cells[0], ["주요 기능3", "결과 확인·", "보정·공유"], bold_first=True, align=None)
    cell(f.rows[2].cells[1], [
        "· 결과/원본/나란히 비교 재생, 처리 리포트(가린 수·등장 구간·처리 속도·재식별률)",
        "· \"확인 필요\" 항목을 사용자가 결정, 화면 터치로 놓친 부분 직접 가리기 → 서버가 다시 합성",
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
        ["영상 자연스러움", "모자이크", "블러", "높음(프레임별 깜빡임 有)", "높음(표정 유지, 사람별 고정)"],
        ["사용 시점·부담", "편집 단계·높음", "업로드 후·중간", "연구용·GPU 필요", "공유 전 앱에서·낮음"],
    ]
    tail = table_after(cur, comp, [2.6, 3.0, 3.0, 3.6, 4.4], T[10], like=p)
    bullets(tail, [
        "  - 차별화 요소: ① 등록자를 자동으로 제외하는 선택적 비식별화 ② 모자이크 대신 표정을 유지하는 가상 얼굴 "
        "③ 재식별률로 비식별 품질을 수치화 ④ 공유 전 처리라 메신저·SNS 어디에 올리든 사용 가능",
        "  - 개발 타당성: 검증된 오픈소스 사전학습 모델(OpenCV YuNet·SFace, InsightFace, StyleGAN2)을 활용해 대규모 학습 없이 "
        "구현했고, 서버는 GPU 없이 CPU로 동작해 시연·소규모 운영 비용이 낮다.",
    ])

    p = find(doc, "서비스의 구조 및 구성 요소간의 관계를")
    bullets(p, [
        "  - Android 앱(Flutter): 얼굴 스캔, 영상 선택·보호 설정, 진행률, 결과 비교·리포트, 확인 필요·직접 가리기, 촬영 미리보기",
        "  - AI 서버(FastAPI, AWS EC2): 등록자·업로드·작업·리뷰 API와 처리 파이프라인(백그라운드 작업 1개씩)",
        "  - 저장소: 영상은 S3(퍼블릭 차단·1일 뒤 자동 삭제), 작업 상태·등록자 벡터는 SQLite. EC2의 S3 권한은 IAM 역할로 부여(접근 키 미사용)",
    ])
    c4 = T[4].rows[0].cells[0]
    cp = c4.paragraphs[0]
    clear(cp)
    cp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    cp.add_run().add_picture(str(FIG / "fig_architecture.png"), width=Cm(16))

    env = T[5]
    def env_row(i, item, detail):
        cells_ = []
        for c_ in env.rows[i].cells:
            if c_._tc not in [x._tc for x in cells_]:
                cells_.append(c_)
        cell(cells_[-2], item, align=None)
        cell(cells_[-1], detail)
    env_row(1, ["Windows 11 / Android 10+ / Ubuntu 24.04"], ["· 개발: Windows 11, 실행: Android 10 이상(갤럭시 Z 폴드 실기기 테스트)",
                                                           "· 배포 서버: AWS EC2 m7i-flex.large, Ubuntu 24.04(서울)"])
    env_row(2, ["VS Code, Android Studio, Git/GitHub, Claude Code"], ["· Flutter 빌드·에뮬레이터·실기기 디버깅, 형상관리(GitHub)",
                                                                    "· AWS CloudShell(배포 스크립트 실행)"])
    env_row(3, ["Dart, Python"], ["· Dart: Flutter 3.38(Riverpod 3, GoRouter, Dio, ML Kit, camera, video_player)",
                                  "· Python 3.10~3.12: FastAPI, OpenCV, ONNX Runtime, boto3, PyTorch(얼굴 풀 생성 시에만)"])
    env_row(4, ["YuNet, SFace, ArcFace r50, genderage, inswapper_128, StyleGAN2-ADA, ML Kit"],
            ["· 얼굴 탐지 YuNet / 인식 SFace(판별)·ArcFace(외모 매칭) / 성별·나이 genderage",
             "· 생성: StyleGAN2-ADA(FFHQ) 얼굴 풀, 교체: inswapper_128 / 온디바이스: ML Kit Face Detection"])
    env_row(5, ["사전학습 모델 추론 + 파이프라인 설계 + 임계값 조정"],
            ["· 대규모 학습 없이 사전학습 가중치 사용, 자체 평가셋으로 판별 임계값·재인식 간격·보정 조건 조정",
             "· 가상 얼굴은 미리 생성한 풀을 사람이 검수(품질·성별·나이)해 사용"])
    oth = []
    for c_ in env.rows[6].cells:
        if c_._tc not in [x._tc for x in oth]:
            oth.append(c_)
    cell(oth[1], ["클라우드·테스트·평가"], align=None)
    cell(oth[-1], ["· AWS: EC2 m7i-flex.large(시연 때만 생성·삭제), S3, IAM 역할",
                   "· 테스트: pytest + moto(S3 흉내) / 평가: 수동 정답 1,487프레임"])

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
        2: ("요구사항·페르소나·기획서 작성", [1, 2]), 3: ("선행 연구 분석·모델 후보 비교", [2, 3]),
        4: ("파이프라인·API 설계", [3, 4]), 5: ("FastAPI 서버·판별·저조도·추적 구현", [4, 5, 6]),
        6: ("평가셋 정량 평가(F1·FPS)", [6, 7]), 7: ("가상 얼굴 생성·교체, 성능 개선", [6, 7]),
        8: ("앱 화면 흐름·와이어프레임", [1, 2]), 9: ("사용자 시나리오·얼굴 등록 방식 분석", [2, 3]),
        10: ("디자인·브랜드·API 계약", [4, 5]), 11: ("Flutter 앱·얼굴 스캔·AWS 배포 구성", [5, 6, 7]),
        12: ("실기기·에뮬레이터 테스트", [6, 7]), 13: ("보고서·시연 영상·APK 배포", [7]),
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

    # ===== AI 적용 방법 =====
    p = find(doc, "적용하려는 AI에 대한 설명")
    p2_ = find(doc, "AI 활용 목적, AI 처리과정, 기대효과 등")
    write(p2_, [""])
    cur = bullets(p, [
        "- 적용 AI",
        "     · 얼굴 탐지 YuNet(OpenCV Zoo): 작은 얼굴·옆모습까지 빠르게 찾는 경량 모델, 5점 랜드마크(눈·코·입꼬리) 제공",
        "     · 얼굴 인식 SFace(128차원): 등록자 판별과 재식별 검사, ArcFace w600k_r50(512차원): 가상 얼굴 외모 매칭·교체 신원 벡터",
        "     · 성별·나이 추정 InsightFace genderage: 가상 얼굴의 성별·나이대 맞춤(가상 얼굴 89장 기준 성별 정확도 97%)",
        "     · 생성형 AI: StyleGAN2-ADA(FFHQ)로 실존하지 않는 얼굴을 생성해 풀을 만들고, inswapper_128로 표정을 유지한 채 신원만 교체",
        "     · OCR EasyOCR(한국어·영어, 선행 연구와 같은 모델): 영상 속 글자를 읽고 정규식으로 개인정보 6유형 판정, "
        "(선택) 애매한 글자만 Claude API로 문맥 재판단",
        "     · 온디바이스 ML Kit: 얼굴 스캔 등록의 고개 각도 측정, 촬영 미리보기 실시간 얼굴 표시",
        "- AI 활용 목적: 사람이 프레임마다 하던 \"찾기 → 판단하기 → 가리기\"를 자동화하고, 규칙으로는 할 수 없는 \"이 사람이 "
        "등록자인가\", \"누구로 바꿔야 자연스러운가\"를 AI가 판단한다.",
        "- AI 처리 과정",
        "     ① 업로드: 앱이 presigned URL로 영상을 S3에 직접 업로드",
        "     ② 밝기 판단·보정(선행 연구 코드 이식): 프레임 60장의 중앙 80% 휘도 중앙값 < 90이고 75퍼센타일 < 120이면 어두운 영상 → "
        "탐지·인식·OCR 입력만 전역 감마(목표 휘도 130) + CLAHE, 흐리면 언샤프 마스크. 결과 영상은 원본 색 유지, 보정본에서 못 찾으면 원본 재탐지",
        "     ③ 탐지·추적: YuNet 탐지 → IoU 추적으로 사람마다 ID 유지(잠깐 놓쳐도 20프레임까지 유지)",
        "     ④ 등록자 판별: 새 ID와 15프레임마다 SFace 벡터를 구해 등록자 벡터들과의 최대 유사도 s 계산. "
        "s ≥ τ(원본 0.40, 보정본 0.43)면 등록자, s < τ−0.06이면 비등록자, 그 사이는 일단 가리고 \"확인 필요\"",
        "     ⑤ 성별·나이·외모: genderage(ID별 평균)와 ArcFace 평균 벡터 계산, 끊긴 ID는 같은 프레임에 함께 나오지 않고 유사도 0.5 "
        "이상이면 같은 사람으로 묶음",
        "     ⑥ 가상 얼굴 교체: 같은 성별 풀 얼굴 중 원래 사람과 다른 사람(ArcFace < 0.3)이면서 가장 비슷한 인상의 얼굴 선택 → "
        "inswapper로 프레임마다 교체(랜드마크 이동평균으로 떨림 완화)",
        "     ⑦ 민감 텍스트: 10프레임마다 EasyOCR로 글자를 읽어 주민번호·휴대폰·계좌·차량번호·동호수 등 형식이 분명하면 바로, "
        "긴 숫자·지명·소속처럼 넓은 규칙에만 걸리면 \"확인 필요\"로 가림 → 앞뒤 10프레임 동안 글자 영역 블러",
        "     ⑧ 검증·인코딩: 15프레임마다 바뀐 얼굴을 다시 인식해 재식별률 계산, \"AI-generated face\" 표시, H.264 + 원본 오디오",
        "- 기대효과: 모자이크 없이 자연스러운 영상을 유지하면서 비동의자의 신원을 보호하고, 판별·재식별을 수치로 확인할 수 있다.",
    ])
    picture_after(cur, FIG / "fig_pipeline.png", 16.5, "그림 1. AI 처리 과정")

    # ===== 기술 개발 방법 =====
    p = find(doc, "추진방식(UI/UX 및 디자인 수행 방식")
    bullets(p, [
        "   - 추진 방식: 기능 단위로 \"구현 → 실기기 확인 → 문제 발견 → 개선\"을 짧게 반복했다. 모든 변경은 GitHub에 커밋으로 기록했다.",
        "   - UI/UX: \"세 번 이내 터치로 처리 시작\", \"결과 확인에 집중\"을 원칙으로 화면 흐름을 설계하고, 브랜드 로고·인트로 "
        "애니메이션·그라데이션 테마로 완성도를 높였다.",
        "   - 사용자 피드백: 실기기 시연에서 나온 피드백(합성이 어색함, 외국인 얼굴만 나옴, USB 연결 불안정 등)을 바로 개선에 반영했다.",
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
    dev_cell(1, ["· 기획서의 시장 조사·경쟁 서비스 비교, 선행 연구(Privacy_Blur)의 밝은/어두운 조건 실험 결과 분석",
                 "· 페르소나(1인 크리에이터·일반 공유자)와 사용 시나리오 정의"])
    dev_cell(2, ["· 얼굴 스캔: ML Kit 고개 각도로 9구간 자동 촬영, 카메라 프레임(NV21)을 JPEG로 변환하는 처리를 별도 isolate로 구현",
                 "· 판별: OpenCV YuNet·SFace(오픈소스, MIT·Apache-2.0) 활용, 임계값은 평가셋으로 조정",
                 "· 저조도: 선행 연구 코드(밝기 판단·감마+CLAHE·적응형 샤픈)를 서버 모듈로 이식해 탐지·OCR 입력에 적용"])
    dev_cell(3, ["· StyleGAN2로 얼굴 900장 생성 → 자동 필터(얼굴 1개·정면·조명) → 직접 검수·라벨링(성별·나이·외모) → 90장",
                 "· 2D 붙이기 방식이 어색해 InsightFace inswapper로 교체, genderage·ArcFace로 성별·인상 맞춤(직접 구현 + 오픈소스 모델)",
                 "· 민감 텍스트: 선행 연구의 EasyOCR + 정규식을 앱 유형 6가지로 나누고 확실/애매 판정, 날짜·시각 제외(직접 구현)"])
    dev_cell(4, ["· Flutter 앱: Riverpod·GoRouter·Dio, 서버 없이 동작하는 Mock 모드와 서버 모드를 같은 인터페이스로 구현",
                 "· 서버 주소 설정, 원본/결과 독립 재생(HDR 원본 대응) 등 실기기 문제를 반영"])
    dev_cell(5, ["· 디자인: 사람 실루엣(왼쪽 선명·오른쪽 모자이크) 로고, 스캔 라인 인트로 애니메이션, Pretendard 폰트",
                 "· 배포: AWS CloudShell 스크립트로 EC2·S3·IAM을 시연 기간에만 생성하고 삭제(비용 관리)"])

    # ===== 문제점 및 해결방법 =====
    pb = T[10]
    cell(pb.rows[1].cells[1], [
        "· 얼굴 사진을 2D로 붙이는 방식은 표정·각도가 맞지 않아 매우 어색함",
        "· 가상 얼굴 성별·인종이 원본과 달라 이질감(FFHQ는 서양인 위주)",
        "· 추적이 끊기면 같은 사람에게 다른 가상 얼굴이 붙음",
        "· 연구 정규식의 지명 규칙이 '영업시간·자동차' 같은 일반 단어까지 가림",
        "· 삼성 HDR(HEVC 10bit) 원본을 일부 기기에서 재생 못 해 결과까지 안 보임"])
    cell(pb.rows[1].cells[2], [
        "· inswapper로 교체해 표정·시선·각도·조명 유지",
        "· genderage로 성별·나이 추정, 얼굴 풀 확장(동아시아인 외모 24장), ArcFace 외모 유사도로 선택",
        "· 같은 프레임에 함께 나오지 않고 유사도가 높은 ID를 같은 사람으로 묶음",
        "· 어절 끝(강남구·역삼동)에서만 보도록 좁히고 날짜·시각 제외, 애매한 글자는 \"확인 필요\"로 사용자에게 확인",
        "· 원본·결과 플레이어를 분리해 결과는 항상 재생, 원본만 안내"])
    cell(pb.rows[2].cells[1], [
        "· 1인 개발로 앱·서버·AI를 짧은 기간에 동시에 진행",
        "· 실기기 USB 연결이 수시로 끊겨 업로드 실패"])
    cell(pb.rows[2].cells[2], [
        "· API 계약을 먼저 정하고 Mock 모드로 앱을 먼저 완성한 뒤 서버 연결",
        "· 와이파이 연결 + 앱 안에서 서버 주소 변경 기능, 에뮬레이터로 화면 검증"])
    cell(pb.rows[3].cells[1], [
        "· inswapper·genderage·StyleGAN2 가중치는 비상업·연구용 라이선스",
        "· CPU에서 가상 얼굴 합성이 느림(1080p 약 1.3 FPS)",
        "· 서버 운영 비용"])
    cell(pb.rows[3].cells[2], [
        "· 상용화 시 상업 이용 가능한 모델로 교체하거나 라이선스 확보",
        "· GPU 인스턴스·모델 경량화, 사람 수만큼만 합성",
        "· 시연 기간에만 EC2 생성·삭제, 60분 무요청 시 자동 중지, 예산 알림"])
    cell(pb.rows[4].cells[1], ["· 얼굴 교체는 딥페이크 기술로 오용 우려", "· 얼굴·영상 데이터 유출 우려"])
    cell(pb.rows[4].cells[2], ["· 실존 인물이 아닌 GAN 가상 인물만 사용, 원래 사람·등록자와 닮은 얼굴 제외, \"AI-generated face\" 표시",
                               "· 사진 대신 벡터만 저장, S3 퍼블릭 차단·1일 자동 삭제, 접근 키 없이 IAM 역할 사용"])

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
        "    · Google Play에는 배포하지 않고 GitHub Release로 설치 파일(APK)을 제공한다. 로그인·계정 없음.",
        "    · 설치: 안드로이드 폰에서 링크 열기 → PrivacyBlur-demo.apk 다운로드 → \"출처를 알 수 없는 앱 설치\" 허용 → 설치",
        "    · 체험판(Mock 모드): 서버 없이 얼굴 등록·영상 선택·진행·결과·리포트·확인 필요·직접 가리기 등 전체 흐름을 체험할 수 있다. "
        "실제 AI 처리 결과는 시연 영상과 아래 결과에서 확인할 수 있다.",
        "    · 실제 처리: 서버를 실행한 뒤 앱 홈 오른쪽 위 \"서버 주소\"에 주소를 넣으면 연결된다(README 참고).",
        ["- 시연 영상: ", ("[제출 전 시연 영상 링크 입력]", {"hl": True})],
        ["- 소스코드(GitHub): ", (REPO, {"link": REPO})],
        "    · app/ (Flutter 앱), server/ (FastAPI AI 서버), deploy/ (AWS 배포 스크립트), docs/ (보고서 그림·평가)",
        ["- 선행 연구 코드: ", (RESEARCH, {"link": RESEARCH})],
    ])
    p = find(doc, "산출물 유형(앱, 웹, 플랫폼, 게임 등)")
    bullets(p, [
        "  - ① PrivacyBlur Android 앱(Flutter, APK) ② AI 처리 서버(FastAPI) ③ AWS 배포 구성(EC2·S3 생성·설치·삭제 스크립트) "
        "④ 가상 얼굴 풀(90장)·평가 스크립트 ⑤ 시연 영상 ⑥ 최종 보고서",
    ])

    p = find(doc, "기능별 설명, 동작의 정확성 등 상세내용")
    cur = bullets(p, [
        "  - 앱 화면: 인트로(사람 실루엣 위로 스캔 라인이 지나가며 모자이크가 선명해지는 애니메이션) → 홈(핵심 문구·주요 버튼·등록자 "
        "요약·최근 작업) → 얼굴 스캔 등록 → 보호 설정(가상 얼굴/모자이크/블러, 그대로 둘 사람, 저조도 보정) → 처리 진행(단계별 진행 링) "
        "→ 결과(결과/원본/나란히 비교, 처리 리포트, 저장·공유)",
    ])
    cur = picture_after(cur, FIG / "fig_screens_1.jpg", 16.5, "그림 2. 앱 화면 ① 시작·등록")
    cur = picture_after(cur, FIG / "fig_screens_2.jpg", 16.5, "그림 3. 앱 화면 ② 처리·결과")
    cur = after(cur, ["  - 가상 얼굴 결과: 등록한 사람은 그대로 두고, 등록하지 않은 사람은 같은 성별·비슷한 인상의 가상 인물로 바뀌며 "
                      "표정·시선·고개 각도는 원본을 따른다. 결과 영상 오른쪽 아래에 \"AI-generated face\"가 표시된다."], 13, like=p)
    cur = picture_after(cur, FIG / "fig_result_compare.jpg", 15.5, "그림 4. 원본과 결과 비교(실기기 촬영 영상)")
    cur = picture_after(cur, FIG / "fig_result_faces.jpg", 16.5, "그림 5. 얼굴 확대 비교")
    cur = after(cur, ["  - 가상 얼굴 풀: StyleGAN2로 900장을 생성해 자동 필터(얼굴 1개·정면·좌우 조명 균일)를 통과한 780장 중 사람이 "
                      "검수한 90장(남 34·여 56, 동아시아인 외모 24)을 사용한다. 아이·안경·모자·가림이 있는 얼굴은 제외했다."], 13, like=p)
    cur = picture_after(cur, FIG / "fig_face_pool.jpg", 16.5, "그림 6. 가상 얼굴 풀 예시(실존하지 않는 인물)")
    cur = after(cur, ["  - 민감 텍스트 결과: 전화번호·주민번호·계좌·주소 같은 글자는 그 영역만 블러로 가리고, 가격·날짜·안내 문구는 그대로 "
                      "둔다. 어두운 영상은 선행 연구의 저조도 보정본으로 글자를 읽는다. 처리 리포트에 유형별 개수가 표시된다."], 13, like=p)
    cur = picture_after(cur, FIG / "fig_text_blur.jpg", 15.5, "그림 7. 민감 텍스트 블러(위: 밝은 영상, 아래: 어두운 영상 · 지어낸 정보)")
    cur = after(cur, ["  - 저조도 보정: 어두운 영상에서는 판단용 프레임만 밝기·대비를 끌어올려 얼굴과 글자를 찾고, 결과 영상은 원본 색 그대로 "
                      "만든다(선행 연구 Patch B 방식)."], 13, like=p)
    cur = picture_after(cur, FIG / "fig_lowlight.jpg", 14.0, "그림 8. 저조도 보정 예시(왼쪽: 밤 수준 프레임, 오른쪽: 판단용 보정본)")
    cur = after(cur, [("  - 정량 평가", {"bold": True})], 13, like=p)
    cur = after(cur, ["    · 평가셋: 선행 연구에서 직접 촬영·수동 라벨링한 1,487프레임(사람 2,028명분, \"가려야 함\" 843 / \"등록자\" 1,195). "
                      f"휘도 중앙값 90 미만인 {EVAL['dark_frames']}프레임을 어두운 조건으로 분류했다.",
                      ], 13, like=p)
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
    write(cur, ["    · 선행 연구(같은 프레임, YOLO + FaceNet) 밝은 조건 F1: Baseline 0.707 → Improved 0.746, "
                      f"이번 파이프라인(YuNet + SFace + 추적): {b['f1']:.3f}. 등록 방식·탐지기가 달라 직접 비교에는 한계가 있다."],
                13)
    cur = after(cur, ["    · 저조도 보정 효과: 평가셋의 어두운 프레임 645장(사람 653명)으로 보정 켬/끔을 비교했다(scripts/eval_lowlight.py). "
                      f"이 프레임들은 휘도 중앙값 {LL['dim']['probe']['y_median']:.0f}·75퍼센타일 {LL['dim']['probe']['y_p75']:.0f}로 "
                      "'조금 어두운' 수준이라, 같은 프레임을 밝기 ×0.3 + 센서 노이즈로 밤 수준"
                      f"(중앙값 {LL['night']['probe']['y_median']:.0f})까지 어둡게 한 조건도 만들었다."], 13, like=p)

    def ll_row(cond, judge, on, r):
        return [cond, judge, on, f"{r['detect_rate']*100:.1f}% ({r['detected']}/{r['people']})",
                f"{r['recognize_rate']*100:.1f}%", f"{r['mean_sim']:.3f}"]
    ll = [
        ["조건", "밝기 판단(연구 코드)", "보정", "얼굴 탐지율", "등록자 인식률", "등록자 평균 유사도"],
        ll_row("조금 어두움", "보정 안 함" if not LL["dim"]["probe"]["dark"] else "보정", "끔", dm_off),
        ll_row("", "", "켬(강제)", dm_on),
        ll_row("밤 수준", "보정" if LL["night"]["probe"]["dark"] else "보정 안 함", "끔", nf),
        ll_row("", "", "켬", nn),
    ]
    cur = table_after(cur, ll, [2.4, 3.0, 1.8, 3.4, 2.8, 3.2], T[10], like=p)
    write(cur, [f"    · 해석: 밤 수준에서는 보정으로 놓친 얼굴이 {nf['people']-nf['detected']}명 → {nn['people']-nn['detected']}명으로 줄어 "
                "비등록자를 놓칠 위험이 낮아졌고, 등록자 유사도는 그대로였다(보정본은 더 엄격한 임계값 0.43을 써서 인식률은 비슷). "
                f"조금 어두운 프레임에 억지로 보정하면 인식률이 {dm_off['recognize_rate']*100:.1f}% → {dm_on['recognize_rate']*100:.1f}%로 "
                "떨어져, 연구 코드의 \"정말 어두울 때만 보정\" 판단이 필요함을 확인했다."], 13)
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
    write(cur, ["    · 일반 글자를 개인정보로 잘못 가린 경우는 " + (f"{fps_}건이었다. " if fps_ else "없었다. ")
                + (f"놓친 카드: {', '.join(missed)}(OCR이 글자를 잘못 읽음). " if missed else "")
                + "\"바로 가림 비율\"은 형식이 분명해 확인 없이 가린 비율이고, 나머지는 가린 채 \"확인 필요\"로 올라간다. "
                "OCR이 CPU에서 느려(720p 프레임당 약 2.5초) 10프레임마다 읽고 앞뒤 10프레임을 함께 가린다."], 13)
    tg = [
        ["지표(기획서)", "목표", "결과", "달성"],
        ["얼굴 판별 F1", "보정 미적용 대비 향상", f"밝은 장면 {b['f1']:.3f}, 전체 {a['f1']:.3f} (선행 연구 0.746)", "달성"],
        ["재식별률", "1% 미만", f"시연 영상 0% / 평가셋 {syn.get('reid_rate',0)*100:.1f}% ({syn.get('reid_checks',0)}회 중 "
                              f"{round(syn.get('reid_rate',0)*syn.get('reid_checks',0))}회)", "일부 미달"],
        ["처리 속도", "15 FPS 이상", f"분석 {EVAL['analyze_fps']} FPS(736×720, CPU), 모자이크 합성 약 46 FPS, "
                                f"가상 얼굴 합성 {syn.get('compose_fps','-')} FPS", "모자이크 달성 / 가상 얼굴 미달"],
        ["민감 텍스트 F1", "정규식 대비 향상",
         f"정규식(선행 연구 규칙 개선) F1 밝은 {tb['f1']:.3f} / 어두운 {te['f1']:.3f}(보정). LLM 재판단은 선택 기능으로 구현, "
         "비교 평가는 미실시", "일부 달성"],
        ["사용성(SUS)", "68점 이상", "정식 설문 미실시(지인 시연 피드백으로 대체)", "미실시"],
    ]
    cur = table_after(cur, tg, [2.8, 3.0, 8.0, 2.8], T[10], like=p)
    write(cur, ["    · 해석: 등록자 판별은 목표를 충분히 넘었고, 오류는 대부분 \"더 가리는\" 쪽이라 개인정보 측면에서 안전하다. 재식별률은 "
                "작은 얼굴·옆모습 프레임에서 일부 발생했으며, 얼굴 교체 해상도 향상(128px → 얼굴 복원 모델)과 재식별 시 다른 가상 얼굴로 "
                "다시 교체하는 방식으로 낮출 계획이다. 가상 얼굴 합성 속도는 GPU 인스턴스로 개선할 수 있다."], 13)

    # ===== 활용방안·기대효과 =====
    p = find(doc, "실제 사용자, 활용처, 적용방안 등(수익모델")
    nxt = find(doc, "등재, 기술 제휴 등)")
    write(nxt, [""])
    bullets(p, [
        "  - 실제 사용자: 가족·친구 모임·여행 영상을 SNS나 단체 채팅방에 올리기 전의 일반 사용자, 브이로그·숏폼을 만드는 1인 크리에이터",
        "  - 활용처: 교육기관(수업·행사 영상 공개 시 학생 얼굴 비식별, 교사만 유지), 기업·기관(홍보 영상, CCTV 영상 외부 제공 시 "
        "비식별 API), 언론·방송(취재 영상의 일반인 비식별)",
        "  - 적용 방안: 1단계 시연·사용자 테스트 → 2단계 LLM 문맥 판단 고도화·GPU 가속·상업용 모델 교체 → 3단계 Google Play 출시, "
        "기관용 비식별 API·라이브 스트리밍 필터로 확장",
        "  - 수익 모델: 무료(월 처리 시간 제한) + 프리미엄 구독(고화질·긴 영상·우선 처리), 기관용 API 사용량 과금",
    ])
    ex = T[12]
    cell(ex.rows[0].cells[1], ["· 프레임마다 직접 가리던 편집이 \"AI 결과를 확인하고 승인\"하는 수준으로 줄어든다.",
                               "· 모자이크 없이 자연스러운 영상을 유지해 콘텐츠 품질을 지킨다."])
    cell(ex.rows[1].cells[1], ["· 크리에이터 구독·기관 API로 수익화 가능, 영상 비식별 수요(언론·교육·CCTV)에 대응",
                               "· 개인정보 보호 규제 강화에 맞춘 B2B 솔루션으로 확장 가능"])
    cell(ex.rows[2].cells[1], ["· 촬영에 동의하지 않은 사람의 초상권·개인정보 보호, 생성형 AI 결과물 표시로 책임 있는 AI 활용 사례 제시"])

    p = find(doc, "요구사항 정의서, 개발 설계서 및 개발 산출물")
    bullets(p, [
        "- 소스코드 압축파일(프로젝트소스코드_23013480이재욱.zip) 및 GitHub 저장소",
        ["- API 명세: app/API_CONTRACT.md (", ("링크", {"link": REPO + "/blob/main/app/API_CONTRACT.md"}), ")"],
        ["- 서버·파이프라인 설계: server/README.md (", ("링크", {"link": REPO + "/blob/main/server/README.md"}), ")"],
        ["- AWS 배포 설계·절차: deploy/README.md (", ("링크", {"link": REPO + "/blob/main/deploy/README.md"}), ")"],
        "- 정량 평가 스크립트: server/scripts/eval_research_set.py, S3 자동 테스트: server/tests/test_s3_storage.py",
        "- 가상 얼굴 풀·라벨: server/face_pool/ (labels.json, sheets/), 보고서 그림 생성: docs/make_figures.py",
    ], size=12)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--template", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    global DOC
    doc = docx.Document(a.template)
    DOC = doc
    fill(doc)
    doc.save(a.out)
    print("저장:", a.out)


if __name__ == "__main__":
    main()
