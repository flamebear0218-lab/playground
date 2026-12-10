"""건강기능식품 검색 — 식품안전나라 공공데이터 (검색은 저장된 파일에서, 비용 0원)."""
import streamlit as st

from hff.search import count, open_db, search, shapes

st.set_page_config(page_title="건강기능식품 검색", page_icon="🔎", layout="wide")


@st.cache_resource
def get_con():
    return open_db()


con = get_con()

st.title("🔎 건강기능식품 검색")
st.caption(
    f"식품안전나라 공공데이터 · 제품 {count(con, 'products'):,}건 · "
    f"고시·인정 원료 {count(con, 'recognized'):,}건 · 개별인정형 {count(con, 'individual'):,}건"
)

tab_p, tab_r, tab_i = st.tabs(["제품 (품목제조신고)", "기능성 원료 인정현황", "개별인정형 원료"])

with tab_p:
    c1, c2 = st.columns([3, 1])
    q = c1.text_input("검색어 (띄어쓰기로 여러 단어 → 모두 포함된 것만)", placeholder="예: 홍삼 피로, 유산균 배변, 회사명, 신고번호")
    shape = c2.selectbox("제형", ["전체"] + shapes(con))
    rows = search(con, "products", q, limit=100, shape=None if shape == "전체" else shape) if (q or shape != "전체") else []
    if q or shape != "전체":
        st.write(f"결과 {len(rows)}건" + (" (최대 100건까지 표시 — 검색어를 더 넣어 좁혀 보세요)" if len(rows) == 100 else ""))
    for r in rows:
        with st.expander(f"**{r['name']}** · {r['company']} · {r['shape']} · 신고 {r['permit_date']}"):
            st.markdown(f"**신고번호** {r['report_no']}　**분류** {r['category'] or '-'}　**소비기한** {r['shelf_life'] or '-'}")
            st.markdown("**주된 기능성**")
            st.text(r["functionality"] or "-")
            st.markdown("**섭취방법**")
            st.text(r["intake"] or "-")
            st.markdown("**섭취 시 주의사항**")
            st.text(r["caution"] or "-")
            st.markdown("**원재료**")
            st.text("\n".join(x for x in [r["raw_materials"], r["indiv_raw"], r["etc_raw"], r["cap_raw"]] if x) or "-")
            st.markdown("**기준규격**")
            st.text(r["standard"] or "-")

with tab_r:
    q2 = st.text_input("원료명 또는 기능성", placeholder="예: 혈압, 관절, 글루코사민", key="q2")
    if q2:
        rows = search(con, "recognized", q2, limit=100)
        st.write(f"결과 {len(rows)}건")
        for r in rows:
            with st.expander(f"**{r['raw_name']}** · 인정번호 {r['recog_no']} · {r['company']}"):
                st.markdown("**기능성**"); st.text(r["functionality"] or "-")
                st.markdown("**1일 섭취량**"); st.text(r["daily_intake"] or "-")
                st.markdown("**주의사항**"); st.text(r["caution"] or "-")

with tab_i:
    q3 = st.text_input("원료명 또는 기능성", placeholder="예: 갱년기, 혈당, 면역", key="q3")
    if q3:
        rows = search(con, "individual", q3, limit=100)
        st.write(f"결과 {len(rows)}건")
        for r in rows:
            with st.expander(f"**{r['raw_name']}** · 인정번호 {r['recog_no']}"):
                st.markdown("**주된 기능성**"); st.text(r["functionality"] or "-")
                st.markdown(f"**1일 섭취량** {r['intake_low'] or '-'} ~ {r['intake_high'] or '-'}")
                st.markdown("**주의사항**"); st.text(r["caution"] or "-")

st.divider()
st.caption("자료: 식품의약품안전처 식품안전나라 Open API. 최신·정확한 정보는 식품안전나라에서 확인하세요.")
