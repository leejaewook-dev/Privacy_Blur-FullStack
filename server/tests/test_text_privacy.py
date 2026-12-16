"""민감 텍스트 규칙·가리기 단위 테스트(OCR 모델 없이)."""
import cv2
import numpy as np
import pytest

from app import text_privacy as tp
from app.lowlight import build_det_input, global_enhance


@pytest.mark.parametrize("text,expected", [
    ("연락처 010-2345-6789", ("phone", True)),
    ("010 9876 5432", ("phone", True)),
    ("hong.gildong@example.com", ("phone", True)),
    ("honggildong@examplecom", ("phone", True)),  # OCR이 점을 빠뜨린 경우
    ("주민등록번호 900101-1234567", ("rrn", True)),
    ("신한 110-234-567890", ("account", True)),
    ("12가 3456", ("plate", True)),
    ("래미안아파트 101동 1203호", ("address", True)),
    ("테헤란로 123", ("address", True)),
    ("이름: 홍길동", ("name", True)),
    ("1234567890123", ("account", False)),
    ("서울특별시 강남구", ("address", False)),
    ("한국대학교 3학년", ("name", False)),
    ("영업시간 10:00~22:00", None),
    ("2026.12.08", None),
    ("가격 12,000원", None),
    ("운동장 가는 길", None),
    ("OPEN", None),
])
def test_classify(text, expected):
    assert tp.classify(text) == expected


@pytest.mark.parametrize("text,expected", [
    ("guulOI-1231507", ("rrn", True)),       # 작은 숫자를 영문자로 잘못 읽음(9→g, 0→u·O, 1→l·I)
    ("900101 - 1234567", ("rrn", True)),
    ("900101ㅡ1234567", ("rrn", True)),       # 하이픈을 한글 'ㅡ'로 읽음
    ("9001011234567", ("rrn", False)),        # 구분 기호 없는 13자리: 생년월일 모양이면 확인 필요
    ("010ㅡ2345ㅡ6789", ("phone", True)),
    ("INTERNATIONALS", None),                 # 숫자 없는 영어 단어는 주민번호로 보지 않음
])
def test_classify_ocr_mistakes(text, expected):
    assert tp.classify(text) == expected


def _box(x, y, w, h):
    return [[x, y], [x + w, y], [x + w, y + h], [x, y + h]]


def test_id_card_context_masks_every_field():
    ocr = [  # (상자, 글자, 신뢰도) — 가짜 신분증 한 장을 OCR한 모양
        (_box(100, 100, 300, 50), "주민등록증", 0.99),
        (_box(100, 200, 260, 40), "홍길동( ;; )", 0.05),      # 이름: 형식 없음·신뢰도 낮음
        (_box(100, 260, 330, 40), "guulOI-1231507", 0.11),
        (_box(100, 330, 420, 30), "서운득면시 강남구 대혜관로 123", 0.19),
        (_box(100, 370, 300, 30), "101동 1001 . (역삼동)", 0.35),
        (_box(250, 450, 160, 30), "2015. 3. 10.", 0.80),      # 발급일은 그대로
        (_box(1500, 900, 200, 40), "WELCOME", 0.99),          # 카드 밖 글자는 그대로
    ]
    got = {c["text"]: (c["type"], c["ctx"]) for c in tp.frame_candidates(ocr)}
    assert got == {
        "홍길동( ;; )": ("name", True),
        "guulOI-1231507": ("rrn", True),
        "서운득면시 강남구 대혜관로 123": ("address", True),
        "101동 1001 . (역삼동)": ("address", True),
    }


def test_split_rrn_pieces_are_joined():
    ocr = [(_box(100, 100, 140, 40), "900101-", 0.6), (_box(250, 100, 160, 40), "1234567", 0.7)]
    c = tp.frame_candidates(ocr)
    assert [(x["type"], x["sure"]) for x in c] == [("rrn", True)]
    assert c[0]["poly"] == [[100, 100], [410, 100], [410, 140], [100, 140]]


def test_sideways_text_is_detected_and_mapped_back():
    tall = [(_box(10 * i, 0, 30, 200), "가", 0.2) for i in range(4)]
    assert tp._looks_vertical(tall)
    assert not tp._looks_vertical([(_box(0, 0, 300, 40), "주민등록증", 0.9)] + tall[:2])
    # 돌린 이미지에서 찾은 위치를 원래 이미지 위치로 정확히 되돌리는지(실제 cv2 회전으로 확인)
    img = np.zeros((30, 50), np.uint8)
    img[7, 41] = 255  # (x=41, y=7)
    for rot in (90, 270):
        y, x = np.argwhere(tp._rotated(img, rot) == 255)[0]
        assert tp._unrotate([[x, y]], rot, 50, 30) == [[41.0, 7.0]]


def test_id_photo_needs_id_title():
    img = np.zeros((100, 100, 3), np.uint8)
    assert tp.id_photo_candidates(img, [(_box(0, 0, 50, 20), "영수증", 0.9)]) == []


def test_display_masks_digits_and_email():
    assert tp.display("010-1234-5678") == "01*-12**-56**"
    assert tp.display("hong@test.com") == "ho***@test.com"


def test_plan_masks_respects_keep_and_window():
    items = [
        {"id": "text_1", "text": "010-1234-5678", "type": "phone", "sure": True, "hits": [[20, [[0, 0], [10, 0], [10, 5], [0, 5]]]]},
        {"id": "text_2", "text": "123-45", "type": "address", "sure": False, "hits": [[50, [[0, 0], [10, 0], [10, 5], [0, 5]]]]},
    ]
    by_frame, counts, spans = tp.plan_masks(items, keep_ids={"text_2"}, total_frames=100, every=10)
    assert counts == {"phone": 1}
    assert sorted(by_frame) == list(range(10, 31))  # OCR 프레임 앞뒤 10프레임
    assert spans == [[10, 30]]
    review = tp.review_items(items, fps=30)
    assert [r["id"] for r in review] == ["text_2"] and review[0]["text_type"] == "address"


def test_plan_masks_fills_short_gaps():
    poly_a = [[0, 0], [10, 0], [10, 5], [0, 5]]
    poly_b = [[20, 0], [30, 0], [30, 5], [20, 5]]
    items = [{"id": "text_1", "text": "900101-1234567", "type": "rrn", "sure": True,
              "hits": [[20, poly_a], [50, poly_b]]}]  # 30·40프레임 OCR에서는 못 읽음
    by_frame, _, _ = tp.plan_masks(items, set(), total_frames=100, every=10)
    assert sorted(by_frame) == list(range(10, 61))  # 중간이 비지 않음
    assert by_frame[35] == [[[10.0, 0.0], [20.0, 0.0], [20.0, 5.0], [10.0, 5.0]]]  # 앞뒤 위치의 중간
    far = [{**items[0], "hits": [[0, poly_a], [90, poly_b]]}]  # 너무 오래 못 읽으면 잇지 않음
    assert 45 not in tp.plan_masks(far, set(), total_frames=100, every=10)[0]


def test_blur_polygon_changes_only_text_area():
    rng = np.random.default_rng(0)
    img = rng.integers(0, 255, (200, 300, 3), dtype=np.uint8)
    before = img.copy()
    tp.blur_polygon(img, [[100, 80], [200, 80], [200, 110], [100, 110]])
    assert not np.array_equal(img[80:110, 100:200], before[80:110, 100:200])
    assert np.array_equal(img[:40], before[:40])  # 먼 곳은 그대로


def test_lowlight_enhance_brightens_dark_frame():
    dark = np.full((120, 160, 3), 30, np.uint8)
    out, used = build_det_input(dark, True)
    assert used["enh"] and out.mean() > dark.mean() + 20
    same, used2 = build_det_input(dark, False)
    assert same is dark and not any(used2.values())
    assert global_enhance(dark).shape == dark.shape


def test_plan_covers_carries_card_and_rotation():
    poly = [[0, 0], [10, 0], [10, 5], [0, 5]]
    items = [{"id": "text_1", "text": "900101-1234567", "type": "rrn", "sure": True, "card": True, "rot": 90,
              "hits": [[20, poly]]}]
    by_frame, counts, _ = tp.plan_covers(items, set(), total_frames=100, every=10)
    assert counts == {"rrn": 1}
    assert by_frame[20] == [{"poly": poly, "type": "rrn", "card": True, "rot": 90}]
    assert tp.plan_masks(items, set(), total_frames=100, every=10)[0][20] == [poly]  # 예전 모양 유지


def test_cover_text_card_hides_text_with_dots():
    img = np.full((200, 300, 3), 235, np.uint8)
    cv2.putText(img, "900101-1234567", (40, 110), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (20, 20, 20), 2)
    before = img.copy()
    tp.cover_text(img, {"poly": [[35, 85], [290, 85], [290, 118], [35, 118]], "type": "rrn", "card": True, "rot": 0})
    box = img[85:118, 35:290]
    assert not np.array_equal(box, before[85:118, 35:290])
    assert (box < 120).mean() < (before[85:118, 35:290] < 120).mean() + 0.2  # ●만 남고 원래 글자는 덮임
    assert np.array_equal(img[:60], before[:60])  # 먼 곳은 그대로
    # 누운 글자도 덮이고, 신분증 밖 글자는 예전처럼 블러
    tp.cover_text(img, {"poly": [[10, 10], [30, 10], [30, 190], [10, 190]], "type": "address", "card": True, "rot": 90})
    tp.cover_text(img, {"poly": [[100, 150], [200, 150], [200, 180], [100, 180]], "type": "phone", "card": False})
