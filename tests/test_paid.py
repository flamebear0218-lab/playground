"""유료 일 '한 번만' 장치 시험: 돈이 두 번 나가지 않는지, 예산을 넘으면 멈추는지."""
import sqlite3

import pytest

from hff import paid


def _ledger(tmp_path):
    return paid.Ledger(lambda: sqlite3.connect(tmp_path / "l.sqlite"))


def test_claim_once_per_rev(tmp_path):
    led = _ledger(tmp_path)
    run = led.claim("AI 답 점검", "1", budget=100)
    assert run is not None
    assert led.claim("AI 답 점검", "1", budget=100) is None  # 같은 판은 두 번 안 돈다
    led.finish(run)
    assert led.claim("AI 답 점검", "2", budget=100) is not None  # 판을 올리면 돈다


def test_crash_midway_does_not_run_again(tmp_path):
    run = _ledger(tmp_path).claim("OCR", "1", budget=500)  # 시작하고 끝내지 못한 채 서버가 꺼짐
    run.spend(120)
    led = _ledger(tmp_path)  # 다시 켜짐
    assert led.claim("OCR", "1", budget=500) is None
    h = led.history()[0]
    assert h["won"] == 120 and h["status"].startswith("running(") and "다시 돌지 않음" in h["status"]


def test_budget_stop(tmp_path):
    led = _ledger(tmp_path)
    run = led.claim("AI 답 점검", "1", budget=10)
    run.spend(6)
    with pytest.raises(paid.OverBudget):
        run.spend(6)
    led.finish(run, "budget_stop")
    assert led.history()[0]["status"] == "budget_stop" and led.history()[0]["won"] == 12


def test_mark_done_before(tmp_path):
    led = _ledger(tmp_path)
    led.mark_done_before("AI 답 점검", "1", "예전 기록")
    assert led.done("AI 답 점검", "1") and led.claim("AI 답 점검", "1", 100) is None
