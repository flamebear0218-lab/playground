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
