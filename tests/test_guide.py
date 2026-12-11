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


def _http():
    return FakeHttp({"https://www.mfds.go.kr/index.do": MAIN,
                     "https://www.mfds.go.kr/brd/m_1060/list.do": BOARD,
                     "https://www.mfds.go.kr/robots.txt": "User-agent: *\nDisallow: /brd/m_99/"})


def test_first_round_follows_same_site_boards_and_respects_robots(monkeypatch):
    monkeypatch.setattr(guide, "DETAIL", [])
    monkeypatch.setattr(guide, "START", ["https://www.mfds.go.kr/index.do"])
    http = _http()
    main, board, hidden = guide.probe(http, pause=0)
    assert main["title"] == "식약처" and len(main["boards"]) == 2  # 남의 누리집은 빼고
    assert board["sample"] == ["식품 표시 안내서 | https://www.mfds.go.kr/brd/m_1060/view.do?seq=1"]
    assert board["files"][0].startswith("첨부.hwp")
    assert hidden["status"] == "robots 금지" and "https://www.mfds.go.kr/brd/m_99/list.do" not in http.got


def test_detail_round_records_links_and_text_without_following(monkeypatch):
    monkeypatch.setattr(guide, "DETAIL", ["https://www.mfds.go.kr/brd/m_1060/list.do"])
    [rec] = guide.probe(_http(), pause=0)
    assert "식품 표시 안내서" in rec["text"] and len(rec["links"]) == 3


def test_probe_runs_once_per_rev_and_shows_in_status(tmp_path, monkeypatch):
    monkeypatch.setattr(guide, "START", ["https://www.mfds.go.kr/index.do"])
    monkeypatch.setattr(guide, "probe", lambda http, pause=1.5: [{"url": "u", "status": 200}])
    r = law.Runner(tmp_path / "law.sqlite", "x")
    r.probe_once(http=object())
    assert r.status()["probe"]["pages"] == [{"url": "u", "status": 200}]
    monkeypatch.setattr(guide, "probe", lambda http, pause=1.5: 1 / 0)
    r.probe_once(http=object())  # 같은 판이면 다시 안 한다 (오류 안 남)


LIST1 = """<div class="bbs_list01"><ul><li><div class="num"> 2 </div><div class="center_column">
<a href="./view.do?seq=11&amp;page=1" class="title" title="자세히보기"> 건강기능식품 표시기준 해설서 </a>
<div class="winfo"><p> 등록번호 | 안내서-0100-03 </p></div><ul class="bbs_file_list"><li>
<div class="bbs_file_list_header"><span>표시기준 해설서(민원인안내서).pdf</span></div><div class="bbs_file_list_icons">
<a href="#" onclick="x">미리보기</a><a href="./down.do?brd_id=data0011&amp;seq=11&amp;data_tp=A&amp;file_seq=1">다운받기</a>
</div></li></ul></div><div class="right_column">2026-12-01</div></li>
<li><div class="num"> 1 </div><div class="center_column"><a href="./view.do?seq=10&amp;page=1" class="title"> 화장품 회수 지침 </a>
<div class="winfo"><p> 등록번호 | </p></div></div><div class="right_column">2026-11-01</div></li></ul></div>"""


def test_mfds_list_items():
    a, b = guide.mfds_items(LIST1)
    assert a == {"seq": "11", "title": "건강기능식품 표시기준 해설서", "number": "안내서-0100-03", "date": "2026-12-01",
                 "files": [("표시기준 해설서(민원인안내서).pdf", "./down.do?brd_id=data0011&seq=11&data_tp=A&file_seq=1")]}
    assert b["files"] == [] and b["number"] == ""


def test_food_filter():
    assert guide.is_food("건강기능식품 표시기준 해설서")
    assert guide.is_food("자주하는 질문집(식품 영업)")
    assert not guide.is_food("화장품 회수 지침")
    assert not guide.is_food("식품의약품안전처 의약품 GMP 지침")  # 기관 이름 속 '식품'은 안 셈
    assert not guide.is_food("의료기기 표시 기재 안내")


def test_collect_guides_and_fsk(tmp_path):
    import json
    from test_law import FakeApi, routes
    api = FakeApi(routes())
    api.pages_web = {
        "https://www.mfds.go.kr/brd/m_1060/list.do?page=1": LIST1,
        "https://www.mfds.go.kr/brd/m_1060/list.do?page=2": LIST1,  # 같은 글만 → 끝
        "https://www.foodsafetykorea.go.kr/portal/board/board.do?menu_grp=MENU_NEW04&menu_no=4108":
            '<form name="baseForm"><input type="hidden" name="bbs_no" value="bbs001"/></form>',
        ("POST", "https://www.foodsafetykorea.go.kr/portal/board/boardList.do"):
            json.dumps({"total_cnt": 1, "list": [{"ntctxt_no": 7, "titl": "품목제조보고 시 원료", "ctgrynm": "품목제조보고",
                                                  "cret_dtm": "2026.10.01", "faq_inquiry_content": "원료 순서?",
                                                  "faq_answer_content": "함량 순서입니다.<br>많은 것부터.",
                                                  "manufacture_titl": "", "cn": ""}]}),
    }
    r = law.Runner(tmp_path / "law.sqlite", "x", api=api)
    r.run_once()
    st = r.status()
    assert st["runs"][0]["ok"], st["runs"][0]
    assert st["docs"]["식약처 안내서·지침"]["current"] == 1  # 화장품 지침은 빼고
    assert st["docs"]["식품안전나라 유권해석"]["current"] == 1
    con = law.connect(tmp_path / "law.sqlite")
    link = con.execute("SELECT link FROM units WHERE key='guide:m_1060:11'").fetchone()[0]
    assert link == "https://www.mfds.go.kr/brd/m_1060/down.do?brd_id=data0011&seq=11&data_tp=A&file_seq=1"
    assert ("download", link) in api.log  # 파일 단계가 첨부 글자를 뽑는다
    text = con.execute("SELECT text FROM units WHERE key='fsk_qa:7'").fetchone()[0]
    assert text == "질의: 원료 순서?\n답변: 함량 순서입니다.\n많은 것부터."
    assert not [k for k in api.log if k[0] == "web" and "boardDetail" in k[1]]  # 상세 화면은 안 연다
    api2 = FakeApi(routes())
    api2.pages_web = api.pages_web
    law.Runner(tmp_path / "law.sqlite", "x", api=api2).run_once()
    assert law.Runner(tmp_path / "law.sqlite", "x").status()["runs"][0]["stats"]["fsk_qa:그대로"] == 1
