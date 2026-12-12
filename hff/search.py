"""검색: 저장된 파일에서 찾는다 (인터넷·AI 사용 안 함, 비용 0원)."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import lzma
import os
import pathlib
import re
import shutil
import sqlite3
from dataclasses import dataclass, field
from functools import lru_cache

from hff import gramindex
from hff.links import recog_keys
from hff.schema import SEARCH_COLS, SEP, normalize

ROOT = pathlib.Path(__file__).resolve().parent.parent
DB_XZ = ROOT / "data" / "hff.sqlite.xz"
# 압축을 푼 검색 파일을 둘 곳. 서버(Docker)에서는 설치 상자를 바꿔도 남는 보관함(/data)을 쓴다.
WORK = pathlib.Path(os.environ.get("FROMSON_DATA_DIR") or ROOT / "data")
DB = WORK / "hff.sqlite"
SYNONYMS = ROOT / "data" / "synonyms.json"

LIMIT = 1000   # 목록에 보여 줄 최대 건수
FEW = 5        # 모든 단어가 맞는 결과가 이보다 적으면 '일부만 맞는 결과'를 더 찾는다

# 화면에 보이는 검색 기준 이름 → 사본 칸
FIELDS = {
    "products": {"전체": "search_text", "제품명": "s_name", "원재료": "s_raw", "기능성": "s_func",
                 "업소명": "s_company", "품목분류": "s_category", "제형": "shape", "섭취방법": "intake",
                 "주의사항": "caution", "기준규격": "standard", "포장재질": "packaging",
                 "포장방법": "packaging_method", "소비기한": "shelf_life",
                 "신고번호": "s_report", "인정번호": "s_recog"},
    "recognized": {"전체": "search_text", "원료명": "s_name", "기능성": "s_func",
                   "업소명": "s_company", "인정번호": "s_recog"},
    "individual": {"전체": "search_text", "원료명": "s_name", "기능성": "s_func", "인정번호": "s_recog"},
    "notified": {"전체": "search_text", "원료명": "s_name", "기능성": "s_func", "지표성분": "s_indicator"},
    # 일반식품: '전체'는 합친 칸 없이 여러 칸을 하나씩 본다(*)
    "foods": {"전체": "*", "제품명": "s_name", "원재료": "s_raw", "업소명": "s_company",
              "식품유형": "s_type", "용법": "usage", "성상": "dispos", "포장재질": "packaging",
              "소비기한": "shelf_life", "업종": "industry", "보고번호": "report_no"},
}
ANY_COLS = {"foods": ["s_name", "s_raw", "s_company", "s_type"]}
# 정렬 기준 칸 (최근 것 먼저)
SORT = {"products": "permit_date", "recognized": "permit_date", "individual": "recog_no", "notified": "name",
        "foods": "permit_date"}
ASC = {"notified"}  # 가나다 순으로 볼 표
DATE_COLS = {"permit_date"}


def data_version(xz_path: pathlib.Path = DB_XZ) -> str:
    """압축 파일 내용의 지문. 내용이 바뀌면 값이 바뀐다 (파일 날짜는 서버마다 믿을 수 없어서 내용으로 본다)."""
    h = hashlib.sha1()
    with open(xz_path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def open_db(xz_path: pathlib.Path = DB_XZ, db_path: pathlib.Path = DB) -> sqlite3.Connection:
    """압축 파일을 풀어 연결한다. 풀어 둔 파일이 없거나, 압축 파일 내용이 바뀌었으면 다시 푼다."""
    ver = data_version(xz_path)
    sig = db_path.with_suffix(".version")
    if not db_path.exists() or not sig.exists() or sig.read_text().strip() != ver:
        tmp = db_path.with_suffix(".tmp")
        with lzma.open(xz_path) as src, open(tmp, "wb") as dst:  # 조금씩 풀어 메모리를 아낀다
            shutil.copyfileobj(src, dst, 4 * 1024 * 1024)
        tmp.replace(db_path)  # 새 파일로 바꿔 끼운다 (이미 열린 옛 연결은 옛 파일을 계속 본다)
        sig.write_text(ver)
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, check_same_thread=False)
    con.row_factory = sqlite3.Row
    return con


# ---------- 검색어 다루기 ----------

_SPLIT = re.compile(r"[,，、\t\r\n]+")


def split_terms(text: str) -> list[str]:
    """쉼표로 나눈 검색어들 (엑셀에서 여러 칸을 붙여 넣으면 생기는 칸 나눔·줄바꿈도 쉼표로 본다).
    띄어쓰기는 나누지 않는다: '6년근 홍삼'은 한 덩어리."""
    out = []
    for part in _SPLIT.split(text or ""):
        part = " ".join(part.split())
        if normalize(part) and part not in out:
            out.append(part)
    return out


@lru_cache(maxsize=1)
def _groups() -> tuple[list[list[str]], list[list[str]]]:
    data = json.loads(SYNONYMS.read_text("utf-8"))
    norm = lambda groups: [[normalize(x) for x in g] for g in groups]  # noqa: E731
    return norm(data["synonyms"]), norm(data["spelling"])


def variants(term: str, use_synonyms: bool = False) -> list[str]:
    """검색어 하나로 함께 찾을 말들 (자기 자신이 맨 앞)."""
    t = normalize(term)
    out = [t]
    synonyms, spelling = _groups()
    # 철자 별명: 항상. 검색어 안의 말을 다른 철자로 바꾼 꼴
    for group in spelling:
        for member in group:
            if member in t:
                out += [t.replace(member, other) for other in group if other != member]
    # 같은 원료 다른 이름: 켰을 때만. 검색어가 묶음 안의 이름과 같을 때
    if use_synonyms:
        for group in synonyms:
            if t in group:
                out += [g for g in group if g != t]
    # 다른 말을 품은 말은 뺀다 ('상어연골'이 있으면 '상어연골추출물'은 찾을 필요 없음)
    uniq = list(dict.fromkeys(out))
    return [v for v in uniq if not any(o != v and o in v for o in uniq)] or [t]


# ---------- 찾기 ----------

@dataclass
class Term:
    label: str          # 기준 이름 (예: 원재료)
    text: str           # 사용자가 쓴 검색어
    col: str            # 사본 칸
    alts: list[str]     # 함께 찾는 말


@dataclass
class Result:
    total: int                     # 모든 조건이 맞는 건수
    rows: list[dict]               # 그중 최근 순 LIMIT건
    partial: list[dict] = field(default_factory=list)  # 일부만 맞는 결과 (_matched = 맞은 단어 수)
    terms: list[Term] = field(default_factory=list)
    need: int = 0                  # 일부 결과에 필요한 최소 단어 수


def _like(v: str) -> str:
    return "%" + v.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def _expr(col: str) -> str:
    """검색용 사본 칸(s_…)은 이미 띄어쓰기를 뺀 꼴. 원래 칸(포장재질 등)은 찾을 때 띄어쓰기를 뺀다."""
    if col.startswith("s_") or col == "search_text":
        return col
    return f"REPLACE(REPLACE(LOWER({col}), ' ', ''), char(10), '')"


def _term_sql(t: Term, table: str = "", gram: bool = False) -> tuple[str, list[str]]:
    if gram and (gcols := gramindex.usable(t.col, table, t.alts)):  # 색인으로 (빠름)
        return (f"(rowid IN (SELECT rowid FROM {gramindex.ALIAS}.{table}(?)))",
                [gramindex.match(gcols, t.alts)])
    cols = ANY_COLS.get(table, []) if t.col == "*" else [t.col]
    sql = "(" + " OR ".join(f"{_expr(c)} LIKE ? ESCAPE '\\'" for c in cols for _ in t.alts) + ")"
    return sql, [_like(a) for _ in cols for a in t.alts]


def build_terms(table: str, conditions: list[tuple[str, str]], use_synonyms: bool = False) -> list[Term]:
    """conditions: [(기준 이름, 검색어 칸 글)] → 단어 목록."""
    terms = []
    for label, text in conditions:
        col = FIELDS[table][label]
        for t in split_terms(text):
            if col == "s_recog":  # 인정번호: '제2009-080호'든 '2009-80'이든 같은 번호로
                keys = recog_keys(t)
                alts = [f"{SEP}{k}{SEP}" for k in keys] or [normalize(t)]
            else:
                alts = variants(t, use_synonyms)
            terms.append(Term(label, t, col, alts))
    return terms


def _order(table: str) -> str:
    col = SORT[table]
    if col in DATE_COLS:
        tomorrow = (dt.date.today() + dt.timedelta(days=1)).strftime("%Y%m%d")
        # 미래 날짜(자료 오기, 예: 21030618)는 맨 뒤로
        return f" ORDER BY ({col} > '{tomorrow}'), {col} DESC"
    return f" ORDER BY {col} {'ASC' if table in ASC else 'DESC'}"


def search(con: sqlite3.Connection, table: str, conditions: list[tuple[str, str]],
           shape: str | None = None, use_synonyms: bool = False, limit: int = LIMIT) -> Result:
    terms = build_terms(table, conditions, use_synonyms)
    base, base_p = [], []
    if shape and table == "products":
        base.append("shape = ?")
        base_p.append(shape)
    if not terms and not base:
        return Result(0, [], terms=terms)

    gram = gramindex.attached(con, table)
    parts = [_term_sql(t, table, gram) for t in terms]
    where = base + [s for s, _ in parts]
    params = base_p + [p for _, ps in parts for p in ps]
    w = " WHERE " + " AND ".join(where)
    total = con.execute(f"SELECT COUNT(*) FROM {table}{w}", params).fetchone()[0]
    rows = [dict(r) for r in con.execute(f"SELECT rowid AS _id, * FROM {table}{w}{_order(table)} LIMIT ?",
                                         params + [limit])]
    res = Result(total, rows, terms=terms)

    # 모든 단어가 맞는 결과가 적으면: 단어 절반 이상(최소 2개) 맞는 것을 더 찾는다
    n = len(terms)
    need = max(2, (n + 1) // 2)
    if total < FEW and n > need:
        score = " + ".join(s for s, _ in parts)
        s_params = [p for _, ps in parts for p in ps]
        cand = []  # 색인이 있으면 '단어 하나라도 맞는 줄'만 놓고 센다 (109만 줄을 다 세지 않게)
        if gram and all(gramindex.usable(t.col, table, t.alts) for t in terms):
            g = gramindex.ALIAS
            cand = [(f"rowid IN (SELECT rowid FROM {g}.{table}(?))",
                     " OR ".join(gramindex.match(gramindex.usable(t.col, table, t.alts), t.alts) for t in terms))]
        pw = " AND ".join(base + [c for c, _ in cand] + [f"({score}) >= ?", f"({score}) < ?"])
        sql = (f"SELECT rowid AS _id, *, ({score}) AS _matched FROM {table} WHERE {pw}"
               f" ORDER BY _matched DESC, {_order(table)[10:]} LIMIT ?")
        p = s_params + base_p + [v for _, v in cand] + s_params + [need] + s_params + [n] + [limit]
        res.partial = [dict(r) for r in con.execute(sql, p)]
        res.need = need
    return res


def count(con: sqlite3.Connection, table: str) -> int:
    return con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def shapes(con: sqlite3.Connection) -> list[str]:
    return [r[0] for r in con.execute(
        "SELECT shape FROM products WHERE shape != '' GROUP BY shape ORDER BY COUNT(*) DESC")]


def search_cols(table: str) -> list[str]:
    return list(SEARCH_COLS[table]) + ["search_text"]


__all__ = ["open_db", "split_terms", "variants", "search", "count", "shapes", "FIELDS", "Result", "Term", "SEP"]
