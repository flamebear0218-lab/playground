"""일반식품/건강기능식품 검색 — 식품안전나라 공공데이터 (검색은 저장된 파일에서, 비용 0원).

화면 구성(ERP처럼): 왼쪽 메뉴(홈 / 건강기능식품 / 일반식품 / 관리) → 각 기능 화면.
"""
import os
import re
import threading

import pandas as pd
import streamlit as st
from PIL import Image

from hff import access, food, theme
from hff.highlight import mark
from hff.links import NotifiedIndex, RecogIndex, functional_raws, intake_text, row_key
from hff.schema import strip_parens
from hff.store import GitHubStore, LocalStore
from hff.search import FIELDS, LIMIT, count, data_version, open_db, search, shapes

# 브라우저 탭 아이콘: 투명한 그림(아무것도 안 보이게)
APP_TITLE = "일반식품/건강기능식품 검색"
st.set_page_config(page_title=APP_TITLE, page_icon=Image.new("RGBA", (16, 16), (0, 0, 0, 0)),
                   layout="wide", initial_sidebar_state="expanded")
st.markdown("""<style>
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
/* 왼쪽 메뉴 색·강조색·글자 크기·모서리는 관리 > 화면 꾸미기(theme.py)에서 */
.hff-brand{font-size:1.05rem;font-weight:800;padding:.2rem 0 .1rem}
.hff-brand-sub{font-size:.78rem}
.hff-user{font-size:.82rem;opacity:.85;margin-top:.4rem}
/* 위치 표시줄 (홈 > 건강기능식품 > 제품 검색) */
.hff-crumb{font-size:.85rem;color:#7b8794;margin-bottom:.1rem}
/* 메인 화면 카드 */
.hff-card{border:1px solid #e3e8f0;padding:1rem 1.1rem;background:#fff;height:100%}
.hff-card h4{margin:0 0 .3rem 0;font-size:1.02rem}
.hff-card p{margin:0;color:#6b7684;font-size:.86rem;line-height:1.5}
.hff-kpi{background:#f5f7fb;padding:.6rem .9rem}
.hff-kpi .n{font-size:1.45rem;font-weight:800}
.hff-login{max-width:460px;margin:8vh auto 0;padding:2rem 2.2rem;border:1px solid #e3e8f0;border-radius:14px;
  background:#fff;box-shadow:0 6px 24px rgba(31,45,74,.08)}
.hff-kpi .l{font-size:.8rem;color:#6b7684}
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
    """일반식품 검색 파일(압축 77MB)을 뒤에서 받아 푼다. 그동안 다른 메뉴는 그대로 쓸 수 있다."""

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

# 표 → (메뉴 묶음, 화면 이름, 설명)
TABS = {
    "products": ("건강기능식품", "제품 검색 (품목제조신고)", "건강기능식품 제품의 기능성·섭취방법·원재료·기준규격"),
    "notified": ("건강기능식품", "고시형 원료 (공전)", "고시형 원료의 기능성·1일 섭취량과 공전 기준·규격"),
    "recognized": ("건강기능식품", "기능성 원료 인정현황", "개별인정 원료의 인정 기능성·1일 섭취량"),
    "individual": ("건강기능식품", "개별인정형 원료", "개별인정형 원료의 기능성·섭취량 상하한"),
    "foods": ("일반식품", "제품 검색 (품목제조보고)", "일반식품 109만 건의 식품유형·원재료·소비기한·용법"),
}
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
                 "shelf_life": "소비기한", "industry": "업종"},
        "body": {"raw": "원재료", "raw_order": "원재료 순번", "usage": "용법", "dispos": "성상",
                 "packaging": "포장재질"},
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
# 검색칸·기준·제형은 주소(링크)에 저장된다 → 링크를 보내면 같은 검색이 열린다.
# 값은 '_saved'에도 따로 적어 둔다: 메뉴로 다른 화면에 갔다 와도 조건이 남게 (화면에 없는 칸은 지워지기 때문).

DEFAULTS = {"f": "전체", "q": "", "shape": "전체"}


def _saved() -> dict:
    return st.session_state.setdefault("_saved", {})


def set_val(key: str, value: str) -> None:
    st.session_state[key] = value
    _saved()[key] = value


def restore(key: str, default: str, allowed=None) -> None:
    """화면에 칸을 만들기 전에: 적어 둔 값이 있으면 되살린다.
    (화면을 옮기면 Streamlit이 칸 값을 지우면서 이름만 남겨 둘 때가 있다 → '있는지'가 아니라 '꺼내지는지'로 본다)"""
    try:
        value = st.session_state[key]
    except KeyError:
        value = None
    if value is None or (allowed is not None and value not in allowed):
        value = _saved().get(key, default)
        if allowed is not None and value not in allowed:  # 링크에 이상한 값이 있으면
            value = default
        st.session_state[key] = value


def _init_rows() -> None:
    """처음 열 때: 링크에 담긴 조건을 읽는다."""
    if st.session_state.get("_ready"):
        return
    for table in TABS:
        ids = sorted({int(m.group(1)) for k in st.query_params
                      for m in [re.fullmatch(rf"[fq]_{table}_(\d+)", k)] if m})
        st.session_state[f"rows_{table}"] = ids or [0]
        st.session_state[f"next_{table}"] = (max(ids) + 1) if ids else 1
    for k, v in st.query_params.items():
        if re.fullmatch(r"[fq]_\w+_\d+|shape", k):
            _saved()[k] = v
    st.session_state["_ready"] = True


def sync_url(table: str | None) -> None:
    """지금 화면의 조건을 주소(링크)에 담는다. 기본값인 칸은 빼서 주소를 짧게."""
    params = {}
    if table:
        for rid in st.session_state[f"rows_{table}"]:
            for kind in ("f", "q"):
                v = st.session_state.get(f"{kind}_{table}_{rid}", DEFAULTS[kind])
                if v != DEFAULTS[kind]:
                    params[f"{kind}_{table}_{rid}"] = v
        if table == "products" and st.session_state.get("shape", "전체") != "전체":
            params["shape"] = st.session_state["shape"]
    if dict(st.query_params) != params:
        st.query_params.from_dict(params)


def _clear_row(table: str, rid: int) -> None:
    set_val(f"q_{table}_{rid}", "")
    set_val(f"f_{table}_{rid}", "전체")


def _reset_selection(table: str) -> None:
    st.session_state.pop(f"df_{table}", None)


def on_clear(table: str, rid: int) -> None:
    set_val(f"q_{table}_{rid}", "")
    _reset_selection(table)


def on_remove(table: str, rid: int) -> None:
    _clear_row(table, rid)  # 링크에서도 지워지게 기본값으로 돌린 뒤 뺀다
    st.session_state[f"rows_{table}"].remove(rid)
    _reset_selection(table)


def on_add(table: str) -> None:
    rid = st.session_state[f"next_{table}"]
    st.session_state[f"rows_{table}"].append(rid)
    st.session_state[f"next_{table}"] = rid + 1


def on_reset(table: str) -> None:
    """이 화면 초기화: 조건·제형·선택을 처음 상태로."""
    for rid in st.session_state[f"rows_{table}"]:
        _clear_row(table, rid)
    st.session_state[f"rows_{table}"] = st.session_state[f"rows_{table}"][:1]
    _reset_selection(table)
    if table == "products":
        set_val("shape", "전체")


def goto(table: str, label: str, query: str) -> None:
    """다른 탭(또는 같은 탭)으로 가서 조건 하나로 새로 찾기."""
    for t in TABS:
        _reset_selection(t)
    for rid in st.session_state[f"rows_{table}"]:
        _clear_row(table, rid)
    first = st.session_state[f"rows_{table}"][0]
    st.session_state[f"rows_{table}"] = [first]
    set_val(f"f_{table}_{first}", label)
    set_val(f"q_{table}_{first}", query)
    if table == "products":
        set_val("shape", "전체")
    # 화면 전환은 아래 '화면' 부분에서 (콜백 안에서는 바꿀 수 없음). 링크에도 조건이 담기게 함께 넘긴다
    st.session_state["_goto"] = (table, {f"f_{table}_{first}": label, f"q_{table}_{first}": query})


def on_company(table: str, company: str) -> None:
    """업소명을 누르면: 그 업소의 제품 전체 보기 (일반식품은 일반식품 화면에서)."""
    goto("foods" if table == "foods" else "products", "업소명", company)


# ---------- 화면 조각 ----------

def condition_rows(table: str) -> list[tuple[str, str]]:
    conds = []
    rows = list(st.session_state[f"rows_{table}"])
    for i, rid in enumerate(rows):
        c1, c2, c3 = st.columns([1.2, 5.35, 0.6], vertical_alignment="bottom")
        vis = "visible" if i == 0 else "collapsed"
        fkey, qkey = f"f_{table}_{rid}", f"q_{table}_{rid}"
        restore(fkey, "전체", allowed=list(FIELDS[table]))
        restore(qkey, "")
        label = c1.selectbox("기준", list(FIELDS[table]), key=fkey, label_visibility=vis)
        with c2:
            text = st.text_input("검색어", key=qkey, label_visibility=vis)
        _saved()[fkey], _saved()[qkey] = label, text
        with c2:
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
    """제품의 기능성 원재료 → 원료 화면 연결."""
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
                c2.button("원료 화면에서 보기", key=f"rawgo_{i}", width="stretch",
                          on_click=goto, args=(ref.table, "인정번호", keys[0]))
            else:
                n = nidx.match(raw)
                if n:
                    intake = intake_text(n)
                    c1.markdown(f"**{mark(raw, [])}**<br><span style='color:#888'>[고시형 · {mark(n['name'], [])}]</span> "
                                f"{mark(_short(n.get('functionality')), [])}"
                                + (f" <span style='color:#888'>· 1일 {mark(intake, [])}</span>" if intake else ""),
                                unsafe_allow_html=True)
                    c2.button("공전 화면에서 보기", key=f"rawgo_{i}", width="stretch",
                              on_click=goto, args=("notified", "원료명", n["name"]))
                else:
                    bare = strip_parens(raw).strip()
                    c1.markdown(f"**{mark(raw, [])}** <span style='color:#888'>· 공전 품목분류에서 찾지 못했어요</span>",
                                unsafe_allow_html=True)
                    c2.button("이 원료 쓴 제품", key=f"rawgo_{i}", width="stretch",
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
    ev = st.dataframe(df, hide_index=True, width="stretch", on_select="rerun",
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
    st.info("일반식품 109만 건을 준비하고 있어요. 처음 한 번만, 1~2분 걸려요. 다른 메뉴는 그대로 쓸 수 있어요.")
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
        restore("shape", "전체", allowed=["전체"] + shapes(con))
        s = c1.selectbox("제형", ["전체"] + shapes(con), key="shape")
        _saved()["shape"] = s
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


# ---------- 설정 · 로그인 · 권한 ----------

def secret(*path, default=None):
    """Streamlit 비밀값(Secrets) 읽기. 없으면 default."""
    try:
        v = st.secrets
        for k in path:
            v = v[k]
        return v
    except Exception:  # noqa: BLE001 (비밀값 파일이 아예 없을 때도)
        return default


AUTH_ON = secret("auth", "client_id") is not None        # 구글 로그인 설정이 들어 있으면 켜짐
DEV_USER = os.environ.get("HFF_DEV_USER", "")             # 내 컴퓨터에서 시험할 때만 쓰는 가짜 로그인
BOOT_ADMINS = [e for e in list(secret("admins", default=[]) or [])
               + os.environ.get("HFF_ADMINS", "").split(",") if e.strip()]


@st.cache_resource
def get_store():
    token = secret("store", "token")
    if token:
        return GitHubStore(secret("store", "repo", default="flamebear0218-lab/playground-config"), token)
    return LocalStore(food.ROOT / "data" / "local_store")


store = get_store()
STORE_OK = isinstance(store, GitHubStore)


@st.cache_data(ttl=30, show_spinner=False)
def load_users() -> dict:
    return access.load(store)


@st.cache_data(ttl=60, show_spinner=False)
def load_theme() -> dict:
    return theme.merged(store.read(theme.PATH)[0])


def current_email() -> str:
    if AUTH_ON:
        return (st.user.get("email") or "") if st.user.is_logged_in else ""
    return DEV_USER


def login_screen() -> None:
    st.markdown(f"<div class='hff-login'><h3 style='margin:0'>{APP_TITLE}</h3>"
                "<p style='color:#6b7684;margin:.6rem 0 1.2rem'>관리자가 허용한 사람만 쓸 수 있어요.<br>"
                "구글 계정으로 로그인해 주세요.</p></div>", unsafe_allow_html=True)
    _, c, _ = st.columns([1, 1, 1])
    c.button("Google 계정으로 로그인", type="primary", width="stretch", on_click=st.login)


def denied_screen(email: str) -> None:
    st.markdown(f"<div class='hff-login'><h3 style='margin:0'>사용 권한이 없어요</h3>"
                f"<p style='color:#6b7684;margin:.6rem 0 0'><b>{email}</b> 계정은 아직 허용되지 않았어요.<br>"
                "아래 버튼으로 관리자에게 사용을 요청할 수 있어요.</p></div>", unsafe_allow_html=True)
    _, c1, c2, _ = st.columns([1, .9, .9, 1])
    if c1.button("사용 요청 보내기", type="primary", width="stretch"):
        try:
            access.request_access(store, email, st.user.get("name", "") if AUTH_ON else "")
            load_users.clear()
            st.success("요청을 보냈어요. 관리자가 허용하면 다시 로그인해 주세요.")
        except Exception as e:  # noqa: BLE001
            st.error(f"요청을 저장하지 못했어요: {e}")
    if AUTH_ON:
        c2.button("다른 계정으로 로그인", width="stretch", on_click=st.logout)


def users_page() -> None:
    crumb("홈", "관리", "사용자 관리")
    st.subheader("사용자 관리")
    st.caption("허용한 이메일만 사이트를 쓸 수 있어요. 구글 계정 이메일로 추가해 주세요.")
    if not STORE_OK:
        st.warning("설정 저장소(비공개 저장소)가 연결되지 않았어요. 지금은 서버에만 저장돼서, "
                   "서버가 다시 켜지면 목록이 사라져요.")
    data = load_users()
    me = current_email()
    if msg := st.session_state.pop("_flash", None):
        st.success(msg)

    reqs = data.get("requests", [])
    if reqs:
        with st.container(border=True):
            st.markdown(f"**📨 사용 요청 {len(reqs)}건**")
            for i, r in enumerate(reqs):
                c0, c1, c2, c3 = st.columns([3, 1, 1, .8], vertical_alignment="center")
                c0.markdown(f"{r['email']} <span style='color:#888'>{r.get('name', '')} · {r.get('at', '')}</span>",
                            unsafe_allow_html=True)
                if c1.button("사용자로 허용", key=f"rq_u_{i}", width="stretch"):
                    access.add_user(store, r["email"], "user", r.get("name", ""), by=me)
                    load_users.clear()
                    st.rerun()
                if c2.button("관리자로 허용", key=f"rq_a_{i}", width="stretch"):
                    access.add_user(store, r["email"], "admin", r.get("name", ""), by=me)
                    load_users.clear()
                    st.rerun()
                if c3.button("거절", key=f"rq_x_{i}", width="stretch"):
                    access.reject_request(store, r["email"], by=me)
                    load_users.clear()
                    st.rerun()

    with st.form("add_user", clear_on_submit=True, border=True):
        st.markdown("**➕ 사용자 추가**")
        c1, c2, c3, c4 = st.columns([3, 2, 1.2, 1], vertical_alignment="bottom")
        email = c1.text_input("이메일", placeholder="name@gmail.com")
        memo = c2.text_input("메모", placeholder="예: 품질팀 김OO")
        role = c3.selectbox("권한", ["user", "admin"], format_func=lambda x: "관리자" if x == "admin" else "사용자")
        if c4.form_submit_button("추가", type="primary", width="stretch"):
            try:
                access.add_user(store, email, role, memo, by=me)
                load_users.clear()
                st.session_state["_flash"] = f"{email} 추가했어요."
                st.rerun()
            except Exception as e:  # noqa: BLE001
                st.error(str(e))

    users = data.get("users", [])
    if BOOT_ADMINS:
        st.caption("처음 관리자(설정에 적힌 이메일)는 목록과 상관없이 늘 관리자예요: " + ", ".join(BOOT_ADMINS))
    if not users:
        st.info("아직 추가한 사용자가 없어요.")
        return
    df = pd.DataFrame([{"email": u["email"], "memo": u.get("memo", ""), "role": u.get("role", "user"),
                        "active": u.get("active", True), "last_login": u.get("last_login", ""),
                        "logins": u.get("logins", 0), "added_at": u.get("added_at", ""), "delete": False}
                       for u in users])
    edited = st.data_editor(
        df, hide_index=True, width="stretch", key="users_editor",
        column_config={
            "email": st.column_config.TextColumn("이메일", disabled=True),
            "memo": st.column_config.TextColumn("메모"),
            "role": st.column_config.SelectboxColumn("권한", options=["user", "admin"], required=True),
            "active": st.column_config.CheckboxColumn("사용"),
            "last_login": st.column_config.TextColumn("마지막 접속", disabled=True),
            "logins": st.column_config.NumberColumn("접속 횟수", disabled=True),
            "added_at": st.column_config.TextColumn("추가한 날", disabled=True),
            "delete": st.column_config.CheckboxColumn("삭제"),
        })
    st.caption("권한: user = 사용자, admin = 관리자. '사용'을 끄면 로그인해도 못 써요.")
    if st.button("변경 저장", type="primary"):
        try:
            access.save_users(store, edited.to_dict("records"), me=me, boot_admins=BOOT_ADMINS)
            load_users.clear()
            st.session_state["_flash"] = "저장했어요."
            st.rerun()
        except Exception as e:  # noqa: BLE001
            st.error(str(e))


def theme_page() -> None:
    crumb("홈", "관리", "화면 꾸미기")
    st.subheader("화면 꾸미기")
    st.caption("바꾸면 바로 이 화면에 미리 보여요. [저장]을 눌러야 모든 사람 화면에 적용돼요.")
    saved = load_theme()
    if "theme_draft" not in st.session_state:
        st.session_state["theme_draft"] = dict(saved)
    d = st.session_state["theme_draft"]
    left, right = st.columns([1, 1.4], gap="large")
    with left:
        with st.container(border=True):
            st.markdown("**색**")
            for k in ("menu_bg", "menu_text", "menu_active", "highlight"):
                d[k] = st.color_picker(theme.LABELS[k], d[k], key=f"th_{k}")
            st.markdown("**크기·모양**")
            d["font_scale"] = st.slider(theme.LABELS["font_scale"], 80, 130, d["font_scale"], 5, key="th_font")
            d["radius"] = st.slider(theme.LABELS["radius"], 0, 20, d["radius"], 1, key="th_radius")
            d["show_brand"] = st.checkbox(theme.LABELS["show_brand"], d["show_brand"], key="th_brand")
        c1, c2, c3 = st.columns(3)
        if c1.button("💾 저장", type="primary", width="stretch", help="모든 사람 화면에 적용"):
            try:
                _, sha = store.read(theme.PATH)
                store.write(theme.PATH, theme.merged(d), sha, f"화면 꾸미기 저장 by {current_email()}")
                load_theme.clear()
                st.success("저장했어요. 다른 사람 화면에는 1분 안에 적용돼요.")
            except Exception as e:  # noqa: BLE001
                st.error(f"저장하지 못했어요: {e}")
        if c2.button("되돌리기", width="stretch", help="마지막으로 저장한 모양으로"):
            st.session_state["theme_draft"] = dict(saved)
            for k in list(st.session_state):
                if k.startswith("th_"):
                    del st.session_state[k]
            st.rerun()
        if c3.button("기본값", width="stretch", help="처음 모양으로"):
            st.session_state["theme_draft"] = dict(theme.DEFAULT)
            for k in list(st.session_state):
                if k.startswith("th_"):
                    del st.session_state[k]
            st.rerun()
    with right:
        st.markdown("**미리 보기**")
        with st.container(border=True):
            crumb("홈", "건강기능식품", "제품 검색")
            k1, k2 = st.columns(2)
            k1.markdown("<div class='hff-kpi'><div class='n'>46,799</div><div class='l'>건강기능식품 제품</div></div>",
                        unsafe_allow_html=True)
            k2.markdown("<div class='hff-kpi'><div class='n'>1,092,375</div><div class='l'>일반식품 제품</div></div>",
                        unsafe_allow_html=True)
            st.markdown("<div class='hff-card' style='margin-top:.8rem'><h4>제품 검색 (품목제조신고)</h4>"
                        "<p>6년근 <mark>홍삼</mark>정 에브리데이 · 면역력 증진·<mark>피로</mark>개선에 도움</p></div>",
                        unsafe_allow_html=True)
            st.button("버튼 모양 예시", key="th_sample_btn")
    st.markdown(theme.css(d), unsafe_allow_html=True)  # 방금 바꾼 값으로 바로 다시 칠하기


# ---------- 화면 ----------

def crumb(*parts: str) -> None:
    st.markdown("<div class='hff-crumb'>" + " › ".join(
        f"<b>{p}</b>" if i == len(parts) - 1 else p for i, p in enumerate(parts)) + "</div>",
        unsafe_allow_html=True)


def search_page(table: str) -> None:
    group, title, desc = TABS[table]
    h1, h2 = st.columns([5, 1], vertical_alignment="bottom")
    with h1:
        crumb("홈", group, title)
        st.subheader(title)
        st.caption(desc)
    h2.button("↺ 초기화", key=f"reset_{table}", on_click=on_reset, args=(table,), width="stretch")
    tab(table)
    sync_url(table)


def _built_at() -> str:
    try:
        return con.execute("SELECT v FROM meta WHERE k='built_at'").fetchone()[0]
    except Exception:  # noqa: BLE001 (예전 파일에는 기록이 없다)
        return "-"


def on_home_search(target: str) -> None:
    q = st.session_state.get("home_q", "").strip()
    if q:
        goto(target, "전체", q)


def home() -> None:
    sync_url(None)
    crumb("홈")
    st.title(APP_TITLE)
    st.caption("식품의약품안전처 식품안전나라 공공데이터를 한곳에서 찾고 비교합니다. 검색 비용 0원.")

    # 바로 찾기
    with st.container(border=True):
        st.markdown("**🔎 바로 찾기**")
        c1, c2, c3 = st.columns([5, 1.4, 1.4], vertical_alignment="bottom")
        c1.text_input("검색어", key="home_q", label_visibility="collapsed",
                      placeholder="제품명·원재료·업소명 — 쉼표(,)로 여러 단어")
        c2.button("건강기능식품에서", on_click=on_home_search, args=("products",), width="stretch")
        c3.button("일반식품에서", on_click=on_home_search, args=("foods",), width="stretch")

    # 데이터 현황
    food_n = count(con_for("foods"), "foods") if con_for("foods") else None
    food_meta = food.get_meta(con_for("foods"), "updated_through") if con_for("foods") else None
    kpis = [
        (f"{count(con, 'products'):,}", "건강기능식품 제품"),
        (f"{count(con, 'notified'):,}", "고시형 원료"),
        (f"{count(con, 'recognized') + count(con, 'individual'):,}", "인정·개별인정 원료"),
        (f"{food_n:,}" if food_n else "준비 중", "일반식품 제품"),
    ]
    cols = st.columns(4)
    for c, (n, label) in zip(cols, kpis):
        c.markdown(f"<div class='hff-kpi'><div class='n'>{n}</div><div class='l'>{label}</div></div>",
                   unsafe_allow_html=True)
    fm = f"{food_meta[:4]}-{food_meta[4:6]}-{food_meta[6:]}" if food_meta else "-"
    if food_meta:
        import datetime as _dt
        days = (food.today_kst() - _dt.datetime.strptime(food_meta, "%Y%m%d").date()).days
        if days >= 3:
            st.warning(f"일반식품 자동 갱신이 {days}일째 멈춰 있어요. 7일을 넘기면 CSV로 다시 만들어야 해요 "
                       "(GitHub → Actions → '일반식품 갱신' 확인).")
    st.caption(f"갱신: 건강기능식품 {_built_at()} (매주 월요일) · 일반식품 {fm} (매일 새벽)")

    # 메뉴 카드
    st.markdown("#### 메뉴")
    groups: dict[str, list[str]] = {}
    for t, (g, _, _) in TABS.items():
        groups.setdefault(g, []).append(t)
    for g, tables in groups.items():
        st.markdown(f"**{g}**")
        cols = st.columns(4)
        for i, t in enumerate(tables):
            _, title, desc = TABS[t]
            with cols[i % 4]:
                with st.container(border=True):
                    st.markdown(f"<div class='hff-card' style='border:none;padding:0'><h4>{title}</h4>"
                                f"<p>{desc}</p></div>", unsafe_allow_html=True)
                    st.page_link(PAGES[t], label="열기 →")


# 로그인 · 권한 확인
ROLE = "open"  # 로그인 설정이 없으면 누구나 (설정을 넣기 전까지 지금처럼)
if AUTH_ON or DEV_USER:
    EMAIL = current_email()
    if not EMAIL:
        st.markdown(theme.css(load_theme()), unsafe_allow_html=True)
        login_screen()
        st.stop()
    ROLE = access.role_of(load_users(), EMAIL, BOOT_ADMINS)
    if ROLE is None:
        denied_screen(EMAIL)
        st.stop()
    if not st.session_state.get("_login_recorded"):
        st.session_state["_login_recorded"] = True
        try:
            access.record_login(store, EMAIL)
        except Exception:  # noqa: BLE001 (기록 실패해도 사이트는 쓸 수 있게)
            pass
else:
    EMAIL = ""

_init_rows()

PAGES = {t: st.Page(lambda t=t: search_page(t), title=TABS[t][1], url_path=t) for t in TABS}
HOME = st.Page(home, title="홈", icon=":material/home:", default=True)
menu = {"": [HOME]}
for t, (g, _, _) in TABS.items():
    menu.setdefault(g, []).append(PAGES[t])

USERS_PAGE = st.Page(users_page, title="사용자 관리", icon=":material/group:", url_path="admin-users")
THEME_PAGE = st.Page(theme_page, title="화면 꾸미기", icon=":material/palette:", url_path="admin-theme")
if ROLE == "admin":
    menu["관리"] = [USERS_PAGE, THEME_PAGE]

with st.sidebar:
    st.markdown(f"<div class='hff-brand'>{APP_TITLE}</div><div class='hff-brand-sub'>식품안전나라 공공데이터</div>",
                unsafe_allow_html=True)
    if EMAIL:
        st.markdown(f"<div class='hff-user'>👤 {EMAIL}<br>{'관리자' if ROLE == 'admin' else '사용자'}</div>",
                    unsafe_allow_html=True)
        if AUTH_ON:
            st.button("로그아웃", on_click=st.logout, key="logout")
page = st.navigation(menu, position="sidebar", expanded=True)
# 화면 꾸미기: 저장된 모양을 모두에게 (화면 꾸미기 화면에서는 고치는 중인 모양으로 미리 보기)
st.markdown(theme.css(st.session_state.get("theme_draft") if page is THEME_PAGE and "theme_draft" in st.session_state
                      else load_theme()), unsafe_allow_html=True)

# 다른 화면으로 가기 (업소 제품 전체 보기, 원료 화면에서 보기 등)
if "_goto" in st.session_state:
    target, params = st.session_state.pop("_goto")
    st.switch_page(PAGES[target], query_params=params)

page.run()

st.divider()
st.caption("자료: 식품의약품안전처 식품안전나라 Open API. 최신·정확한 정보는 식품안전나라에서 확인하세요.")
