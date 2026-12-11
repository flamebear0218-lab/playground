"""식약처 누리집 정찰 시험: 가짜 누리집 (실제 식약처 화면 아님)."""
from hff import guide, law


class R:
    def __init__(self, text, url, code=200):
        self.text, self.url, self.status_code = text, url, code


class FakeHttp:
    def __init__(self, pages):
        self.pages, self.got = pages, []

    def get(self, url, **kw):
        self.got.append(url)
        if url in self.pages:
            return R(self.pages[url], url)
        return R("", url, 404)


MAIN = """<html><title>식약처</title><a href="/brd/m_1060/list.do">안내서</a>
<a href='javascript:void(0)'>x</a><a href="https://other.example/brd/m_1/list.do">남의 누리집</a>
<a href="/brd/m_99/list.do">비공개</a></html>"""
BOARD = """<title>안내서·지침</title><a href="/brd/m_1060/view.do?seq=1">식품 표시 안내서</a>
<a href="/cmm/fms/FileDown.do?atchFileId=A">첨부.hwp</a><a href="/brd/m_1060/list.do?page=2">2</a>"""


def test_probe_follows_same_site_boards_and_respects_robots(monkeypatch):
    monkeypatch.setattr(guide, "START", ["https://www.mfds.go.kr/index.do"])
    http = FakeHttp({"https://www.mfds.go.kr/index.do": MAIN,
                     "https://www.mfds.go.kr/brd/m_1060/list.do": BOARD,
                     "https://www.mfds.go.kr/robots.txt": "User-agent: *\nDisallow: /brd/m_99/"})
    pages = guide.probe(http, pause=0)
    main, board, hidden = pages
    assert main["title"] == "식약처" and len(main["boards"]) == 2  # 남의 누리집은 빼고
    assert board["sample"] == ["식품 표시 안내서 | https://www.mfds.go.kr/brd/m_1060/view.do?seq=1"]
    assert board["files"][0].startswith("첨부.hwp")
    assert hidden["status"] == "robots 금지" and "https://www.mfds.go.kr/brd/m_99/list.do" not in http.got


def test_probe_runs_once_per_rev_and_shows_in_status(tmp_path, monkeypatch):
    monkeypatch.setattr(guide, "START", ["https://www.mfds.go.kr/index.do"])
    monkeypatch.setattr(guide, "probe", lambda http, pause=1.5: [{"url": "u", "status": 200}])
    r = law.Runner(tmp_path / "law.sqlite", "x")
    r.probe_once(http=object())
    assert r.status()["probe"]["pages"] == [{"url": "u", "status": 200}]
    monkeypatch.setattr(guide, "probe", lambda http, pause=1.5: 1 / 0)
    r.probe_once(http=object())  # 같은 판이면 다시 안 한다 (오류 안 남)
