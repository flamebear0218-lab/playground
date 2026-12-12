"""스캔 PDF 글자 읽기 시험: 가짜 AI(0원)와 시험용 빈 PDF."""
import io
from types import SimpleNamespace

import pypdf

from hff import law, lawocr
from test_law import FakeApi, routes

LINK = "https://www.law.go.kr/LSW/flDownload.do?flSeq=77"


def pdf(pages: int) -> bytes:
    w = pypdf.PdfWriter()
    for _ in range(pages):
        w.add_blank_page(100, 100)
    buf = io.BytesIO()
    w.write(buf)
    return buf.getvalue()


class FakeVision:
    def __init__(self):
        self.calls, self.pages = 0, []
        self.messages = self

    def create(self, **kw):
        self.calls += 1
        doc = kw["messages"][0]["content"][0]
        import base64
        n = len(pypdf.PdfReader(io.BytesIO(base64.b64decode(doc["source"]["data"]))).pages)
        self.pages.append(n)
        return SimpleNamespace(stop_reason="end_turn", usage=SimpleNamespace(input_tokens=2500 * n, output_tokens=1000 * n),
                               content=[SimpleNamespace(type="text", text=f"읽은 글 {self.calls}")])


def _runner(tmp_path, pages=7):
    api = FakeApi(routes())
    api.files = {LINK: pdf(pages)}
    p = tmp_path / "law.sqlite"
    r = law.Runner(p, "x", api=api)
    r.run_once()
    con = law.connect(p)
    con.execute("INSERT OR REPLACE INTO files VALUES (?, 'pdf', 'empty', 1, '', '', '1', 0)", (LINK,))
    con.commit()
    ai = FakeVision()
    r.ai_client = lambda: ai
    return r, ai


def test_ocr_reads_in_5_page_parts_once(tmp_path):
    r, ai = _runner(tmp_path)
    r.ocr_once()
    assert ai.pages == [5, 2]
    con = law.connect(r.path)
    kind, status, text = con.execute("SELECT kind, status, text FROM files WHERE link=?", (LINK,)).fetchone()
    assert (kind, status) == ("pdf-ocr", "ok") and text == "읽은 글 1\n\n읽은 글 2"
    st = r.status()
    assert st["ocr_plan"]["pages"] == 7 and st["paid"][0]["name"] == "스캔 PDF 글자 읽기"
    r.ocr_once()
    assert ai.calls == 2  # 두 번 안 돈다


def test_ocr_not_started_when_estimate_over_budget(tmp_path, monkeypatch):
    r, ai = _runner(tmp_path, pages=7)
    monkeypatch.setattr(law, "OCR_BUDGET", 5)  # 예상 7쪽 × 1.2원 = 8원 > 5원
    r.ocr_once()
    assert ai.calls == 0 and r.status()["ocr_plan"]["estimate_won"] == 8
    assert not r.ledger().done("스캔 PDF 글자 읽기", law.OCR_REV)  # 장부에 안 적힘 (예산을 올리면 그때 돈다)


def test_ocr_stops_at_budget(tmp_path, monkeypatch):
    r, ai = _runner(tmp_path, pages=7)
    monkeypatch.setattr(lawocr, "WON_PER_PAGE", 0.01)  # 예상은 싸게 잡혔지만
    monkeypatch.setattr(law, "OCR_BUDGET", 1)  # 실제로는 첫 5쪽에 약 4원 → 예산 넘음
    r.ocr_once()
    assert ai.calls == 1 and r.status()["paid"][0]["status"] == "budget_stop"


def test_ocr_resumes_after_restart_without_rereading_or_new_budget(tmp_path):
    r, ai = _runner(tmp_path, pages=7)
    other = "https://www.law.go.kr/LSW/flDownload.do?flSeq=78"
    api = r.api_factory()
    api.files[other] = pdf(3)
    con = law.connect(r.path)
    con.execute("INSERT OR REPLACE INTO files VALUES (?, 'pdf', 'empty', 1, '', '', '1', 0)", (other,))
    con.commit()
    # 첫 파일을 읽고 서버가 꺼진 상황: 장부에는 '시작'과 쓴 돈만, 첫 파일은 읽어서 저장됨
    run = r.ledger().claim("스캔 PDF 글자 읽기", law.OCR_REV, law.OCR_BUDGET, "")
    run.spend(10)
    con.execute("UPDATE files SET kind='pdf-ocr', status='ok', text='먼저 읽음' WHERE link=?", (LINK,))
    con.commit()
    r.ocr_once()  # 다시 켜짐 → 남은 파일(3쪽)만 이어서
    assert ai.pages == [3]
    h = r.status()["paid"][0]
    assert h["status"] == "done" and h["won"] > 10  # 쓴 돈은 이어서 센다
    r.ocr_once()
    assert ai.pages == [3]  # 끝난 뒤에는 다시 안 돈다
