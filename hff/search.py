"""검색: 저장된 파일에서 찾는다 (인터넷·AI 사용 안 함, 비용 0원)."""
from __future__ import annotations

import lzma
import pathlib
import sqlite3

from hff.schema import normalize

ROOT = pathlib.Path(__file__).resolve().parent.parent
DB_XZ = ROOT / "data" / "hff.sqlite.xz"
DB = ROOT / "data" / "hff.sqlite"


def open_db(xz_path: pathlib.Path = DB_XZ, db_path: pathlib.Path = DB) -> sqlite3.Connection:
    """압축 파일을 풀어(처음 한 번, 또는 압축본이 더 새로우면) 연결한다."""
    if not db_path.exists() or db_path.stat().st_mtime < xz_path.stat().st_mtime:
        db_path.write_bytes(lzma.decompress(xz_path.read_bytes()))
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, check_same_thread=False)
    con.row_factory = sqlite3.Row
    return con


def split_terms(query: str) -> list[str]:
    """띄어쓰기로 나눈 검색어들. 모두 들어 있는 것만 찾는다 (AND 검색)."""
    return [normalize(t) for t in (query or "").split() if normalize(t)]


def search(con: sqlite3.Connection, table: str, query: str, limit: int = 50,
           shape: str | None = None) -> list[dict]:
    terms = split_terms(query)
    where, params = [], []
    for t in terms:
        where.append("search_text LIKE ? ESCAPE '\\'")
        params.append("%" + t.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%")
    if shape and table == "products":
        where.append("shape = ?")
        params.append(shape)
    sql = f"SELECT * FROM {table}"
    if where:
        sql += " WHERE " + " AND ".join(where)
    if table == "products":
        sql += " ORDER BY permit_date DESC"
    sql += " LIMIT ?"
    params.append(limit)
    return [dict(r) for r in con.execute(sql, params)]


def count(con: sqlite3.Connection, table: str) -> int:
    return con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def shapes(con: sqlite3.Connection) -> list[str]:
    return [r[0] for r in con.execute(
        "SELECT shape FROM products WHERE shape != '' GROUP BY shape ORDER BY COUNT(*) DESC")]
