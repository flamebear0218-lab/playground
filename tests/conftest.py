import lzma
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))


def _make(rows_by_service, d):
    import build_db
    from hff.search import open_db

    build_db.build(rows_by_service, d / "built.sqlite")
    xz = d / "hff.sqlite.xz"
    xz.write_bytes(lzma.compress((d / "built.sqlite").read_bytes()))
    return open_db(xz, d / "hff.sqlite")


@pytest.fixture(scope="session")
def con(tmp_path_factory):
    """tests/fixtures(실제 API 응답 5건씩, 고정본)로 만든 시험용 검색 파일.
    data/samples는 자동 작업이 다시 받아 덮어쓰므로 시험에는 쓰지 않는다."""
    import build_db
    return _make(build_db.load_samples(ROOT / "tests" / "fixtures"), tmp_path_factory.mktemp("db"))


def _p(no, name, date="20250101", raw="", func="", company="시험회사", shape="정", pack=""):
    return {"PRDLST_REPORT_NO": no, "PRDLST_NM": name, "PRMS_DT": date, "RAWMTRL_NM": raw,
            "PRIMARY_FNCLTY": func, "BSSH_NM": company, "PRDT_SHAP_CD_NM": shape, "FRMLC_MTRQLT": pack}


@pytest.fixture(scope="session")
def edge(tmp_path_factory):
    """일부러 만든 시험용 제품들 (실제 제품 아님). 함정 사례를 재현한다."""
    products = [
        _p("E1", "간건강 밀크씨슬", raw="밀크씨슬(카르두스 마리아누스) 추출물"),
        _p("E2", "닥터벨런스 멀티", raw="비타민C"),
        _p("E3", "닥터밸런스 오메가", raw="EPA 및 DHA 함유 유지"),
        _p("E4", "관절엔 상어연골", raw="상어연골추출물"),
        _p("E5", "콘드로이친 1200", raw="콘드로이친황산"),
        _p("E6", "미래날짜 오기 제품", date="21030618", raw="홍삼농축액"),
        _p("E7", "최근 홍삼", date="20260101", raw="홍삼농축액"),
        _p("E8", "예전 홍삼", date="20100101", raw="홍삼농축액"),
        _p("E9", "A&B 비타민", raw="아스코르브산"),
        _p("E10", "칸 경계 시험", raw="홍", func="삼"),
        _p("E11", "루테인 눈건강", raw="마리골드꽃추출물", func="눈의 피로도 개선"),
        _p("E12", "장건강 올리고", raw="프로바이오틱스, 자일로올리고당 분말(제2009-80호)"),
        _p("E13", "빌베리 눈", raw="빌베리추출물(2008-22)"),
        _p("E14", "다른번호", raw="무슨추출물(제2009-800호)"),
        _p("E15", "PET병 음료", shape="액상", pack="PET 재질 병, 알루미늄 캡"),
    ]
    return _make({"I0030": products, "I-0040": [], "I-0050": []}, tmp_path_factory.mktemp("edge"))
