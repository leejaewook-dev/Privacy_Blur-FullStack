"""민감 텍스트 규칙·가리기 단위 테스트(OCR 모델 없이)."""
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
