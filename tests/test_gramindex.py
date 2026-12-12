"""검색 색인(두 글자 색인): 색인으로 찾은 결과가 예전 방식(LIKE)과 한 줄도 다르지 않아야 한다."""
import sqlite3

import pytest

from hff import food, gramindex
from hff.search import search

NAMES = ["홍삼 캔디", "6년근 홍삼정", "콩", "검은콩 두유", "비타민C 1000", "비타민 C 젤리", "\"따옴표\" 과자",
         "100% 오렌지", "a_b 음료", "루테인", "김치", "총각김치", "콩", "x", "홍삼"]
RAWS = ["홍삼농축액, 설탕", "", "대두", "검은콩, 정제수", "비타민C", "비타민C, 젤라틴", "밀가루", "오렌지",
        "정제수", "마리골드꽃추출물", "배추, 고춧가루", "무, 고춧가루", "콩", "", "인삼"]


@pytest.fixture
def cons(tmp_path):
    db = tmp_path / "food.sqlite"
    con = sqlite3.connect(db)
    food.create(con)
    food.upsert_raws(con, [{"PRDLST_REPORT_NO": f"F{i}", "PRDLST_NM": n, "BSSH_NM": f"회사{i % 3}",
                                "PRDLST_DCNM": "캔디류" if i % 2 else "두유류", "PRMS_DT": f"2025{i % 12 + 1:02d}01",
                                "RAWMTRL_NM": r} for i, (n, r) in enumerate(zip(NAMES, RAWS))])
    con.commit()
    con.close()
    idx = tmp_path / "food_gram.sqlite"
    gramindex.build(db, idx, ["foods"], "v1")
    plain = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    fast = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    for c in (plain, fast):
        c.row_factory = sqlite3.Row
    gramindex.attach(fast, idx)
    return plain, fast, idx


QUERIES = ["홍삼", "콩", "비타민c", "비타민 C", "6년근 홍삼", "\"따옴표", "100%", "a_b", "x", "고춧가루, 배추",
           "홍삼, 콩, 김치", "없는말", "회사1", "캔디류", "삼정", "%", "_"]


@pytest.mark.parametrize("q", QUERIES)
def test_same_as_like(cons, q):
    plain, fast, _ = cons
    assert gramindex.attached(fast, "foods") and not gramindex.attached(plain, "foods")
    a = search(plain, "foods", [("전체", q)], use_synonyms=True)
    b = search(fast, "foods", [("전체", q)], use_synonyms=True)
    assert a.total == b.total
    assert [r["_id"] for r in a.rows] == [r["_id"] for r in b.rows]
    assert [(r["_id"], r["_matched"]) for r in a.partial] == [(r["_id"], r["_matched"]) for r in b.partial]


def test_field_search_and_unindexed_column(cons):
    plain, fast, _ = cons
    for cond in ([("제품명", "홍삼")], [("원재료", "콩")], [("포장재질", "비닐")], [("제품명", "콩"), ("업소명", "회사0")]):
        a, b = search(plain, "foods", cond), search(fast, "foods", cond)
        assert (a.total, [r["_id"] for r in a.rows]) == (b.total, [r["_id"] for r in b.rows])


def test_grams_and_phrase():
    assert gramindex.grams("|홍삼정|") == "|홍 홍삼 삼정 정|"
    assert gramindex.grams("홍삼") == "홍삼 삼|"        # 끝에 SEP를 붙여 끝 글자도 찾히게
    assert gramindex.grams("") == ""
    assert gramindex.phrase("홍삼정") == '"홍삼 삼정"'
    assert gramindex.phrase("콩") == '"콩"*'
    assert gramindex.phrase('a"b') == '"a"" ""b"'


def test_version_written(cons):
    _, _, idx = cons
    assert gramindex.built_version(idx) == "v1"
    assert gramindex.built_version(idx.with_name("없음.sqlite")) == ""
