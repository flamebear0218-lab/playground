"""화면 구성 정보: 메뉴·표마다 보일 칸. React 화면은 이 정보를 /api/meta로 받아 그린다 (한 곳에서만 정한다)."""
from __future__ import annotations

from hff.search import FIELDS

# 표 → (메뉴 묶음, 화면 이름, 설명)
TABS = {
    "products": ("건강기능식품", "제품 검색", "건강기능식품 제품의 기능성·섭취방법·원재료·기준규격"),
    "notified": ("건강기능식품", "고시형 원료 (공전)", "고시형 원료의 기능성·1일 섭취량과 공전 기준·규격"),
    "recognized": ("건강기능식품", "기능성 원료 인정현황", "개별인정 원료의 인정 기능성·1일 섭취량"),
    "individual": ("건강기능식품", "개별인정형 원료", "개별인정형 원료의 기능성·섭취량 상하한"),
    "foods": ("일반식품", "제품 검색", "일반식품 109만 건의 식품유형·원재료·소비기한·용법"),
}
GROUP_SLUG = {"건강기능식품": "health", "일반식품": "food", "관리": "admin"}
COMPARE_MAX = 3

# 표마다: 목록에 보일 칸(list), 제목 칸(title), 상세 위쪽 한 줄(meta), 상세 본문(body)
VIEW = {
    "products": {
        "list": {"name": "제품명", "company": "업소명", "shape": "제형", "category": "분류", "permit_date": "신고일자"},
        "title": "name",
        "meta": {"report_no": "신고번호", "category": "분류", "shape": "제형", "permit_date": "신고일자",
                 "shelf_life": "소비기한"},
        "body": {"functionality": "주된 기능성", "intake": "섭취방법", "caution": "섭취 시 주의사항",
                 "raw_materials": "기능성 원재료", "indiv_raw": "개별 원재료", "etc_raw": "기타 원재료",
                 "cap_raw": "캡슐 원재료", "standard": "기준규격", "packaging": "포장재질",
                 "packaging_method": "포장방법"},
    },
    "recognized": {
        "list": {"raw_name": "원료명", "recog_no": "인정번호", "company": "업소명", "permit_date": "인정일자"},
        "title": "raw_name",
        "meta": {"recog_no": "인정번호", "permit_date": "인정일자"},
        "body": {"functionality": "기능성", "daily_intake": "1일 섭취량", "caution": "주의사항"},
    },
    "individual": {
        "list": {"raw_name": "원료명", "recog_no": "인정번호", "intake_low": "1일 섭취량 하한",
                 "intake_high": "1일 섭취량 상한"},
        "title": "raw_name",
        "meta": {"recog_no": "인정번호", "intake_low": "1일 섭취량 하한", "intake_high": "1일 섭취량 상한"},
        "body": {"functionality": "주된 기능성", "caution": "주의사항"},
    },
    "foods": {
        "list": {"name": "제품명", "company": "업소명", "food_type": "식품유형", "permit_date": "보고일자"},
        "title": "name",
        "meta": {"report_no": "품목제조보고번호", "food_type": "식품유형", "permit_date": "보고일자",
                 "shelf_life": "소비기한", "industry": "업종"},
        "body": {"raw": "원재료", "raw_order": "원재료 순번", "usage": "용법", "dispos": "성상",
                 "packaging": "포장재질"},
    },
    "notified": {
        "list": {"name": "원료명", "intake": "1일 섭취량", "functionality": "주된 기능성"},
        "title": "name",
        "meta": {"intake": "1일 섭취량", "updated": "최종 수정일"},
        "body": {"functionality": "주된 기능성", "intake_memo": "섭취량 참고", "caution": "섭취 시 주의사항",
                 "indicator": "기능(지표)성분 원료"},
    },
}

# 내려받기(CSV) 칸
CSV_COLS = {
    "products": ["report_no", "name", "company", "industry", "shape", "category", "permit_date", "shelf_life",
                 "functionality", "intake", "caution", "raw_materials", "indiv_raw", "etc_raw", "cap_raw",
                 "standard", "packaging", "packaging_method"],
}
CSV_LABELS = {"report_no": "신고번호", "industry": "업종", "shelf_life": "소비기한", "name": "제품명",
              "company": "업소명", "packaging": "포장재질", "packaging_method": "포장방법"}


def csv_cols(table: str) -> list[str]:
    v = VIEW[table]
    return CSV_COLS.get(table) or list(dict.fromkeys([*v["list"], *v["meta"], *v["body"]]))


def csv_labels(table: str) -> dict[str, str]:
    v = VIEW[table]
    return {**CSV_LABELS, **v["list"], **v["meta"], **v["body"]}  # 화면 이름이 우선 (고시형 원료의 name은 '원료명')


# (표, 기준) → 자동완성 목록 이름. 없으면 추천 없이 검색만
FIELD_VOCAB = {
    ("products", "전체"): "p_all", ("products", "원재료"): "p_raw", ("products", "업소명"): "p_company",
    ("products", "품목분류"): "p_cat", ("products", "제형"): "p_shape",
    ("foods", "전체"): "f_all", ("foods", "원재료"): "f_raw", ("foods", "업소명"): "f_company",
    ("foods", "식품유형"): "f_type",
    ("notified", "전체"): "n_name", ("notified", "원료명"): "n_name",
    ("recognized", "전체"): "r_name", ("recognized", "원료명"): "r_name", ("recognized", "업소명"): "p_company",
    ("individual", "전체"): "r_name", ("individual", "원료명"): "r_name",
}

# 통합검색에서 함께 찾는 곳: 표 → 결과 묶음 이름
HOME_TABLES = {"products": "건강기능식품 제품", "foods": "일반식품 제품", "notified": "고시형 원료 (공전)"}


def meta() -> dict:
    """React 화면에 넘길 구성 정보."""
    return {
        "tabs": {t: {"group": g, "title": title, "desc": desc, "fields": list(FIELDS[t]),
                     "vocab": {lab: FIELD_VOCAB.get((t, lab)) for lab in FIELDS[t]},
                     "list": VIEW[t]["list"], "meta": VIEW[t]["meta"], "body": VIEW[t]["body"],
                     "title_col": VIEW[t]["title"]}
                 for t, (g, title, desc) in TABS.items()},
        "groups": GROUP_SLUG,
        "home_tables": HOME_TABLES,
        "compare_max": COMPARE_MAX,
    }
