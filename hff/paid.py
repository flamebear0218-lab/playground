"""유료 일(AI 점검·OCR 등)을 '판마다 딱 한 번'만 돌리는 장치 + 예산 상한.

- 시작하기 '전에' 장부(paid_runs)에 (이름, 판)을 적는다. 이미 적혀 있으면 돌지 않는다.
  → 도중에 서버가 꺼져도(배포·재시작) 다시 켜졌을 때 처음부터 또 돌아 돈이 두 번 나가는 일이 없다.
  (끊긴 일은 '중단됨'으로 남는다. 다시 돌리려면 판 번호를 올린다 = 사람이 정한다)
- 예산(원)을 넘으면 그 자리에서 멈추고 '예산 초과로 멈춤'으로 적는다.
- 장부는 상태 주소(/api/law/status)의 paid 칸에 보인다.
"""
from __future__ import annotations

import sqlite3
import time

SCHEMA = """CREATE TABLE IF NOT EXISTS paid_runs (name TEXT, rev TEXT, started REAL, finished REAL, status TEXT,
  won REAL DEFAULT 0, budget REAL, note TEXT, PRIMARY KEY (name, rev))"""


class OverBudget(Exception):
    pass


class PaidRun:
    """한 번의 유료 일. spend(원)로 쓴 돈을 더하고, 예산을 넘으면 OverBudget."""

    def __init__(self, ledger: "Ledger", name: str, rev: str, budget: float):
        self.ledger, self.name, self.rev, self.budget, self.won = ledger, name, rev, budget, 0.0

    def spend(self, won: float) -> None:
        self.won += won
        self.ledger._update(self.name, self.rev, won=self.won)
        if self.won > self.budget:
            raise OverBudget(f"예산 {self.budget:.0f}원을 넘어 멈춤 ({self.won:.1f}원)")


class Ledger:
    def __init__(self, con_factory):
        self.con_factory = con_factory  # 부를 때마다 새 연결 (일하는 줄이 달라도 안전하게)

    def _con(self) -> sqlite3.Connection:
        con = self.con_factory()
        con.execute(SCHEMA)
        return con

    def done(self, name: str, rev: str) -> bool:
        con = self._con()
        try:
            return con.execute("SELECT 1 FROM paid_runs WHERE name=? AND rev=?", (name, rev)).fetchone() is not None
        finally:
            con.close()

    def claim(self, name: str, rev: str, budget: float, note: str = "") -> PaidRun | None:
        """처음이면 장부에 적고 PaidRun을 준다. 이미 했거나(끊긴 것 포함) 누가 하고 있으면 None."""
        con = self._con()
        try:
            con.execute("INSERT INTO paid_runs (name, rev, started, status, budget, note) VALUES (?,?,?,?,?,?)",
                        (name, rev, time.time(), "running", budget, note))
            con.commit()
        except sqlite3.IntegrityError:
            return None
        finally:
            con.close()
        return PaidRun(self, name, rev, budget)

    def resume(self, name: str, rev: str) -> PaidRun | None:
        """서버 재시작으로 끊긴 일(시작만 적히고 끝나지 않음)을 이어 한다. 쓴 돈은 이어서 센다 → 예산 상한은 그대로.
        이어 할 수 있는 일에만 쓴다 (예: OCR — 이미 읽은 파일은 저장돼 있어 남은 것만 읽음)."""
        con = self._con()
        try:
            row = con.execute("SELECT won, budget FROM paid_runs WHERE name=? AND rev=? AND status='running'"
                              " AND finished IS NULL", (name, rev)).fetchone()
        finally:
            con.close()
        if row is None:
            return None
        run = PaidRun(self, name, rev, row[1])
        run.won = row[0] or 0.0
        return run

    def mark_done_before(self, name: str, rev: str, note: str) -> None:
        """이 장치가 생기기 전에 이미 한 일을 장부에 옮겨 적는다 (다시 돌지 않게)."""
        con = self._con()
        try:
            con.execute("INSERT OR IGNORE INTO paid_runs (name, rev, started, finished, status, budget, note)"
                        " VALUES (?,?,?,?,?,?,?)", (name, rev, time.time(), time.time(), "done", 0, note))
            con.commit()
        finally:
            con.close()

    def _update(self, name: str, rev: str, **kw) -> None:
        con = self._con()
        try:
            sets = ", ".join(f"{k}=?" for k in kw)
            con.execute(f"UPDATE paid_runs SET {sets} WHERE name=? AND rev=?", (*kw.values(), name, rev))
            con.commit()
        finally:
            con.close()

    def finish(self, run: PaidRun, status: str = "done", note: str = "") -> None:
        self._update(run.name, run.rev, finished=time.time(), status=status, won=round(run.won, 1),
                     **({"note": note} if note else {}))

    def history(self, limit: int = 10) -> list[dict]:
        con = self._con()
        try:
            rows = con.execute("SELECT name, rev, started, finished, status, won, budget, note FROM paid_runs"
                               " ORDER BY started DESC LIMIT ?", (limit,)).fetchall()
        finally:
            con.close()
        out = []
        for name, rev, st, fin, status, won, budget, note in rows:
            if status == "running" and fin is None:
                status = "running(진행 중이거나 서버 재시작으로 끊김 — 다시 돌지 않음)"
            out.append({"name": name, "rev": rev, "status": status, "won": won, "budget": budget, "note": note,
                        "started": _t(st), "finished": _t(fin)})
        return out


def _t(x) -> str | None:
    return time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(x + 9 * 3600)) if x else None
