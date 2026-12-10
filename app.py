"""건강기능식품 검색 — 식품안전나라 공공데이터 (검색은 저장된 파일에서, 비용 0원)."""
import re
import threading

import pandas as pd
import streamlit as st
from PIL import Image

from hff import food
from hff.highlight import mark
from hff.links import NotifiedIndex, RecogIndex, functional_raws, intake_text, row_key
from hff.schema import strip_parens
from hff.search import FIELDS, LIMIT, count, data_version, open_db, search, shapes

# 브라우저 탭 아이콘: 투명한 그림(아무것도 안 보이게)
st.set_page_config(page_title="건강기능식품 검색", page_icon=Image.new("RGBA", (16, 16), (0, 0, 0, 0)),
                   layout="wide")
st.markdown("""<style>
mark{background:#fff3a3;padding:0 1px;border-radius:2px}
.hff-text{white-space:pre-wrap;line-height:1.6;margin:0 0 .8rem 0}
/* 검색칸 안쪽 오른쪽의 동그란 ✕ */
div[class*="st-key-q_"] input{padding-right:2.4rem}
div[class*="st-key-clr_"]{position:relative;height:0;margin-top:-1rem;z-index:5;width:100% !important}
div[class*="st-key-clr_"] button{position:absolute;top:-2.05rem;right:.55rem;
  width:1.35rem;height:1.35rem;min-height:0;padding:0;border:none;border-radius:50%;
  background:#c9c9c9;color:#fff;font-size:.7rem;line-height:1}
div[class*="st-key-clr_"] button:hover{background:#8a8a8a;color:#fff}
/* 비교 표 */
.hff-cmp{width:100%;border-collapse:collapse;table-layout:fixed;font-size:.92rem}
.hff-cmp th,.hff-cmp td{border:1px solid #e6e6e6;padding:.5rem .6rem;vertical-align:top;
  white-space:pre-wrap;line-height:1.55;word-break:break-all}
.hff-cmp th{background:#f6f6f6;text-align:left}
.hff-cmp td.k{background:#fafafa;font-weight:600;width:9rem}
</style>""", unsafe_allow_html=True)


# 데이터 파일 내용이 바뀌면(매주 갱신) 지문이 바뀌고 → 연결·색인을 새로 만든다.
# (지문 없이 저장해 두면 서버가 옛 파일을 계속 붙잡고 있어서, 새 표가 없다는 오류가 났다)
@st.cache_resource
def get_con(version: str):
    return open_db()


@st.cache_resource
def get_index(version: str):
    return RecogIndex(get_con(version))


@st.cache_resource
def get_notified(version: str):
    return NotifiedIndex(get_con(version))


@st.cache_data(ttl=600)
def current_version() -> str:
    return data_version()  # 10분마다 한 번만 확인


VERSION = current_version()
con = get_con(VERSION)
idx = get_index(VERSION)
nidx = get_notified(VERSION)


class FoodLoader:
    """일반식품 검색 파일(압축 77MB)을 뒤에서 받아 푼다. 그동안 다른 탭은 그대로 쓸 수 있다."""

    def __init__(self, version: str):
        self.version, self.progress, self.error, self.con = version, 0.0, None, None
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self) -> None:
        try:
            have = food.LOCAL_VERSION.read_text().strip() if food.LOCAL_VERSION.exists() else ""
            if not food.DB.exists() or have != self.version:
                food.download_db(self.version, progress=lambda x: setattr(self, "progress", x))
            self.con = food.open_food()
        except Exception as e:  # noqa: BLE001
            self.error = f"{type(e).__name__}: {e}"


@st.cache_resource
def get_food(version: str) -> FoodLoader:
    return FoodLoader(version)


FOOD_VERSION = food.VERSION_FILE.read_text().strip() if food.VERSION_FILE.exists() else ""
food_loader = get_food(FOOD_VERSION) if FOOD_VERSION else None


def con_for(table: str):
    if table == "foods":
        return food_loader.con if food_loader else None
    return con

TABS = {"products": "제품 (품목제조신고)", "notified": "고시형 원료 (공전)",
        "recognized": "기능성 원료 인정현황", "individual": "개별인정형 원료", "foods": "일반식품"}
COMPARE_MAX = 3

# 표마다: 목록에 보일 칸, 상세에 보일 칸
VIEW = {
    "products": {
        "list": {"name": "제품명", "company": "업소명", "shape": "제형", "category": "분류", "permit_date": "신고일자"},
        "title": lambda r: r["name"],
        "meta": {"report_no": "신고번호", "category": "분류", "shape": "제형", "permit_date": "신고일자", "shelf_life": "소비기한"},
        "body": {"functionality": "주된 기능성", "intake": "섭취방법", "caution": "섭취 시 주의사항",
                 "raw_materials": "기능성 원재료", "indiv_raw": "개별 원재료", "etc_raw": "기타 원재료",
                 "cap_raw": "캡슐 원재료", "standard": "기준규격"},
    },
    "recognized": {
        "list": {"raw_name": "원료명", "recog_no": "인정번호", "company": "업소명", "permit_date": "인정일자"},
        "title": lambda r: r["raw_name"],
        "meta": {"recog_no": "인정번호", "permit_date": "인정일자"},
        "body": {"functionality": "기능성", "daily_intake": "1일 섭취량", "caution": "주의사항"},
    },
    "individual": {
        "list": {"raw_name": "원료명", "recog_no": "인정번호", "intake_low": "1일 섭취량 하한", "intake_high": "1일 섭취량 상한"},
        "title": lambda r: r["raw_name"],
        "meta": {"recog_no": "인정번호", "intake_low": "1일 섭취량 하한", "intake_high": "1일 섭취량 상한"},
        "body": {"functionality": "주된 기능성", "caution": "주의사항"},
    },
    "foods": {
        "list": {"name": "제품명", "company": "업소명", "food_type": "식품유형", "permit_date": "보고일자"},
        "title": lambda r: r["name"],
        "meta": {"report_no": "품목제조보고번호", "food_type": "식품유형", "permit_date": "보고일자",
                 "shelf_life": "소비기한"},
        "body": {"raw": "원재료"},
    },
    "notified": {
        "list": {"name": "원료명", "intake": "1일 섭취량", "functionality": "주된 기능성"},
        "title": lambda r: r["name"],
        "meta": {"intake": "1일 섭취량", "updated": "최종 수정일"},
        "body": {"functionality": "주된 기능성", "intake_memo": "섭취량 참고", "caution": "섭취 시 주의사항",
                 "indicator": "기능(지표)성분 원료"},
    },
}


# ---------- 화면 상태 (조건 줄) ----------
# 검색칸·기준·제형·탭은 주소(링크)에 저장된다 → 링크를 보내면 같은 검색이 열린다.

def _init_rows() -> None:
    """처음 열 때: 링크에 담긴 조건 줄 번호대로 줄을 만든다."""
    if st.session_state.get("_ready"):
        return
    for table in TABS:
        ids = sorted({int(m.group(1)) for k in st.query_params
                      for m in [re.fullmatch(rf"[fq]_{table}_(\d+)", k)] if m})
        st.session_state[f"rows_{table}"] = ids or [0]
        st.session_state[f"next_{table}"] = (max(ids) + 1) if ids else 1
    st.session_state["_ready"] = True


def _clear_row(table: str, rid: int) -> None:
    st.session_state[f"q_{table}_{rid}"] = ""
    st.session_state[f"f_{table}_{rid}"] = "전체"


def _reset_selection(table: str) -> None:
    st.session_state.pop(f"df_{table}", None)


def on_clear(table: str, rid: int) -> None:
    st.session_state[f"q_{table}_{rid}"] = ""
    _reset_selection(table)


def on_remove(table: str, rid: int) -> None:
    _clear_row(table, rid)  # 링크에서도 지워지게 기본값으로 돌린 뒤 뺀다
    st.session_state[f"rows_{table}"].remove(rid)
    _reset_selection(table)


def on_add(table: str) -> None:
    rid = st.session_state[f"next_{table}"]
    st.session_state[f"rows_{table}"].append(rid)
    st.session_state[f"next_{table}"] = rid + 1


def on_reset() -> None:
    """전체 초기화: 모든 탭의 조건·제형·선택을 처음 상태로."""
    for table in TABS:
        for rid in st.session_state[f"rows_{table}"]:
            _clear_row(table, rid)
        st.session_state[f"rows_{table}"] = st.session_state[f"rows_{table}"][:1]
        _reset_selection(table)
    st.session_state["shape"] = "전체"


def goto(table: str, label: str, query: str) -> None:
    """다른 탭(또는 같은 탭)으로 가서 조건 하나로 새로 찾기."""
    for t in TABS:
        _reset_selection(t)
    for rid in st.session_state[f"rows_{table}"]:
        _clear_row(table, rid)
    first = st.session_state[f"rows_{table}"][0]
    st.session_state[f"rows_{table}"] = [first]
    st.session_state[f"f_{table}_{first}"] = label
    st.session_state[f"q_{table}_{first}"] = query
    if table == "products":
        st.session_state["shape"] = "전체"
    st.session_state["tab"] = TABS[table]


def on_company(table: str, company: str) -> None:
    """업소명을 누르면: 그 업소의 제품 전체 보기 (일반식품은 일반식품 탭에서)."""
    goto("foods" if table == "foods" else "products", "업소명", company)


# ---------- 화면 조각 ----------

def condition_rows(table: str) -> list[tuple[str, str]]:
    conds = []
    rows = list(st.session_state[f"rows_{table}"])
    for i, rid in enumerate(rows):
        c1, c2, c3 = st.columns([1.2, 5.35, 0.6], vertical_alignment="bottom")
        vis = "visible" if i == 0 else "collapsed"
        fkey, qkey = f"f_{table}_{rid}", f"q_{table}_{rid}"
        label = c1.selectbox("기준", list(FIELDS[table]), key=fkey, label_visibility=vis, bind="query-params")
        with c2:
            text = st.text_input("검색어", key=qkey, label_visibility=vis, bind="query-params")
            if text:
                st.button("✕", key=f"clr_{table}_{rid}", help="검색어 지우기",
                          on_click=on_clear, args=(table, rid))
        if len(rows) > 1:
            c3.button("빼기", key=f"x_{table}_{rid}", on_click=on_remove, args=(table, rid))
        conds.append((label, text))
    return conds


def _html_meta(table: str, r: dict) -> str:
    return " · ".join(f"{lab} {r.get(c) or '-'}" for c, lab in VIEW[table]["meta"].items())


def show_detail(table: str, r: dict, words: list[str]) -> None:
    v = VIEW[table]
    st.markdown(f"#### {mark(v['title'](r), words)}", unsafe_allow_html=True)
    if r.get("company"):
        st.button(f"🏢 {r['company']} — 이 업소 제품 전체 보기", key=f"co_{table}",
                  on_click=on_company, args=(table, r["company"]))
    st.caption(_html_meta(table, r))
    if table == "products":
        raw_info(r)
    elif table != "foods":
        users_link(table, r)
    for col, label in v["body"].items():
        if r.get(col):
            st.markdown(f"**{label}**")
            st.markdown(f"<div class='hff-text'>{mark(r[col], words)}</div>", unsafe_allow_html=True)
    if table == "notified":
        specs_table(nidx.specs_for_name(r["name"]), words)
    elif table in ("recognized", "individual"):
        key = row_key(r)
        if key:
            specs_table(nidx.specs_for_recog(key), words)


def specs_table(specs: list[dict], words: list[str]) -> None:
    """건강기능식품공전(I0960)의 기준·규격 표."""
    if not specs:
        return
    st.markdown(f"**기준·규격** <span style='color:#888'>(건강기능식품공전 · {len(specs)}항목)</span>",
                unsafe_allow_html=True)
    body = "".join(
        f"<tr><td>{mark(x['test_item'], words)}</td><td>{mark(x['spec'] or x['spec_value'] or '-', words)}</td>"
        f"<td>{mark(x['unit'] or '', [])}</td><td>{mark(x['source'] or '', [])}</td></tr>" for x in specs)
    st.markdown("<table class='hff-cmp'><tr><th style='width:22%'>시험 항목</th><th>기준·규격</th>"
                f"<th style='width:9%'>단위</th><th style='width:22%'>출처</th></tr>{body}</table>",
                unsafe_allow_html=True)

def _short(text: str, n: int = 90) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[:n] + "…"


def raw_info(r: dict) -> None:
    """제품의 기능성 원재료 → 원료 탭 연결."""
    raws = functional_raws(r)
    if not raws:
        return
    with st.expander(f"🧪 기능성 원료 정보 ({len(raws)}종)", expanded=True):
        for i, (raw, keys) in enumerate(raws):
            refs = [ref for k in keys for ref in idx.find(k)]
            c1, c2 = st.columns([5, 1.6], vertical_alignment="center")
            if refs:
                lines = []
                for ref in refs:
                    kind = "개별인정형" if ref.table == "individual" else "기능성 원료 인정"
                    intake = ref.row.get("daily_intake") or " ~ ".join(
                        x for x in [ref.row.get("intake_low"), ref.row.get("intake_high")] if x)
                    lines.append(f"<span style='color:#888'>[{kind}]</span> {mark(_short(ref.row.get('functionality')), [])}"
                                 + (f" <span style='color:#888'>· 1일 {mark(_short(intake, 40), [])}</span>" if intake else ""))
                c1.markdown(f"**{mark(raw, [])}**<br>" + "<br>".join(lines), unsafe_allow_html=True)
                ref = refs[0]
                c2.button("원료 탭에서 보기", key=f"rawgo_{i}", use_container_width=True,
                          on_click=goto, args=(ref.table, "인정번호", keys[0]))
            else:
                n = nidx.match(raw)
                if n:
                    intake = intake_text(n)
                    c1.markdown(f"**{mark(raw, [])}**<br><span style='color:#888'>[고시형 · {mark(n['name'], [])}]</span> "
                                f"{mark(_short(n.get('functionality')), [])}"
                                + (f" <span style='color:#888'>· 1일 {mark(intake, [])}</span>" if intake else ""),
                                unsafe_allow_html=True)
                    c2.button("공전 탭에서 보기", key=f"rawgo_{i}", use_container_width=True,
                              on_click=goto, args=("notified", "원료명", n["name"]))
                else:
                    bare = strip_parens(raw).strip()
                    c1.markdown(f"**{mark(raw, [])}** <span style='color:#888'>· 공전 품목분류에서 찾지 못했어요</span>",
                                unsafe_allow_html=True)
                    c2.button("이 원료 쓴 제품", key=f"rawgo_{i}", use_container_width=True,
                              on_click=goto, args=("products", "원재료", bare))


def users_link(table: str, r: dict) -> None:
    """원료 → 이 원료를 쓴 제품."""
    if table == "notified":
        bare = strip_parens(r["name"]).strip()
        n = search(con, "products", [("원재료", bare)]).total
        if n:
            st.button(f"📦 원재료에 '{bare}' 들어간 제품 {n:,}건 보기", key=f"users_{table}",
                      on_click=goto, args=("products", "원재료", bare))
        return
    key = row_key(r)
    if not key:
        return
    n = search(con, "products", [("인정번호", key)]).total
    if n:
        st.button(f"📦 이 원료를 쓴 제품 {n:,}건 보기", key=f"users_{table}",
                  on_click=goto, args=("products", "인정번호", key))
    else:
        st.caption("이 원료를 원재료로 적은 제품을 찾지 못했어요.")


def show_compare(table: str, picked: list[dict], words: list[str]) -> None:
    v = VIEW[table]
    fields = {**({"company": "업소명"} if table != "individual" else {}), **v["meta"], **v["body"]}
    head = "".join(f"<th>{mark(v['title'](r), words)}</th>" for r in picked)
    body = ""
    for col, lab in fields.items():
        if not any(r.get(col) for r in picked):
            continue
        cells = "".join(f"<td>{mark(r.get(col) or '-', words)}</td>" for r in picked)
        body += f"<tr><td class='k'>{lab}</td>{cells}</tr>"
    st.markdown(f"<table class='hff-cmp'><tr><th style='width:9rem'></th>{head}</tr>{body}</table>",
                unsafe_allow_html=True)
    if table != "individual":
        cols = st.columns(len(picked))
        for i, r in enumerate(picked):
            cols[i].button(f"🏢 {r['company']} 제품 전체", key=f"cmpco_{table}_{i}",
                           on_click=on_company, args=(table, r["company"]))


def results(table: str, res, words: list[str]) -> None:
    v = VIEW[table]
    total_all = count(con_for(table), table)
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
    if table == "notified":
        for r in rows:
            r["intake"] = intake_text(r)
    if not rows:
        st.info("결과가 없어요. 검색어를 줄이거나, 다른 기준으로 찾아보세요.")
        return
    df = pd.DataFrame([{**{lab: r[c] for c, lab in v["list"].items()},
                        **({"맞은 단어": f"{r['_matched']}/{len(res.terms)}"} if "_matched" in r else {})}
                       for r in rows])
    if res.partial:
        st.warning(f"모든 단어가 맞는 결과가 적어서, 단어 {res.need}개 이상 맞는 결과 {len(res.partial)}건을 아래에 더했어요 ('맞은 단어' 칸).")
    ev = st.dataframe(df, hide_index=True, use_container_width=True, on_select="rerun",
                      selection_mode="multi-row", key=f"df_{table}", height=min(420, 38 + 35 * len(df)))
    csv_cols = ["report_no", "name", "company", "industry", "shape", "category", "permit_date", "shelf_life",
                "functionality", "intake", "caution", "raw_materials", "indiv_raw", "etc_raw", "cap_raw",
                "standard"] if table == "products" else list(dict.fromkeys([*v["list"], *v["meta"], *v["body"]]))
    labels = {**v["list"], **v["meta"], **v["body"], "report_no": "신고번호", "industry": "업종",
              "shelf_life": "소비기한", "name": "제품명", "company": "업소명"}
    csv = pd.DataFrame([{labels.get(c, c): r.get(c, "") for c in csv_cols} for r in rows])
    st.download_button("⬇ 목록 내려받기 (CSV·엑셀용)", csv.to_csv(index=False).encode("utf-8-sig"),
                       file_name=f"{table}_검색결과.csv", mime="text/csv", key=f"csv_{table}")

    sel = [i for i in (ev.selection.rows if ev and ev.selection else []) if i < len(rows)]
    if not sel:
        st.caption("표에서 줄을 고르면 아래에 자세한 내용이, 2~3개를 고르면 나란히 비교가 나와요.")
        return
    with st.container(border=True):
        if len(sel) == 1:
            show_detail(table, rows[sel[0]], words)
        else:
            if len(sel) > COMPARE_MAX:
                st.caption(f"비교는 {COMPARE_MAX}개까지예요. 먼저 고른 {COMPARE_MAX}개만 보여요.")
            show_compare(table, [rows[i] for i in sel[:COMPARE_MAX]], words)


@st.fragment(run_every=3)
def food_waiting() -> None:
    """일반식품 파일을 받는 동안 3초마다 진행을 보여 주고, 다 되면 화면을 새로 그린다."""
    if food_loader is None:
        st.info("일반식품 데이터를 준비하고 있어요. (GitHub에서 처음 만드는 중 — 잠시 뒤 다시 열어 주세요)")
        return
    if food_loader.con is not None:
        st.rerun()
    if food_loader.error:
        st.error("일반식품 데이터를 받지 못했어요. 잠시 뒤 새로고침해 주세요.")
        st.caption(food_loader.error)
        return
    st.info("일반식품 109만 건을 준비하고 있어요. 처음 한 번만, 1~2분 걸려요. 다른 탭은 그대로 쓸 수 있어요.")
    st.progress(min(food_loader.progress, 1.0))


@st.cache_data(max_entries=300, ttl=3600, show_spinner=False)
def cached_search(version: str, table: str, conds: tuple, shape):
    """같은 검색은 한 시간 동안 저장해 둔 결과를 다시 쓴다 (화면을 다시 그릴 때마다 다시 찾지 않게).
    version이 바뀌면(데이터 갱신) 저장한 결과는 저절로 안 쓰인다."""
    return search(con_for(table), table, list(conds), shape=shape, use_synonyms=True)  # 다른 이름: 항상 켬


def tab(table: str) -> None:
    if table == "foods" and con_for("foods") is None:
        food_waiting()
        return
    conds = condition_rows(table)
    shape = None
    c1, c2, _ = st.columns([1.2, 1.2, 4.75], vertical_alignment="bottom")
    if table == "products":
        s = c1.selectbox("제형", ["전체"] + shapes(con), key="shape", bind="query-params")
        shape = None if s == "전체" else s
        c2.button("＋ 조건 추가", key=f"add_{table}", on_click=on_add, args=(table,))
    else:
        c1.button("＋ 조건 추가", key=f"add_{table}", on_click=on_add, args=(table,))
    if not any(t.strip(" ,") for _, t in conds) and not shape:
        return
    ver = FOOD_VERSION if table == "foods" else VERSION
    res = cached_search(ver, table, tuple(conds), shape)
    words = [a for t in res.terms for a in t.alts]
    results(table, res, words)


# ---------- 화면 ----------
_init_rows()

h1, h2 = st.columns([5, 1], vertical_alignment="bottom")
h1.title("건강기능식품 검색")
h2.button("↺ 전체 초기화", on_click=on_reset, use_container_width=True)
st.caption(
    f"식품안전나라 공공데이터 · 제품 {count(con, 'products'):,}건 · "
    f"고시·인정 원료 {count(con, 'recognized'):,}건 · 개별인정형 {count(con, 'individual'):,}건 · "
    "일반식품 109만 건 · 검색하면 주소창 링크에 검색 조건이 담겨요. 링크를 보내면 같은 결과가 열려요."
)
tabs = st.tabs(list(TABS.values()), key="tab", bind="query-params", on_change="rerun")
# 모든 탭을 매번 그린다: 안 보이는 탭의 검색칸도 있어야 다른 탭으로 옮겨 갈 때 링크에 조건이 담긴다
for (table, _), t in zip(TABS.items(), tabs):
    with t:
        tab(table)

st.divider()
st.caption("자료: 식품의약품안전처 식품안전나라 Open API. 최신·정확한 정보는 식품안전나라에서 확인하세요.")
