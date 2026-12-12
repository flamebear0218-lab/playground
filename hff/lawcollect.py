"""법령 자료 한 번 모으기: 법령 → 위임 행정규칙 → 식약처 행정규칙 → 해석 → 안내서·유권해석 → 파일 글자.

단계마다 따로: 한 단계가 실패해도 다음 단계는 해 본다 (인증 실패만 바로 멈춤). 바뀐 문서만 본문을 다시 받는다.
"""
from __future__ import annotations

import collections
import json
import time

from hff.lawapi import Api, AuthError
from hff.lawparse import KINDS, PARSERS, describe, g, norm, walk
from hff.lawstore import save_doc

MFDS = "식품의약품안전처"
MFDS_CODE = "1471000"
LAW_KEYWORDS = ("식품", "축산물", "건강기능")   # 법령 이름에 이 말이 들어간 식약처 소관 법령
EXPC_QUERIES = ("식품", "축산물")               # 법제처 해석례: 안건명 검색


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
        """식약처 행정규칙 전부 + 법령이 맡긴(위임한) 다른 부처 행정규칙.
        위임 정보는 '어느 판'의 일련번호로 오는데 옛 판일 수 있다 → 이름으로 현행 판을 다시 찾아 하나로 합친다
        (같은 고시가 두 번, 그중 하나는 옛 판으로 들어오던 문제, 2026-12). 열쇠는 판이 바뀌어도 같은 행정규칙ID."""
        rows = {}
        for r in self.api.pages("admrul", org=MFDS_CODE, nw=1):
            rows[g(r, "행정규칙ID") or g(r, "행정규칙일련번호")] = r
        self.stats["행정규칙 목록"] = len(rows)
        serials = {g(r, "행정규칙일련번호") for r in rows.values()}
        titles = {norm(g(r, "행정규칙명")) for r in rows.values()}
        for s, r in extra.items():
            name = g(r, "행정규칙명")
            if s in serials or norm(name) in titles:
                self.stats["위임:이미 있음"] += 1
                continue
            current = None
            try:
                for c in self.api.pages("admrul", query=name, nw=1):
                    if norm(g(c, "행정규칙명")) == norm(name):
                        current = c
                        break
            except AuthError:
                raise
            except Exception:  # noqa: BLE001 (못 찾으면 받은 판 그대로)
                current = None
            r = current or r
            key = g(r, "행정규칙ID") or g(r, "행정규칙일련번호")
            if key not in rows:
                rows[key] = r
                titles.add(norm(name))
                self.stats["위임:현행 판으로" if current else "위임:판 확인 못 함"] += 1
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

    STEPS = ("법령·고시", "해석", "안내서", "파일")

    def run(self, skip=(), on_done=None) -> None:
        """단계마다 따로: 한 단계가 실패해도 다음 단계는 해 본다 (인증 실패만 바로 멈춤).
        skip: 이번 바퀴에서 이미 끝낸 단계 (서버가 다시 켜져 이어 할 때). on_done(단계): 단계가 끝나면 알려 준다."""
        steps = {"법령·고시": lambda: self.admrules(self.delegated(self.laws())),
                 "해석": self.interps, "안내서": self.guides, "파일": self.files}
        for name in self.STEPS:
            if name in skip:
                self.stats[f"건너뜀:{name}"] = 1
                continue
            try:
                steps[name]()
            except AuthError:
                raise
            except Exception as e:  # noqa: BLE001
                self.con.commit()
                self.step_errors.append(self.api.scrub(f"{name} 단계: {type(e).__name__}: {e}")[:300])
                continue
            if on_done:
                on_done(name)
