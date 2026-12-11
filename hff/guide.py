"""식약처 안내서·질의응답 수집 (2단계) — 지금은 누리집 구조를 살펴보는 '정찰'만.

식약처 누리집(mfds.go.kr)·식품안전나라는 해외 접속을 막아서, 개발하는 곳(해외)에서는 열 수 없다.
그래서 서울 서버가 정해 둔 주소만 열어 보고 메뉴·게시판 목록(제목·링크)을 기록한다 → 상태 주소에서 보고 수집기를 만든다.
- 정해 둔 주소와, 그 첫 화면에 있는 같은 누리집의 게시판 목록(/brd/…/list.do 등)만 연다 (최대 60쪽, 1.5초 간격).
- robots.txt 가 막은 경로는 열지 않는다.
"""
from __future__ import annotations

import html
import json
import re
import time
import urllib.parse
import urllib.robotparser

PROBE_REV = "3"
START = ["https://www.mfds.go.kr/index.do", "https://www.foodsafetykorea.go.kr/main.do"]
BOARD = re.compile(r"/brd/m_\d+/list\.do|/portal/board/board\.do|/portal/.+?/.+?\.do|/wpge/m_\d+/")
MAX_PAGES = 60
# 2차 정찰: 이 쪽들은 링크 전부와 화면 글 앞부분을 기록한다 (목록의 칸·탭·첨부 모양을 보려고)
# 3차: 원본 화면에서 이 말들이 처음 나오는 곳 앞뒤를 그대로 적는다 (목록 칸·첨부·목록을 불러오는 주소 찾기)
SNIP = ["view.do?seq", "down.do", "boardList", "ajax", "url:", "url :", "<tbody", "<th", "itm_seq_1", ".do'", '.do"']
DETAIL = [
    "https://www.mfds.go.kr/brd/m_1059/list.do",
    "https://www.mfds.go.kr/brd/m_1060/list.do",
    "https://www.mfds.go.kr/brd/m_1059/view.do?seq=15322",
    "https://www.foodsafetykorea.go.kr/portal/board/board.do?menu_grp=MENU_NEW04&menu_no=4108",
    "https://www.foodsafetykorea.go.kr/portal/board/board.do?menu_grp=MENU_NEW01&menu_no=2660",
]
UA = "FromSON guide collector"

_A = re.compile(r"<a\b[^>]*?href\s*=\s*[\"']([^\"'#]+)[\"'][^>]*>(.*?)</a>", re.S | re.I)
_TAG = re.compile(r"<[^>]+>")


def links(page: str, base: str) -> list[tuple[str, str]]:
    out = []
    for href, text in _A.findall(page):
        href = html.unescape(href.strip())
        if href.lower().startswith(("javascript", "mailto", "tel")):
            continue
        text = " ".join(html.unescape(_TAG.sub(" ", text)).split())
        out.append((urllib.parse.urljoin(base, href), text[:80]))
    return out


def title(page: str) -> str:
    m = re.search(r"<title[^>]*>(.*?)</title>", page, re.S | re.I)
    return " ".join(html.unescape(m.group(1)).split())[:120] if m else ""


def probe(http, pause: float = 1.5) -> list[dict]:
    """첫 화면들과 거기서 찾은 게시판 목록을 열어 (주소, 상태, 제목, 링크 몇 개)를 돌려준다."""
    robots: dict[str, urllib.robotparser.RobotFileParser] = {}

    def allowed(url: str) -> bool:
        host = urllib.parse.urlsplit(url).netloc
        if host not in robots:
            rp = urllib.robotparser.RobotFileParser()
            try:
                r = http.get(f"https://{host}/robots.txt", headers={"User-Agent": UA}, timeout=30)
                rp.parse(r.text.splitlines() if r.status_code == 200 else [])
            except Exception:  # noqa: BLE001
                rp.parse([])
            robots[host] = rp
        return robots[host].can_fetch(UA, url)

    seen, queue, out = set(), list(DETAIL or START), []  # 2차 정찰 목록이 있으면 그것만
    while queue and len(out) < MAX_PAGES:
        url = queue.pop(0)
        if url in seen:
            continue
        seen.add(url)
        rec = {"url": url}
        if not allowed(url):
            rec["status"] = "robots 금지"
            out.append(rec)
            continue
        try:
            time.sleep(pause)
            r = http.get(url, headers={"User-Agent": UA}, timeout=40, follow_redirects=True)
            page = r.text
            rec.update(status=r.status_code, title=title(page), size=len(page))
            found = links(page, str(r.url))
            host = urllib.parse.urlsplit(url).netloc
            same = [(u, t) for u, t in found if urllib.parse.urlsplit(u).netloc == host]
            if url in DETAIL:
                body = page[max(page.find("<body"), 0):]
                body = re.sub(r"<(script|style)\b.*?</\1>", " ", body, flags=re.S | re.I)
                rec["text"] = " ".join(html.unescape(_TAG.sub(" ", body)).split())[:4000]
                rec["links"] = [f"{t} | {u}" for u, t in dict(found).items()][:200]
                rec["forms"] = re.findall(r"<(?:form|input|select)\b[^>]*>", page, re.I)[:30]
                main = page[max(page.find("<body"), 0):]
                main = main[max(main.find("contents"), 0):]  # 메뉴를 건너뛰고 본문부터
                rec["snips"] = {}
                for w in SNIP:
                    i = main.find(w)
                    if i >= 0:
                        rec["snips"][w] = main[max(0, i - 600):i + 1400]
                rec["scripts"] = re.findall(r"<script[^>]+src=[\"']([^\"']+)", page, re.I)[:20]
            elif url in START:  # 첫 화면: 게시판처럼 보이는 링크를 모두 적고 열어 본다
                boards = [(u, t) for u, t in same if BOARD.search(u)]
                rec["boards"] = [f"{t} | {u}" for u, t in dict((u, t) for u, t in boards).items()][:150]
                queue += [u for u, _ in boards if u not in seen]
            else:  # 게시판: 글 링크 몇 개와 첨부(내려받기) 링크 모양
                rec["sample"] = [f"{t} | {u}" for u, t in same if t and ("view" in u or "View" in u)][:8]
                rec["files"] = [f"{t} | {u}" for u, t in found if re.search(r"down|file|atch", u, re.I)][:5]
                rec["paging"] = sorted({u for u, _ in same if re.search(r"page|pageIndex", u)})[:3]
        except Exception as e:  # noqa: BLE001
            rec["status"] = f"{type(e).__name__}: {e}"[:200]
        out.append(rec)
    return out


# ---------- 수집 (2단계) ----------
# 식약처 공무원지침서(m_1059)·민원인안내서(m_1060, 자주하는 질문집 포함): 목록 화면에 제목·등록번호·첨부·날짜가 다 있다.
# 식품안전나라 법령 유권해석 모음(menu_no 4108): 목록은 boardList.do(JSON), 본문은 boardDetail.do.
MFDS = "https://www.mfds.go.kr"
FSK = "https://www.foodsafetykorea.go.kr"
BOARDS = {"m_1059": "공무원지침서", "m_1060": "민원인안내서"}
FSK_BOARDS = {"4108": ("MENU_NEW04", "법령 유권해석 모음")}
MAX_LIST_PAGES = 400
FOOD = ("식품", "건강기능", "축산", "영양", "첨가물", "기구", "용기", "포장", "HACCP", "해썹", "위생", "원료", "표시", "광고",
        "수입", "소비기한", "유통기한", "알레르기", "농약", "잔류", "주류", "음료", "급식", "GMO", "유전자변형", "이물",
        "회수", "영업", "품목제조", "자가품질", "미생물", "식중독", "먹는", "곰팡이", "중금속", "자주하는 질문")
NOT_FOOD = ("의약품", "의약외품", "화장품", "의료기기", "마약", "한약", "임상", "인체조직", "백신", "혈액", "세포치료",
            "체외진단", "위생용품")
STRONG = ("식품", "건강기능", "축산물", "HACCP", "해썹", "품목제조")


def is_food(text: str) -> bool:
    t = text.replace("식품의약품안전처", "").replace("식품의약품안전평가원", "").replace("식약처", "")
    if any(w in t for w in STRONG):
        return True
    return any(w in t for w in FOOD) and not any(w in t for w in NOT_FOOD)


def _text(s: str) -> str:
    return " ".join(html.unescape(_TAG.sub(" ", s)).split())


def mfds_items(page: str) -> list[dict]:
    """식약처 안내서 목록 화면 → 글 목록 (번호·제목·등록번호·첨부·날짜)."""
    out = []
    for chunk in re.split(r'<div class="num">', page)[1:]:
        m = re.search(r'href="\./view\.do\?seq=(\d+)[^"]*"[^>]*>(.*?)</a>', chunk, re.S)
        if not m:
            continue
        no = re.search(r"등록번호\s*\|\s*([^<]*)<", chunk)
        date = re.search(r'class="right_column">\s*([\d.-]+)\s*<', chunk)
        files = []
        for name, link in re.findall(
                r'bbs_file_list_header">\s*<span>(.*?)</span>.*?href="(\./down\.do\?[^"]+)"', chunk, re.S):
            files.append((_text(name), html.unescape(link)))
        out.append({"seq": m.group(1), "title": _text(m.group(2)), "number": _text(no.group(1)) if no else "",
                    "date": date.group(1) if date else "", "files": files})
    return out


def hidden_inputs(page: str, form: str = "baseForm") -> dict:
    m = re.search(rf'<form[^>]*name="{form}".*?</form>', page, re.S | re.I)
    box = m.group(0) if m else page
    out = {}
    for tag in re.findall(r"<input\b[^>]*>", box, re.I):
        name = re.search(r'name="([^"]+)"', tag)
        if name and re.search(r'type="hidden"', tag, re.I):
            val = re.search(r'value="([^"]*)"', tag)
            out[name.group(1)] = html.unescape(val.group(1)) if val else ""
    return out


def detail_text(page: str) -> str:
    """본문 화면의 글: 스크립트·메뉴를 빼고, 본문 상자(있으면)만."""
    body = re.sub(r"<(script|style)\b.*?</\1>", " ", page, flags=re.S | re.I)
    for mark in ('class="board-view', 'class="bbs_view', 'id="contents"', 'class="contents'):
        i = body.find(mark)
        if i >= 0:
            body = body[body.rfind("<", 0, i):]  # 그 태그 처음부터 (태그 조각이 글로 남지 않게)
            break
    lines = [_text(x) for x in re.split(r"<(?:br|/p|/tr|/li|/div|/h\d)\b[^>]*>", body, flags=re.I)]
    return "\n".join(x for x in lines if x)[:60000]


def collect(col, kinds: dict) -> None:
    """law.Collector(col)를 빌려 쓴다: 저장(save_doc)·파일 단계·오류 기록을 같이 쓰려고."""
    from hff import law
    api, con = col.api, col.con
    debug = {}
    # 식약처 안내서·지침서
    for board, name in BOARDS.items():
        rows, seen = {}, set()
        for page in range(1, MAX_LIST_PAGES + 1):
            col.progress(f"식약처 {name} 목록", page, 0)
            items = mfds_items(api.web(f"{MFDS}/brd/{board}/list.do?page={page}"))
            new = [x for x in items if x["seq"] not in seen]
            if not new:
                break
            for x in new:
                seen.add(x["seq"])
                if is_food(x["title"] + " " + " ".join(f for f, _ in x["files"])):
                    rows[x["seq"]] = x
        col.stats[f"{name} 전체"] = len(seen)
        col.stats[f"{name} 식품"] = len(rows)
        debug.setdefault("mfds_first", next(iter(rows.values()), None))
        con.execute("UPDATE docs SET current=0 WHERE kind='guide' AND key LIKE ?", (f"guide:{board}:%",))
        for x in rows.values():
            units = [("첨부", f, "", f"{MFDS}/brd/{board}/{link[2:]}") for f, link in x["files"]]
            d = {"key": f"guide:{board}:{x['seq']}", "serial": x["seq"], "title": x["title"], "sub": name,
                 "org": "식품의약품안전처", "number": x["number"], "effective": "", "promulgated": x["date"].replace("-", ""),
                 "url": f"{MFDS}/brd/{board}/view.do?seq={x['seq']}",
                 "version": x["date"] + "|" + "|".join(f for f, _ in x["files"])}
            old = con.execute("SELECT version FROM docs WHERE key=?", (d["key"],)).fetchone()
            if old and old[0] == d["version"]:
                con.execute("UPDATE docs SET current=1 WHERE key=?", (d["key"],))
                col.stats["guide:그대로"] += 1
                continue
            raw = json.dumps({"item": x, "units": units}, ensure_ascii=False).encode()
            law.save_doc(con, "guide", d, raw, ({}, units))
            col.stats["guide:받음"] += 1
        con.commit()
    # 식품안전나라 유권해석 모음
    for menu_no, (grp, name) in FSK_BOARDS.items():
        page = api.web(f"{FSK}/portal/board/board.do?menu_grp={grp}&menu_no={menu_no}")
        form = hidden_inputs(page)
        form.update(menu_no=menu_no, menu_grp=grp)
        debug["fsk_form"] = sorted(form)
        rows, total = {}, None
        for idx in range(1, MAX_LIST_PAGES + 1):
            col.progress(f"식품안전나라 {name} 목록", idx, 0)
            j = json.loads(api.web(f"{FSK}/portal/board/boardList.do", data={**form, "start_idx": str(idx),
                                                                             "show_cnt": "48"}))
            total = j.get("total_cnt", total)
            lst = j.get("list") or []
            debug.setdefault("fsk_row", lst[0] if lst else j)
            new = [r for r in lst if str(r.get("ntctxt_no")) not in rows]
            if not new:
                break
            for r in new:
                rows[str(r.get("ntctxt_no"))] = r
        col.stats[f"{name} 전체"] = len(rows)
        col.stats[f"{name} 전체(누리집 표시)"] = total
        con.execute("UPDATE docs SET current=0 WHERE kind='fsk_qa'")
        bbs = form.get("bbs_no", "")
        for i, (no, r) in enumerate(rows.items()):
            col.progress(f"식품안전나라 {name}", i, len(rows))
            key = f"fsk_qa:{no}"
            version = str(r.get("last_updt_dtm") or r.get("updt_dtm") or r.get("cret_dtm") or r.get("cretdt") or "")
            old = con.execute("SELECT version FROM docs WHERE key=?", (key,)).fetchone()
            if old and old[0] == version and version:
                con.execute("UPDATE docs SET current=1 WHERE key=?", (key,))
                col.stats["fsk_qa:그대로"] += 1
                continue
            url = f"{FSK}/portal/board/boardDetail.do?menu_grp={grp}&menu_no={menu_no}&bbs_no={bbs}&ntctxt_no={no}"
            try:
                text = detail_text(api.web(url))
            except Exception as e:  # noqa: BLE001
                col.stats["fsk_qa:실패"] += 1
                if len(col.errors) < 10:
                    col.errors.append(f"유권해석 {no}: {type(e).__name__}: {e}"[:300])
                continue
            debug.setdefault("fsk_detail", text[:2500])
            title = _text(str(r.get("titl") or ""))
            units = [("해석", title, text, "")]
            d = {"key": key, "serial": no, "title": title, "sub": _text(str(r.get("ctgrynm") or "")),
                 "org": "식품안전나라", "number": "", "effective": "",
                 "promulgated": re.sub(r"\D", "", str(r.get("cret_dtm") or r.get("cretdt") or ""))[:8],
                 "url": url, "version": version}
            law.save_doc(con, "fsk_qa", d, json.dumps({"row": r, "units": units}, ensure_ascii=False).encode(),
                         ({}, units))
            con.commit()
            col.stats["fsk_qa:받음"] += 1
    con.execute("INSERT OR REPLACE INTO meta VALUES ('guide_debug', ?)", (json.dumps(debug, ensure_ascii=False)[:20000],))
    con.commit()
