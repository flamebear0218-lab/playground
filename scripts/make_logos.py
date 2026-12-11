"""로고 파일 만들기: 사용자가 준 원본(design/logo_source/*.webp, 흰 배경)으로 사이트에 쓸 투명 PNG들을 만든다.

- logo_light.png      가로형, 밝은 배경용 (원래 색)
- logo_dark.png       가로형, 어두운 메뉴용 (갈색 'rom'을 밝은 크림색으로)
- logo_dark_small.png 위 어두운 판 작은 크기 (예전 Streamlit 메뉴용)
- logo_square.png / logo_square_dark.png   정사각형(From/SON 쌓은 모양) — 필요할 때 쓰려고 보관
- logo_mark.png       탭·앱 아이콘: 로고의 F와 S만 오려 꽉 채운 'FS' (굵게, 16px 탭에서도 보이게)
- logo_fson.png       'FS / ON' 2×2 판 (보관용)
- apple-touch-icon.png  휴대폰 홈 화면 아이콘 (흰 바탕 + FS)
- favicon.svg         탭 아이콘 (logo_mark를 담은 SVG)
실행: pip install scipy && python scripts/make_logos.py
"""
import base64
import io
import pathlib

import numpy as np
from PIL import Image

ROOT = pathlib.Path(__file__).resolve().parent.parent
A = ROOT / "assets"
CREAM = np.array([239, 233, 228], dtype=float)


def white_to_alpha(img: Image.Image) -> Image.Image:
    """흰 배경 → 투명. 가장자리의 반투명도 살린다 (색에서 흰색 성분을 빼고 원래 색을 되살림)."""
    c = np.array(img.convert("RGB")).astype(float)
    a = (255 - c.min(axis=2)) / 255.0                       # 흰색에서 얼마나 먼지 = 진하기
    a[a < 0.04] = 0                                          # 흰 바탕의 미세한 얼룩 제거
    safe = np.where(a > 0, a, 1)[..., None]
    rgb = np.clip((c - (1 - a[..., None]) * 255) / safe, 0, 255)
    return Image.fromarray(np.dstack([rgb, a * 255]).astype(np.uint8), "RGBA")


def crop(img: Image.Image, pad_ratio: float = 0.04) -> Image.Image:
    al = np.array(img)[:, :, 3]
    ys, xs = np.where(al > 10)
    pad = int(max(xs.max() - xs.min(), ys.max() - ys.min()) * pad_ratio)
    return img.crop((max(0, xs.min() - pad), max(0, ys.min() - pad),
                     min(img.width, xs.max() + pad + 1), min(img.height, ys.max() + pad + 1)))


def for_dark(img: Image.Image) -> Image.Image:
    """어두운 배경용: 진한 갈색 글자(rom)만 크림색으로 (주황은 그대로)."""
    a = np.array(img).astype(float)
    rgb = a[:, :, :3]
    brown = rgb.max(axis=2) < 140                            # 주황은 빨강 값이 높아서 빠진다
    rgb[brown] = CREAM
    return Image.fromarray(np.dstack([rgb, a[:, :, 3]]).astype(np.uint8), "RGBA")


def fit(img: Image.Image, width: int) -> Image.Image:
    return img.resize((width, round(img.height * width / img.width)), Image.LANCZOS)


def square(img: Image.Image, size: int, bg=None, pad_ratio: float = 0.08) -> Image.Image:
    s = int(size * (1 - 2 * pad_ratio))
    k = s / max(img.size)
    im = img.resize((round(img.width * k), round(img.height * k)), Image.LANCZOS)
    cv = Image.new("RGBA", (size, size), bg or (0, 0, 0, 0))
    cv.alpha_composite(im, ((size - im.width) // 2, (size - im.height) // 2))
    return cv


def letters(wide: Image.Image) -> list:
    """가로 로고에서 주황 글자 조각을 왼쪽부터: [F, S(하트 포함), ON(이어 쓴 덩어리)]"""
    from scipy import ndimage
    a = np.array(wide)
    lab, _ = ndimage.label(a[:, :, 3] > 60)
    parts = []
    for i, sl in enumerate(ndimage.find_objects(lab), 1):
        m = lab[sl] == i
        if m.sum() < 0.01 * (a[:, :, 3] > 60).sum():
            continue
        if np.median(a[sl][m][:, 0]) < 180:      # 갈색 rom은 뺀다
            continue
        piece = a.copy()
        grow = ndimage.binary_dilation(lab == i, iterations=3)   # 가장자리 반투명까지
        piece[~grow] = 0
        ys, xs = np.where(grow)
        parts.append((xs.min(), Image.fromarray(piece).crop((xs.min(), ys.min(), xs.max() + 1, ys.max() + 1))))
    return [p for _, p in sorted(parts, key=lambda t: t[0])][:3]


def fson(wide: Image.Image, size: int, bg=None, pad_ratio: float = 0.12) -> Image.Image:
    """F S / O N 2×2 (보관용)"""
    f, s_, on = letters(wide)
    gap = int(f.height * 0.06)
    top_w = f.width + s_.width - int(f.width * 0.22)
    w = max(top_w, on.width); h = max(f.height, s_.height) + gap + on.height
    cv = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    x0 = (w - top_w) // 2; row = max(f.height, s_.height)
    cv.alpha_composite(f, (x0, row - f.height))
    cv.alpha_composite(s_, (x0 + f.width - int(f.width * 0.22), row - s_.height))
    cv.alpha_composite(on, ((w - on.width) // 2, row + gap))
    return square(cv, size, bg=bg, pad_ratio=pad_ratio)


def fs_mark(wide: Image.Image, size: int, bg=None, pad_ratio: float = 0.02) -> Image.Image:
    """탭·앱 아이콘: 로고의 F와 S(하트 포함)만 오려 정사각형을 꽉 채운다. 16px 탭에서도 보이게 획을 굵게."""
    from PIL import ImageFilter
    f, s_, _ = letters(wide)
    ov = int(f.width * 0.18)
    w, h = f.width + s_.width - ov, max(f.height, s_.height)
    cv = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    cv.alpha_composite(f, (0, h - f.height))
    cv.alpha_composite(s_, (f.width - ov, h - s_.height))
    big = cv.resize((w * 2, h * 2), Image.LANCZOS)
    alpha = big.split()[3].filter(ImageFilter.MaxFilter(17))      # 획 굵게
    solid = Image.new("RGBA", big.size, (250, 82, 0, 255))
    solid.putalpha(alpha)
    return square(solid, size, bg=bg, pad_ratio=pad_ratio)


def b64(img: Image.Image) -> str:
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return base64.b64encode(buf.getvalue()).decode()


def main() -> None:
    wide = crop(white_to_alpha(Image.open(ROOT / "design" / "logo_source" / "logo_wide_original.webp")))
    sq = crop(white_to_alpha(Image.open(ROOT / "design" / "logo_source" / "logo_square_original.webp")))
    fit(wide, 800).save(A / "logo_light.png", optimize=True)
    fit(for_dark(wide), 800).save(A / "logo_dark.png", optimize=True)
    fit(for_dark(wide), 480).save(A / "logo_dark_small.png", optimize=True)
    square(sq, 512, pad_ratio=0.03).save(A / "logo_square.png", optimize=True)
    square(for_dark(sq), 512, pad_ratio=0.03).save(A / "logo_square_dark.png", optimize=True)
    fson(wide, 512, pad_ratio=0.06).save(A / "logo_fson.png", optimize=True)
    mark = fs_mark(wide, 512)
    mark.save(A / "logo_mark.png", optimize=True)
    fs_mark(wide, 180, bg=(255, 255, 255, 255), pad_ratio=0.12).save(A / "apple-touch-icon.png", optimize=True)
    small = mark.resize((128, 128), Image.LANCZOS)
    (A / "favicon.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128">'
        f'<image width="128" height="128" href="data:image/png;base64,{b64(small)}"/></svg>', "utf-8")
    print("완료:", ", ".join(p.name for p in sorted(A.glob("*.*"))))


if __name__ == "__main__":
    main()
