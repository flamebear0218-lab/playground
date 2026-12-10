"""검색용 파일(SQLite)의 표 구조와, API 응답을 표에 넣는 방법."""
from __future__ import annotations

import sqlite3

# 받을 서비스: 품목제조 신고사항(I0030), 기능성 원료인정(I-0040), 개별인정형(I-0050)
SERVICES = ["I0030", "I-0040", "I-0050"]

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
    "I-0050": ("individual", {
        "HF_FNCLTY_MTRAL_RCOGN_NO": "recog_no",  # 인정번호
        "RAWMTRL_NM": "raw_name",                # 원료명
        "PRIMARY_FNCLTY": "functionality",       # 주된 기능성
        "DAY_INTK_LOWLIMIT": "intake_low",       # 1일 섭취량 하한
        "DAY_INTK_HIGHLIMIT": "intake_high",     # 1일 섭취량 상한
        "IFTKN_ATNT_MATR_CN": "caution",         # 주의사항
    }),
}

# 검색할 때 들여다볼 칸들 (이 칸들을 합쳐 search_text를 만든다)
SEARCH_FIELDS = {
    "products": ["name", "company", "category", "functionality", "raw_materials", "indiv_raw", "etc_raw", "report_no"],
    "recognized": ["raw_name", "functionality", "company", "recog_no"],
    "individual": ["raw_name", "functionality", "recog_no"],
}


def normalize(text: str) -> str:
    """검색 비교용: 소문자로, 공백 제거 ("비타민 C" 와 "비타민C"를 같게 본다)."""
    return "".join((text or "").lower().split())


def create_tables(con: sqlite3.Connection) -> None:
    for table, cols in TABLES.values():
        names = list(cols.values())
        pk = names[0]
        col_sql = ", ".join(f"{c} TEXT" + (" PRIMARY KEY" if c == pk else "") for c in names)
        con.execute(f"DROP TABLE IF EXISTS {table}")
        con.execute(f"CREATE TABLE {table} ({col_sql}, search_text TEXT)")


def insert_rows(con: sqlite3.Connection, service: str, rows: list[dict]) -> None:
    table, cols = TABLES[service]
    names = list(cols.values())
    sql = f"INSERT OR REPLACE INTO {table} ({', '.join(names)}, search_text) VALUES ({', '.join('?' * (len(names) + 1))})"
    data = []
    # 신고번호 순으로 정렬해 넣는다 (같은 데이터면 같은 파일이 나오게)
    for r in sorted(rows, key=lambda r: str(r.get(next(iter(cols)), ""))):
        rec = {ours: (r.get(api) or "").strip() for api, ours in cols.items()}
        search = normalize(" ".join(rec[f] for f in SEARCH_FIELDS[table]))
        data.append([rec[n] for n in names] + [search])
    con.executemany(sql, data)
