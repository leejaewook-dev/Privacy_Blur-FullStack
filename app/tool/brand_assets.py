"""PrivacyBlur 브랜드 이미지 생성(앱 아이콘·스플래시·로고).

    python tool/brand_assets.py      (Pillow 필요)

로고 콘셉트: 사람 실루엣의 왼쪽은 선명, 오른쪽은 모자이크
→ "등록한 사람은 그대로, 나머지는 가린다".
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

OUT = Path(__file__).resolve().parent.parent / "assets" / "brand"
OUT.mkdir(parents=True, exist_ok=True)

C1 = (79, 70, 229)    # #4F46E5 인디고
C2 = (139, 92, 246)   # #8B5CF6 바이올렛
NAVY = (14, 18, 37)   # #0E1225 스플래시 배경
SS = 4                # 슈퍼샘플링(안티에일리어싱)


def gradient(size: int) -> Image.Image:
    g = Image.new("RGB", (size, size))
    px = g.load()
    for y in range(size):
        for x in range(size):
            t = (x + y) / (2 * (size - 1))
            px[x, y] = tuple(int(C1[i] + (C2[i] - C1[i]) * t) for i in range(3))
    return g


def bust_mask(size: int, scale: float = 1.0) -> Image.Image:
    """사람 실루엣(머리+어깨) 마스크, size 정사각형 중앙 기준."""
    s = size * SS
    m = Image.new("L", (s, s), 0)
    d = ImageDraw.Draw(m)
    cx = s / 2
    u = s / 1024 * scale
    cy = s / 2 - (512 - 470) * u
    hr = 128 * u
    d.ellipse((cx - hr, cy - 70 * u - hr, cx + hr, cy - 70 * u + hr), fill=255)        # 머리
    top = cy + 95 * u
    d.ellipse((cx - 245 * u, top, cx + 245 * u, top + 380 * u), fill=255)            # 어깨
    d.rectangle((0, cy + 290 * u, s, s), fill=0)                                     # 아래 자르기
    return m.resize((size, size), Image.LANCZOS)


def mosaic_right(mask: Image.Image, block: int, gap: int) -> Image.Image:
    """오른쪽 절반을 모자이크 블록(커버리지 비율 알파)으로."""
    size = mask.size[0]
    out = Image.new("L", mask.size, 0)
    left = mask.crop((0, 0, size // 2 - gap // 2, size))
    out.paste(left, (0, 0))
    mp = mask.load()
    d = ImageDraw.Draw(out)
    x0 = size // 2 + gap // 2
    for by in range(0, size, block):
        for bx in range(x0, size, block):
            tot = cnt = 0
            for yy in range(by, min(by + block, size), 2):
                for xx in range(bx, min(bx + block, size), 2):
                    tot += mp[xx, yy]
                    cnt += 1
            a = tot / max(cnt, 1)
            if a > 20:
                inset = max(2, block // 14)
                d.rounded_rectangle((bx + inset, by + inset, bx + block - inset, by + block - inset),
                                    radius=block // 6, fill=int(min(255, a * 1.15)))
    return out


def glyph(size: int, scale: float = 1.0) -> Image.Image:
    """흰색 로고 글리프(투명 배경 RGBA)."""
    m = mosaic_right(bust_mask(size, scale), block=max(8, int(size / 1024 * 44 * scale)), gap=int(size / 1024 * 14))
    g = Image.new("RGBA", (size, size), (255, 255, 255, 0))
    g.putalpha(m)
    return g


def rounded(img: Image.Image, radius: int) -> Image.Image:
    s = img.size[0]
    m = Image.new("L", (s * SS, s * SS), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, s * SS, s * SS), radius=radius * SS, fill=255)
    out = img.convert("RGBA")
    out.putalpha(m.resize((s, s), Image.LANCZOS))
    return out


def main() -> None:
    S = 1024
    bg = gradient(S)

    # 1) 적응형 아이콘: 배경(그라데이션) + 전경(글리프, 안전 영역 안)
    bg.save(OUT / "icon_background.png")
    fg = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    fg.alpha_composite(glyph(S, scale=0.72))
    fg.save(OUT / "icon_foreground.png")

    # 2) 일반 아이콘(둥근 사각형)
    icon = bg.convert("RGBA")
    icon.alpha_composite(glyph(S, scale=0.8))
    rounded(icon, 220).save(OUT / "icon.png")

    # 3) 로고 마크(원형 그라데이션 + 글리프, 투명 배경) — 앱 안 헤더·스플래시
    mark = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    circle = Image.new("L", (S * SS, S * SS), 0)
    ImageDraw.Draw(circle).ellipse((0, 0, S * SS, S * SS), fill=255)
    disc = bg.convert("RGBA")
    disc.putalpha(circle.resize((S, S), Image.LANCZOS))
    mark.alpha_composite(disc)
    mark.alpha_composite(glyph(S, scale=0.78))
    mark.save(OUT / "logo_mark.png")

    # 4) 스플래시: 안드로이드 12는 1152 캔버스 안 지름 768 원만 보임 → 마크를 그 안에
    sp = Image.new("RGBA", (1152, 1152), (0, 0, 0, 0))
    m640 = mark.resize((600, 600), Image.LANCZOS)
    glow = Image.new("RGBA", (1152, 1152), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse((256, 256, 896, 896), fill=(139, 92, 246, 90))
    glow = glow.filter(ImageFilter.GaussianBlur(40))
    sp.alpha_composite(glow)
    sp.alpha_composite(m640, (276, 276))
    sp.save(OUT / "splash_android12.png")
    sp.resize((576, 576), Image.LANCZOS).save(OUT / "splash.png")
    print("생성:", sorted(p.name for p in OUT.glob("*.png")))


if __name__ == "__main__":
    main()
