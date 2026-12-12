"""법령 자료 수집기 (서버에서 하루 한 번 뒤에서 돈다) + 검색 색인·점검 + 상태.

모으는 것 (모두 공식 자료, 현행만):
- 법령: 식약처 소관 법률·시행령·시행규칙 중 이름에 식품·축산물·건강기능이 들어간 것 (조문·부칙·별표)
- 행정규칙: 식약처 고시·훈령·예규 등 전부 + 위 법령이 위임한 행정규칙 (다른 부처 것도)
- 식약처 법령해석, 법제처 법령해석례(식품·축산물), 식약처 안내서·지침, 식품안전나라 유권해석, 첨부파일 글자

나눠 둔 파일: lawapi(부르기) · lawparse(읽기) · lawstore(저장) · lawcollect(모으기 순서) · law(이 파일: 실행·상태)
LAW_OC가 설정돼 있을 때만 돈다.
"""
from __future__ import annotations

import json
import pathlib
import threading
import time

from hff.lawapi import Api, AuthError, LawError  # noqa: F401 (다른 곳에서 law.Api 등으로 쓴다)
from hff.lawcollect import Collector
from hff.lawparse import KINDS, list_rows, parse_admrul, parse_interp, parse_law  # noqa: F401
from hff.lawstore import connect, reparse, save_doc  # noqa: F401

REV = "9"             # 모으는 방법(대상·요청)을 바꾸면 올린다 → 서버가 새 코드로 켜지자마자 다시 모은다
AI_EVAL_REV = "2"     # 법령 AI 답 점검(정답지 20문항, 약 30원): 판마다 한 번만 (장부 hff/paid.py). 다시 돌리려면 올린다
AI_EVAL_BUDGET = 100  # 원. 넘으면 그 자리에서 멈춘다
OCR_REV = "1"         # 스캔 PDF 글자 읽기(유료): 판마다 한 번. 예상 비용이 예산 안일 때만 시작
OCR_BUDGET = 2000     # 원 (2026-12 사용자 허락: 1,466쪽 예상 약 1,760원 → 상한 2,000원)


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
        try:  # 예전 정찰·디버그 기록 지우기 (2026-12 정리)
            con = connect(self.path)
            con.execute("DELETE FROM meta WHERE k IN ('probe', 'probe_rev', 'guide_debug', 'shapes')")
            con.commit()
            con.close()
        except Exception:  # noqa: BLE001
            pass
        try:
            reparse(connect(self.path))
        except Exception:  # noqa: BLE001
            pass
        while True:
            for job in (self.index_once, self.ocr_once, self.index_once, self.ai_eval_once, self._run_if_due,
                        self.index_once):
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

    def ocr_once(self) -> None:
        """스캔 PDF 글자 읽기: 먼저 무료로 쪽수를 세어(계획) 상태 주소에 적고, 예상 비용이 예산 안이면 한 번만 읽는다."""
        if self.ai_client is None or self.running or self.ai_client() is None:
            return
        from hff import lawocr
        ledger = self.ledger()
        resumed = ledger.resume("스캔 PDF 글자 읽기", OCR_REV)  # 서버 재시작으로 끊겼으면 남은 파일만 이어서
        if resumed is None and ledger.done("스캔 PDF 글자 읽기", OCR_REV):
            return
        con = connect(self.path)
        try:
            if not lawocr.targets(con):
                if resumed:
                    ledger.finish(resumed, "done", "이어서 끝냄")
                return
            if resumed:
                self._ocr(con, ledger, resumed)
                return
            self.phase = "스캔 PDF 쪽수 세기 (무료)"
            api = self.api_factory()
            plan = lawocr.plan(con, api)
            con.execute("INSERT OR REPLACE INTO meta VALUES ('ocr_plan', ?)", (json.dumps(plan, ensure_ascii=False),))
            con.commit()
            if plan["estimate_won"] > OCR_BUDGET:  # 예상이 예산을 넘으면 시작하지 않는다 (사람이 정함)
                return
            run = ledger.claim("스캔 PDF 글자 읽기", OCR_REV, OCR_BUDGET,
                               f"{len(plan['files'])}개 파일 {plan['pages']}쪽, 예상 {plan['estimate_won']}원")
            if run is None:
                return
            self._ocr(con, ledger, run)
        finally:
            con.close()
            self.phase = ""

    def _ocr(self, con, ledger, run) -> None:
        from hff import ai, lawocr, paid
        self.phase = "스캔 PDF 글자 읽기"
        status, note = "done", ""
        try:
            res = lawocr.run(con, self.api_factory(), self.ai_client(), run, ai.MODEL)
            note = f"읽음 {res['done']}개, 실패 {res['failed']}개"
        except paid.OverBudget as e:
            status, note = "budget_stop", str(e)
        ledger.finish(run, status, note)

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
        cycle = self._cycle(con)

        def step_done(name: str) -> None:
            cycle["steps"].append(name)
            con.execute("INSERT OR REPLACE INTO meta VALUES ('cycle', ?)", (json.dumps(cycle, ensure_ascii=False),))
            con.commit()

        ok, err = False, ""
        try:
            c.run(skip=set(cycle["steps"]), on_done=step_done)
            ok = not c.step_errors
            err = "; ".join(c.step_errors)
            if ok:  # 한 바퀴 다 돌았다 → 다음엔 처음부터
                con.execute("DELETE FROM meta WHERE k='cycle'")
        except Exception as e:  # noqa: BLE001
            err = api.scrub(f"{type(e).__name__}: {e}")[:500]
        stats = {"calls": api.calls, **c.stats, "errors": c.errors}
        con.execute("UPDATE runs SET finished=?, ok=?, error=?, stats=? WHERE id=?",
                    (time.time(), int(ok), err[:1000], json.dumps(stats, ensure_ascii=False), rid))
        con.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", ("rev" if ok else "failed_rev", REV))
        con.commit()
        con.close()
        self.running, self.phase = False, ""

    CYCLE_MAX = 24 * 3600  # 이보다 오래된 바퀴는 버리고 처음부터

    def _cycle(self, con) -> dict:
        """수집 한 바퀴의 기록: 끝낸 단계들. 서버가 다시 켜져도(배포 등) 남은 단계부터 이어 한다 (2026-12).
        모으는 방법(REV)이 바뀌었거나 24시간이 지난 바퀴는 처음부터."""
        row = con.execute("SELECT v FROM meta WHERE k='cycle'").fetchone()
        cyc = json.loads(row[0]) if row else None
        if not cyc or cyc.get("rev") != REV or time.time() - cyc.get("started", 0) > self.CYCLE_MAX:
            cyc = {"rev": REV, "started": time.time(), "steps": []}
            con.execute("INSERT OR REPLACE INTO meta VALUES ('cycle', ?)", (json.dumps(cyc, ensure_ascii=False),))
            con.commit()
        return cyc

    def status(self) -> dict:
        """누구나 볼 수 있는 상태: 건수·최근 실행·파일·색인·점검 점수·유료 장부 (공개 법령 자료뿐, 비밀값 없음).
        길지 않게: 점검은 틀린 문항만 자세히 보여 준다."""
        out = {"configured": bool(self.oc), "running": self.running,
               "progress": {"phase": self.phase, "done": self.done, "total": self.total} if self.running else None}
        if not self.path.exists():
            return out
        con = connect(self.path)
        meta = lambda k: (lambda r: json.loads(r[0]) if r else None)(  # noqa: E731
            con.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone())
        out["docs"] = {KINDS.get(k, k): {"current": cur, "all": n} for k, n, cur in con.execute(
            "SELECT kind, COUNT(*), SUM(current) FROM docs GROUP BY kind")}
        out["units"] = {p: n for p, n in con.execute("SELECT part, COUNT(*) FROM units GROUP BY part")}
        out["runs"] = [{"started": _t(s), "finished": _t(f), "ok": bool(ok), "error": e,
                        "stats": json.loads(st) if st else None}
                       for s, f, ok, e, st in con.execute(
                           "SELECT started, finished, ok, error, stats FROM runs ORDER BY id DESC LIMIT 3")]
        cyc = meta("cycle")
        out["cycle"] = {"started": _t(cyc["started"]), "done_steps": cyc["steps"]} if cyc else None
        out["files"] = {f"{k or '?'}:{st}": n for k, st, n in con.execute(
            "SELECT kind, status, COUNT(*) FROM files GROUP BY kind, status ORDER BY 3 DESC")}
        out["file_problems"] = [{"link": lk, "kind": k, "status": st, "note": nt} for lk, k, st, nt in con.execute(
            "SELECT link, kind, status, note FROM files WHERE status != 'ok' AND rowid IN"
            " (SELECT MIN(rowid) FROM files GROUP BY kind, status, note) LIMIT 10")]
        idx = meta("index")
        if idx and idx.get("eval"):
            ev = idx["eval"]
            idx["eval"] = {"k": ev["k"], "score": ev["score"],
                           "rows": [{"q": r["q"], "ok": r["ok"], "top": r["top"][:1 if r["ok"] else 3]} for r in ev["rows"]]}
        out["index"] = idx
        ai_eval = meta("ai_eval")
        if ai_eval:
            ai_eval["rows"] = [r if not r.get("cite_ok") or r.get("status") != "answer"
                               else {"q": r["q"], "status": r["status"], "cite_ok": True, "used": r["used"][:1]}
                               for r in ai_eval["rows"]]
        out["ai_eval"] = ai_eval
        from hff import lawocr
        out["ocr_plan"] = lawocr.summary(meta("ocr_plan"))
        out["paid"] = self.ledger().history()
        con.close()
        return out


def _t(x) -> str | None:
    return time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(x + 9 * 3600)) if x else None  # 한국 시간
