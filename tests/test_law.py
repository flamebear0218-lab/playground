"""법령 수집기 시험: 가짜 법제처 응답(가이드의 필드 이름대로 만든 것)으로 읽기·저장·다시 받기를 확인한다."""
import json

import pytest

from hff import law, lawparse

LAW_BODY = {"법령": {
    "기본정보": {"법령ID": "1234", "법령명_한글": "건강기능식품에 관한 법률", "법종구분": {"content": "법률"},
              "소관부처": {"content": "식품의약품안전처"}, "시행일자": "20260101", "공포일자": "20250101"},
    "조문": {"조문단위": [
        {"조문번호": "1", "조문여부": "전문", "조문내용": "제1장 총칙"},
        {"조문번호": "3", "조문여부": "조문", "조문제목": "정의", "조문내용": "제3조(정의) 이 법에서 사용하는 용어의 뜻은 다음과 같다.",
         "항": {"호": [{"호번호": "1.", "호내용": "1. \"건강기능식품\"이란 ...",
                      "목": [{"목번호": "가.", "목내용": [["가. 첫째 목"]]}]},
                     {"호번호": "2.", "호내용": "2. \"기능성\"이란 ..."}]}},
        {"조문번호": "14", "조문가지번호": "2", "조문여부": "조문", "조문제목": "기준",
         "조문내용": "제14조의2(기준)", "항": [{"항번호": "①", "항내용": "① 첫째 항"}, {"항번호": "②", "항내용": "② <b>둘째</b> 항"}]},
    ]},
    "부칙": {"부칙단위": [{"부칙공포일자": "20250101", "부칙공포번호": "123", "부칙내용": [["부칙", "이 법은 공포한 날부터 시행한다."]]}]},
    "별표": {"별표단위": [{"별표번호": "000100", "별표가지번호": "00", "별표구분": "별표", "별표제목": "과태료의 부과기준",
                        "별표내용": [["1. 일반기준"], ["2. 개별기준"]], "별표서식PDF파일링크": "/LSW/flDownload.do?flSeq=1",
                        "별표서식파일링크": "/LSW/flDownload.do?flSeq=2"}]},
}}

ADMRUL_BODY = {"AdmRulService": {
    "행정규칙기본정보": {"행정규칙명": "건강기능식품의 기준 및 규격", "행정규칙종류": "고시", "소관부처명": "식품의약품안전처",
                   "시행일자": "20260301", "발령일자": "20260201", "발령번호": "제2026-1호"},
    "조문내용": ["제1조(목적) 이 고시는 ...", "제 2 조 (정의) 이 고시에서 ...", "별도 문단"],
    "부칙": {"부칙내용": ["부칙", "이 고시는 발령한 날부터 시행한다."]},
    "별표": {"별표단위": [{"별표번호": "1", "별표제목": "기능성 원료", "별표내용": "원료 목록"}]},
    "첨부파일": {"첨부파일명": ["서식.hwp", "고시 전문.hwp"], "첨부파일링크": ["/LSW/flDownload.do?flSeq=8", "/LSW/flDownload.do?flSeq=9"]},
}}

INTERP_BODY = {"CgmExpcService": {"법령해석일련번호": "77", "안건명": "식품 표시 관련", "안건번호": "26-0001",
                                  "해석일자": "20260105", "해석기관명": "식품의약품안전처",
                                  "질의요지": "질의입니다.", "회답": "회답입니다.", "이유": "이유입니다.", "관련법령": ""}}


def _list(box: str, item: str, rows: list, total=None):
    return {box: {"totalCnt": str(total if total is not None else len(rows)), "page": "1", item: rows}}


class FakeApi(law.Api):
    """서비스·target·쪽마다 정해 둔 응답을 돌려주고, 부른 기록을 남긴다."""

    def __init__(self, routes: dict, fail: set = frozenset()):
        super().__init__("SECRETOC", http=object(), pause=0)
        self.routes, self.fail, self.log = routes, fail, []
        self.files: dict = {}
        self.pages_web: dict = {}

    def web(self, url, data=None):
        self.log.append(("web", url))
        return self.pages_web.get(url, "") if data is None else self.pages_web.get(("POST", url), '{"list": []}')

    def download(self, url):
        self.log.append(("download", url))
        self.calls += 1
        if url in self.fail:
            raise law.LawError("연결 실패")
        return self.files.get(url, b"GIF89a")

    def get(self, service, **params):
        key = (service, params.get("target"), str(params.get("ID") or params.get("MST") or params.get("query") or ""))
        self.log.append(key)
        self.calls += 1
        if key in self.fail:
            raise law.LawError("SECRETOC 때문에 실패")
        for k in (key, key[:2]):
            if k in self.routes:
                v = self.routes[k]
                v = v(params) if callable(v) else v
                return v
        return {"Empty": {"totalCnt": "0"}}


def routes(law_mst="900", admrul_serial="2100"):
    law_row = {"법령일련번호": law_mst, "법령명한글": "건강기능식품에 관한 법률", "법령ID": "1234", "시행일자": "20260101",
               "공포일자": "20250101", "법령구분명": "법률", "소관부처명": "식품의약품안전처", "소관부처코드": "1471000"}
    other = {"법령일련번호": "1", "법령명한글": "식품산업진흥법", "법령ID": "55", "소관부처명": "농림축산식품부"}
    return {
        ("lawSearch", "eflaw", "건강기능"): _list("LawSearch", "law", [law_row]),
        ("lawSearch", "eflaw", "식품"): _list("LawSearch", "law", [law_row, other]),
        ("lawService", "eflaw", law_mst): LAW_BODY,
        ("lawService", "lsDelegated", law_mst): {"LawService": {"위임정보": [
            {"조문번호": "14", "위임행정규칙일련번호": "3300", "위임행정규칙제목": "다른 부처 고시"}]}},
        ("lawSearch", "admrul"): _list("AdmRulSearch", "admrul", [
            {"행정규칙일련번호": admrul_serial, "행정규칙명": "건강기능식품의 기준 및 규격", "행정규칙ID": "A1",
             "행정규칙종류": "고시", "소관부처명": "식품의약품안전처", "시행일자": "20260301"}]),
        ("lawService", "admrul"): ADMRUL_BODY,
        ("lawSearch", "mfdsCgmExpc"): _list("CgmExpcSearch", "cgmExpc", {"법령해석일련번호": "77", "안건명": "식품 표시 관련"}),
        ("lawService", "mfdsCgmExpc"): INTERP_BODY,
        ("lawSearch", "expc", "식품"): _list("Expc", "expc", [{"법령해석례일련번호": "500", "안건명": "식품 해석례"}]),
        ("lawService", "expc"): {"ExpcService": {"안건명": "식품 해석례", "질의요지": "요지", "회답": "답"}},
    }


def test_parse_law_articles_items_addenda_annex():
    meta, units = law.parse_law(LAW_BODY)
    assert meta["title"] == "건강기능식품에 관한 법률" and meta["effective"] == "20260101" and meta["sub"] == "법률"
    arts = [u for u in units if u[0] == "조문"]
    assert [u[1] for u in arts] == ["제3조(정의)", "제14조의2(기준)"]  # 장 제목(전문)은 단위가 아니다
    assert arts[0][2].splitlines() == ["제3조(정의) 이 법에서 사용하는 용어의 뜻은 다음과 같다.",
                                       "1. \"건강기능식품\"이란 ...", "가. 첫째 목", "2. \"기능성\"이란 ..."]
    assert "② 둘째 항" in arts[1][2]  # 태그는 지운다
    add = [u for u in units if u[0] == "부칙"][0]
    assert add[1] == "부칙 <20250101, 제123호>" and "공포한 날부터" in add[2]
    annex = [u for u in units if u[0] == "별표"][0]
    assert annex[1] == "[별표 1] 과태료의 부과기준" and annex[2] == "1. 일반기준\n2. 개별기준"
    assert annex[3] == "https://www.law.go.kr/LSW/flDownload.do?flSeq=2 https://www.law.go.kr/LSW/flDownload.do?flSeq=1"


def test_parse_admrul_splits_articles_and_attachments():
    meta, units = law.parse_admrul(ADMRUL_BODY)
    assert meta["title"] == "건강기능식품의 기준 및 규격" and meta["number"] == "제2026-1호"
    assert [u[1] for u in units if u[0] == "조문"] == ["제1조(목적)", "제2조(정의)", "본문"]
    assert [u[0] for u in units][-4:] == ["부칙", "별표", "첨부", "첨부"]  # 첨부파일 둘은 따로
    assert units[-1][3].endswith("flSeq=9") and units[-1][1] == "고시 전문.hwp" and units[-2][1] == "서식.hwp"


def test_admrul_items_get_their_own_lines_and_unnumbered_annex():
    j = {"AdmRulService": {"행정규칙기본정보": {"행정규칙명": "가"},
                           "조문내용": "제2조(적용범위) 다음 각 호와 같다.1. 수산동식물(조류를 말한다)2. 식품첨가물 제2조제1호 및 2023.8.10.",
                           "별표": {"별표단위": {"별표번호": "0000", "별표제목": "조치", "별표내용": "내용"}}}}
    _, units = law.parse_admrul(j)
    assert units[0][2].splitlines() == ["제2조(적용범위) 다음 각 호와 같다.", "1. 수산동식물(조류를 말한다)",
                                        "2. 식품첨가물 제2조제1호 및 2023.8.10."]
    assert units[1][1] == "[별표] 조치"


def test_article_text_starts_with_its_own_sentence_even_if_items_come_first():
    # 실제 법제처 응답에서 항이 조문내용보다 앞에 와서 머리말이 뒤로 밀렸던 실수 (2026-12)
    u = {"조문번호": "2", "조문여부": "조문", "조문제목": "정의", "항": {"호": [{"호내용": "1. 식품"}, {"호내용": "2. 기구"}]},
         "조문내용": "제2조(정의) 용어의 뜻은 다음과 같다."}
    _, units = law.parse_law({"법령": {"조문": {"조문단위": [u]}}})
    assert units[0][2].splitlines() == ["제2조(정의) 용어의 뜻은 다음과 같다.", "1. 식품", "2. 기구"]


def test_parse_interp_keeps_only_filled_parts():
    meta, units = law.parse_interp(INTERP_BODY)
    assert meta["number"] == "26-0001" and [u[1] for u in units] == ["질의요지", "회답", "이유"]


def test_list_rows_single_result_is_dict_and_total():
    assert law.list_rows(_list("X", "law", {"법령ID": "1"}, total="1,234")) == (1234, [{"법령ID": "1"}])
    assert law.list_rows({"아무것도": 1}) == (0, [])


def test_collect_end_to_end_then_skip_unchanged(tmp_path):
    api = FakeApi(routes())
    r = law.Runner(tmp_path / "law.sqlite", "SECRETOC", api=api)
    r.run_once()
    st = r.status()
    assert st["runs"][0]["ok"], st["runs"][0]
    assert st["docs"]["법령"] == {"current": 1, "all": 1}  # 농림부 법령은 뺀다
    assert st["docs"]["행정규칙"]["current"] == 2  # 식약처 고시 + 법령이 위임한 다른 부처 고시
    assert st["docs"]["식약처 법령해석"]["current"] == 1 and st["docs"]["법제처 법령해석례"]["current"] == 1
    assert st["units"]["조문"] >= 5 and "SECRETOC" not in json.dumps(st, ensure_ascii=False)

    first = len(api.log)
    r.run_once()  # 바뀐 것 없음 → 목록만 다시 보고 본문은 안 받는다
    bodies = [k for k in api.log[first:] if k[0] == "lawService" and k[1] != "lsDelegated"]
    assert bodies == []
    assert r.status()["runs"][0]["stats"]["law:그대로"] == 1


def test_changed_and_removed_docs(tmp_path):
    p = tmp_path / "law.sqlite"
    law.Runner(p, "x", api=FakeApi(routes())).run_once()
    rt = routes(admrul_serial="2200")  # 고시 개정 → 새 일련번호
    api = FakeApi(rt)
    law.Runner(p, "x", api=api).run_once()
    assert ("lawService", "admrul", "2200") in api.log
    con = law.connect(p)
    assert con.execute("SELECT serial FROM docs WHERE key='admrul:A1'").fetchone()[0] == "2200"
    rt[("lawSearch", "mfdsCgmExpc")] = _list("CgmExpcSearch", "cgmExpc", [])  # 목록에서 빠짐 → 현행 아님
    law.Runner(p, "x", api=FakeApi(rt)).run_once()
    assert con.execute("SELECT current FROM docs WHERE kind='mfds_expc'").fetchone()[0] == 0


def test_one_bad_doc_does_not_stop_the_rest_and_hides_oc(tmp_path):
    api = FakeApi(routes(), fail={("lawService", "eflaw", "900")})
    r = law.Runner(tmp_path / "law.sqlite", "SECRETOC", api=api)
    r.run_once()
    st = r.status()
    assert st["runs"][0]["ok"] and st["runs"][0]["stats"]["law:실패"] == 1
    assert st["docs"]["행정규칙"]["current"] >= 1
    assert "SECRETOC" not in json.dumps(st, ensure_ascii=False) and "***" in json.dumps(st, ensure_ascii=False)


def test_auth_failure_stops_and_is_reported(tmp_path, monkeypatch):
    class Denied(FakeApi):
        def get(self, service, **params):
            raise law.AuthError("사용자 정보 검증에 실패하였습니다.")
    r = law.Runner(tmp_path / "law.sqlite", "x", api=Denied({}))
    r.run_once()
    run = r.status()["runs"][0]
    assert not run["ok"] and "검증에 실패" in run["error"]
    assert not r.due()  # 실패 직후에는 바로 다시 하지 않는다 (1시간 뒤)
    monkeypatch.setattr(law, "REV", "고친판")
    assert r.due()  # 고친 코드가 올라오면 기다리지 않고 바로


def test_due_rules(tmp_path, monkeypatch):
    p = tmp_path / "law.sqlite"
    r = law.Runner(p, "x", api=FakeApi(routes()))
    assert r.due()  # 처음
    con = law.connect(p)
    con.execute("INSERT INTO runs (started) VALUES (?)", (__import__("time").time(),))  # 재시작으로 끊긴 실행
    con.commit()
    assert r.due()  # 끊긴 건 실패로 치지 않는다
    r.run_once()
    assert not r.due()  # 방금 성공
    monkeypatch.setattr(law, "REV", "다음")
    assert r.due()  # 모으는 방법이 바뀌면 바로 다시


def test_reparse_uses_stored_raw_without_network(tmp_path, monkeypatch):
    p = tmp_path / "law.sqlite"
    law.Runner(p, "x", api=FakeApi(routes())).run_once()
    con = law.connect(p)
    con.execute("DELETE FROM units")
    con.commit()
    monkeypatch.setattr(lawparse, "PARSER", "다음판")
    assert law.reparse(con) == 5  # 법령 1 + 고시 2 + 해석 2: 모두 다시 읽음
    assert law.reparse(con) == 0  # 두 번째는 할 것 없음
    assert con.execute("SELECT COUNT(*) FROM units").fetchone()[0] > 5


def test_api_detects_auth_error_and_non_json():
    class Resp:
        def __init__(self, text, code=200):
            self.text, self.status_code = text, code

    class Http:
        def __init__(self, resp):
            self.resp = resp

        def get(self, url, params):
            assert params["OC"] == "MYOC" and params["type"] == "JSON"
            return self.resp
    with pytest.raises(law.AuthError) as e:
        law.Api("MYOC", http=Http(Resp("MYOC: 사용자 정보 검증에 실패하였습니다.")), pause=0).get("lawSearch", target="eflaw")
    assert "MYOC" not in str(e.value)
    with pytest.raises(law.LawError):
        law.Api("MYOC", http=Http(Resp("<html>점검 중</html>")), pause=0).get("lawSearch", target="eflaw")
    # 긴 본문 속 '등록되지 않은'은 거절이 아니다 (실제로 고시 수집이 멈췄던 실수, 2026-12)
    for body in ({"AdmRulService": {"조문내용": "등록되지 않은 시설은 " + "가" * 3000}},
                 {"CgmExpcService": {"안건명": "수입신고", "회답": "등록되지 않은 해외업소는 미신청 상태로…"}}):  # 짧은 해석도
        j = law.Api("MYOC", http=Http(Resp(json.dumps(body, ensure_ascii=False))), pause=0).get("lawService", target="x")
        assert j == body
    with pytest.raises(law.AuthError):  # JSON으로 온 거절 안내
        law.Api("MYOC", http=Http(Resp('{"result": "사용자 정보 검증에 실패하였습니다.", "msg": "MYOC"}')), pause=0).get("lawSearch")
    j = law.Api("MYOC", http=Http(Resp('{"LawSearch": {"totalCnt": "0"}}')), pause=0).get("lawSearch", target="eflaw")
    assert j["LawSearch"]["totalCnt"] == "0"


def test_status_endpoint_is_public(tmp_path):
    from fastapi.testclient import TestClient
    from server.config import Settings
    from server.main import Ctx, create_app
    runner = law.Runner(tmp_path / "law.sqlite", "")
    s = Settings(google_client_id="x", google_client_secret="y")  # 로그인 켜져 있어도
    ctx = Ctx.__new__(Ctx)
    ctx.settings, ctx.law = s, runner
    c = TestClient(create_app(s, ctx=ctx))
    r = c.get("/api/law/status")
    assert r.status_code == 200 and r.json()["configured"] is False


def test_files_stage_extracts_text_once_and_retries_errors(tmp_path):
    from test_docfile import hwpx
    p = tmp_path / "law.sqlite"
    hwp_link, gif_link = "https://www.law.go.kr/LSW/flDownload.do?flSeq=9", "https://www.law.go.kr/LSW/flDownload.do?flSeq=8"
    api = FakeApi(routes(), fail={gif_link})
    api.files = {hwp_link: hwpx(["고시 전문 내용"])}
    law.Runner(p, "x", api=api).run_once()
    st = law.Runner(p, "x").status()
    assert st["files"] == {"hwpx:ok": 1, "?:error": 1}
    con = law.connect(p)
    assert con.execute("SELECT text FROM files WHERE link=?", (hwp_link,)).fetchone()[0].startswith("고시 전문 내용")
    # 별표는 글이 이미 있어서 파일을 받지 않는다
    assert not any("flSeq=1" == k[1][-7:] for k in api.log if k[0] == "download")

    api2 = FakeApi(routes())  # 다음 실행: 성공한 것은 건너뛰고 실패한 것만 다시
    law.Runner(p, "x", api=api2).run_once()
    assert [k[1] for k in api2.log if k[0] == "download"] == [gif_link]
    assert law.Runner(p, "x").status()["files"] == {"hwpx:ok": 1, "image:skip": 1}


def test_annex_without_text_tries_hwp_first_then_pdf(tmp_path):
    from test_docfile import hwpx
    rt = routes()
    body = json.loads(json.dumps(ADMRUL_BODY))
    body["AdmRulService"]["별표"]["별표단위"] = [{"별표번호": "2", "별표제목": "그림 별표", "별표내용": "",
                                                 "별표서식파일링크": "/f?hwp", "별표서식PDF파일링크": "/f?pdf"},
                                                {"별표번호": "3", "별표제목": "한글 별표", "별표내용": "",
                                                 "별표서식파일링크": "/f?hwp3", "별표서식PDF파일링크": "/f?pdf3"}]
    rt[("lawService", "admrul")] = body
    api = FakeApi(rt)
    W = "https://www.law.go.kr"
    api.files = {W + "/f?hwp": b"GIF89a", W + "/f?pdf": hwpx(["PDF 대신"]), W + "/f?hwp3": hwpx(["한글로 읽음"])}
    p = tmp_path / "law.sqlite"
    law.Runner(p, "x", api=api).run_once()
    got = [k[1][len(W):] for k in api.log if k[0] == "download" and "/f?" in k[1]]
    assert got == ["/f?hwp", "/f?pdf", "/f?hwp3"]  # 한글이 되면 PDF는 받지 않는다
    api2 = FakeApi(rt)
    law.Runner(p, "x", api=api2).run_once()
    assert not [k for k in api2.log if k[0] == "download" and "/f?" in k[1]]  # 다음 날엔 다시 안 받는다


def test_annex_read_from_pdf_earlier_gets_one_try_with_hwp(tmp_path):
    from test_docfile import hwpx
    p = tmp_path / "law.sqlite"
    api = FakeApi(routes())
    law.Runner(p, "x", api=api).run_once()
    con = law.connect(p)
    hwp, pdf = "https://x/hwp", "https://x/pdf"
    con.execute("INSERT INTO units VALUES ('admrul:A1', 99, '별표', '[별표 9]', '', ?)", (f"{hwp} {pdf}",))
    con.execute("INSERT INTO files VALUES (?, 'pdf', 'ok', 1, 'PDF 글', '', '1', 0)", (pdf,))
    con.commit()
    c = law.Collector(con, FakeApi(routes()))
    c.api.files = {hwp: hwpx(["한글 글"])}
    c.files()
    assert ("download", hwp) in c.api.log and ("download", pdf) not in c.api.log
    c2 = law.Collector(con, FakeApi(routes()))
    c2.files()
    assert not [k for k in c2.api.log if k[0] == "download"]


def test_one_unsavable_file_does_not_stop_the_stage(tmp_path, monkeypatch):
    from hff import docfile
    p = tmp_path / "law.sqlite"
    api = FakeApi(routes())
    law.Runner(p, "x", api=api).run_once()
    con = law.connect(p)
    con.execute("DELETE FROM files")
    con.commit()
    monkeypatch.setattr(docfile, "extract", lambda data: ("hwp", "깨진\ud800글자"))  # 저장 못 하는 글자
    c = law.Collector(con, FakeApi(routes()))
    c.files()
    assert c.stats["파일:error"] == 2 and c.step_errors == []


def test_failure_of_old_code_does_not_block_fixed_code(tmp_path, monkeypatch):
    class Denied(FakeApi):
        def get(self, service, **params):
            raise law.AuthError("사용자 정보 검증에 실패하였습니다.")
    p = tmp_path / "law.sqlite"
    law.Runner(p, "x", api=Denied({})).run_once()  # 옛 코드로 실패
    monkeypatch.setattr(law, "REV", "고친판")
    r = law.Runner(p, "x", api=FakeApi(routes()))
    con = law.connect(p)  # 고친 코드로 시작했다가 서버 재시작으로 끊김
    con.execute("INSERT INTO runs (started) VALUES (?)", (__import__("time").time(),))
    con.execute("INSERT OR REPLACE INTO meta VALUES ('tried_rev', '고친판')")
    con.commit()
    assert r.due()  # 옛 코드의 실패 때문에 기다리지 않는다


def test_delegated_rule_uses_current_version_and_is_not_duplicated(tmp_path):
    rt = routes()
    # 법령이 맡긴 고시 둘: 하나는 식약처 목록에 이미 있는 고시의 옛 판, 하나는 다른 부처 고시(옛 판 번호)
    rt[("lawService", "lsDelegated", "900")] = {"LawService": {"위임정보": [
        {"조문번호": "14", "위임행정규칙일련번호": "1999", "위임행정규칙제목": "건강기능식품의 기준 및 규격"},
        {"조문번호": "15", "위임행정규칙일련번호": "3300", "위임행정규칙제목": "다른 부처 고시"}]}}
    rt[("lawSearch", "admrul", "다른 부처 고시")] = _list("AdmRulSearch", "admrul", [
        {"행정규칙일련번호": "3400", "행정규칙명": "다른 부처 고시", "행정규칙ID": "B7", "소관부처명": "농림축산식품부"}])
    api = FakeApi(rt)
    p = tmp_path / "law.sqlite"
    law.Runner(p, "x", api=api).run_once()
    con = law.connect(p)
    keys = sorted(k for (k,) in con.execute("SELECT key FROM docs WHERE kind='admrul' AND current=1"))
    assert keys == ["admrul:A1", "admrul:B7"]  # 옛 판 1999는 따로 저장되지 않는다
    assert ("lawService", "admrul", "3400") in api.log and ("lawService", "admrul", "3300") not in api.log


def test_restart_resumes_unfinished_cycle(tmp_path):
    p = tmp_path / "law.sqlite"
    r = law.Runner(p, "x", api=FakeApi(routes()))
    orig = law.Collector.files
    law.Collector.files = lambda self: (_ for _ in ()).throw(KeyboardInterrupt())  # 파일 단계 도중 서버가 꺼진 것처럼
    try:
        try:
            r.run_once()
        except KeyboardInterrupt:
            pass
    finally:
        law.Collector.files = orig
        r.running = False
    assert r.status()["cycle"]["done_steps"] == ["법령·고시", "해석", "안내서"]
    api2 = FakeApi(routes())
    law.Runner(p, "x", api=api2).run_once()  # 다시 켜짐 → 파일 단계만
    assert not [k for k in api2.log if k[0] == "lawSearch"]  # 목록을 처음부터 다시 보지 않는다
    assert any(k[0] == "download" for k in api2.log)
    st = law.Runner(p, "x").status()
    assert st["runs"][0]["ok"] and st["cycle"] is None and st["runs"][0]["stats"]["건너뜀:법령·고시"] == 1
    api3 = FakeApi(routes())
    law.Runner(p, "x", api=api3).run_once()  # 바퀴가 끝났으니 다음은 처음부터
    assert any(k[0] == "lawSearch" for k in api3.log)
