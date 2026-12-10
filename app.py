"""건강기능식품 검색 — 식품안전나라 공공데이터 (검색은 저장된 파일에서, 비용 0원)."""
import pandas as pd
import streamlit as st

from hff.highlight import mark
from hff.search import FIELDS, LIMIT, count, open_db, search, shapes

st.set_page_config(page_title="건강기능식품 검색", page_icon="🔎", layout="wide")
st.markdown(
    "<style>mark{background:#fff3a3;padding:0 1px;border-radius:2px}"
    ".hff-text{white-space:pre-wrap;line-height:1.6;margin:0 0 .8rem 0}</style>",
    unsafe_allow_html=True,
)


@st.cache_resource
def get_con():
    return open_db()


con = get_con()

# 표마다: 목록에 보일 칸, 상세에 보일 칸, CSV 칸 이름
VIEW = {
    "products": {
        "list": {"name": "제품명", "company": "업소명", "shape": "제형", "category": "분류", "permit_date": "신고일자"},
        "title": lambda r: f"{r['name']} · {r['company']}",
        "meta": lambda r: f"신고번호 {r['report_no']} · 분류 {r['category'] or '-'} · 제형 {r['shape'] or '-'} · 신고 {r['permit_date']} · 소비기한 {r['shelf_life'] or '-'}",
        "body": {"functionality": "주된 기능성", "intake": "섭취방법", "caution": "섭취 시 주의사항",
                 "raw_materials": "기능성 원재료", "indiv_raw": "개별 원재료", "etc_raw": "기타 원재료",
                 "cap_raw": "캡슐 원재료", "standard": "기준규격"},
    },
    "recognized": {
        "list": {"raw_name": "원료명", "recog_no": "인정번호", "company": "업소명", "permit_date": "인정일자"},
        "title": lambda r: r["raw_name"],
        "meta": lambda r: f"인정번호 {r['recog_no']} · {r['company']} · 인정 {r['permit_date']}",
        "body": {"functionality": "기능성", "daily_intake": "1일 섭취량", "caution": "주의사항"},
    },
    "individual": {
        "list": {"raw_name": "원료명", "recog_no": "인정번호", "intake_low": "1일 섭취량 하한", "intake_high": "1일 섭취량 상한"},
        "title": lambda r: r["raw_name"],
        "meta": lambda r: f"인정번호 {r['recog_no']} · 1일 섭취량 {r['intake_low'] or '-'} ~ {r['intake_high'] or '-'}",
        "body": {"functionality": "주된 기능성", "caution": "주의사항"},
    },
}
EXAMPLES = {"products": "예: 6년근 홍삼, 피로", "recognized": "예: 혈압", "individual": "예: 갱년기"}


def condition_rows(table: str) -> list[tuple[str, str]]:
    """[+ 조건 추가]로 늘리는 조건 줄들. 돌려주는 값: [(기준, 검색어)]"""
    key = f"rows_{table}"
    if key not in st.session_state:
        st.session_state[key] = [0]
        st.session_state[f"next_{table}"] = 1
    conds = []
    for i, rid in enumerate(list(st.session_state[key])):
        c1, c2, c3 = st.columns([1.2, 5, 0.6], vertical_alignment="bottom")
        label = c1.selectbox("기준", list(FIELDS[table]), key=f"f_{table}_{rid}",
                             label_visibility="visible" if i == 0 else "collapsed")
        text = c2.text_input("검색어 — 쉼표(,)로 나누면 모두 포함된 것만", key=f"q_{table}_{rid}",
                             placeholder=EXAMPLES[table],
                             label_visibility="visible" if i == 0 else "collapsed")
        if len(st.session_state[key]) > 1 and c3.button("빼기", key=f"x_{table}_{rid}"):
            st.session_state[key].remove(rid)
            st.rerun()
        conds.append((label, text))
    if st.button("＋ 조건 추가", key=f"add_{table}"):
        st.session_state[key].append(st.session_state[f"next_{table}"])
        st.session_state[f"next_{table}"] += 1
        st.rerun()
    return conds


def show_detail(table: str, r: dict, words: list[str]) -> None:
    v = VIEW[table]
    st.markdown(f"#### {mark(v['title'](r), words)}", unsafe_allow_html=True)
    st.caption(v["meta"](r))
    for col, label in v["body"].items():
        if r.get(col):
            st.markdown(f"**{label}**")
            st.markdown(f"<div class='hff-text'>{mark(r[col], words)}</div>", unsafe_allow_html=True)


def results(table: str, res, words: list[str]) -> None:
    v = VIEW[table]
    total_all = count(con, table)
    pct = res.total / total_all * 100 if total_all else 0
    msg = f"전체 {total_all:,}건 중 **{res.total:,}건** 찾았어요 ({pct:.1f}%)"
    if res.total > LIMIT:
        msg += f" — 최근 {LIMIT:,}건만 보여요. 조건을 더 넣어 좁혀 보세요."
    st.markdown(msg)
    if res.terms:
        st.caption("찾은 말: " + " · ".join(
            f"[{t.label}] {t.text}" + (f" (+{', '.join(t.alts[1:])})" if len(t.alts) > 1 else "")
            for t in res.terms))

    rows = res.rows + res.partial
    if not rows:
        st.info("결과가 없어요. 검색어를 줄이거나, 다른 기준으로 찾아보세요.")
        return
    df = pd.DataFrame([{**{lab: r[c] for c, lab in v["list"].items()},
                        **({"맞은 단어": f"{r['_matched']}/{len(res.terms)}"} if "_matched" in r else {})}
                       for r in rows])
    if res.partial:
        st.warning(f"모든 단어가 맞는 결과가 적어서, 단어 {res.need}개 이상 맞는 결과 {len(res.partial)}건을 아래에 더했어요 ('맞은 단어' 칸).")
    ev = st.dataframe(df, hide_index=True, use_container_width=True, on_select="rerun",
                      selection_mode="single-row", key=f"df_{table}", height=min(420, 38 + 35 * len(df)))
    csv_cols = list(v["list"]) + list(v["body"]) if table != "products" else \
        ["report_no", "name", "company", "industry", "shape", "category", "permit_date", "shelf_life",
         "functionality", "intake", "caution", "raw_materials", "indiv_raw", "etc_raw", "cap_raw", "standard"]
    labels = {**v["list"], **v["body"], "report_no": "신고번호", "industry": "업종", "shelf_life": "소비기한"}
    csv = pd.DataFrame([{labels.get(c, c): r.get(c, "") for c in dict.fromkeys(csv_cols)} for r in rows])
    st.download_button("⬇ 목록 내려받기 (CSV·엑셀용)", csv.to_csv(index=False).encode("utf-8-sig"),
                       file_name=f"{table}_검색결과.csv", mime="text/csv", key=f"csv_{table}")
    sel = ev.selection.rows if ev and ev.selection else []
    st.caption("표에서 줄을 누르면 아래에 자세한 내용이 나와요.")
    if sel:
        with st.container(border=True):
            show_detail(table, rows[sel[0]], words)


def tab(table: str) -> None:
    conds = condition_rows(table)
    shape = None
    c1, c2 = st.columns([1.2, 5.6])
    if table == "products":
        s = c1.selectbox("제형", ["전체"] + shapes(con), key="shape")
        shape = None if s == "전체" else s
    syn = c2.toggle("같은 원료 다른 이름도 찾기 (예: 콘드로이친 → 상어연골)", key=f"syn_{table}")
    if not any(t.strip(" ,") for _, t in conds) and not shape:
        return
    res = search(con, table, conds, shape=shape, use_synonyms=syn)
    words = [a for t in res.terms for a in t.alts]
    results(table, res, words)


st.title("🔎 건강기능식품 검색")
st.caption(
    f"식품안전나라 공공데이터 · 제품 {count(con, 'products'):,}건 · "
    f"고시·인정 원료 {count(con, 'recognized'):,}건 · 개별인정형 {count(con, 'individual'):,}건"
)
t1, t2, t3 = st.tabs(["제품 (품목제조신고)", "기능성 원료 인정현황", "개별인정형 원료"])
with t1:
    tab("products")
with t2:
    tab("recognized")
with t3:
    tab("individual")

st.divider()
st.caption("자료: 식품의약품안전처 식품안전나라 Open API. 최신·정확한 정보는 식품안전나라에서 확인하세요. "
           "엑셀에서 여러 칸을 복사해 붙여 넣으면 쉼표로 나눈 것처럼 찾아요.")
