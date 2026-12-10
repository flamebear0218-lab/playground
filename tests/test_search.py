"""정답지 시험: 실제 샘플 데이터(5건씩)로 검색 결과가 맞는지 확인한다."""
from hff.search import count, search, shapes, split_terms


def names(res):
    return {r["name"] for r in res.rows}


def all_(q):
    return [("전체", q)]


def test_samples_loaded(con):
    assert count(con, "products") == 5
    assert count(con, "recognized") == 5
    assert count(con, "individual") == 5


def test_search_by_product_name(con):
    assert names(search(con, "products", all_("홍삼"))) == {"6년근 고려홍삼정 PREMIUM", "6년근 홍삼 자신만만 홍삼스틱"}


def test_search_by_functionality(con):
    assert names(search(con, "products", all_("배변활동"))) == {"11종 혼합유산균", "7종혼합유산균(N)"}


def test_spaces_and_case_ignored(con):
    assert "ATOMY VITAMIN C(브라질)" in names(search(con, "products", all_("vitamin c")))


def test_comma_terms_are_and(con):
    # 쉼표로 나눈 단어를 모두 포함하는 것만
    assert names(search(con, "products", all_("홍삼, 스틱"))) == {"6년근 홍삼 자신만만 홍삼스틱"}


def test_space_kept_in_one_term(con):
    # '6년근 홍삼'은 한 덩어리 → '6년근 고려홍삼정'(사이에 '고려')은 안 걸린다
    assert names(search(con, "products", all_("6년근 홍삼"))) == {"6년근 홍삼 자신만만 홍삼스틱"}


def test_shape_filter(con):
    res = search(con, "products", [], shape="액상")
    assert names(res) == {"6년근 고려홍삼정 PREMIUM", "6년근 홍삼 자신만만 홍삼스틱"}
    assert res.total == 2
    assert shapes(con)[0] in ("분말", "액상")


def test_search_by_report_no(con):
    assert names(search(con, "products", [("신고번호", "20140017002183")])) == {"11종 혼합유산균"}


def test_field_specific(con):
    # 업소명으로만 찾으면 제품명에 든 말은 안 걸린다
    assert names(search(con, "products", [("업소명", "일동바이오")])) == {"11종 혼합유산균"}
    assert names(search(con, "products", [("업소명", "홍삼")])) == set()


def test_recognized_raw_material(con):
    res = search(con, "recognized", all_("혈압"))
    assert {r["raw_name"] for r in res.rows} == {"가쯔오부시 올리고 펩타이드", "카제인가수분해물"}


def test_individual_raw_material(con):
    res = search(con, "individual", [("기능성", "관절")])
    assert res.rows and all("관절" in r["functionality"] for r in res.rows)


def test_no_result(con):
    res = search(con, "products", all_("존재하지않는제품명xyz"))
    assert res.total == 0 and res.rows == []


def test_special_chars_are_literal(con):
    # "%"는 실제로 원재료에 "대추60%"가 적힌 홍삼정 1건만 찾아야 한다 (전체 5건이 아님)
    assert names(search(con, "products", all_("%"))) == {"6년근 고려홍삼정 PREMIUM"}
    assert search(con, "products", all_("_")).rows == []


def test_empty_search_returns_nothing(con):
    assert search(con, "products", all_("  ,  ")).total == 0


def test_split_terms():
    assert split_terms(" 6년근 홍삼 , 피로 ") == ["6년근 홍삼", "피로"]
    # 엑셀에서 여러 칸 붙여 넣기 (칸 나눔·줄바꿈)
    assert split_terms("홍삼\t비타민C\r\n아연") == ["홍삼", "비타민C", "아연"]
    assert split_terms("홍삼，아연、셀렌") == ["홍삼", "아연", "셀렌"]
    assert split_terms("홍삼, 홍삼") == ["홍삼"]
    assert split_terms("") == []


def test_open_db_refreshes_when_data_changes(tmp_path):
    """압축 파일 내용이 바뀌면, 파일 날짜가 더 옛날이어도 다시 풀어야 한다 (배포 서버에서 실제로 난 오류)."""
    import lzma
    import os
    import sqlite3
    from hff.search import open_db

    def make(xz, table):
        raw = tmp_path / "build.sqlite"
        raw.unlink(missing_ok=True)
        c = sqlite3.connect(raw)
        c.execute(f"CREATE TABLE {table} (x)")
        c.commit()
        c.close()
        xz.write_bytes(lzma.compress(raw.read_bytes()))

    xz, db = tmp_path / "d.sqlite.xz", tmp_path / "d.sqlite"
    make(xz, "old_table")
    open_db(xz, db).close()
    make(xz, "new_table")
    os.utime(xz, (1, 1))  # 압축 파일 날짜를 아주 옛날로
    names = [r[0] for r in open_db(xz, db).execute("SELECT name FROM sqlite_master")]
    assert names == ["new_table"]
