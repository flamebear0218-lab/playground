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


# ---------- 고시형 원료 (품목분류정보 I2710) · 공전 기준규격 (I0960) ----------

def name_key(text: str) -> str:
    """이름 비교용: 괄호 설명을 빼고, 띄어쓰기·대소문자를 무시한다."""
    from hff.schema import normalize, strip_parens  # schema가 이 파일을 불러오므로 여기서 불러온다
    k = normalize(strip_parens(text or ""))
    return k.translate(_DOTS)


_DOTS = str.maketrans({"․": ".", "·": ".", "ㆍ": ".", "‧": "."})  # 가운뎃점 여러 모양을 하나로
_GENERIC = re.compile(r"(제품|원료성)$")
_PAREN_INNER = re.compile(r"[(（]([^()（）]*)[)）]")


def _aliases(name: str) -> list[str]:
    """괄호 안의 다른 이름들: 'NAG(엔에이지, N-아세틸글루코사민)' → ['엔에이지', 'n-아세틸글루코사민']"""
    out = []
    for inner in _PAREN_INNER.findall(name or ""):
        if recog_keys(inner):
            continue  # (제2013-17호) 같은 인정번호는 별명이 아님
        for part in re.split(r"[,，/]", inner):
            k = name_key(part)
            if len(k) >= 2 and not k.replace(".", "").isdigit():
                out.append(k)
    return out


def clean_key(raw: str) -> str:
    """제품 원재료 이름 → 비교용. '홍삼 제품', '홍삼(원료성)'의 군말을 뺀다."""
    k = name_key(raw)
    while True:
        k2 = _GENERIC.sub("", k)
        if k2 == k:
            return k
        k = k2


class NotifiedIndex:
    """고시형 원료(555건)와 공전 기준규격(약 4천 건)을 이름·인정번호로 바로 찾게 묶어 둔다."""

    def __init__(self, con: sqlite3.Connection):
        self.by_name: dict[str, dict] = {}
        aliases: dict[str, dict] = {}
        for r in con.execute("SELECT * FROM notified"):
            r = dict(r)
            self.by_name.setdefault(name_key(r["name"]), r)
            for a in _aliases(r["name"]):
                aliases.setdefault(a, r)
        # 대표 이름이 별명보다 우선
        self.keys: dict[str, dict] = {**aliases, **self.by_name}
        # 긴 이름부터 맞춰 보기 위해 정렬 ('홍삼'보다 '홍삼농축액'이 먼저)
        self._long_first = sorted(self.keys, key=len, reverse=True)
        self._short_first = sorted(self.keys, key=len)
        self.specs_by_name: dict[str, list[dict]] = {}
        self.specs_by_recog: dict[str, list[dict]] = {}
        for r in con.execute("SELECT * FROM specs ORDER BY item_name, test_item, spec"):
            r = dict(r)
            keys = recog_keys(r["item_name"])[:1]
            if keys:  # 개별인정 원료의 규격은 인정번호로만 (같은 이름의 고시형 원료와 섞지 않는다)
                self.specs_by_recog.setdefault(keys[0], []).append(r)
            else:
                self.specs_by_name.setdefault(name_key(r["item_name"]), []).append(r)
        for d in (self.specs_by_name, self.specs_by_recog):
            for k in d:
                d[k] = dedupe_specs(d[k])

    def match(self, raw: str) -> dict | None:
        """제품 원재료 이름 → 고시형 원료.
        1) 이름(또는 괄호 속 별명)이 같은 것  2) 원재료 이름 안에 든 가장 긴 이름
        3) 원재료 이름을 품은 가장 짧은 이름 ('차전자피' → '차전자피식이섬유')"""
        k = clean_key(raw)
        if not k:
            return None
        if k in self.keys:
            return self.keys[k]
        for n in self._long_first:
            if len(n) >= 2 and n in k:
                return self.keys[n]
        if len(k) >= 2:
            for n in self._short_first:
                if k in n:
                    return self.keys[n]
        # 4) 같은 원료 다른 이름 목록(data/synonyms.json): '오메가-3 지방산 함유 유지' → 'EPA 및 DHA 함유 유지'
        from hff.search import _groups
        for group in _groups()[0]:
            if any(len(m) >= 3 and m in k for m in group):
                for other in group:
                    if other in self.keys:
                        return self.keys[other]
        return None

    def specs_for_name(self, name: str) -> list[dict]:
        return self.specs_by_name.get(name_key(name), [])

    def specs_for_recog(self, key: str) -> list[dict]:
        return self.specs_by_recog.get(key, [])


def dedupe_specs(rows: list[dict]) -> list[dict]:
    """같은 시험 항목·같은 규격이 여러 줄이면 한 줄만. 규격이 빈 줄은 같은 항목에 규격 있는 줄이 있으면 뺀다."""
    filled = {r["test_item"] for r in rows if (r.get("spec") or r.get("spec_value"))}
    out, seen = [], set()
    for r in rows:
        spec = r.get("spec") or r.get("spec_value") or ""
        if not spec and r["test_item"] in filled:
            continue
        k = (r["test_item"], spec)
        if k not in seen:
            seen.add(k)
            out.append(r)
    return out


def _num(x: str) -> str:
    """큰 정수에 쉼표: '100000000' → '100,000,000' (소수·글자는 그대로)."""
    return f"{int(x):,}" if x.isdigit() and len(x) > 4 else x


def intake_text(r: dict) -> str:
    """1일 섭취량 '0.42 ~ 7 mg' 꼴로."""
    lo, hi, unit = (_num(r.get("intake_low") or ""), _num(r.get("intake_high") or ""),
                    r.get("intake_unit") or "")
    if lo and hi:
        s = f"{lo} ~ {hi}"
    else:
        s = lo or hi
    return f"{s} {unit}".strip() if s else ""
