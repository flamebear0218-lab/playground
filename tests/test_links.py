"""정답지 시험: 제품 ↔ 기능성 원료 연결."""
from hff.links import RecogIndex, functional_raws, product_term, recog_keys, row_key, split_top


def test_recog_keys_formats():
    assert recog_keys("자일로올리고당(xylooligosaccharide) 분말(제2009-80호)") == ["2009-80"]
    assert recog_keys("New제2007-13호") == ["2007-13"]
    assert recog_keys("2004-1") == ["2004-1"]
    assert recog_keys("제 2004 - 001 호") == ["2004-1"]   # 띄어쓰기·앞의 0
    assert recog_keys("홍삼농축액(고시형)") == []
    assert recog_keys("a(제2009-80호), b(제2010-5호), c(제2009-80호)") == ["2009-80", "2010-5"]


def test_split_top_keeps_paren_commas():
    assert split_top("a(b, c), d") == ["a(b, c)", "d"]
    assert split_top("프로바이오틱스, 자일로올리고당(xylo) 분말(제2009-80호), 비타민 D") == \
        ["프로바이오틱스", "자일로올리고당(xylo) 분말(제2009-80호)", "비타민 D"]
    assert split_top("") == []


def test_product_term_not_confused():
    # '2009-80호'는 '2009-800호' 안에 들어 있지 않다
    assert product_term("2009-80") not in "제2009-800호"
    assert product_term("2009-80") in "제2009-80호"


def test_row_key():
    assert row_key({"recog_no": "New제2007-13호", "raw_name": "x"}) == "2007-13"
    assert row_key({"recog_no": "", "raw_name": "두충(제2023-40호)"}) == "2023-40"
    assert row_key({"recog_no": "", "raw_name": "풋사과농축분말"}) is None


def test_functional_raws():
    p = {"raw_materials": "프로바이오틱스, 자일로올리고당 분말(제2009-80호)"}
    assert functional_raws(p) == [("프로바이오틱스", []), ("자일로올리고당 분말(제2009-80호)", ["2009-80"])]
    # 인정번호가 개별 원재료 칸에만 있는 경우 (실제 데이터에 있음)
    p2 = {"raw_materials": "프로바이오틱스", "indiv_raw": "유산균, 자일로올리고당 분말(제2009-80호), 자일로(제2009-80호)"}
    assert functional_raws(p2) == [("프로바이오틱스", []), ("자일로올리고당 분말(제2009-80호)", ["2009-80"])]


def test_index_from_samples(con):
    idx = RecogIndex(con)
    # 샘플: 개별인정형 '정어리펩타이드 SP100N(기능성원료인정제2004-1호)'
    refs = idx.find("2004-1")
    assert any(r.table == "individual" and "정어리펩타이드" in r.row["raw_name"] for r in refs)
    assert idx.find("1999-99") == []


def test_search_by_recog_no_any_format(edge):
    from hff.search import search
    for q in ["제2009-80호", "2009-80", "2009-080"]:
        res = search(edge, "products", [("인정번호", q)])
        assert [r["report_no"] for r in res.rows] == ["E12"], q   # 2009-800호(E14)는 아님
    res = search(edge, "products", [("인정번호", "2008-22")])     # '호' 없이 적힌 것도
    assert [r["report_no"] for r in res.rows] == ["E13"]


def test_recognized_by_recog_no(con):
    from hff.search import search
    res = search(con, "individual", [("인정번호", "제2004-1호")])
    assert [r["raw_name"] for r in res.rows] == ["정어리펩타이드 SP100N(기능성원료인정제2004-1호)"]


def test_notified_match():
    import sqlite3
    from hff.links import NotifiedIndex, intake_text
    from hff.schema import create_tables, insert_rows
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    create_tables(con)
    insert_rows(con, "I2710", [
        {"PRDCT_NM": "홍삼", "DAY_INTK_LOWLIMIT": "3", "DAY_INTK_HIGHLIMIT": "80", "INTK_UNIT": "mg"},
        {"PRDCT_NM": "가르시니아캄보지아 추출물"},
        {"PRDCT_NM": "비타민D", "DAY_INTK_LOWLIMIT": "1.5", "DAY_INTK_HIGHLIMIT": "10", "INTK_UNIT": "μg"},
        {"PRDCT_NM": "철"},
    ])
    insert_rows(con, "I0960", [
        {"PC_KOR_NM": "홍삼", "T_KOR_NM": "진세노사이드", "SPEC_VAL_SUMUP": "표시량의 80% 이상"},
        {"PC_KOR_NM": "포도추출분말(제2019-30호)", "T_KOR_NM": "카테킨", "SPEC_VAL_SUMUP": "80~120%"},
        {"PC_KOR_NM": "홍삼", "T_KOR_NM": "진세노사이드", "SPEC_VAL_SUMUP": "표시량의 80% 이상", "VALD_BEGN_DT": "2026"},
    ])
    idx = NotifiedIndex(con)
    assert idx.match("홍삼")["name"] == "홍삼"
    assert idx.match("가르시니아캄보지아 추출물(HCA 60%)")["name"] == "가르시니아캄보지아 추출물"
    assert idx.match("비타민 D")["name"] == "비타민D"            # 띄어쓰기
    assert idx.match("홍삼농축액")["name"] == "홍삼"             # 이름 안에 든 고시형 원료
    assert idx.match("철갑상어") is None                         # 한 글자 이름은 같을 때만
    assert idx.match("철")["name"] == "철"
    assert idx.match("없는원료") is None
    assert len(idx.specs_for_name("홍삼")) == 2                  # 같은 품목의 규격 줄이 겹쳐도 모두 남는다
    assert [r["test_item"] for r in idx.specs_for_recog("2019-30")] == ["카테킨"]
    assert intake_text(dict(idx.match("홍삼"))) == "3 ~ 80 mg"
    assert intake_text({"intake_low": "", "intake_high": "", "intake_unit": "g"}) == ""
