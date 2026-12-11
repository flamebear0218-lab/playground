"""화면 꾸미기: 관리자가 고른 색·크기 (theme.json). 화면(React)은 /api/theme으로 받아 색 변수로 쓴다.

theme.json에 저장되고, 저장하면 모든 사용자 화면에 바로 적용된다.
"""
from __future__ import annotations

PATH = "theme.json"

# 이름: (기본값, 설명)
DEFAULT = {
    "menu_bg": "#26221f",       # 왼쪽 메뉴 배경
    "menu_text": "#efe9e4",     # 왼쪽 메뉴 글자
    "menu_active": "#fa5200",   # 지금 보고 있는 메뉴 / 강조 색
    "highlight": "#ffe1d3",     # 찾은 말 칠하는 색
    "font_scale": 100,          # 글자 크기 (%)
    "radius": 10,               # 카드·상자 모서리 둥글기 (px)
    "show_brand": True,         # 메뉴 아래 사이트 이름 보이기
}
LABELS = {
    "menu_bg": "왼쪽 메뉴 배경색", "menu_text": "왼쪽 메뉴 글자색", "menu_active": "선택된 메뉴·강조 색",
    "highlight": "찾은 말 강조색", "font_scale": "글자 크기 (%)", "radius": "모서리 둥글기 (px)",
    "show_brand": "메뉴 아래 사이트 이름 보이기",
}


def merged(saved: dict | None) -> dict:
    """저장된 값 + 빠진 항목은 기본값. 이상한 값은 기본값으로."""
    t = dict(DEFAULT)
    for k, v in (saved or {}).items():
        if k not in DEFAULT:
            continue
        d = DEFAULT[k]
        if isinstance(d, bool):
            t[k] = bool(v)
        elif isinstance(d, int):
            try:
                t[k] = max(50, min(200, int(v))) if k == "font_scale" else max(0, min(30, int(v)))
            except (TypeError, ValueError):
                pass
        elif isinstance(v, str) and len(v) in (4, 7) and v.startswith("#"):
            t[k] = v
    return t

