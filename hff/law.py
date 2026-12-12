"""법령 자료 수집기: 법제처 국가법령정보 Open API(DRF)에서 식품 관련 공식 자료를 받아 파일(SQLite)에 저장한다.

모으는 것 (모두 공식 자료, 현행만):
- 법령: 식약처 소관 법률·시행령·시행규칙 중 이름에 식품·축산물·건강기능이 들어간 것 (조문·부칙·별표)
- 행정규칙: 식약처 고시·훈령·예규 등 전부 + 위 법령이 위임한 행정규칙 (다른 부처 것도)
- 식약처 법령해석, 법제처 법령해석례(식품·축산물)

- 서버에서 하루 한 번 뒤에서 돈다 (LAW_OC가 설정돼 있을 때만). 바뀐 문서만 본문을 다시 받는다.
- 받은 원본(JSON)도 압축해 두어서, 읽는 방법(파서)을 고치면 다시 받지 않고 다시 읽기만 한다.
- 응답 모양을 미리 알 수 없어서 필드 '이름'으로 찾는다 (어디에 있든). 상태 확인(status)에 응답 모양을 보여 준다.
- OC(법제처 API 인증값)는 어떤 기록·화면에도 남기지 않는다 (scrub).
"""
from __future__ import annotations

import collections
import json
import pathlib
import re
import sqlite3
import threading
import time
import zlib

BASE = "https://www.law.go.kr/DRF"
WEB = "https://www.law.go.kr"
MFDS = "식품의약품안전처"
MFDS_CODE = "1471000"
LAW_KEYWORDS = ("식품", "축산물", "건강기능")   # 법령 이름에 이 말이 들어간 식약처 소관 법령
EXPC_QUERIES = ("식품", "축산물")               # 법제처 해석례: 안건명 검색
PARSER = "6"          # 읽는 방법을 바꾸면 올린다 → 저장된 원본으로 다시 읽는다 (다시 받지 않음)
REV = "8"             # 모으는 방법(대상·요청)을 바꾸면 올린다 → 서버가 새 코드로 켜지자마자 다시 모은다
AI_EVAL_REV = "1"     # 법령 AI 답 점검(정답지 20문항, 약 30원): 판마다 한 번만 (장부 hff/paid.py). 다시 돌리려면 올린다
AI_EVAL_BUDGET = 100  # 원. 넘으면 그 자리에서 멈춘다
MAX_FILE = 150_000_000  # 파일 하나 150MB까지 (고시 전문 압축은 50MB가 넘기도 한다)
MAX_PAGES = 100       # 목록 한 종류에 최대 100쪽 × 100건
KINDS = {"law": "법령", "admrul": "행정규칙", "mfds_expc": "식약처 법령해석", "expc": "법제처 법령해석례",
         "guide": "식약처 안내서·지침", "fsk_qa": "식품안전나라 유권해석"}


AUTH_WORDS = ("검증에 실패", "미신청", "등록되지 않은")
NOTICE_KEYS = ("result", "msg", "message", "resultmsg", "errmsg", "error")


class LawError(Exception):
    pass


class AuthError(LawError):
    """인증값(OC)이 틀렸거나 서버 IP가 등록되지 않음: 더 해 봐야 소용없어서 멈춘다."""


# ---------- 응답 읽기 도우미 (모양을 몰라도 이름으로 찾는다) ----------

def listify(x) -> list:
    if x is None or x == "":
        return []
    return x if isinstance(x, list) else [x]


def walk(obj):
    """안에 든 dict를 모두 (앞에서부터) 돌려준다."""
    if isinstance(obj, dict):
        yield obj
        for v in obj.values():
            yield from walk(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from walk(v)


def owner(obj, key: str) -> dict | None:
    """key를 가진 첫 dict."""
    return next((d for d in walk(obj) if key in d), None)


def find(obj, key: str):
    d = owner(obj, key)
    return None if d is None else d[key]


def g(row: dict | None, *names: str) -> str:
    """여러 이름 중 처음 값이 있는 것 (글자로). 이름의 띄어쓰기는 무시한다 ('법령 ID' = '법령ID')."""
    if not row:
        return ""
    flat = {k.replace(" ", ""): v for k, v in row.items()}
    for n in names:
        v = flat.get(n.replace(" ", ""))
        if v not in (None, "", []):
            return clean(" ".join(texts(v)))
    return ""


def texts(x) -> list[str]:
    """글자 조각을 순서대로 (리스트 안의 리스트까지)."""
    if x is None:
        return []
    if isinstance(x, str):
        return [x]
    if isinstance(x, (int, float)):
        return [str(x)]
    if isinstance(x, list):
        return [t for v in x for t in texts(v)]
    if isinstance(x, dict):
        return [t for k, v in x.items() if k.endswith("내용") or k == "content" for t in texts(v)]
    return []


_TAG = re.compile(r"<[^>]+>")


def clean(s: str) -> str:
    s = _TAG.sub("", s or "").replace("\xa0", " ")
    lines = [" ".join(line.split()) for line in s.splitlines()]
    return "\n".join(line for line in lines if line).strip()


def collect(node) -> list[str]:
    """조문 하나의 글: ○○내용 + 항 → 호 → 목 (적힌 순서대로)."""
    if isinstance(node, (str, int, float)):
        return [str(node)]
    if isinstance(node, list):
        return [t for v in node for t in collect(v)]
    out: list[str] = []
    if isinstance(node, dict):  # 응답 속 순서와 상관없이: 자기 내용 먼저, 그다음 항 → 호 → 목
        out += [t for k, v in node.items() if k.endswith("내용") for t in collect(v)]
        for k in ("항", "호", "목"):
            out += collect(node.get(k))
    return out


def join(parts) -> str:
    return clean("\n".join(p for p in parts if p))


def norm(name: str) -> str:
    """이름 비교용: 띄어쓰기·가운뎃점 무시."""
    return re.sub(r"[\s·ㆍ∙・]", "", name or "")


# ---------- 문서별 읽기 (본문 응답 → 정보 + 단위 목록) ----------
# 단위 = (갈래, 이름표, 글, 파일링크)  예: ("조문", "제3조(정의)", "제3조(정의) 이 법에서…", "")

def _article_label(u: dict) -> str:
    no, br, title = g(u, "조문번호"), g(u, "조문가지번호"), g(u, "조문제목")
    label = f"제{no}조" + (f"의{br}" if br and br != "0" else "") if no else ""
    return f"{label}({title})" if title else label


def _annex(u: dict) -> tuple:
    no, br, kind, title = g(u, "별표번호"), g(u, "별표가지번호"), g(u, "별표구분") or "별표", g(u, "별표제목")
    if no.isdigit() and int(no) == 0:  # 번호 없는 별표 ("0000")
        no = ""
    if len(no) == 6 and no.isdigit():  # 조문번호처럼 번호 4자리 + 가지번호 2자리로 올 때
        no, br = no[:4], br or no[4:]
    try:
        no = str(int(no))
        br = str(int(br)) if br else ""
    except ValueError:
        pass
    head = f"[{kind} {no}" + (f"의{br}" if br and br != "0" else "") + "]" if no else f"[{kind}]"
    # 한글 파일이 줄바꿈이 깔끔해서 먼저, 안 되면 PDF (주소 여러 개는 띄어쓰기로 나눠 적는다 — 주소엔 빈칸이 없다)
    links = [WEB + x if x.startswith("/") else x for x in (g(u, "별표서식파일링크"), g(u, "별표서식PDF파일링크")) if x]
    return ("별표", clean(f"{head} {title}"), join(texts(u.get("별표내용"))), " ".join(dict.fromkeys(links)))


def _addenda(j) -> list[tuple]:
    out = []
    for u in listify(find(j, "부칙단위")):
        if isinstance(u, dict):
            day, no = g(u, "부칙공포일자"), g(u, "부칙공포번호")
            label = "부칙" + (f" <{day}" + (f", 제{no}호" if no else "") + ">" if day else "")
            out.append(("부칙", label, join(texts(u.get("부칙내용"))), ""))
    if not out:  # 행정규칙: 부칙 { 부칙내용: [...] } 꼴
        t = join(texts(find(j, "부칙")))
        if t:
            out.append(("부칙", "부칙", t, ""))
    return out


def parse_law(j) -> tuple[dict, list[tuple]]:
    info = owner(j, "법령명_한글") or owner(j, "법령명한글") or {}
    units = []
    chapter = ""
    for u in listify(find(j, "조문단위")):
        if not isinstance(u, dict):
            continue
        if g(u, "조문여부") == "전문":  # 장·절 제목
            chapter = join(collect(u.get("조문내용")))
            continue
        text = join(collect(u))
        if text:
            units.append(("조문", _article_label(u) or chapter, text, ""))
    units += _addenda(j)
    units += [_annex(u) for u in listify(find(j, "별표단위")) if isinstance(u, dict)]
    meta = {"title": g(info, "법령명_한글", "법령명한글"), "sub": g(info, "법종구분", "법령구분명"),
            "org": g(info, "소관부처", "소관부처명"), "effective": g(info, "시행일자"), "promulgated": g(info, "공포일자")}
    return meta, units


_ITEM = re.compile(r"(?<=[.)])\s*(?=(?:\d{1,2}|[가나다라마바사아자차카타파하])\.\s)")


def split_items(text: str) -> str:
    """행정규칙 조문은 '…같다.1. 수산물…2. …'처럼 호가 붙어 온다 → 호마다 줄을 바꾼다."""
    return _ITEM.sub("\n", text)


_ART = re.compile(r"^\s*(제\s*\d+\s*조(?:\s*의\s*\d+)?(?:\s*\([^)\n]*\))?)")


def parse_admrul(j) -> tuple[dict, list[tuple]]:
    info = owner(j, "행정규칙명") or {}
    units = []
    for s in listify(find(j, "조문내용")):
        text = split_items(join(texts(s)))
        if text:
            m = _ART.match(text)
            units.append(("조문", m.group(1).replace(" ", "") if m else "본문", text, ""))
    units += _addenda(j)
    units += [_annex(u) for u in listify(find(j, "별표단위")) if isinstance(u, dict)]
    for u in listify(find(j, "첨부파일")):
        if isinstance(u, dict):  # {첨부파일명: [ㄱ, ㄴ], 첨부파일링크: [ㄱ, ㄴ]} 처럼 나란히 온다
            for name, link in zip(listify(u.get("첨부파일명")), listify(u.get("첨부파일링크"))):
                name, link = clean(" ".join(texts(name))), clean(" ".join(texts(link)))
                if name:
                    units.append(("첨부", name, "", WEB + link if link.startswith("/") else link))
    meta = {"title": g(info, "행정규칙명"), "sub": g(info, "행정규칙종류"), "org": g(info, "소관부처명"),
            "effective": g(info, "시행일자"), "promulgated": g(info, "발령일자"), "number": g(info, "발령번호")}
    return meta, units


def parse_interp(j) -> tuple[dict, list[tuple]]:
    info = owner(j, "안건명") or {}
    units = [("해석", k, g(info, k), "") for k in ("질의요지", "회답", "이유", "관련법령") if g(info, k)]
    meta = {"title": g(info, "안건명"), "number": g(info, "안건번호"),
            "org": g(info, "해석기관명", "회신기관명"), "promulgated": g(info, "해석일자", "회신일자")}
    return meta, units


def parse_stored(j) -> tuple[dict, list[tuple]]:
    """누리집에서 모은 것(안내서·유권해석): 저장할 때 단위까지 만들어 두었다."""
    return {}, [tuple(u) for u in j.get("units", [])]


PARSERS = {"law": parse_law, "admrul": parse_admrul, "mfds_expc": parse_interp, "expc": parse_interp,
           "guide": parse_stored, "fsk_qa": parse_stored}


def describe(kind: str, row: dict) -> dict:
    """목록 한 줄 → 문서 열쇠·판·본문 요청값·원문 주소."""
    if kind == "law":
        mst, ef, lid = g(row, "법령일련번호"), g(row, "시행일자"), g(row, "법령ID")
        return {"key": f"law:{lid or mst}", "serial": mst, "version": f"{mst}:{ef}",
                "title": g(row, "법령명한글", "법령명_한글"), "sub": g(row, "법령구분명"), "org": g(row, "소관부처명"),
                "effective": ef, "promulgated": g(row, "공포일자"), "number": g(row, "공포번호"),
                "params": {"target": "eflaw", "MST": mst, "efYd": ef},
                "url": f"{WEB}/LSW/lsInfoP.do?lsiSeq={mst}&efYd={ef}"}
    if kind == "admrul":
        s = g(row, "행정규칙일련번호")
        return {"key": f"admrul:{g(row, '행정규칙ID') or s}", "serial": s, "version": s,
                "title": g(row, "행정규칙명"), "sub": g(row, "행정규칙종류"), "org": g(row, "소관부처명"),
                "effective": g(row, "시행일자"), "promulgated": g(row, "발령일자"), "number": g(row, "발령번호"),
                "params": {"target": "admrul", "ID": s}, "url": f"{WEB}/LSW/admRulInfoP.do?admRulSeq={s}"}
    s = g(row, "법령해석일련번호", "법령해석례일련번호")
    target = "mfdsCgmExpc" if kind == "mfds_expc" else "expc"
    return {"key": f"{kind}:{s}", "serial": s, "version": s, "title": g(row, "안건명"),
            "sub": KINDS[kind], "org": g(row, "해석기관명", "회신기관명"), "effective": "",
            "promulgated": g(row, "해석일자", "회신일자"), "number": g(row, "안건번호"),
            "params": {"target": target, "ID": s},
            "url": f"{WEB}/LSW/expcInfoP.do?expcSeq={s}" if kind == "expc" else ""}


def list_rows(j) -> tuple[int, list[dict]]:
    """목록 응답 → (전체 건수, 줄들). totalCnt가 든 상자 안에서 dict 목록을 찾는다."""
    box = owner(j, "totalCnt")
    if box is None:
        return 0, []
    try:
        total = int(str(box.get("totalCnt") or 0).replace(",", ""))
    except ValueError:
        total = 0
    for v in box.values():
        items = listify(v)
        if items and all(isinstance(x, dict) for x in items):
            return total, items
    return total, []


def shape(obj, depth: int = 0):
    """응답 모양 (열쇠 이름만, 값 없음): 화면에서 확인하려고."""
    if depth > 5:
        return "…"
    if isinstance(obj, dict):
        return {k: shape(v, depth + 1) for k, v in list(obj.items())[:40]}
    if isinstance(obj, list):
        return [shape(obj[0], depth + 1), f"×{len(obj)}"] if obj else []
    return type(obj).__name__


# ---------- 법제처 API 부르기 ----------

class Api:
    def __init__(self, oc: str, http=None, pause: float = 0.25):
        self.oc, self.pause = oc, pause
        self.file_pause = 1.0 if pause else 0
        self._robots: dict = {}
        self._http = http
        self.calls = 0
        self.samples: dict[str, object] = {}   # 종류별 첫 응답 (모양 확인용)

    def http(self):
        if self._http is None:
            import httpx
            self._http = httpx.Client(timeout=60.0, follow_redirects=True,
                                      headers={"User-Agent": "FromSON law collector"})
        return self._http

    def scrub(self, s: str) -> str:
        return s.replace(self.oc, "***") if self.oc else s

    def get(self, service: str, **params) -> dict:
        params = {"OC": self.oc, "type": "JSON", **{k: v for k, v in params.items() if v not in (None, "")}}
        last = None
        for attempt in range(4):
            if self.calls:
                time.sleep(self.pause)
            self.calls += 1
            try:
                r = self.http().get(f"{BASE}/{service}.do", params=params)
            except Exception as e:  # noqa: BLE001 (연결 문제: 잠시 뒤 다시)
                last = LawError(f"연결 실패: {type(e).__name__}")
                time.sleep(3 * 2 ** attempt)
                continue
            if r.status_code >= 500:
                last = LawError(f"법제처 서버 오류 {r.status_code}")
                time.sleep(3 * 2 ** attempt)
                continue
            text = r.text
            try:
                j = json.loads(text)
            except ValueError:
                j = None
            # 거절 안내는 JSON이 아닌 글이거나, result·msg 같은 안내 칸에 온다. 본문(법령·해석)에 '등록되지 않은'
            # 같은 말이 있어도 거절로 착각하지 않게 안내 칸만 본다 (2026-12 실수 두 번: 고시 본문, 해석 본문)
            notice = text if j is None else " ".join(
                str(v) for d in walk(j) for k, v in d.items() if k.lower() in NOTICE_KEYS and isinstance(v, str))
            if any(w in notice for w in AUTH_WORDS):
                raise AuthError(self.scrub(clean(notice))[:300])
            if j is None:
                raise LawError(f"JSON이 아닌 응답 ({r.status_code}): {self.scrub(clean(text))[:300]}")
            self.samples.setdefault(f"{service}:{params.get('target')}", j)
            return j
        raise last or LawError("알 수 없는 오류")

    def download(self, url: str) -> bytes:
        """첨부·별표 파일 받기 (OC 필요 없음). 법제처는 빨리 연달아 받으면 끊어서 1초씩 쉰다."""
        last = None
        for attempt in range(3):
            time.sleep(self.file_pause)
            self.calls += 1
            try:
                r = self.http().get(url)
            except Exception as e:  # noqa: BLE001
                last = LawError(f"연결 실패: {type(e).__name__}")
                time.sleep(5 * 2 ** attempt)
                continue
            if r.status_code >= 500:
                last = LawError(f"법제처 서버 오류 {r.status_code}")
                time.sleep(5 * 2 ** attempt)
                continue
            if len(r.content) > MAX_FILE:
                raise LawError(f"파일이 너무 큼 ({len(r.content) // 1_000_000}MB)")
            return r.content
        raise last or LawError("알 수 없는 오류")

    def web(self, url: str, data: dict | None = None) -> str:
        """누리집 화면 열기 (식약처·식품안전나라). robots.txt 가 막은 곳은 열지 않고, 1초씩 쉰다."""
        import urllib.parse
        import urllib.robotparser
        host = urllib.parse.urlsplit(url).netloc
        if host not in self._robots:
            rp = urllib.robotparser.RobotFileParser()
            try:
                r = self.http().get(f"https://{host}/robots.txt")
                rp.parse(r.text.splitlines() if r.status_code == 200 else [])
            except Exception:  # noqa: BLE001
                rp.parse([])
            self._robots[host] = rp
        if not self._robots[host].can_fetch("FromSON", url):
            raise LawError(f"robots.txt 가 막은 주소: {url}")
        last = None
        for attempt in range(3):
            time.sleep(self.file_pause)
            self.calls += 1
            try:
                r = self.http().post(url, data=data) if data is not None else self.http().get(url)
            except Exception as e:  # noqa: BLE001
                last = LawError(f"연결 실패: {type(e).__name__}")
                time.sleep(5 * 2 ** attempt)
                continue
            if r.status_code >= 500:
                last = LawError(f"누리집 오류 {r.status_code}")
                time.sleep(5 * 2 ** attempt)
                continue
            if r.status_code >= 400:
                raise LawError(f"누리집 오류 {r.status_code}: {url}")
            return r.text
        raise last or LawError("알 수 없는 오류")

    def pages(self, target: str, **params):
        """목록 전체 (100건씩 넘겨 가며)."""
        for page in range(1, MAX_PAGES + 1):
            total, rows = list_rows(self.get("lawSearch", target=target, display=100, page=page, **params))
            yield from rows
            if not rows or page * 100 >= total:
                return


# ---------- 저장 ----------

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
         pick("effective"), pick("promulgated"), d.get("url", ""), zlib.compress(raw, 6), time.time(), PARSER))
    con.executemany("INSERT INTO units (key, seq, part, label, text, link) VALUES (?,?,?,?,?,?)",
                    [(d["key"], i, *u) for i, u in enumerate(units)])


def reparse(con) -> int:
    """읽는 방법(PARSER)이 바뀐 문서를 저장된 원본으로 다시 읽는다 (다시 받지 않음)."""
    rows = con.execute("SELECT key, kind, raw FROM docs WHERE parser IS NOT ? AND raw IS NOT NULL", (PARSER,)).fetchall()
    for key, kind, raw in rows:
        _, units = PARSERS[kind](json.loads(zlib.decompress(raw)))
        con.execute("DELETE FROM units WHERE key=?", (key,))
        con.executemany("INSERT INTO units (key, seq, part, label, text, link) VALUES (?,?,?,?,?,?)",
                        [(key, i, *u) for i, u in enumerate(units)])
        con.execute("UPDATE docs SET parser=? WHERE key=?", (PARSER, key))
    if rows:  # 색인이 다시 만들어지게 표시
        con.execute("INSERT OR REPLACE INTO meta VALUES ('parser_done', ?)", (f"{PARSER}:{time.time()}",))
    con.commit()
    return len(rows)


# ---------- 한 번 모으기 ----------

class Collector:
    def __init__(self, con, api: Api, progress=None):
        self.con, self.api = con, api
        self.stats: collections.Counter = collections.Counter()
        self.errors: list[str] = []       # 문서 몇 개 실패 (나머지는 받음)
        self.step_errors: list[str] = []  # 단계 전체 실패 (목록을 못 받음 등)
        self.progress = progress or (lambda phase, done, total: None)

    def sync(self, kind: str, row: dict) -> None:
        d = describe(kind, row)
        if not d["serial"]:
            self.stats[f"{kind}:번호없음"] += 1
            return
        old = self.con.execute("SELECT version FROM docs WHERE key=?", (d["key"],)).fetchone()
        if old and old[0] == d["version"]:
            self.con.execute("UPDATE docs SET current=1 WHERE key=?", (d["key"],))
            self.stats[f"{kind}:그대로"] += 1
            return
        try:
            j = self.api.get("lawService", **d["params"])
            parsed = PARSERS[kind](j)
        except AuthError:
            raise
        except Exception as e:  # noqa: BLE001 (문서 하나가 안 돼도 나머지는 계속)
            self.stats[f"{kind}:실패"] += 1
            if len(self.errors) < 10:
                self.errors.append(self.api.scrub(f"{d['title'] or d['key']}: {type(e).__name__}: {e}")[:300])
            return
        save_doc(self.con, kind, d, json.dumps(j, ensure_ascii=False).encode(), parsed)
        self.con.commit()
        self.stats[f"{kind}:받음"] += 1

    def _all(self, kind: str, rows: dict) -> None:
        """목록 전체를 맞춘다: 새것·바뀐 것은 받고, 목록에서 빠진 것은 현행 아님으로."""
        self.con.execute("UPDATE docs SET current=0 WHERE kind=?", (kind,))
        for i, row in enumerate(rows.values()):
            self.progress(KINDS[kind], i, len(rows))
            self.sync(kind, row)
        self.con.commit()

    def laws(self) -> dict:
        rows = {}
        for kw in LAW_KEYWORDS:
            for r in self.api.pages("eflaw", query=kw, nw=3):
                org, code = g(r, "소관부처명"), g(r, "소관부처코드")
                if (MFDS in org or MFDS_CODE in code) and any(k in norm(g(r, "법령명한글")) for k in LAW_KEYWORDS):
                    rows[g(r, "법령ID") or g(r, "법령일련번호")] = r
        self.stats["법령 목록"] = len(rows)
        self._all("law", rows)
        return rows

    def delegated(self, laws: dict) -> dict:
        """법령이 맡긴(위임한) 행정규칙: 조문 ↔ 고시 연결도 남긴다."""
        extra = {}
        self.con.execute("DELETE FROM links")
        for i, r in enumerate(laws.values()):
            self.progress("위임 행정규칙", i, len(laws))
            d = describe("law", r)
            try:
                j = self.api.get("lawService", target="lsDelegated", MST=d["serial"])
            except AuthError:
                raise
            except Exception as e:  # noqa: BLE001
                self.stats["위임:실패"] += 1
                if len(self.errors) < 10:
                    self.errors.append(self.api.scrub(f"위임 {d['title']}: {e}")[:300])
                continue
            for x in walk(j):
                s = g(x, "위임행정규칙일련번호")
                if s:
                    t = g(x, "위임행정규칙제목")
                    self.con.execute("INSERT INTO links VALUES (?,?,?,?,?)",
                                     (d["key"], g(x, "조문번호"), "admrul", t, s))
                    extra.setdefault(s, {"행정규칙일련번호": s, "행정규칙명": t})
        self.con.commit()
        self.stats["위임 행정규칙"] = len(extra)
        return extra

    def admrules(self, extra: dict) -> None:
        rows = {g(r, "행정규칙일련번호"): r for r in self.api.pages("admrul", org=MFDS_CODE, nw=1)}
        self.stats["행정규칙 목록"] = len(rows)
        for s, r in extra.items():
            rows.setdefault(s, r)
        self._all("admrul", rows)

    def interps(self) -> None:
        rows = {g(r, "법령해석일련번호"): r for r in self.api.pages("mfdsCgmExpc")}
        self.stats["식약처 해석 목록"] = len(rows)
        self._all("mfds_expc", rows)
        rows = {}
        for q in EXPC_QUERIES:
            rows.update({g(r, "법령해석례일련번호"): r for r in self.api.pages("expc", query=q)})
        self.stats["법제처 해석례 목록"] = len(rows)
        self._all("expc", rows)

    def files(self) -> None:
        """첨부파일·글 없는 별표의 파일을 받아 글자를 뽑는다 (PDF·한글·워드). 이미 뽑은 것은 건너뛴다."""
        from hff import docfile
        # 실패한 것, 예전엔 못 읽던 종류(압축·모름 등 — 읽는 기능이 늘었을 수 있음)는 다시 해 본다
        done = {lk: st for lk, st in self.con.execute(
            "SELECT link, status FROM files WHERE ver = ? AND status != 'error'"
            " AND NOT (status = 'skip' AND kind IN ('zip', 'unknown', 'ole', ''))", (docfile.VERSION,))}
        todo = []
        for (field,) in self.con.execute(
                "SELECT DISTINCT link FROM units WHERE link != '' AND (part = '첨부' OR text = '' OR text IS NULL)"):
            need = []  # 앞의 것부터 차례로: 글자를 뽑은 것을 만나면 끝. 그 앞에서 아직 안 해 본 것만 한다
            for c in field.split():  # (PDF로 먼저 읽어 둔 별표도 앞의 한글 파일을 한 번 해 본다)
                if done.get(c) == "ok":
                    break
                if c not in done:
                    need.append(c)
            if need:
                todo.append(need)
        self.stats["파일 할 일"] = len(todo)
        for i, cands in enumerate(todo):
            self.progress("파일 글자 뽑기", i, len(todo))
            for link in cands:
                if self._file(link, docfile) == "ok":
                    break

    def _file(self, link: str, docfile) -> str:
        kind, status, text, note, size, data = "", "error", "", "", 0, b""
        try:
            data = self.api.download(link)
            size = len(data)
            kind, text = docfile.extract(data)
            status = "ok" if text.strip() else "empty"
        except docfile.Unsupported as e:
            kind, status, note = docfile.kind_of(data), "skip", str(e)
        except Exception as e:  # noqa: BLE001 (파일 하나가 안 돼도 나머지는 계속)
            note = self.api.scrub(f"{type(e).__name__}: {e}")[:300]
        try:
            self.con.execute("INSERT OR REPLACE INTO files VALUES (?,?,?,?,?,?,?,?)",
                             (link, kind, status, size, text, note, docfile.VERSION, time.time()))
        except Exception as e:  # noqa: BLE001 (저장 못 하는 글자 등: 이 파일만 실패로 적고 다음으로)
            status, note = "error", f"저장 실패: {type(e).__name__}"
            self.con.execute("INSERT OR REPLACE INTO files VALUES (?,?,?,?,?,?,?,?)",
                             (link, kind, status, size, "", note, docfile.VERSION, time.time()))
        self.con.commit()
        self.stats[f"파일:{status}"] += 1
        return status

    def guides(self) -> None:
        from hff import guide
        guide.collect(self, KINDS)

    def run(self) -> None:
        """단계마다 따로: 한 단계가 실패해도 다음 단계는 해 본다 (인증 실패만 바로 멈춤)."""
        laws = {}
        for name, step in (("법령", lambda: laws.update(self.laws())),
                           ("위임", lambda: self.admrules(self.delegated(laws)) if laws else self.admrules({})),
                           ("해석", self.interps),
                           ("안내서", self.guides),
                           ("파일", self.files)):
            try:
                step()
            except AuthError:
                raise
            except Exception as e:  # noqa: BLE001
                self.con.commit()
                self.step_errors.append(self.api.scrub(f"{name} 단계: {type(e).__name__}: {e}")[:300])


# ---------- 서버에서 하루 한 번 뒤에서 돌리기 + 상태 ----------

class Runner:
    EVERY = 20 * 3600   # 마지막 성공에서 이만큼 지났으면 다시
    FAIL_WAIT = 3600    # 실패하면 1시간 뒤 다시

    def __init__(self, path: pathlib.Path | str, oc: str = "", api: Api | None = None):
        self.path, self.oc = pathlib.Path(path), oc
        self.api_factory = (lambda: api) if api else (lambda: Api(oc))
        self.running, self.phase, self.done, self.total = False, "", 0, 0
        self.lock = threading.Lock()
        from hff import lawindex
        self.index = lawindex.LawIndex(self.path, self.path.parent / "law_index.sqlite")
        self.eval_path = pathlib.Path(__file__).resolve().parent.parent / "data" / "law_eval.json"
        self.ai_client = None  # 서버가 넣어 준다 (AI 열쇠는 서버 .env 에만 있다)

    def start(self) -> None:
        if self.oc:
            threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self) -> None:
        time.sleep(20)  # 서버가 먼저 켜지게
        try:
            reparse(connect(self.path))
        except Exception:  # noqa: BLE001
            pass
        while True:
            for job in (self.probe_once, self.index_once, self.ai_eval_once, self._run_if_due, self.index_once):
                try:
                    job()
                except Exception:  # noqa: BLE001 (기록은 각 일이 남긴다)
                    pass
            time.sleep(600)

    def ai_eval_once(self) -> None:
        """정답지로 법령 AI 답 점검 (유료). 장부(hff.paid)에 먼저 적고 돈다 → 판마다 딱 한 번, 예산을 넘으면 멈춤.
        근거로 기대한 법령·조문을 댔는지 센다. 다시 돌리려면 AI_EVAL_REV를 올린다."""
        if self.ai_client is None or not self.index.path.exists() or not self.eval_path.exists():
            return
        from hff import ai, lawai, paid
        ledger = self.ledger()
        con = connect(self.path)
        legacy = con.execute("SELECT v FROM meta WHERE k='ai_eval_rev'").fetchone()
        con.close()
        if legacy and legacy[0] == AI_EVAL_REV:  # 장부가 생기기 전에 이미 한 점검
            ledger.mark_done_before("AI 답 점검", AI_EVAL_REV, "장부 이전에 끝난 점검")
        if ledger.done("AI 답 점검", AI_EVAL_REV) or self.ai_client() is None:
            return
        run = ledger.claim("AI 답 점검", AI_EVAL_REV, AI_EVAL_BUDGET, "정답지 20문항")
        if run is None:
            return
        client = self.ai_client()
        self.phase = "AI 답 점검"
        qs = json.loads(self.eval_path.read_text("utf-8"))["questions"]
        rows, tokens, limit, status = [], [0, 0], ai.DailyLimit(0), "done"
        try:
            for item in qs:
                terms, hits = self.index.search(item["q"], limit=lawai.MAX_EVIDENCE, follow=True)
                a = lawai.ask(client, item["q"], hits, terms, limit)
                used = [f"{u['title']} {u['label']}" for u in a["used"]]
                tokens = [tokens[0] + a["tokens"][0], tokens[1] + a["tokens"][1]]
                rows.append({"q": item["q"], "status": a["status"], "error": a.get("error", ""),
                             "cite_ok": any(any(e in n for e in item["expect"]) for n in used),
                             "answer": a["text"][:700], "used": used[:4]})
                run.spend(ai.cost_won(ai.MODEL, tuple(a["tokens"])))
        except paid.OverBudget as e:
            status = f"예산 초과로 멈춤: {e}"
        finally:
            ledger.finish(run, "done" if status == "done" else "budget_stop", "" if status == "done" else status)
            self.phase = ""
        result = {"at": _t(time.time()), "rev": AI_EVAL_REV, "status": status,
                  "score": f"{sum(r['cite_ok'] for r in rows)}/{len(rows)}",
                  "answered": sum(r["status"] == "answer" for r in rows), "tokens": tokens,
                  "won": round(run.won, 1), "rows": rows}
        con = connect(self.path)
        con.execute("INSERT OR REPLACE INTO meta VALUES ('ai_eval', ?)", (json.dumps(result, ensure_ascii=False),))
        con.commit()
        con.close()

    def ledger(self):
        from hff import paid
        return paid.Ledger(lambda: connect(self.path))

    def _run_if_due(self) -> None:
        if self.due():
            self.run_once()

    def index_once(self) -> None:
        """법령 자료가 바뀌었으면 검색 색인을 다시 만들고, 정답지로 검색을 점검한다 (0원)."""
        if self.running:
            return
        self.phase = "검색 색인 만들기"
        try:
            if not self.index.refresh():
                return
            from hff import lawindex
            result = {"index": self.index.info}
            if self.eval_path.exists():
                result["eval"] = lawindex.evaluate(self.index, self.eval_path)
            con = connect(self.path)
            con.execute("INSERT OR REPLACE INTO meta VALUES ('index', ?)", (json.dumps(result, ensure_ascii=False),))
            con.commit()
            con.close()
        finally:
            self.phase = ""

    def probe_once(self, http=None) -> None:
        """식약처 누리집 정찰 (판이 바뀌었을 때 한 번): 결과는 상태 주소의 probe 칸에."""
        from hff import guide
        con = connect(self.path)
        row = con.execute("SELECT v FROM meta WHERE k='probe_rev'").fetchone()
        if row and row[0] == guide.PROBE_REV:
            con.close()
            return
        if http is None:
            import httpx
            http = httpx.Client(timeout=40.0)
        self.phase = "식약처 누리집 정찰"
        result = {"at": _t(time.time()), "pages": guide.probe(http)}
        con.execute("INSERT OR REPLACE INTO meta VALUES ('probe', ?)", (json.dumps(result, ensure_ascii=False),))
        con.execute("INSERT OR REPLACE INTO meta VALUES ('probe_rev', ?)", (guide.PROBE_REV,))
        con.commit()
        con.close()
        self.phase = ""

    def due(self) -> bool:
        """다시 모을 때인가: 모으는 방법이 바뀌었거나, 마지막 성공이 오래됐고 방금 실패한 게 아니면.
        (서버를 다시 켜서 중간에 끊긴 실행은 실패로 치지 않는다: 바로 이어서 한다)"""
        con = connect(self.path)
        tried = con.execute("SELECT v FROM meta WHERE k='tried_rev'").fetchone()
        if tried is None or tried[0] != REV:  # 새 코드로는 아직 안 해 봤다 → 바로
            con.close()
            return True
        rev = con.execute("SELECT v FROM meta WHERE k='rev'").fetchone()
        ok = con.execute("SELECT MAX(finished) FROM runs WHERE ok=1").fetchone()[0] or 0
        failed = con.execute("SELECT MAX(finished) FROM runs WHERE ok=0").fetchone()[0] or 0
        failed_rev = con.execute("SELECT v FROM meta WHERE k='failed_rev'").fetchone()
        con.close()
        # 기다리기는 '지금 코드로' 실패했을 때만 (고치기 전 코드의 실패 때문에 고친 코드가 기다리던 실수, 2026-12)
        if failed_rev and failed_rev[0] == REV and time.time() - failed < self.FAIL_WAIT:
            return False
        return (rev is None or rev[0] != REV) or time.time() - ok > self.EVERY

    def _progress(self, phase, done, total):
        self.phase, self.done, self.total = phase, done, total

    def run_once(self) -> None:
        with self.lock:
            if self.running:
                return
            self.running = True
        con = connect(self.path)
        api = self.api_factory()
        rid = con.execute("INSERT INTO runs (started) VALUES (?)", (time.time(),)).lastrowid
        con.execute("INSERT OR REPLACE INTO meta VALUES ('tried_rev', ?)", (REV,))
        con.commit()
        c = Collector(con, api, self._progress)
        ok, err = False, ""
        try:
            c.run()
            ok = not c.step_errors
            err = "; ".join(c.step_errors)
        except Exception as e:  # noqa: BLE001
            err = api.scrub(f"{type(e).__name__}: {e}")[:500]
        stats = {"calls": api.calls, **c.stats, "errors": c.errors}
        con.execute("UPDATE runs SET finished=?, ok=?, error=?, stats=? WHERE id=?",
                    (time.time(), int(ok), err[:1000], json.dumps(stats, ensure_ascii=False), rid))
        con.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", ("rev" if ok else "failed_rev", REV))
        con.execute("INSERT OR REPLACE INTO meta VALUES ('shapes', ?)",
                    (api.scrub(json.dumps({k: shape(v) for k, v in api.samples.items()}, ensure_ascii=False)),))
        con.commit()
        con.close()
        self.running, self.phase = False, ""

    def status(self) -> dict:
        """누구나 볼 수 있는 상태 (공개 법령 자료의 건수·마지막 실행·응답 모양. 비밀값 없음)."""
        out = {"configured": bool(self.oc), "running": self.running,
               "progress": {"phase": self.phase, "done": self.done, "total": self.total} if self.running else None}
        if not self.path.exists():
            return out
        con = connect(self.path)
        out["docs"] = {KINDS.get(k, k): {"current": cur, "all": n} for k, n, cur in con.execute(
            "SELECT kind, COUNT(*), SUM(current) FROM docs GROUP BY kind")}
        out["units"] = {p: n for p, n in con.execute("SELECT part, COUNT(*) FROM units GROUP BY part")}
        out["runs"] = [{"started": _t(s), "finished": _t(f), "ok": bool(ok), "error": e,
                        "stats": json.loads(st) if st else None}
                       for s, f, ok, e, st in con.execute(
                           "SELECT started, finished, ok, error, stats FROM runs ORDER BY id DESC LIMIT 3")]
        samples = []
        for kind in KINDS:
            for key, title, eff in con.execute(
                    "SELECT key, title, effective FROM docs WHERE kind=? AND current=1 ORDER BY fetched_at DESC LIMIT 2",
                    (kind,)):
                us = con.execute("SELECT part, label, text FROM units WHERE key=? ORDER BY seq LIMIT 2", (key,)).fetchall()
                n = con.execute("SELECT COUNT(*) FROM units WHERE key=?", (key,)).fetchone()[0]
                samples.append({"kind": KINDS[kind], "title": title, "effective": eff, "units": n,
                                "first": [{"part": p, "label": lb, "text": (t or "")[:160]} for p, lb, t in us]})
        out["samples"] = samples
        out["files"] = {f"{k or '?'}:{st}": n for k, st, n in con.execute(
            "SELECT kind, status, COUNT(*) FROM files GROUP BY kind, status ORDER BY 3 DESC")}
        out["file_examples"] = [{"link": lk, "kind": k, "status": st, "note": nt, "text": (t or "")[:120]}
                                for lk, k, st, nt, t in con.execute(
            "SELECT link, kind, status, note, text FROM files WHERE rowid IN (SELECT MIN(rowid) FROM files"
            " GROUP BY kind, status, note) LIMIT 30")]
        row = con.execute("SELECT v FROM meta WHERE k='shapes'").fetchone()
        out["shapes"] = json.loads(row[0]) if row else None
        out["paid"] = self.ledger().history()
        row = con.execute("SELECT v FROM meta WHERE k='ai_eval'").fetchone()
        out["ai_eval"] = json.loads(row[0]) if row else None
        row = con.execute("SELECT v FROM meta WHERE k='index'").fetchone()
        out["index"] = json.loads(row[0]) if row else None
        row = con.execute("SELECT v FROM meta WHERE k='guide_debug'").fetchone()
        out["guide_debug"] = json.loads(row[0]) if row else None
        row = con.execute("SELECT v FROM meta WHERE k='probe'").fetchone()
        out["probe"] = json.loads(row[0]) if row else None
        con.close()
        return out


def _t(x) -> str | None:
    return time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(x + 9 * 3600)) if x else None  # 한국 시간
