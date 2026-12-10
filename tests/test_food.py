"""정답지 시험: 일반식품 만들기 · 매일 바뀐 것 반영."""
import csv
import gzip
import sqlite3

from hff import food


def _csv_gz(path, rows):
    with gzip.open(path, "wt", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def _p(no, name, typ="김치류", date="20250101", company="시험식품"):
    return {"PRDLST_REPORT_NO": no, "PRDLST_NM": name, "BSSH_NM": company, "PRDLST_DCNM": typ,
            "PRMS_DT": date, "POG_DAYCNT": "제조일로부터 30일", "USAGE": "그대로 섭취"}


def _r(no, raw, name="", date="20250101"):
    return {"PRDLST_REPORT_NO": no, "PRDLST_NM": name, "BSSH_NM": "시험식품", "PRDLST_DCNM": "김치류",
            "PRMS_DT": date, "RAWMTRL_NM": raw, "RAWMTRL_ORDNO": "1,2,3", "CHNG_DT": "20250101"}


def make(tmp_path):
    _csv_gz(tmp_path / "I1250.csv.gz", [_p("F1", "포기김치"), _p("F2", "깍두기", date="20240101")])
    _csv_gz(tmp_path / "C002.csv.gz", [_r("F1", "배추(국산), 고춧가루, 젓갈"), _r("F2", "무, 고춧가루")])
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    assert food.build_from_csv(con, tmp_path / "I1250.csv.gz", tmp_path / "C002.csv.gz") == (2, 2)
    return con


def get(con, no):
    return dict(con.execute("SELECT * FROM foods WHERE report_no=?", (no,)).fetchone())


def test_build_joins_products_and_raws(tmp_path):
    con = make(tmp_path)
    r = get(con, "F1")
    assert (r["name"], r["food_type"], r["raw"]) == ("포기김치", "김치류", "배추(국산), 고춧가루, 젓갈")
    assert "|배추,고춧가루,젓갈|" in r["s_raw"]          # 괄호 뺀 꼴도 검색 칸에
    assert r["usage"] == "그대로 섭취"


def test_product_update_keeps_raw(tmp_path):
    con = make(tmp_path)
    food.upsert_products(con, [_p("F1", "포기김치 (리뉴얼)")])  # 제품 정보만 바뀜
    r = get(con, "F1")
    assert r["name"] == "포기김치 (리뉴얼)" and r["raw"] == "배추(국산), 고춧가루, 젓갈"
    assert r["raw_order"] == "1,2,3"                     # 원재료 순번도 그대로
    assert "포기김치(리뉴얼)" in r["s_name"]


def test_raw_update_keeps_product(tmp_path):
    con = make(tmp_path)
    food.upsert_raws(con, [_r("F2", "무, 고춧가루, 새우젓")])
    r = get(con, "F2")
    assert r["raw"] == "무, 고춧가루, 새우젓" and r["shelf_life"] == "제조일로부터 30일"


def test_new_product_from_raw_first(tmp_path):
    # 원재료 변경분이 제품보다 먼저 와도 줄이 생기고, 나중에 제품 정보가 채워진다
    con = make(tmp_path)
    food.upsert_raws(con, [_r("F3", "오이, 소금", name="오이소박이")])
    assert get(con, "F3")["name"] == "오이소박이"
    food.upsert_products(con, [_p("F3", "오이소박이", typ="김치류")])
    r = get(con, "F3")
    assert r["raw"] == "오이, 소금" and r["shelf_life"] == "제조일로부터 30일"


def test_meta(tmp_path):
    con = make(tmp_path)
    assert food.get_meta(con, "updated_through") is None
    food.set_meta(con, "updated_through", "20261210")
    assert food.get_meta(con, "updated_through") == "20261210"


def test_search_foods(tmp_path):
    from hff.search import search
    con = make(tmp_path)
    names = lambda res: [r["name"] for r in res.rows]  # noqa: E731
    assert names(search(con, "foods", [("전체", "고춧가루")])) == ["포기김치", "깍두기"]   # 최근 보고 순
    assert names(search(con, "foods", [("전체", "젓갈, 김치")])) == ["포기김치"]       # 원재료 + 제품명
    assert names(search(con, "foods", [("원재료", "배추고춧가루")])) == []            # 칸 안 쉼표를 건너뛰지 않음
    assert names(search(con, "foods", [("원재료", "배추, 고춧가루")])) == ["포기김치"]
    assert names(search(con, "foods", [("식품유형", "김치류"), ("제품명", "깍두기")])) == ["깍두기"]
    assert names(search(con, "foods", [("보고번호", "F2")])) == ["깍두기"]
    assert search(con, "foods", [("업소명", "시험 식품")]).total == 2                # 띄어쓰기 무시


def test_retry_when_key_in_use(monkeypatch):
    """식품안전나라가 '현재 접속 중인 인증키'(INFO-500)라고 하면 기다렸다 다시 받는다 (실제로 실패했던 상황)."""
    import io
    import json as _json

    import build_food

    answers = [
        {"I1250": {"RESULT": {"CODE": "INFO-500", "MSG": "현재 접속 중인 인증키입니다."}}},
        {"I1250": {"RESULT": {"CODE": "INFO-000"}, "total_count": "1", "row": [{"PRDLST_NM": "김치"}]}},
    ]
    calls = []

    def fake_urlopen(url, timeout=0):
        calls.append(url)
        return io.BytesIO(_json.dumps(answers.pop(0)).encode())

    monkeypatch.setattr(build_food.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(build_food.time, "sleep", lambda s: None)
    block = build_food.get_block("http://x/KEY/I1250", "KEY", "I1250")
    assert block["row"] == [{"PRDLST_NM": "김치"}] and len(calls) == 2


def test_no_retry_on_real_error(monkeypatch):
    import io
    import json as _json

    import build_food
    import pytest

    def fake_urlopen(url, timeout=0):
        return io.BytesIO(_json.dumps({"I1250": {"RESULT": {"CODE": "ERROR-303", "MSG": "7일까지"}}}).encode())

    monkeypatch.setattr(build_food.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(build_food.time, "sleep", lambda s: None)
    with pytest.raises(RuntimeError, match="ERROR-303"):
        build_food.get_block("http://x/KEY/I1250", "KEY", "I1250")
