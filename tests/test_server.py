"""정답지 시험: 새 서버(FastAPI) — 검색·상세·통합검색·AI(가짜, 비용 0원)·로그인 권한·관리 비밀번호."""
import json
import lzma
import sqlite3
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from conftest import _p
from hff import food
from hff.store import LocalStore
from server.config import Settings
from server.data import AiCache, FoodData, HffData, Vocab
from server.main import Ctx, create_app


class FakeAI:
    """messages.create를 흉내 낸다. 부른 횟수를 센다."""

    def __init__(self):
        self.calls = 0
        self.messages = self
        self.beta = self

    def create(self, **kw):
        self.calls += 1
        first = kw["messages"][0]["content"].split("\n")[1]
        body = {"status": "answer", "answer": "시험 답", "used": [first.split(" ")[0], "E99"]}
        return SimpleNamespace(stop_reason="end_turn", model=kw["model"],
                               usage=SimpleNamespace(input_tokens=1000, output_tokens=100),
                               content=[SimpleNamespace(type="text", text=json.dumps(body, ensure_ascii=False))])


@pytest.fixture(scope="module")
def data(tmp_path_factory):
    import build_db
    d = tmp_path_factory.mktemp("srv")
    products = [
        _p("P1", "장건강 올리고", raw="프로바이오틱스, 자일로올리고당 분말(제2009-80호)", company="가나다(주)"),
        _p("P2", "최근 홍삼", date="20260101", raw="홍삼농축액", func="면역력 증진"),
        _p("P3", "예전 홍삼", date="20100101", raw="홍삼농축액", company="가나다(주)"),
    ]
    recognized = [{"HF_FNCLTY_MTRAL_RCOGN_NO": "제2009-80호", "APLC_RAWMTRL_NM": "자일로올리고당",
                   "FNCLTY_CN": "장 건강에 도움", "DAY_INTK_CN": "12 g", "BSSH_NM": "원료회사", "PRMS_DT": "20090101"}]
    notified = [{"PRDCT_NM": "프로바이오틱스", "PRIMARY_FNCLTY": "유산균 증식", "DAY_INTK_LOWLIMIT": "100000000",
                 "DAY_INTK_HIGHLIMIT": "10000000000", "INTK_UNIT": "CFU"},
                {"PRDCT_NM": "홍삼", "PRIMARY_FNCLTY": "면역력 증진", "DAY_INTK_LOWLIMIT": "2.4",
                 "DAY_INTK_HIGHLIMIT": "80", "INTK_UNIT": "mg"}]
    build_db.build({"I0030": products, "I-0040": recognized, "I-0050": [], "I2710": notified, "I0960": []},
                   d / "built.sqlite")
    xz = d / "hff.sqlite.xz"
    xz.write_bytes(lzma.compress((d / "built.sqlite").read_bytes()))
    vocab = Vocab()
    hff = HffData(xz, d / "hff.sqlite", vocab_store=vocab, gram_background=False)
    fdb = d / "food.sqlite"
    con = sqlite3.connect(fdb)
    food.create(con)
    food.upsert_products(con, [{"PRDLST_REPORT_NO": "F1", "PRDLST_NM": "홍삼 캔디", "BSSH_NM": "과자회사",
                                "PRDLST_DCNM": "캔디류", "PRMS_DT": "20250101"}])
    con.commit()
    con.close()
    (d / "food.version").write_text("v1")
    fd = FoodData(d / "food.version", fdb, vocab_store=vocab, download=False)
    return hff, fd, d


def make_client(data, ai=None, ai_cache_path=None, law_runner=None, **settings) -> TestClient:
    hff, fd, d = data
    s = Settings(**settings)
    n = len(list(d.iterdir()))
    store = LocalStore(d / f"store_{n}")
    cache = AiCache(ai_cache_path or d / f"ai_{n}.sqlite")  # 시험마다 새 AI 답 보관함
    ctx = Ctx(s, hff_data=hff, food_data=fd, store=store, ai_client=ai, ai_cache=cache, law_runner=law_runner)
    return TestClient(create_app(ctx=ctx))


@pytest.fixture()
def client(data):
    return make_client(data)  # 로그인 설정 없음 → 누구나 (내 컴퓨터 시험 모드)


def _search(client, table, *conds):
    params = [x for f, q in conds for x in (("f", f), ("q", q))]
    return client.get(f"/api/search/{table}", params=params)


def test_search_returns_light_rows_newest_first(client):
    r = _search(client, "products", ("원재료", "홍삼")).json()
    assert r["status"] == "ok" and r["total"] == 2 and r["total_all"] == 3
    assert [x["name"] for x in r["rows"]] == ["최근 홍삼", "예전 홍삼"]
    assert set(r["rows"][0]) == {"_id", "name", "company", "shape", "category", "permit_date"}  # 목록 칸만
    assert "홍삼" in r["words"]


def test_search_rejects_unknown_field_and_table(client):
    assert _search(client, "products", ("없는기준", "홍삼")).status_code == 400
    assert _search(client, "nope", ("전체", "홍삼")).status_code == 404
    assert _search(client, "products", ("전체", " , ")).json() == {"status": "empty"}


def test_detail_links_product_to_recognized_and_notified(client):
    rid = _search(client, "products", ("제품명", "장건강")).json()["rows"][0]["_id"]
    d = client.get(f"/api/detail/products/{rid}").json()
    assert not any(k.startswith("s_") or k == "search_text" for k in d["row"])  # 검색용 사본 칸은 안 보낸다
    assert d["company_go"] == {"table": "products", "field": "업소명", "value": "가나다(주)"}
    by_raw = {x["raw"]: x for x in d["raw_info"]}
    assert by_raw["프로바이오틱스"]["go"] == {"table": "notified", "field": "원료명", "value": "프로바이오틱스"}
    assert by_raw["프로바이오틱스"]["lines"][0]["intake"] == "100,000,000 ~ 10,000,000,000 CFU"
    assert by_raw["자일로올리고당 분말(제2009-80호)"]["go"] == {"table": "recognized", "field": "인정번호",
                                                         "value": "2009-80"}


def test_detail_of_material_counts_products(client):
    rid = _search(client, "recognized", ("인정번호", "2009-80")).json()["rows"][0]["_id"]
    d = client.get(f"/api/detail/recognized/{rid}").json()
    assert d["users"]["count"] == 1 and d["users"]["go"]["value"] == "2009-80"
    nid = _search(client, "notified", ("원료명", "홍삼")).json()["rows"][0]["_id"]
    n = client.get(f"/api/detail/notified/{nid}").json()
    assert n["users"]["count"] == 2 and n["row"]["intake"] == "2.4 ~ 80 mg"
    assert client.get("/api/detail/products/99999").status_code == 404


def test_foods_search_and_home(client):
    r = _search(client, "foods", ("전체", "홍삼")).json()
    assert r["total"] == 1 and r["rows"][0]["name"] == "홍삼 캔디"
    h = client.get("/api/home", params={"q": "홍삼"}).json()
    assert {g["table"]: g["total"] for g in h["groups"]} == {"products": 2, "foods": 1, "notified": 1}
    assert h["is_question"] is False


def test_home_question_searches_extracted_terms(client):
    h = client.get("/api/home", params={"q": "홍삼농축액 들어간 제품 알려줘"}).json()
    assert h["is_question"] and h["search_q"] == "홍삼농축액"


def test_export_csv_uses_screen_labels(client):
    r = client.get("/api/export/notified", params={"f": "원료명", "q": "홍삼"})
    text = r.content.decode("utf-8-sig")
    assert text.splitlines()[0].startswith("원료명,1일 섭취량")   # 고시형 원료의 name은 '제품명'이 아니라 '원료명'
    assert "filename*=UTF-8''" in r.headers["content-disposition"]


def test_vocab_and_meta(client):
    m = client.get("/api/meta").json()
    assert m["tabs"]["products"]["vocab"]["원재료"] == "p_raw" and "p_raw" in m["vocab"] and "home" in m["vocab"]
    assert m["ai_on"] is False and m["food"]["status"] == "ready"
    words = client.get("/api/vocab/home").json()
    assert "홍삼농축액" in words and "프로바이오틱스" in words


def test_ai_answer_cached_and_drops_unknown_evidence(data):
    fake = FakeAI()
    c = make_client(data, ai=fake)
    a = c.post("/api/ai", json={"q": "홍삼 섭취량이 얼마야?"}).json()
    assert a["status"] == "answer" and len(a["used"]) == 1   # 받지 않은 근거 번호(E99)는 버린다
    assert "cost" not in a                                    # 비용 표시는 관리자에게만
    b = c.post("/api/ai", json={"q": "홍삼  섭취량이 얼마야?"}).json()  # 띄어쓰기만 다른 같은 질문
    assert b["cached"] and fake.calls == 1                     # 다시 묻지 않는다 (비용 0원)
    d = c.post("/api/ai", json={"q": "홍삼 섭취량이 얼마야?", "detail": True}).json()
    assert d["detail"] and fake.calls == 2 and d["detail_name"] == "Sonnet"


def test_ai_daily_limit(data):
    fake = FakeAI()
    c = make_client(data, ai=fake, ai_daily_limit=1)
    assert c.post("/api/ai", json={"q": "홍삼 뭐야?"}).json()["status"] == "answer"
    assert c.post("/api/ai", json={"q": "프로바이오틱스 뭐야?"}).json()["status"] == "limit"
    assert fake.calls == 1


def test_ai_off_without_key(client):
    assert client.post("/api/ai", json={"q": "홍삼 뭐야?"}).status_code == 503


def test_login_required_when_google_login_on(data):
    c = make_client(data, google_client_id="x", google_client_secret="y")
    me = c.get("/api/me").json()
    assert me["auth_on"] and not me["logged_in"]
    assert _search(c, "products", ("전체", "홍삼")).status_code == 401
    assert c.get("/api/stats").status_code == 401


def test_not_allowed_user_is_denied_and_can_request(data):
    c = make_client(data, dev_user="guest@x.com", admins=["boss@x.com"])
    assert c.get("/api/me").json()["role"] is None
    assert _search(c, "products", ("전체", "홍삼")).status_code == 403
    assert c.post("/api/access-request").json() == {"ok": True}


def test_admin_needs_password_then_manages_users(data):
    c = make_client(data, dev_user="boss@x.com", admins=["boss@x.com"], admin_password="pw")
    assert c.get("/api/admin/users").status_code == 423          # 비밀번호 확인 전
    assert c.post("/api/admin/unlock", json={"password": "틀림"}).status_code == 400
    assert c.post("/api/admin/unlock", json={"password": "pw"}).status_code == 200
    assert c.post("/api/admin/users", json={"email": "Mate@X.com", "role": "user", "memo": "품질팀"}).json()["ok"]
    users = c.get("/api/admin/users").json()["users"]
    assert [u["email"] for u in users] == ["mate@x.com"]
    assert c.post("/api/admin/users", json={"email": "이메일아님", "role": "user"}).status_code == 400


def test_user_cannot_open_admin(data):
    hff, fd, d = data
    store = LocalStore(d / "store_user")
    from hff import access
    access.add_user(store, "mate@x.com", "user", "", by="boss@x.com")
    ctx = Ctx(Settings(dev_user="mate@x.com", admin_password="pw"), hff_data=hff, food_data=fd, store=store,
              ai_cache=AiCache(d / "ai_user.sqlite"))
    c = TestClient(create_app(ctx=ctx))
    assert c.get("/api/me").json()["role"] == "user"
    assert _search(c, "products", ("전체", "홍삼")).status_code == 200
    assert c.post("/api/admin/unlock", json={"password": "pw"}).status_code == 403
    assert c.get("/api/admin/users").status_code == 403


def test_unknown_api_path_is_404_not_page(client):
    assert client.get("/api/없는주소").status_code == 404


def test_page_paths_accept_head(client):
    """감시 도구는 HEAD로 '살아 있니?'를 묻는다 → 405(허용 안 함)가 아니어야 한다."""
    assert client.head("/products").status_code != 405


def test_ai_unlimited_by_default(data):
    """기본 설정은 상한 없음 → 화면에 '남은 횟수'를 보이지 않게 left는 None."""
    fake = FakeAI()
    c = make_client(data, ai=fake)
    answers = [c.post("/api/ai", json={"q": f"홍삼 {i}번째 질문 뭐야?"}).json() for i in range(3)]
    assert all(a["status"] == "answer" and a["left"] is None for a in answers) and fake.calls == 3


def test_ai_answers_survive_server_restart(data, tmp_path):
    """AI 답은 파일에 보관 → 서버를 다시 켜도(코드 업데이트) 같은 질문은 다시 묻지 않는다 (비용 0원)."""
    path = tmp_path / "ai_cache.sqlite"
    first = FakeAI()
    a = make_client(data, ai=first, ai_cache_path=path).post("/api/ai", json={"q": "홍삼 섭취량이 얼마야?"}).json()
    second = FakeAI()  # 다시 켠 서버
    b = make_client(data, ai=second, ai_cache_path=path).post("/api/ai", json={"q": "홍삼 섭취량이 얼마야?"}).json()
    assert first.calls == 1 and second.calls == 0 and b["cached"]
    assert b["text"] == a["text"] and b["used"] == a["used"]          # 근거까지 그대로 되살아난다


def test_ai_cache_expires_and_skips_errors(tmp_path):
    from hff import ai as hai
    c = AiCache(tmp_path / "c.sqlite")
    ans = hai.Answer("answer", "답", used=[hai.Evidence("E1", "종류", "notified", "원료명", "홍삼", "홍삼", "글")],
                     tokens=(10, 2))
    c.put(("v", "f", "q", "m"), ans)
    got = c.get(("v", "f", "q", "m"))
    assert got == ans and got.used[0].value == "홍삼"
    assert c.get(("v2", "f", "q", "m")) is None                       # 데이터 판이 바뀌면 옛 답은 안 쓴다
    c.TTL = -1
    assert c.get(("v", "f", "q", "m")) is None                        # 7일이 지나면 안 쓴다


def _law_runner(tmp_path):
    from test_lawindex import _built
    from hff import law
    idx = _built(tmp_path)
    r = law.Runner(idx.law_db, "")
    r.index = idx
    return r


def test_law_search_is_free_and_ask_cites_only_given_sources(data, tmp_path, monkeypatch):
    from server import api as api_mod
    monkeypatch.setattr(api_mod, "LAW_AI", True)
    ai = FakeAI()
    c = make_client(data, ai=ai, law_runner=_law_runner(tmp_path))
    r = c.get("/api/law/search", params={"q": "건강기능식품의 정의가 뭐야"}).json()
    assert r["terms"] == ["건강기능식품", "정의"] and r["hits"] and ai.calls == 0  # 검색은 AI 없이
    assert {"kind", "title", "label", "date", "url", "text"} <= set(r["hits"][0])
    a = c.post("/api/law/ask", json={"q": "건강기능식품의 정의가 뭐야"}).json()
    assert a["status"] == "answer" and a["text"] == "시험 답" and ai.calls == 1
    assert [u["title"] for u in a["used"]] and all("text" not in u for u in a["used"])  # 'L99' 같은 없는 번호는 버림
    assert len(a["used"]) == 1
    again = c.post("/api/law/ask", json={"q": "건강기능식품의 정의가 뭐야"}).json()
    assert again["cached"] and ai.calls == 1  # 같은 질문은 저장된 답 (0원)


def test_law_ask_without_sources_does_not_call_ai(data, tmp_path, monkeypatch):
    from server import api as api_mod
    monkeypatch.setattr(api_mod, "LAW_AI", True)
    ai = FakeAI()
    c = make_client(data, ai=ai, law_runner=_law_runner(tmp_path))
    a = c.post("/api/law/ask", json={"q": "우주선 발사 절차"}).json()
    assert a["status"] == "not_found" and ai.calls == 0


def test_law_search_needs_login(data, tmp_path):
    c = make_client(data, law_runner=_law_runner(tmp_path), google_client_id="x", google_client_secret="y")
    assert c.get("/api/law/search", params={"q": "정의"}).status_code == 401


def test_law_ai_switch_off_means_no_ai(data, tmp_path, monkeypatch):
    from server import api as api_mod
    monkeypatch.setattr(api_mod, "LAW_AI", False)
    ai = FakeAI()
    c = make_client(data, ai=ai, law_runner=_law_runner(tmp_path))
    assert c.post("/api/law/ask", json={"q": "정의"}).status_code == 503 and ai.calls == 0
    assert c.get("/api/meta").json()["law_ai_on"] is False


def test_law_ai_eval_runs_once_per_rev(tmp_path, monkeypatch):
    import json as _json
    from hff import law
    r = _law_runner(tmp_path)
    r.eval_path = tmp_path / "eval.json"
    r.eval_path.write_text(_json.dumps({"questions": [{"q": "건강기능식품 정의", "expect": ["정의"]},
                                                       {"q": "우주선 발사", "expect": ["우주"]}]}, ensure_ascii=False))
    ai = FakeAI()
    r.ai_client = lambda: ai
    r.ai_eval_once()
    ev = r.status()["ai_eval"]
    assert ai.calls == 1  # 근거가 없는 질문은 AI를 부르지 않는다
    assert ev["score"] == "1/2" and ev["rows"][1]["status"] == "not_found" and ev["won"] > 0
    r.ai_eval_once()
    assert ai.calls == 1  # 같은 판이면 다시 돈을 쓰지 않는다
    monkeypatch.setattr(law, "AI_EVAL_REV", "다음판")
    r.ai_eval_once()
    assert ai.calls == 2


def test_law_ai_eval_crash_and_budget(tmp_path, monkeypatch):
    import json as _json
    from hff import law
    r = _law_runner(tmp_path)
    r.eval_path = tmp_path / "eval.json"
    r.eval_path.write_text(_json.dumps({"questions": [{"q": "건강기능식품 정의", "expect": ["정의"]}] * 3},
                                       ensure_ascii=False))
    ai = FakeAI()
    r.ai_client = lambda: ai
    monkeypatch.setattr(law, "AI_EVAL_BUDGET", 0.3)  # 한 문항 약 0.22원 → 두 문항째에서 예산 초과
    r.ai_eval_once()
    ev = r.status()["ai_eval"]
    assert ev["status"].startswith("예산 초과로 멈춤") and ai.calls < 3
    assert r.status()["paid"][0]["status"] == "budget_stop"
    # 서버가 도중에 꺼졌던 판: 장부에 시작만 적혀 있어도 다시 돌지 않는다
    monkeypatch.setattr(law, "AI_EVAL_REV", "끊긴판")
    r.ledger().claim("AI 답 점검", "끊긴판", 100)
    before = ai.calls
    r.ai_eval_once()
    assert ai.calls == before


def test_law_ai_eval_legacy_record_is_respected(tmp_path):
    from hff import law
    r = _law_runner(tmp_path)
    con = law.connect(r.path)
    con.execute("INSERT OR REPLACE INTO meta VALUES ('ai_eval_rev', ?)", (law.AI_EVAL_REV,))  # 장부 전에 이미 한 점검
    con.commit()
    ai = FakeAI()
    r.ai_client = lambda: ai
    r.ai_eval_once()
    assert ai.calls == 0


def test_law_doc_endpoint(data, tmp_path):
    c = make_client(data, law_runner=_law_runner(tmp_path))
    hit = c.get("/api/law/search", params={"q": "건강기능식품 정의"}).json()["hits"][0]
    d = c.get("/api/law/doc", params={"key": hit["key"]}).json()
    assert d["title"] == hit["title"] and d["units"] and d["kind_name"]
    assert c.get("/api/law/doc", params={"key": "없는:문서"}).status_code == 404


def test_law_follow_up_sends_previous_turn_and_caches_separately(data, tmp_path, monkeypatch):
    from server import api as api_mod
    monkeypatch.setattr(api_mod, "LAW_AI", True)
    ai = FakeAI()
    seen = []
    orig = ai.create
    ai.create = lambda **kw: (seen.append(kw["messages"][0]["content"]), orig(**kw))[1]
    c = make_client(data, ai=ai, law_runner=_law_runner(tmp_path))
    c.post("/api/law/ask", json={"q": "건강기능식품 정의"})
    a = c.post("/api/law/ask", json={"q": "그럼 과태료는?", "prev": [{"q": "건강기능식품 정의", "a": "시험 답"}]}).json()
    assert a["status"] == "answer" and ai.calls == 2
    assert "[앞 대화" in seen[1] and "Q: 건강기능식품 정의" in seen[1] and "[앞 대화" not in seen[0]
    again = c.post("/api/law/ask", json={"q": "그럼 과태료는?", "prev": [{"q": "건강기능식품 정의", "a": "x"}]}).json()
    assert again["cached"] and ai.calls == 2
    other = c.post("/api/law/ask", json={"q": "그럼 과태료는?"}).json()  # 앞 대화 없으면 다른 질문
    assert not other["cached"]


def test_law_library_lists_filters_and_pages(data, tmp_path):
    c = make_client(data, law_runner=_law_runner(tmp_path))
    r = c.get("/api/law/library").json()
    assert r["total"] == r["all"] == 5 and r["pages"] == 1
    assert [x["date"] for x in r["items"]][:2] == ["2026.03.01", "2026.03.01"]  # 최근 날짜부터
    assert {k["kind"]: k["n"] for k in r["kinds"]}["admrul"] == 2
    one = c.get("/api/law/library", params={"size": 2, "page": 3}).json()
    assert one["pages"] == 3 and len(one["items"]) == 1
    assert c.get("/api/law/library", params={"kind": "admrul"}).json()["total"] == 2
    t = c.get("/api/law/library", params={"q": "기준 및규격"}).json()  # 띄어쓰기 달라도 제목에서 찾음
    assert [x["key"] for x in t["items"]] == ["admrul:A1"]
    body = c.get("/api/law/library", params={"q": "정의", "field": "text"}).json()
    assert body["total"] >= 1 and all("정의" not in x["title"] for x in body["items"])  # 제목엔 없고 내용에 있음
    assert c.get("/api/law/library", params={"q": "정의", "field": "title"}).json()["total"] == 0
    both = c.get("/api/law/library", params={"q": "정의", "field": "all"}).json()
    assert both["total"] == body["total"]
    assert c.get("/api/law/library", params={"field": "x"}).status_code == 400
    assert c.get("/api/law/library", params={"kind": "x"}).status_code == 400


def test_search_status_public(data):
    c = make_client(data, google_client_id="x", google_client_secret="y")
    r = c.get("/api/search-status").json()
    assert r["hff"]["ready"] is True and r["food"]["ready"] is True
