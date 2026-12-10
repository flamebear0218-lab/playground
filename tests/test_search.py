"""정답지 시험: 실제 샘플 데이터로 검색 결과가 맞는지 확인한다."""
from hff.schema import normalize
from hff.search import count, search, shapes, split_terms


def names(rows):
    return {r["name"] for r in rows}


def test_samples_loaded(con):
    assert count(con, "products") == 5
    assert count(con, "recognized") == 5
    assert count(con, "individual") == 5


def test_search_by_product_name(con):
    assert names(search(con, "products", "홍삼")) == {"6년근 고려홍삼정 PREMIUM", "6년근 홍삼 자신만만 홍삼스틱"}


def test_search_by_functionality(con):
    # 기능성 문구로도 찾아진다
    assert names(search(con, "products", "배변활동")) == {"11종 혼합유산균", "7종혼합유산균(N)"}


def test_spaces_and_case_ignored(con):
    # "비타민 C"(띄어쓰기) / "vitamin c"(소문자) 모두 같은 제품을 찾는다
    assert "ATOMY VITAMIN C(브라질)" in names(search(con, "products", "vitamin c"))
    assert normalize("비타민 C") == normalize("비타민c")


def test_multiple_terms_are_and(con):
    # 두 단어를 모두 포함하는 것만
    assert names(search(con, "products", "홍삼 스틱")) == {"6년근 홍삼 자신만만 홍삼스틱"}


def test_shape_filter(con):
    assert names(search(con, "products", "", shape="액상")) == {"6년근 고려홍삼정 PREMIUM", "6년근 홍삼 자신만만 홍삼스틱"}
    assert shapes(con)[0] in ("분말", "액상")


def test_search_by_report_no(con):
    rows = search(con, "products", "20140017002183")
    assert names(rows) == {"11종 혼합유산균"}


def test_recognized_raw_material(con):
    rows = search(con, "recognized", "혈압")
    assert {r["raw_name"] for r in rows} == {"가쯔오부시 올리고 펩타이드", "카제인가수분해물"}


def test_individual_raw_material(con):
    rows = search(con, "individual", "관절")
    assert {r["recog_no"] for r in rows} and all("관절" in r["functionality"] for r in rows)


def test_no_result(con):
    assert search(con, "products", "존재하지않는제품명xyz") == []


def test_special_chars_are_literal(con):
    # %, _ 같은 기호가 "아무 글자"로 해석되지 않는다.
    # "%"는 실제로 원재료에 "대추60%"가 적힌 홍삼정 1건만 찾아야 한다 (전체 5건이 아님)
    assert names(search(con, "products", "%")) == {"6년근 고려홍삼정 PREMIUM"}
    assert search(con, "products", "_") == []


def test_split_terms():
    assert split_terms("  홍삼   스틱 ") == ["홍삼", "스틱"]
    assert split_terms("") == []
