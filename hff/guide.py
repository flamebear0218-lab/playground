"""식약처 안내서·질의응답 수집 (2단계) — 지금은 누리집 구조를 살펴보는 '정찰'만.

식약처 누리집(mfds.go.kr)·식품안전나라는 해외 접속을 막아서, 개발하는 곳(해외)에서는 열 수 없다.
그래서 서울 서버가 정해 둔 주소만 열어 보고 메뉴·게시판 목록(제목·링크)을 기록한다 → 상태 주소에서 보고 수집기를 만든다.
- 정해 둔 주소와, 그 첫 화면에 있는 같은 누리집의 게시판 목록(/brd/…/list.do 등)만 연다 (최대 60쪽, 1.5초 간격).
- robots.txt 가 막은 경로는 열지 않는다.
"""
from __future__ import annotations

import html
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
