"""정답지 시험: 일부러 만든 함정 사례 (실제 제품 아님)."""
from hff.highlight import mark
from hff.schema import strip_parens
from hff.search import search, variants


def nos(rows):
    return [r["report_no"] for r in rows]


def test_strip_parens():
    assert strip_parens("밀크씨슬(카르두스 마리아누스) 추출물") == "밀크씨슬 추출물"
    assert strip_parens("A(B(C))D") == "AD"
    assert strip_parens("괄호없음") == "괄호없음"


def test_paren_free_search(edge):
    # '밀크씨슬추출물'로 '밀크씨슬(카르두스 마리아누스) 추출물'을 찾는다
    assert nos(search(edge, "products", [("원재료", "밀크씨슬추출물")]).rows) == ["E1"]


def test_spelling_aliases_always_on(edge):
    # 밸런스/벨런스 어느 쪽으로 찾아도 둘 다
    assert set(nos(search(edge, "products", [("제품명", "닥터밸런스")]).rows)) == {"E2", "E3"}
    assert set(nos(search(edge, "products", [("제품명", "닥터벨런스")]).rows)) == {"E2", "E3"}


def test_synonyms_toggle(edge):
    off = search(edge, "products", [("원재료", "콘드로이친")])
    on = search(edge, "products", [("원재료", "콘드로이친")], use_synonyms=True)
    assert set(nos(off.rows)) == {"E5"}
    assert set(nos(on.rows)) == {"E4", "E5"}  # 상어연골도
    on2 = search(edge, "products", [("원재료", "비타민C")], use_synonyms=True)
    assert set(nos(on2.rows)) == {"E2", "E9"}  # 아스코르브산도


def test_variants_drop_superstrings():
    v = variants("콘드로이친", use_synonyms=True)
    assert "콘드로이친" in v and "콘드로이친황산" not in v  # 콘드로이친이 이미 품고 있음


def test_future_dates_sorted_last(edge):
    res = search(edge, "products", [("원재료", "홍삼")])
    assert nos(res.rows) == ["E7", "E8", "E6"]  # 최근 → 예전 → 미래 날짜(오기)


def test_terms_do_not_cross_columns(edge):
    # 원재료 '홍' + 기능성 '삼'이 이어져 '홍삼'으로 잘못 찾히면 안 된다
    assert "E10" not in nos(search(edge, "products", [("전체", "홍삼")]).rows)


def test_partial_matches(edge):
    # 4단어 중 모두 맞는 제품이 없을 때 → 2단어 이상 맞는 제품을 '일부만 맞음'으로
    res = search(edge, "products", [("전체", "루테인, 마리골드, 눈의피로, 없는말")])
    assert res.total == 0
    assert res.need == 2
    assert nos(res.partial) == ["E11"] and res.partial[0]["_matched"] == 3


def test_no_partial_for_two_terms(edge):
    # 2단어면 '절반 이상(최소 2개)' = 전부이므로 보충 검색을 하지 않는다
    res = search(edge, "products", [("전체", "루테인, 없는말")])
    assert res.partial == [] and res.need == 0


def test_multiple_condition_rows(edge):
    res = search(edge, "products", [("제품명", "홍삼"), ("원재료", "농축액")])
    assert set(nos(res.rows)) == {"E7", "E8"}


def test_mark_basic():
    assert mark("6년근 홍삼 스틱", ["홍삼스틱"]) == "6년근 <mark>홍삼 스틱</mark>"
    assert mark("Vitamin C", ["vitaminc"]) == "<mark>Vitamin C</mark>"


def test_mark_does_not_break_html():
    # 'amp'가 &amp; 안을 칠하면 안 된다. 원래 글의 &는 안전하게 바뀐다
    out = mark("A&B 비타민", ["amp", "a"])
    assert out == "<mark>A</mark>&amp;B 비타민"
    assert mark("<script>", ["홍삼"]) == "&lt;script&gt;"


def test_mark_overlap_merged():
    assert mark("홍삼홍삼", ["홍삼", "삼홍"]) == "<mark>홍삼홍삼</mark>"


def test_search_raw_columns(edge):
    # 포장재질·제형처럼 사본 칸이 없는 칸도 찾는다 (띄어쓰기·대소문자 무시)
    assert nos(search(edge, "products", [("포장재질", "pet재질")]).rows) == ["E15"]
    assert nos(search(edge, "products", [("포장재질", "알루미늄 캡")]).rows) == ["E15"]
    assert "E15" in nos(search(edge, "products", [("제형", "액상")]).rows)
    assert search(edge, "products", [("포장재질", "유리")]).total == 0
