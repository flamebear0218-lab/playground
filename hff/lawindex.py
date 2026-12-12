"""법령 검색 색인: 모은 법령·고시·해석·안내서(+첨부파일 글자)를 조각으로 나눠 낱말로 빨리 찾게 한다 (AI 없이, 0원).

- 조각: 조문·별표·해석 하나가 한 조각. 긴 글(고시 전문·안내서 파일)은 약 900자씩 나눈다 (앞 조각과 조금 겹치게).
- 색인: SQLite FTS5. 한국어는 낱말 뒤에 조사가 붙어서('원료를') 질문 낱말에서 조사를 떼고 '원료*'처럼 앞부분으로 찾는다.
- 순위: 제목·조문 이름에서 맞으면 더 높게(bm25 가중치) + 법령·고시를 해석·안내서보다 조금 앞에. 한 문서에서 최대 3조각.
- 색인 파일은 따로(law_index.sqlite) 만들고 다 만든 뒤 바꿔 끼운다 → 만드는 동안에도 검색은 옛 색인으로 된다.
"""
from __future__ import annotations

import hashlib
import os
import pathlib
import re
import sqlite3
import time

INDEX_REV = "3"  # 색인 만드는 법을 바꾸면 올린다 → 자료가 그대로여도 다시 만든다
CHUNK = 900
OVERLAP = 120
PER_DOC = 3
# 종류별 순위 가산 (bm25는 작을수록 좋음 → 곱해서 조정)
KIND_WEIGHT = {"law": 1.0, "admrul": 0.95, "mfds_expc": 0.9, "fsk_qa": 0.9, "expc": 0.85, "guide": 0.9}
KIND_NAME = {"law": "법령", "admrul": "고시·훈령", "mfds_expc": "식약처 법령해석", "expc": "법제처 해석례",
             "guide": "식약처 안내서", "fsk_qa": "식품안전나라 유권해석"}

SCHEMA = """
CREATE TABLE chunks (id INTEGER PRIMARY KEY, key TEXT, kind TEXT, title TEXT, sub TEXT, number TEXT, date TEXT,
  url TEXT, label TEXT, text TEXT, link TEXT);
CREATE VIRTUAL TABLE fts USING fts5(title, label, text, content='chunks', content_rowid='id',
  tokenize='unicode61 remove_diacritics 0');
CREATE TABLE meta (k TEXT PRIMARY KEY, v TEXT);
"""


def split(text: str, size: int = CHUNK, overlap: int = OVERLAP) -> list[str]:
    """줄 단위로 모아 size자 안팎으로 나눈다. 한 줄이 너무 길면 그 줄도 자른다."""
    text = (text or "").strip()
    if len(text) <= size:
        return [text] if text else []
    lines = []
    for line in text.split("\n"):
        while len(line) > size:
            lines.append(line[:size])
            line = line[size - overlap:]
        lines.append(line)
    out, cur = [], ""
    for line in lines:
        if cur and len(cur) + len(line) + 1 > size:
            out.append(cur)
            cur = cur[-overlap:] if overlap else ""
            cur = cur[cur.find("\n") + 1:] if "\n" in cur else cur  # 겹치는 부분은 줄 처음부터
        cur = f"{cur}\n{line}" if cur else line
    if cur.strip():
        out.append(cur)
    return out


_YEAR_PATTERNS = (
    re.compile(r"제\s*(20\d\d)\s*-\s*\d+\s*호"),            # 고시 제2018-108호
    re.compile(r"(20\d\d)\s*[.\-년]\s*\d{1,2}\s*[.\-월]"),     # 2018.12.19 / 2018년 12월
    re.compile(r"['‘’]\s*(\d\d)\s*\.\s*\d{1,2}\s*\.\s*\d{1,2}"),  # '18.12.19
)


def file_year(name: str) -> int | None:
    """첨부파일 이름 속 연도 (없으면 None). 여러 개면 가장 최근 것."""
    years = []
    for pat in _YEAR_PATTERNS:
        for y in pat.findall(name or ""):
            y = int(y)
            years.append(y + 2000 if y < 100 else y)
    return max(years) if years else None


def is_old_attachment(name: str, doc_date: str) -> bool:
    """고시의 옛 판 첨부(예: 2026년 고시에 붙은 '고시 제2018-108호' 전문)인가.
    파일 이름의 연도가 문서 발령 연도보다 2년 이상 앞서면 옛 판으로 본다 (옛 기준으로 답하지 않게, 2026-12)."""
    y = file_year(name)
    doc = "".join(ch for ch in (doc_date or "") if ch.isdigit())
    return bool(y and len(doc) >= 4 and y <= int(doc[:4]) - 2)


def _file_texts(law_con) -> dict[str, str]:
    return {lk: t for lk, t in law_con.execute("SELECT link, text FROM files WHERE status='ok'")}


def source_version(law_db: pathlib.Path) -> str:
    """법령 자료가 바뀌었는지 볼 지문 (문서·파일 수와 마지막 시각)."""
    con = sqlite3.connect(f"file:{law_db}?mode=ro", uri=True)
    try:
        a = con.execute("SELECT COUNT(*), MAX(fetched_at), SUM(current) FROM docs").fetchone()
        b = con.execute("SELECT COUNT(*), MAX(at) FROM files WHERE status='ok'").fetchone()
        c = con.execute("SELECT v FROM meta WHERE k='parser_done'").fetchone()
    except sqlite3.Error:
        return ""
    finally:
        con.close()
    return hashlib.sha1(repr((a, b, c, INDEX_REV)).encode()).hexdigest()[:16]


def build(law_db: pathlib.Path, index_path: pathlib.Path) -> dict:
    """색인을 새로 만든다 (임시 파일에 만들고 다 되면 바꿔 끼움)."""
    t0 = time.time()
    ver = source_version(law_db)
    tmp = index_path.with_suffix(".tmp")
    if tmp.exists():
        tmp.unlink()
    law = sqlite3.connect(f"file:{law_db}?mode=ro", uri=True)
    files = _file_texts(law)
    out = sqlite3.connect(tmp)
    out.executescript(SCHEMA)
    rows = []
    n_chunks = n_old = 0
    docs = law.execute("SELECT key, kind, title, sub, number, effective, promulgated, url FROM docs WHERE current=1")
    for key, kind, title, sub, number, eff, prom, url in docs.fetchall():
        for part, label, text, link in law.execute(
                "SELECT part, label, text, link FROM units WHERE key=? ORDER BY seq", (key,)):
            if part == "첨부" and kind == "admrul" and is_old_attachment(label, prom):
                n_old += 1
                continue
            body = text or ""
            first_link = ""
            if link:
                cands = link.split()
                first_link = cands[-1]
                got = next((files[c] for c in cands if c in files), "")
                if not body and got:  # 글 없는 별표·첨부: 파일에서 뽑은 글
                    body = got
                elif part == "첨부" and got:
                    body = got
            if not body:
                continue
            pieces = split(body)
            for i, piece in enumerate(pieces, 1):
                lab = label if len(pieces) == 1 else f"{label} ({i}/{len(pieces)})"
                rows.append((key, kind, title, sub, number, eff or prom, url, lab, piece, first_link))
                n_chunks += 1
            if len(rows) >= 5000:
                out.executemany("INSERT INTO chunks (key, kind, title, sub, number, date, url, label, text, link)"
                                " VALUES (?,?,?,?,?,?,?,?,?,?)", rows)
                rows = []
    if rows:
        out.executemany("INSERT INTO chunks (key, kind, title, sub, number, date, url, label, text, link)"
                        " VALUES (?,?,?,?,?,?,?,?,?,?)", rows)
    out.execute("INSERT INTO fts(fts) VALUES ('rebuild')")
    out.execute("INSERT INTO meta VALUES ('version', ?)", (ver,))
    out.execute("INSERT INTO meta VALUES ('built_at', ?)", (time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(time.time() + 9 * 3600)),))
    out.commit()
    out.execute("VACUUM")
    out.close()
    law.close()
    os.replace(tmp, index_path)
    return {"version": ver, "chunks": n_chunks, "old_attachments_skipped": n_old, "seconds": round(time.time() - t0, 1)}


# ---------- 찾기 ----------

_PARTICLES = re.compile(
    r"(으로서|으로써|으로는|에서는|에게는|이라도|이라면|이라는|라는|하려면|하려고|하는데|하는지|인지요|인가요|입니까|"
    r"으로|에서|에게|까지|부터|처럼|보다|하고|이랑|이나|이면|하면|해야|하는|해서|인지|인가|에는|에도|으며|"
    r"은|는|이|가|을|를|에|의|도|와|과|로|만|요|나|면|고|며)$")
_STOP = {
    "무엇", "뭐", "뭔가요", "무엇인가요", "어떤", "어떻게", "얼마", "몇", "언제", "왜", "알려", "알려줘", "주세요", "있나요",
    "있어", "있나", "되나요", "되나", "돼", "가능", "가능한가요", "경우", "때", "것", "거", "수", "좀", "그", "이", "저",
    "해야", "하나요", "하나", "합니까", "됩니까", "인가요", "인지", "관련", "대해", "대한", "등", "및", "또는", "어디",
    "해당", "필요", "필요한가요", "하는", "한", "할", "된", "되는", "모든", "다른", "같은", "누가", "어느", "궁금",
    "궁금합니다", "싶어요", "싶습니다", "하고", "요", "꼭", "나와", "나와있나요", "있다", "있는", "받으", "받아야",
    "필요한", "해도", "되요", "돼요", "할까요", "건가요", "뭘", "무슨", "뭐야", "뭔지", "뭐예요", "무엇인지", "어떻게", "되는지",
}


def is_food(title: str) -> bool:
    from hff.guide import is_food as _f
    return _f(title)


def query_terms(question: str, limit: int = 8) -> list[str]:
    """질문 → 찾을 낱말 (조사·물음말을 떼고, 겹치는 것은 하나만)."""
    terms: list[str] = []
    for tok in re.split(r"[\s,?.!？·「」『』()\[\]<>\"'“”‘’/~]+", question or ""):
        tok = tok.strip()
        for n in range(2):  # '원료를' → '원료', '표시하려면' → '표시' ('정의가' → '정의'에서 멈춤: '정'까지 떼지 않게)
            m = _PARTICLES.search(tok)
            if not m or len(tok) - len(m.group(1)) < 2 or (n == 1 and len(m.group(1)) < 2):
                break
            tok = tok[: m.start()]
        if len(tok) < 2 or tok in _STOP:
            continue
        if any(tok == t for t in terms):
            continue
        terms.append(tok)
        if len(terms) >= limit:
            break
    return terms


def fts_query(terms: list[str]) -> str:
    return " OR ".join('"' + t.replace('"', "") + '"*' for t in terms)


SYNONYMS_PATH = pathlib.Path(__file__).resolve().parent.parent / "data" / "law_synonyms.json"
_SYN: list[list[str]] | None = None


def _norm(t: str) -> str:
    return re.sub(r"[\s·ㆍ∙・]", "", t or "").lower()


def synonyms() -> list[list[str]]:
    global _SYN
    if _SYN is None:
        import json
        try:
            _SYN = json.loads(SYNONYMS_PATH.read_text("utf-8"))["groups"]
        except (OSError, ValueError, KeyError):
            _SYN = []
    return _SYN


def expand(question: str, terms: list[str]) -> list[list[str]]:
    """낱말마다 [그 낱말, 같은 뜻 다른 말…]. 질문 속에 사전의 여러 낱말 말(예: '1일 섭취량')이 있으면 그 묶음도 더한다."""
    groups = synonyms()
    nq = _norm(question)
    out = []
    used = set()
    for t in terms:
        vs = [t]
        for gi, grp in enumerate(groups):
            if _norm(t) in {_norm(m) for m in grp}:
                vs += [m for m in grp if _norm(m) != _norm(t)]
                used.add(gi)
        out.append(vs)
    for gi, grp in enumerate(groups):
        if gi not in used and any(len(_norm(m)) >= 2 and _norm(m) in nq for m in grp):
            out.append(list(grp))
    return out


def search(con: sqlite3.Connection, question: str, limit: int = 12) -> tuple[list[str], list[dict]]:
    """(찾은 낱말, 조각들). 낱말이 많이 맞을수록·제목에서 맞을수록 위로.
    같은 뜻 다른 말(data/law_synonyms.json)로도 찾되, 질문의 말 그대로 맞은 결과를 조금 더 위로."""
    terms = query_terms(question)
    if not terms:
        return terms, []
    groups = expand(question, terms)
    every = list(dict.fromkeys(v for vs in groups for v in vs))
    rows = con.execute(
        "SELECT c.id, c.key, c.kind, c.title, c.sub, c.number, c.date, c.url, c.label, c.text, c.link,"
        " bm25(fts, 6.0, 3.0, 1.0) AS score FROM fts JOIN chunks c ON c.id = fts.rowid"
        " WHERE fts MATCH ? ORDER BY score LIMIT 400", (fts_query(every),)).fetchall()
    scored = []
    for r in rows:
        d = dict(zip(("id", "key", "kind", "title", "sub", "number", "date", "url", "label", "text", "link", "score"), r))
        hay = f"{d['title']} {d['label']} {d['text']}"
        hits = sum(1 for vs in groups if any(v in hay for v in vs))  # 맞은 낱말 수 (같은 뜻 말 포함)
        exact = sum(1 for t in terms if t in hay)  # 질문의 말 그대로 맞은 수
        d["hits"] = hits
        w = KIND_WEIGHT.get(d["kind"], 0.9)
        if d["kind"] == "admrul" and not is_food(d["title"]):  # 식약처 고시 중 의약품·화장품 것은 뒤로
            w *= 0.5
        d["rank"] = d["score"] * w * (1 + hits) ** 1.5 * (1 + 0.1 * exact)
        scored.append(d)
    scored.sort(key=lambda d: d["rank"])  # bm25는 음수: 작을수록 좋음
    out, per, seen = [], {}, set()
    for d in scored:
        same = (d["title"], d["label"].split(" (")[0], d["text"][:300])  # 같은 고시가 두 길로 들어온 것: 하나만
        if per.get(d["key"], 0) >= PER_DOC or same in seen:
            continue
        seen.add(same)
        per[d["key"]] = per.get(d["key"], 0) + 1
        out.append(d)
        if len(out) >= limit:
            break
    return terms, out


_ANNEX_REF = re.compile(r"(?<![법령영칙]\s)(?<![법령영칙])별표\s*(\d+)(?:\s*의\s*(\d+))?")


def follow_annexes(con: sqlite3.Connection, hits: list[dict], max_add: int = 3) -> list[dict]:
    """맞은 조문이 같은 문서의 '별표 ○'를 가리키면 그 별표(첫 조각)도 함께 가져온다.
    예: 시행규칙 제6조 '별표 4의 식품등' → 같은 시행규칙의 [별표 4]. ('법 별표'·'영 별표'처럼 다른 법의 별표는 따라가지 않음)"""
    have = {(h["key"], h["label"].split(" (")[0]) for h in hits}
    added: list[dict] = []
    cols = ("id", "key", "kind", "title", "sub", "number", "date", "url", "label", "text", "link")
    for h in hits:
        if h["kind"] not in ("law", "admrul") or h["label"].startswith("[별표"):
            continue
        for no, br in _ANNEX_REF.findall(h["text"]):
            head = f"[별표 {int(no)}" + (f"의{int(br)}" if br else "") + "]"
            if any(k == h["key"] and lab.startswith(head) for k, lab in have):
                continue
            row = con.execute(
                "SELECT " + ", ".join(cols) + " FROM chunks WHERE key=? AND (label LIKE ? OR label LIKE ?)"
                " ORDER BY id LIMIT 1", (h["key"], head + " %", head)).fetchone()
            if row:
                d = dict(zip(cols, row))
                d["followed"] = True
                added.append(d)
                have.add((d["key"], d["label"].split(" (")[0]))
            if len(added) >= max_add:
                return hits + added
    return hits + added


class LawIndex:
    """서버에서 쓰는 색인: 읽기 전용 연결 + 법령 자료가 바뀌면 뒤에서 다시 만든다."""

    def __init__(self, law_db: pathlib.Path, path: pathlib.Path):
        self.law_db, self.path = pathlib.Path(law_db), pathlib.Path(path)
        self.info: dict = {}
        self.building = False

    def version(self) -> str:
        if not self.path.exists():
            return ""
        con = sqlite3.connect(f"file:{self.path}?mode=ro", uri=True)
        try:
            row = con.execute("SELECT v FROM meta WHERE k='version'").fetchone()
            return row[0] if row else ""
        finally:
            con.close()

    def refresh(self) -> bool:
        """법령 자료가 바뀌었으면 다시 만든다. 만들었으면 True."""
        if self.building or not self.law_db.exists():
            return False
        if source_version(self.law_db) == self.version():
            return False
        self.building = True
        try:
            self.info = build(self.law_db, self.path)
        finally:
            self.building = False
        return True

    def con(self) -> sqlite3.Connection | None:
        if not self.path.exists():
            return None
        return sqlite3.connect(f"file:{self.path}?mode=ro", uri=True, check_same_thread=False)

    def search(self, question: str, limit: int = 12, follow: bool = False):
        """follow=True: 맞은 조문이 가리키는 같은 문서의 별표도 덧붙인다 (AI 답할 때)."""
        con = self.con()
        if con is None:
            return query_terms(question), []
        try:
            terms, hits = search(con, question, limit)
            return terms, (follow_annexes(con, hits) if follow else hits)
        finally:
            con.close()


LIB_FIELDS = ("title", "text", "all")  # 제목 / 내용 / 제목+내용


def library(law_con: sqlite3.Connection, index_con: sqlite3.Connection | None, kind: str = "", field: str = "title",
            q: str = "", page: int = 1, size: int = 20) -> dict:
    """자료실: 모은 문서(현행) 목록. 종류로 거르고, 제목·내용으로 찾고, 최근 날짜부터 쪽마다 size개.
    - 제목: 띄어쓰기를 뺀 글자로 찾는다 ('품목제조 보고' = '품목제조보고').
    - 내용: 검색 색인에서 낱말 앞부분으로 찾는다 (낱말마다 모두 맞아야 함)."""
    page, size = max(1, page), min(max(1, size), 100)
    where, params = ["current=1"], []
    counts = dict(law_con.execute("SELECT kind, COUNT(*) FROM docs WHERE current=1 GROUP BY kind").fetchall())
    if kind:
        where.append("kind=?")
        params.append(kind)
    words = [w for w in (q or "").split() if w.replace('"', "")][:8]
    if words:
        conds = []
        if field in ("title", "all"):
            conds.append("REPLACE(LOWER(title || ' ' || COALESCE(sub,'')), ' ', '') LIKE ?")
            params.append("%" + "".join(words).lower().replace("%", "").replace("_", "") + "%")
        if field in ("text", "all") and index_con is not None:
            expr = "{label text} : (" + " AND ".join('"' + w.replace('"', "") + '"*' for w in words) + ")"
            keys = [r[0] for r in index_con.execute(
                "SELECT DISTINCT c.key FROM fts JOIN chunks c ON c.id = fts.rowid WHERE fts MATCH ?", (expr,))]
            law_con.execute("CREATE TEMP TABLE IF NOT EXISTS lib_keys (key TEXT PRIMARY KEY)")
            law_con.execute("DELETE FROM lib_keys")
            law_con.executemany("INSERT OR IGNORE INTO lib_keys VALUES (?)", ((k,) for k in keys))
            conds.append("key IN (SELECT key FROM lib_keys)")
        where.append("(" + (" OR ".join(conds) or "0") + ")")
    w = " WHERE " + " AND ".join(where)
    total = law_con.execute(f"SELECT COUNT(*) FROM docs{w}", params).fetchone()[0]
    rows = law_con.execute(
        f"SELECT key, kind, title, sub, org, number, COALESCE(NULLIF(effective,''), promulgated, '') AS d FROM docs{w}"
        " ORDER BY d DESC, title LIMIT ? OFFSET ?", params + [size, (page - 1) * size]).fetchall()
    items = []
    for key, k, title, sub, org, number, d in rows:
        digits = "".join(ch for ch in (d or "") if ch.isdigit())
        items.append({"key": key, "kind": k, "kind_name": KIND_NAME.get(k, k), "title": title or "", "sub": sub or "",
                      "org": org or "", "number": number or "",
                      "date": f"{digits[:4]}.{digits[4:6]}.{digits[6:8]}" if len(digits) >= 8 else ""})
    return {"total": total, "page": page, "size": size, "pages": max(1, -(-total // size)), "items": items,
            "kinds": [{"kind": k, "name": KIND_NAME.get(k, k), "n": counts[k]} for k in KIND_NAME if k in counts],
            "all": sum(counts.values())}


def evaluate(index: "LawIndex", eval_path: pathlib.Path, k: int = 5) -> dict:
    """정답지로 검색 점검 (AI 없이 0원): 위쪽 k개 결과의 제목·조문 이름에 기대한 말이 있으면 맞음."""
    import json
    qs = json.loads(pathlib.Path(eval_path).read_text("utf-8"))["questions"]
    rows, ok = [], 0
    for item in qs:
        terms, hits = index.search(item["q"], limit=k)
        names = [f"{h['title']} {h['label']}" for h in hits]
        good = any(any(e in n for e in item["expect"]) for n in names)
        ok += good
        rows.append({"q": item["q"], "ok": good, "terms": terms,
                     "top": [f"[{KIND_NAME.get(h['kind'], h['kind'])}] {h['title']} {h['label']}"[:120] for h in hits[:3]]})
    return {"k": k, "score": f"{ok}/{len(qs)}", "rows": rows}
