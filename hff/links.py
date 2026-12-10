"""제품 ↔ 기능성 원료(인정현황·개별인정형) 연결.

제품의 원재료에는 개별인정 원료가 '자일로올리고당 분말(제2009-80호)'처럼 인정번호와 함께 적혀 있다.
인정번호는 표마다 모양이 제각각이다('2004-1', '제2004-1호', 'New제2007-13호').
그래서 '연도-번호'(예: 2009-80)만 뽑아 같은 원료인지 맞춘다.
"""
from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass

_KEY = re.compile(r"(\d{4})\s*-\s*0*(\d+)")


def recog_keys(text: str) -> list[str]:
    """글에서 인정번호를 '연도-번호' 모양으로 뽑는다. 예: '(제2009-080호)' → ['2009-80']"""
    out = []
    for y, n in _KEY.findall(text or ""):
        k = f"{y}-{n}"
        if k not in out:
            out.append(k)
    return out


def split_top(text: str) -> list[str]:
    """쉼표로 나누되 괄호 안의 쉼표는 나누지 않는다. 'a(b, c), d' → ['a(b, c)', 'd']"""
    parts, buf, depth = [], [], 0
    for ch in text or "":
        if ch in "(（[":
            depth += 1
        elif ch in ")）]" and depth:
            depth -= 1
        if ch == "," and depth == 0:
            parts.append("".join(buf).strip())
            buf = []
        else:
            buf.append(ch)
    parts.append("".join(buf).strip())
    return [p for p in parts if p]


def product_term(key: str) -> str:
    """제품 원재료에서 이 인정번호를 찾을 검색어. '2009-80' → '2009-80호' ('2009-800호'와 헷갈리지 않게)"""
    return f"{key}호"


@dataclass
class Ref:
    table: str      # recognized 또는 individual
    row: dict


class RecogIndex:
    """인정현황(784건)·개별인정형(455건)을 인정번호로 바로 찾게 묶어 둔다 (작아서 메모리에 올림)."""

    def __init__(self, con: sqlite3.Connection):
        self.by_key: dict[str, list[Ref]] = {}
        for table in ("recognized", "individual"):
            for r in con.execute(f"SELECT * FROM {table}"):
                r = dict(r)
                keys = recog_keys(r.get("recog_no", "")) or recog_keys(r.get("raw_name", ""))
                for k in keys[:1]:
                    self.by_key.setdefault(k, []).append(Ref(table, r))

    def find(self, key: str) -> list[Ref]:
        return self.by_key.get(key, [])


def row_key(row: dict) -> str | None:
    """인정현황·개별인정형 한 줄의 '연도-번호'."""
    keys = recog_keys(row.get("recog_no", "")) or recog_keys(row.get("raw_name", ""))
    return keys[0] if keys else None


def functional_raws(product: dict) -> list[tuple[str, list[str]]]:
    """제품의 기능성 원재료 목록: [(원료 글, 인정번호 목록)]. 인정번호가 없으면 고시형 원료.
    기능성 원재료 칸에 인정번호가 없고 개별 원재료 칸에만 적힌 경우도 있어서, 그 원료도 더한다."""
    out = [(p, recog_keys(p)) for p in split_top(product.get("raw_materials", ""))]
    seen = {k for _, ks in out for k in ks}
    for p in split_top(product.get("indiv_raw", "")):
        new = [k for k in recog_keys(p) if k not in seen]
        if new:
            out.append((p, new))
            seen.update(new)
    return out
