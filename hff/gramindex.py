"""검색 빠르게: 두 글자씩 끊은 낱말 색인 (책 뒤의 '찾아보기'처럼).

예전에는 '홍삼'을 찾을 때 일반식품 109만 줄을 처음부터 끝까지 읽었다(LIKE '%홍삼%', 1~10초).
이제 글을 두 글자씩 끊어 색인('홍삼 삼정 정…')을 미리 만들어 두고, 검색어도 같은 식으로 끊어
'붙어 있는 순서 그대로' 찾는다(FTS5 구절 검색). 결과는 LIKE와 똑같고, 0.01~0.2초에 끝난다.

- 한 글자 검색어('콩')는 그 글자로 시작하는 두 글자 낱말을 모두 찾는다(앞부분 검색).
  글 끝 글자도 찾히도록 칸 끝에 SEP('|')를 하나 붙여 둔다 (검색 사본 칸은 원래 SEP로 끝난다).
- 색인은 데이터 파일 옆의 별도 파일이다. 데이터 판이 바뀌면 서버가 뒤에서 다시 만든다.
  만드는 동안에는 예전 방식(LIKE)으로 찾는다 — 느릴 뿐 결과는 같다.
"""
from __future__ import annotations

import os
import pathlib
import sqlite3

from hff.schema import SEP

GRAM_REV = "1"   # 끊는 법을 바꾸면 올린다 → 서버가 색인을 다시 만든다
ALIAS = "gx"     # 검색 연결에 붙이는(ATTACH) 이름
# 색인할 칸: 표 → 칸들. 이 칸으로 찾는 검색어만 색인을 쓰고, 나머지 칸은 예전처럼 찾는다.
COLUMNS = {
    "products": ["search_text"],
    "foods": ["s_name", "s_raw", "s_company", "s_type"],
}
# 공백(Z*)·제어 글자(Cc·Cf)만 낱말 나눔으로 보고, 나머지 글자(한글·영문·숫자·문장부호·기호)는 모두 낱말 글자
TOKENIZE = "unicode61 remove_diacritics 0 categories 'L* N* M* P* S* Co Cn Cs'"


def grams(text: str | None) -> str:
    """'|홍삼정|' → '|홍 홍삼 삼정 정|' (띄어쓰기는 빼고, 끝에 SEP가 없으면 붙인다)."""
    t = "".join((text or "").split())
    if not t:
        return ""
    if not t.endswith(SEP):
        t += SEP
    return " ".join(t[i:i + 2] for i in range(len(t) - 1))


def phrase(alt: str) -> str:
    """검색어 하나 → FTS5 검색식. 두 글자 이상은 구절, 한 글자는 앞부분 검색."""
    t = "".join(alt.split())
    if len(t) == 1:
        return '"' + t.replace('"', '""') + '"*'
    return '"' + " ".join(t[i:i + 2] for i in range(len(t) - 1)).replace('"', '""') + '"'


def match(cols: list[str], alts: list[str]) -> str:
    """'{s_name s_raw} : ("홍삼" OR "인삼")' — 이 칸들 중 하나에 검색어(다른 이름 포함) 중 하나가 있으면."""
    body = " OR ".join(phrase(a) for a in alts)
    return "{" + " ".join(cols) + "} : (" + body + ")"


def usable(t_col: str, table: str, alts: list[str]) -> list[str] | None:
    """이 검색어를 색인으로 찾을 수 있으면 찾을 칸들을, 못 찾으면 None."""
    have = COLUMNS.get(table)
    if not have or not alts or any(not "".join(a.split()) for a in alts):
        return None
    if t_col == "*":
        return list(have)
    return [t_col] if t_col in have else None


def attached(con: sqlite3.Connection, table: str) -> bool:
    """이 연결에 이 표의 색인이 붙어 있나."""
    if table not in COLUMNS:
        return False
    try:
        return con.execute(f"SELECT 1 FROM {ALIAS}.sqlite_master WHERE name=?", (table,)).fetchone() is not None
    except sqlite3.Error:
        return False


def built_version(path: pathlib.Path) -> str:
    """색인 파일에 적힌 판 (없거나 깨졌으면 '')."""
    if not path.exists():
        return ""
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            return con.execute("SELECT v FROM meta WHERE k='version'").fetchone()[0]
        finally:
            con.close()
    except (sqlite3.Error, TypeError):
        return ""


def key(data_version: str) -> str:
    return f"{data_version}:{GRAM_REV}"


def build(src: pathlib.Path, out: pathlib.Path, tables: list[str], version: str, batch: int = 20000) -> None:
    """src 데이터 파일의 표들을 색인해 out에 쓴다 (임시 파일에 다 만든 뒤 바꿔 끼운다)."""
    tmp = out.with_suffix(".building")
    if tmp.exists():
        tmp.unlink()
    o = sqlite3.connect(tmp)
    try:
        o.execute("PRAGMA journal_mode=OFF")
        o.execute("PRAGMA synchronous=OFF")
        o.execute("CREATE TABLE meta (k TEXT PRIMARY KEY, v TEXT)")
        s = sqlite3.connect(f"file:{src}?mode=ro", uri=True)
        try:
            for table in tables:
                cols = COLUMNS[table]
                o.execute(f"CREATE VIRTUAL TABLE {table} USING fts5({', '.join(cols)}, content='', "
                          f"columnsize=0, tokenize=\"{TOKENIZE}\")")
                sql = f"INSERT INTO {table}(rowid, {', '.join(cols)}) VALUES ({', '.join('?' * (len(cols) + 1))})"
                rows = []
                for r in s.execute(f"SELECT rowid, {', '.join(cols)} FROM {table}"):
                    rows.append((r[0], *[grams(x) for x in r[1:]]))
                    if len(rows) >= batch:
                        o.executemany(sql, rows)
                        rows = []
                o.executemany(sql, rows)
                o.execute(f"INSERT INTO {table}({table}) VALUES('optimize')")
        finally:
            s.close()
        o.execute("INSERT INTO meta VALUES ('version', ?)", (version,))
        o.commit()
    finally:
        o.close()
    os.replace(tmp, out)  # 이미 붙어 있는 옛 색인은 옛 파일을 계속 본다 (리눅스)


def attach(con: sqlite3.Connection, path: pathlib.Path) -> None:
    con.execute(f"ATTACH DATABASE ? AS {ALIAS}", (f"file:{path}?mode=ro",))


__all__ = ["GRAM_REV", "COLUMNS", "grams", "phrase", "match", "usable", "attached", "build", "attach",
           "built_version", "key"]
