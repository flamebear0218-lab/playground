"""법령 자료 저장 (SQLite): 문서·단위·파일 글자·실행 기록. 원본(JSON)도 압축해 두어 다시 읽을 수 있게."""
from __future__ import annotations

import json
import pathlib
import sqlite3
import time
import zlib

from hff import lawparse


SCHEMA = """
CREATE TABLE IF NOT EXISTS docs (key TEXT PRIMARY KEY, kind TEXT, serial TEXT, version TEXT, title TEXT, sub TEXT,
  org TEXT, number TEXT, effective TEXT, promulgated TEXT, url TEXT, current INTEGER DEFAULT 1,
  raw BLOB, fetched_at REAL, parser TEXT);
CREATE TABLE IF NOT EXISTS units (key TEXT, seq INTEGER, part TEXT, label TEXT, text TEXT, link TEXT);
CREATE INDEX IF NOT EXISTS units_key ON units(key);
CREATE TABLE IF NOT EXISTS links (src TEXT, article TEXT, dkind TEXT, title TEXT, serial TEXT);
CREATE TABLE IF NOT EXISTS runs (id INTEGER PRIMARY KEY, started REAL, finished REAL, ok INTEGER,
  error TEXT, stats TEXT);
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS files (link TEXT PRIMARY KEY, kind TEXT, status TEXT, size INTEGER, text TEXT,
  note TEXT, ver TEXT, at REAL);
"""


def connect(path: pathlib.Path | str) -> sqlite3.Connection:
    pathlib.Path(path).parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(path), check_same_thread=False, timeout=30)
    con.execute("PRAGMA journal_mode=WAL")
    con.executescript(SCHEMA)
    return con


def save_doc(con, kind: str, d: dict, raw: bytes, parsed: tuple[dict, list[tuple]]) -> None:
    meta, units = parsed
    pick = lambda k: d.get(k) or meta.get(k) or ""  # noqa: E731 (목록 값 우선, 없으면 본문 값)
    con.execute("DELETE FROM units WHERE key=?", (d["key"],))
    con.execute(
        "INSERT OR REPLACE INTO docs (key, kind, serial, version, title, sub, org, number, effective, promulgated,"
        " url, current, raw, fetched_at, parser) VALUES (?,?,?,?,?,?,?,?,?,?,?,1,?,?,?)",
        (d["key"], kind, d["serial"], d["version"], pick("title"), pick("sub"), pick("org"), pick("number"),
         pick("effective"), pick("promulgated"), d.get("url", ""), zlib.compress(raw, 6), time.time(),
         lawparse.PARSER))
    con.executemany("INSERT INTO units (key, seq, part, label, text, link) VALUES (?,?,?,?,?,?)",
                    [(d["key"], i, *u) for i, u in enumerate(units)])


def reparse(con) -> int:
    """읽는 방법(PARSER)이 바뀐 문서를 저장된 원본으로 다시 읽는다 (다시 받지 않음)."""
    rows = con.execute("SELECT key, kind, raw FROM docs WHERE parser IS NOT ? AND raw IS NOT NULL",
                       (lawparse.PARSER,)).fetchall()
    for key, kind, raw in rows:
        _, units = lawparse.PARSERS[kind](json.loads(zlib.decompress(raw)))
        con.execute("DELETE FROM units WHERE key=?", (key,))
        con.executemany("INSERT INTO units (key, seq, part, label, text, link) VALUES (?,?,?,?,?,?)",
                        [(key, i, *u) for i, u in enumerate(units)])
        con.execute("UPDATE docs SET parser=? WHERE key=?", (lawparse.PARSER, key))
    if rows:  # 색인이 다시 만들어지게 표시
        con.execute("INSERT OR REPLACE INTO meta VALUES ('parser_done', ?)", (f"{lawparse.PARSER}:{time.time()}",))
    con.commit()
    return len(rows)


def document(con, key: str, max_unit: int = 30000, max_total: int = 400000) -> dict | None:
    """문서 하나의 전문 (화면 '전문 보기'): 정보 + 조문·부칙·별표·해석 + 첨부·별표 파일에서 뽑은 글자.
    파일 글이 아주 길면(고시 전문 등) 앞부분만 (max_unit). 전체도 max_total까지."""
    row = con.execute("SELECT key, kind, title, sub, org, number, effective, promulgated, url FROM docs WHERE key=?",
                      (key,)).fetchone()
    if row is None:
        return None
    d = dict(zip(("key", "kind", "title", "sub", "org", "number", "effective", "promulgated", "url"), row))
    files = {}
    units, total = [], 0
    for part, label, text, link in con.execute("SELECT part, label, text, link FROM units WHERE key=? ORDER BY seq",
                                               (key,)):
        body, cut = text or "", False
        cands = (link or "").split()
        if cands and (not body or part == "첨부"):
            for c in cands:
                if c not in files:
                    r = con.execute("SELECT text FROM files WHERE link=? AND status='ok'", (c,)).fetchone()
                    files[c] = r[0] if r else ""
                if files[c]:
                    body = files[c]
                    break
        if len(body) > max_unit:
            body, cut = body[:max_unit], True
        if total + len(body) > max_total:
            units.append({"part": part, "label": label, "text": "", "cut": True, "link": cands[-1] if cands else ""})
            continue
        total += len(body)
        units.append({"part": part, "label": label, "text": body, "cut": cut, "link": cands[-1] if cands else ""})
    d["units"] = units
    return d
