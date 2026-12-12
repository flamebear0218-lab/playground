"""법제처 국가법령정보 Open API(DRF) 부르기 + 파일 받기 + 누리집 열기(식약처·식품안전나라).

- OC(인증값)는 어떤 기록·화면에도 남기지 않는다 (scrub).
- 법제처는 빨리 연달아 받으면 연결을 끊어서 쉬어 가며 받는다. 누리집은 robots.txt 를 지킨다.
"""
from __future__ import annotations

import json
import time

from hff.lawparse import clean, list_rows, walk

BASE = "https://www.law.go.kr/DRF"
MAX_FILE = 150_000_000  # 파일 하나 150MB까지 (고시 전문 압축은 50MB가 넘기도 한다)
MAX_PAGES = 100         # 목록 한 종류에 최대 100쪽 × 100건
AUTH_WORDS = ("검증에 실패", "미신청", "등록되지 않은")
NOTICE_KEYS = ("result", "msg", "message", "resultmsg", "errmsg", "error")


class LawError(Exception):
    pass


class AuthError(LawError):
    """인증값(OC)이 틀렸거나 서버 IP가 등록되지 않음: 더 해 봐야 소용없어서 멈춘다."""


# ---------- 법제처 API 부르기 ----------

class Api:
    def __init__(self, oc: str, http=None, pause: float = 0.25):
        self.oc, self.pause = oc, pause
        self.file_pause = 1.0 if pause else 0
        self._robots: dict = {}
        self._http = http
        self.calls = 0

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
