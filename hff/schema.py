"""검색용 파일(SQLite)의 표 구조와, API 응답을 표에 넣는 방법."""
from __future__ import annotations

import re
import sqlite3

from hff.links import recog_keys, row_key

# 받을 서비스: 품목제조 신고사항(I0030), 기능성 원료인정(I-0040), 개별인정형(I-0050),
#             품목분류정보(I2710, 고시형 원료의 기능성·1일 섭취량), 건강기능식품공전(I0960, 기준·규격)
SERVICES = ["I0030", "I-0040", "I-0050", "I2710", "I0960"]

# 겹치지 않는 번호(고유 키)가 있는 표. 나머지는 같은 번호가 여러 줄일 수 있어 그대로 다 넣는다.
UNIQUE = {"products": "report_no"}

# 표 이름: (API 항목명 → 우리 칸 이름)
TABLES = {
    "I0030": ("products", {
        "PRDLST_REPORT_NO": "report_no",      # 품목제조 신고번호
        "PRDLST_NM": "name",                  # 제품명
        "BSSH_NM": "company",                 # 업소명
        "INDUTY_CD_NM": "industry",           # 업종
        "PRMS_DT": "permit_date",             # 신고일자
        "PRDT_SHAP_CD_NM": "shape",           # 제형
        "PRDLST_CDNM": "category",            # 품목 분류
        "PRIMARY_FNCLTY": "functionality",    # 주된 기능성
        "NTK_MTHD": "intake",                 # 섭취방법
        "IFTKN_ATNT_MATR_CN": "caution",      # 섭취 시 주의사항
        "RAWMTRL_NM": "raw_materials",        # 기능성 원재료
        "INDIV_RAWMTRL_NM": "indiv_raw",      # 개별 원재료
        "ETC_RAWMTRL_NM": "etc_raw",          # 기타 원재료
        "CAP_RAWMTRL_NM": "cap_raw",          # 캡슐 원재료
        "POG_DAYCNT": "shelf_life",           # 소비기한
        "STDR_STND": "standard",              # 기준규격
        "FRMLC_MTRQLT": "packaging",          # 포장재질
        "FRMLC_MTHD": "packaging_method",     # 포장방법
        "LAST_UPDT_DTM": "updated",           # 최종 수정일
    }),
    "I-0040": ("recognized", {
        "HF_FNCLTY_MTRAL_RCOGN_NO": "recog_no",  # 인정번호
        "APLC_RAWMTRL_NM": "raw_name",           # 원료명
        "FNCLTY_CN": "functionality",            # 기능성 내용
        "DAY_INTK_CN": "daily_intake",           # 1일 섭취량
        "IFTKN_ATNT_MATR_CN": "caution",         # 주의사항
        "BSSH_NM": "company",                    # 업소명
        "PRMS_DT": "permit_date",                # 인정일자
    }),
    "I2710": ("notified", {
        "PRDCT_NM": "name",                      # 원료(품목)명
        "PRIMARY_FNCLTY": "functionality",       # 주된 기능성
        "DAY_INTK_LOWLIMIT": "intake_low",       # 1일 섭취량 하한
        "DAY_INTK_HIGHLIMIT": "intake_high",     # 1일 섭취량 상한
        "INTK_UNIT": "intake_unit",              # 섭취량 단위
        "INTK_MEMO": "intake_memo",              # 섭취량 메모
        "IFTKN_ATNT_MATR_CN": "caution",         # 섭취 시 주의사항
        "SKLL_IX_IRDNT_RAWMTRL": "indicator",    # 기능(지표)성분 원료
        "LAST_UPDT_DTM": "updated",              # 최종 수정일
    }),
    "I0960": ("specs", {
        "PC_KOR_NM": "item_name",                # 품목명
        "T_KOR_NM": "test_item",                 # 시험 항목
        "SPEC_VAL_SUMUP": "spec",                # 기준·규격 (요약)
        "SPEC_VAL": "spec_value",                # 규격 값
        "UNIT_NM": "unit",                       # 단위
        "SORC": "source",                        # 출처
        "VALD_BEGN_DT": "valid_from",            # 적용 시작일
        "VALD_END_DT": "valid_to",               # 적용 종료일
        "PRDLST_CD": "item_code",                # 품목 코드
    }),
    "I-0050": ("individual", {
        "HF_FNCLTY_MTRAL_RCOGN_NO": "recog_no",  # 인정번호
        "RAWMTRL_NM": "raw_name",                # 원료명
        "PRIMARY_FNCLTY": "functionality",       # 주된 기능성
        "DAY_INTK_LOWLIMIT": "intake_low",       # 1일 섭취량 하한
        "DAY_INTK_HIGHLIMIT": "intake_high",     # 1일 섭취량 상한
        "IFTKN_ATNT_MATR_CN": "caution",         # 주의사항
    }),
}

# 검색용 사본 칸: (사본 칸 이름 → 원래 칸들).
# 사본 칸에는 띄어쓰기를 빼고 소문자로 바꾼 글과, 괄호 속 설명을 뺀 글을 함께 넣어 둔다.
# (찾을 때마다 바꾸면 느리기 때문에 미리 만들어 둔다.)
SEARCH_COLS = {
    "products": {
        "s_name": ["name"],
        "s_raw": ["raw_materials", "indiv_raw", "etc_raw", "cap_raw"],
        "s_func": ["functionality"],
        "s_company": ["company"],
        "s_category": ["category"],
        "s_report": ["report_no"],
        "s_recog": [],   # 원재료에 적힌 인정번호들 '|2009-80|2010-5|' (아래 recog_value)
    },
    "recognized": {
        "s_name": ["raw_name"],
        "s_func": ["functionality"],
        "s_company": ["company"],
        "s_report": ["recog_no"],
        "s_recog": [],
    },
    "individual": {
        "s_name": ["raw_name"],
        "s_func": ["functionality"],
        "s_report": ["recog_no"],
        "s_recog": [],
    },
    "notified": {
        "s_name": ["name"],
        "s_func": ["functionality"],
        "s_indicator": ["indicator"],
    },
    "specs": {
        "s_name": ["item_name"],
        "s_item": ["test_item"],
        "s_recog": [],
    },
}

SEP = "|"  # 칸과 칸 사이 경계. 검색어가 두 칸에 걸쳐 맞는 일을 막는다.


def normalize(text: str) -> str:
    """검색 비교용: 소문자로, 공백 제거 ("비타민 C" 와 "비타민C"를 같게 본다)."""
    return "".join((text or "").lower().split()).replace(SEP, "")


_PAREN = re.compile(r"[(（\[][^()（）\[\]]*[)）\]]")


def strip_parens(text: str) -> str:
    """괄호 속 설명을 뺀다: '밀크씨슬(카르두스 마리아누스) 추출물' → '밀크씨슬 추출물'."""
    prev = None
    while prev != text:  # 괄호 안 괄호까지
        prev, text = text, _PAREN.sub("", text)
    return text


def search_value(values: list[str]) -> str:
    parts = []
    for v in values:
        if not v:
            continue
        parts.append(normalize(v))
        bare = normalize(strip_parens(v))
        if bare and bare != parts[-1]:
            parts.append(bare)
    return SEP + SEP.join(parts) + SEP if parts else ""


def recog_value(table: str, rec: dict) -> str:
    """인정번호 칸: 모양이 제각각인 인정번호를 '연도-번호'로 맞춰 '|2009-80|' 꼴로 담는다."""
    if table == "products":
        keys = recog_keys(rec.get("raw_materials", "") + " " + rec.get("indiv_raw", ""))
    elif table == "specs":
        keys = recog_keys(rec.get("item_name", ""))[:1]
    else:
        k = row_key(rec)
        keys = [k] if k else []
    return SEP + SEP.join(keys) + SEP if keys else ""


def create_tables(con: sqlite3.Connection) -> None:
    for table, cols in TABLES.values():
        names = list(cols.values())
        pk = UNIQUE.get(table)
        col_sql = ", ".join(f"{c} TEXT" + (" PRIMARY KEY" if c == pk else "") for c in names)
        s_sql = ", ".join(f"{c} TEXT" for c in SEARCH_COLS[table])
        con.execute(f"DROP TABLE IF EXISTS {table}")
        con.execute(f"CREATE TABLE {table} ({col_sql}, {s_sql}, search_text TEXT)")


def insert_rows(con: sqlite3.Connection, service: str, rows: list[dict]) -> None:
    table, cols = TABLES[service]
    names = list(cols.values())
    s_cols = SEARCH_COLS[table]
    all_cols = names + list(s_cols) + ["search_text"]
    sql = f"INSERT OR REPLACE INTO {table} ({', '.join(all_cols)}) VALUES ({', '.join('?' * len(all_cols))})"
    data = []
    # 정렬해 넣는다 (같은 데이터면 같은 파일이 나오게)
    for r in sorted(rows, key=lambda r: tuple(str(r.get(api) or "") for api in cols)):
        rec = {ours: (r.get(api) or "").strip() for api, ours in cols.items()}
        s_vals = [search_value([rec[f] for f in fields]) if fields else recog_value(table, rec)
                  for fields in s_cols.values()]
        data.append([rec[n] for n in names] + s_vals + ["".join(s_vals)])
    con.executemany(sql, data)
