"""일반식품(품목제조보고 I1250 + 원재료 C002): 표 구조, 만들기, 매일 변경분 반영.

108만 건이라 건강기능식품과 따로 파일(food.sqlite)로 둔다.
- 처음: 식품안전나라에서 받은 전체 CSV(I1250.csv.gz, C002.csv.gz)로 만든다.
- 그 뒤: 매일 식품안전나라 API의 '바뀐 것만 받기'(CHNG_DT, 최근 7일까지)로 고친다.
"""
from __future__ import annotations

import csv
import gzip
import io
import sqlite3
from typing import Iterable

from hff.schema import SEP, search_value

# I1250 항목 → 우리 칸
I1250_COLS = {
    "PRDLST_REPORT_NO": "report_no",     # 품목제조보고 번호
    "PRDLST_NM": "name",                 # 제품명
    "BSSH_NM": "company",                # 업소명
    "PRDLST_DCNM": "food_type",          # 식품유형
    "PRMS_DT": "permit_date",            # 보고일자
    "POG_DAYCNT": "shelf_life",          # 소비기한
    "USAGE": "usage",                    # 용법
    "DISPOS": "dispos",                  # 성상
    "FRMLC_MTRQLT": "packaging",         # 포장재질
    "INDUTY_CD_NM": "industry",          # 업종
}
# C002 항목 → 우리 칸 (같은 보고번호의 원재료)
C002_COLS = {
    "RAWMTRL_NM": "raw",                 # 원재료 (', '로 이어짐)
    "RAWMTRL_ORDNO": "raw_order",        # 원재료 순번
}
COLS = list(I1250_COLS.values()) + list(C002_COLS.values())

# 검색용 사본 칸. '전체' 검색은 따로 합친 칸을 두지 않고 이 칸들을 하나씩 본다 (파일 크기를 줄이려고).
SEARCH = {
    "s_name": ["name"],
    "s_raw": ["raw"],
    "s_company": ["company"],
    "s_type": ["food_type"],
}


def create(con: sqlite3.Connection) -> None:
    cols = ", ".join(f"{c} TEXT" + (" PRIMARY KEY" if c == "report_no" else "") for c in COLS)
    s_cols = ", ".join(f"{c} TEXT" for c in SEARCH)
    con.execute("DROP TABLE IF EXISTS foods")
    con.execute(f"CREATE TABLE foods ({cols}, {s_cols})")
    con.execute("CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT)")


def _search_vals(rec: dict) -> list[str]:
    return [search_value([rec.get(f, "") for f in fields]) for fields in SEARCH.values()]


def upsert_products(con: sqlite3.Connection, rows: Iterable[dict]) -> int:
    """I1250 줄들을 넣거나 고친다 (원재료 칸은 건드리지 않는다)."""
    n = 0
    for r in rows:
        rec = {ours: (r.get(api) or "").strip() for api, ours in I1250_COLS.items()}
        if not rec["report_no"]:
            continue
        old = con.execute("SELECT raw, raw_order FROM foods WHERE report_no=?",
                          (rec["report_no"],)).fetchone()
        if old:
            rec.update(raw=old[0] or "", raw_order=old[1] or "")
        _write(con, rec)
        n += 1
    return n


def upsert_raws(con: sqlite3.Connection, rows: Iterable[dict]) -> int:
    """C002 줄들로 원재료 칸을 넣거나 고친다. 제품 줄이 아직 없으면 C002의 기본 정보로 만든다."""
    n = 0
    for r in rows:
        no = (r.get("PRDLST_REPORT_NO") or "").strip()
        if not no:
            continue
        old = con.execute(f"SELECT {', '.join(COLS)} FROM foods WHERE report_no=?", (no,)).fetchone()
        rec = dict(zip(COLS, old)) if old else {
            "report_no": no, "name": (r.get("PRDLST_NM") or "").strip(),
            "company": (r.get("BSSH_NM") or "").strip(), "food_type": (r.get("PRDLST_DCNM") or "").strip(),
            "permit_date": (r.get("PRMS_DT") or "").strip()}
        rec = {c: rec.get(c) or "" for c in COLS}
        for api, ours in C002_COLS.items():
            rec[ours] = (r.get(api) or "").strip()
        _write(con, rec)
        n += 1
    return n


def _write(con: sqlite3.Connection, rec: dict) -> None:
    rec = {c: rec.get(c) or "" for c in COLS}
    all_cols = COLS + list(SEARCH)
    con.execute(f"INSERT OR REPLACE INTO foods ({', '.join(all_cols)}) VALUES ({', '.join('?' * len(all_cols))})",
                [rec[c] for c in COLS] + _search_vals(rec))


def read_csv_gz(path) -> Iterable[dict]:
    with gzip.open(path, "rb") as f:
        yield from csv.DictReader(io.TextIOWrapper(f, encoding="utf-8-sig", newline=""))


def build_from_csv(con: sqlite3.Connection, i1250_path, c002_path) -> tuple[int, int]:
    create(con)
    a = upsert_products(con, read_csv_gz(i1250_path))
    con.commit()
    b = upsert_raws(con, read_csv_gz(c002_path))
    con.commit()
    return a, b


def get_meta(con: sqlite3.Connection, k: str) -> str | None:
    row = con.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
    return row[0] if row else None


def set_meta(con: sqlite3.Connection, k: str, v: str) -> None:
    con.execute("INSERT OR REPLACE INTO meta (k, v) VALUES (?, ?)", (k, v))


__all__ = ["create", "upsert_products", "upsert_raws", "build_from_csv", "read_csv_gz", "get_meta", "set_meta",
           "COLS", "SEARCH", "SEP"]


# ---------- 파일 보관 (GitHub Release) ----------
import datetime as _dt
import lzma as _lzma
import os as _os
import pathlib as _pathlib
import urllib.request as _urlreq

REPO = _os.environ.get("GITHUB_REPOSITORY", "flamebear0218-lab/playground")
RAW_TAG = "food-raw"      # 사람이 올린 전체 CSV
DB_TAG = "food-db"        # 자동으로 만든 검색 파일
ROOT = _pathlib.Path(__file__).resolve().parent.parent
WORK = _pathlib.Path(_os.environ.get("FROMSON_DATA_DIR") or ROOT / "data")  # 받은 파일을 둘 곳 (서버는 /data)
DB = WORK / "food.sqlite"
DB_XZ = ROOT / "data" / "food.sqlite.xz"
VERSION_FILE = ROOT / "data" / "food.version"          # 저장소에 올라가는 '최신 판' 표시
LOCAL_VERSION = WORK / "food.local_version"    # 이 서버에 풀어 둔 판
KST = _dt.timezone(_dt.timedelta(hours=9))


def release_url(tag: str, name: str) -> str:
    return f"https://github.com/{REPO}/releases/download/{tag}/{name}"


def today_kst() -> _dt.date:
    return _dt.datetime.now(KST).date()


def download_db(version: str, url: str | None = None, db_path: _pathlib.Path = DB,
                progress=None) -> None:
    """Release의 압축 검색 파일을 받아 바로 풀어 둔다 (압축본은 디스크에 남기지 않는다)."""
    url = url or release_url(DB_TAG, "food.sqlite.xz")
    tmp = db_path.with_suffix(".download")
    dec = _lzma.LZMADecompressor()
    with _urlreq.urlopen(url, timeout=120) as resp, open(tmp, "wb") as out:
        total = int(resp.headers.get("Content-Length") or 0)
        got = 0
        while chunk := resp.read(1 << 20):
            got += len(chunk)
            out.write(dec.decompress(chunk))
            if progress and total:
                progress(got / total)
    tmp.replace(db_path)
    LOCAL_VERSION.write_text(version)


def open_food(db_path: _pathlib.Path = DB) -> sqlite3.Connection:
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, check_same_thread=False)
    con.row_factory = sqlite3.Row
    return con
