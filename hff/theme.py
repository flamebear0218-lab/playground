"""화면 꾸미기: 관리자가 '화면 꾸미기'에서 고른 색·크기 → 사이트 전체 CSS.

theme.json에 저장되고, 저장하면 모든 사용자 화면에 바로 적용된다.
"""
from __future__ import annotations

PATH = "theme.json"

# 이름: (기본값, 설명)
DEFAULT = {
    "menu_bg": "#1f2d4a",       # 왼쪽 메뉴 배경
    "menu_text": "#e8edf7",     # 왼쪽 메뉴 글자
    "menu_active": "#3b5288",   # 지금 보고 있는 메뉴 / 강조 색
    "highlight": "#fff3a3",     # 찾은 말 칠하는 색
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


def css(t: dict) -> str:
    t = merged(t)
    return f"""<style>
html {{ font-size: {t['font_scale']}%; }}
mark{{background:{t['highlight']};padding:0 1px;border-radius:2px}}
section[data-testid="stSidebar"]{{background:{t['menu_bg']}}}
section[data-testid="stSidebar"] *{{color:{t['menu_text']}}}
section[data-testid="stSidebar"] [data-testid="stNavSectionHeader"]{{opacity:.75;font-weight:700;margin-top:.6rem}}
section[data-testid="stSidebar"] a[data-testid="stSidebarNavLink"]{{border-radius:6px}}
section[data-testid="stSidebar"] a[data-testid="stSidebarNavLink"]:hover{{background:rgba(255,255,255,.08)}}
section[data-testid="stSidebar"] a[aria-current="page"]{{background:{t['menu_active']} !important}}
/* 왼쪽 메뉴 안 버튼(로그아웃): 메뉴 색에 어울리게 투명 + 얇은 테두리 */
section[data-testid="stSidebar"] button{{background:transparent;border:1px solid rgba(255,255,255,.35);
  color:{t['menu_text']}}}
section[data-testid="stSidebar"] button:hover{{background:rgba(255,255,255,.1);border-color:rgba(255,255,255,.6);
  color:{t['menu_text']}}}
.hff-brand{{display:{'block' if t['show_brand'] else 'none'}}}
.hff-brand-sub{{display:{'block' if t['show_brand'] else 'none'};opacity:.7}}
.hff-crumb b{{color:{t['menu_bg']}}}
.hff-kpi{{border-left:4px solid {t['menu_active']};border-radius:{t['radius'] // 2}px}}
.hff-kpi .n{{color:{t['menu_bg']}}}
.hff-card{{border-radius:{t['radius']}px}}
.hff-card h4{{color:{t['menu_bg']}}}
div[data-testid="stVerticalBlockBorderWrapper"]{{border-radius:{t['radius']}px}}
button[kind="primary"],button[data-testid="stBaseButton-primary"],button[data-testid="stBaseButton-primaryFormSubmit"]{{
  background:{t['menu_active']};border-color:{t['menu_active']};color:#fff}}
button[kind="primary"]:hover,button[data-testid="stBaseButton-primary"]:hover,
button[data-testid="stBaseButton-primaryFormSubmit"]:hover{{filter:brightness(1.12);color:#fff}}
</style>"""
