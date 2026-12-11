"""로고 파일 만들기: 사용자가 준 원본(design/logo_source/*.webp, 흰 배경)으로 사이트에 쓸 투명 PNG들을 만든다.

- logo_light.png      가로형, 밝은 배경용 (원래 색)
- logo_dark.png       가로형, 어두운 메뉴용 (갈색 'rom'을 밝은 크림색으로)
- logo_dark_small.png 위 어두운 판 작은 크기 (예전 Streamlit 메뉴용)
- logo_mark.png       정사각형(쌓은 모양), 탭 아이콘용 (원래 색)
- logo_mark_dark.png  정사각형, 브라우저 다크 모드 탭용
- apple-touch-icon.png  휴대폰 홈 화면 아이콘 (흰 바탕 정사각형)
- favicon.svg         탭 아이콘: 브라우저가 밝으면 logo_mark, 어두우면 logo_mark_dark
실행: python scripts/make_logos.py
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
    mark, mark_dark = square(sq, 512, pad_ratio=0.03), square(for_dark(sq), 512, pad_ratio=0.03)
    mark.save(A / "logo_mark.png", optimize=True)
    mark_dark.save(A / "logo_mark_dark.png", optimize=True)
    square(sq, 180, bg=(255, 255, 255, 255), pad_ratio=0.10).save(A / "apple-touch-icon.png", optimize=True)
    small, small_dark = mark.resize((128, 128), Image.LANCZOS), mark_dark.resize((128, 128), Image.LANCZOS)
    (A / "favicon.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 128 128">'
        '<style>.d{display:none}@media (prefers-color-scheme: dark){.l{display:none}.d{display:inline}}</style>'
        f'<image class="l" width="128" height="128" href="data:image/png;base64,{b64(small)}"/>'
        f'<image class="d" width="128" height="128" href="data:image/png;base64,{b64(small_dark)}"/></svg>',
        "utf-8")
    print("완료:", ", ".join(p.name for p in sorted(A.glob("*.*"))))


if __name__ == "__main__":
    main()
