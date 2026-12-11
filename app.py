"""일반식품/건강기능식품 검색 — 식품안전나라 공공데이터 (검색은 저장된 파일에서, 비용 0원).

화면 구성(ERP처럼): 왼쪽 메뉴(홈 / 건강기능식품 / 일반식품 / 관리) → 각 기능 화면.
"""
import base64
import hmac
import os
import pathlib
import re
import threading

import pandas as pd
import streamlit as st
from PIL import Image

from hff import access, ai, food, theme, vocab
from hff.highlight import mark
from hff.searchbox import searchbox
from hff.links import NotifiedIndex, RecogIndex, functional_raws, intake_text, row_key
from hff.schema import strip_parens
from hff.store import GitHubStore, LocalStore
from hff.search import FIELDS, LIMIT, count, data_version, open_db, search, shapes

# 브라우저 탭 아이콘: 정사각형 FromSON 로고
APP_TITLE = "FromSon"
APP_SUB = "일반식품·건강기능식품 검색"
st.set_page_config(page_title=APP_TITLE, page_icon=str(pathlib.Path(__file__).parent / "assets" / "logo_mark.png"),
                   layout="wide", initial_sidebar_state="expanded")
st.markdown(("""<style>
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
.st-key-crumb{gap:.35rem !important;margin-bottom:-.4rem}
.st-key-crumb [data-testid="stPageLink"] a{padding:0;min-height:0;background:none}
.st-key-crumb [data-testid="stPageLink"] p{font-size:.85rem;color:#7b8794}
.st-key-crumb [data-testid="stPageLink"] a:hover p{color:#e4572e;text-decoration:underline}
.st-key-crumb .hff-sep{font-size:.85rem;color:#b4bcc8}
.st-key-crumb .hff-here{font-size:.85rem;font-weight:700;color:#26221f}
.st-key-crumb [data-testid="stMarkdownContainer"] p{margin:0;line-height:1.5}
.st-key-crumb [data-testid="stIconMaterial"]{display:none}
.st-key-crumb [data-testid="stPageLink"] a span:first-child:has([data-testid="stIconMaterial"]){display:none}
.st-key-crumb > [data-testid="stElementContainer"]{align-self:center;margin:0}
.st-key-crumb [data-testid="stPageLink"] a{line-height:1.5;gap:0}
.st-key-crumb [data-testid="stPageLink"] p{line-height:1.5;margin:0}
.st-key-crumb [data-testid="stPageLink"],.st-key-crumb [data-testid="stPageLink"] > div,
.st-key-crumb [data-testid="stPageLink"] a,.st-key-crumb [data-testid="stMarkdown"],
.st-key-crumb [data-testid="stMarkdownContainer"]{height:auto !important;min-height:0 !important;
  padding:0 !important;margin:0 !important;display:flex;align-items:center}
.st-key-crumb p{margin:0 !important;line-height:1.5 !important;font-size:.85rem !important}
[data-testid="stLogoLink"]{border:none !important;outline:none !important;box-shadow:none !important;background:none !important}
/* 메인 화면 카드 */
.hff-card{border:1px solid #ebe5df;padding:1rem 1.1rem;background:#fff;height:100%}
.hff-card h4{margin:0 0 .3rem 0;font-size:1.02rem}
.hff-card p{margin:0;color:#6b7684;font-size:.86rem;line-height:1.5}
/* 왼쪽 위 로고: Streamlit 기본 로고는 버전마다 구조가 달라 위치가 흔들려서 숨기고(메뉴를 접었을 때 아이콘만 씀),
   직접 만든 로고 링크를 메뉴 전체 폭의 가운데에 둔다. 누르면 새로고침 없이 홈으로 */
section[data-testid="stSidebar"] [data-testid="stSidebarContent"]{position:relative}
section[data-testid="stSidebar"] [data-testid="stLogoLink"],
section[data-testid="stSidebar"] [data-testid="stSidebarLogo"]{display:none !important}
[data-testid="stSidebarHeader"]{height:7.8rem !important;min-height:7.8rem !important}
[data-testid="stSidebarCollapseButton"]{position:absolute !important;right:.35rem !important;top:.35rem !important;z-index:1000001}
.st-key-logohome{position:absolute !important;top:2.3rem;left:0 !important;right:0 !important;width:auto !important;
  height:4.6rem;z-index:1000000;margin:0 !important;padding:0 !important;display:flex !important;
  align-items:center;justify-content:center}
.st-key-logohome > div,.st-key-logohome [data-testid="stElementContainer"],.st-key-logohome [data-testid="stPageLink"],
.st-key-logohome [data-testid="stPageLink"] > div{width:auto !important;margin:0 auto !important;padding:0 !important;
  display:flex;justify-content:center}
.st-key-logohome a{display:block !important;width:12.5rem !important;height:4.6rem !important;padding:0 !important;
  background:url("LOGO_SMALL_URI") center / contain no-repeat !important;border-radius:6px}
.st-key-logohome a *{opacity:0 !important}
.hff-homelogo{height:5.2rem;margin:-2.2rem 0 1.6rem -.4rem;display:block}
/* 홈 메뉴 묶음 이름 (건강기능식품·일반식품): 메뉴 제목처럼 */
[class*="st-key-grp_"]{margin-top:1.1rem}
[class*="st-key-grp_"] [data-testid="stPageLink"] a{padding:.15rem 0 .15rem .7rem;border-left:4px solid #e4572e;
  border-radius:0;background:none}
[class*="st-key-grp_"] [data-testid="stPageLink"] p{font-size:1.15rem;font-weight:800;color:#26221f}
[class*="st-key-grp_"] [data-testid="stPageLink"] a:hover p{color:#e4572e}
[class*="st-key-grp_"] [data-testid="stIconMaterial"]{display:none}
/* AI 답변 칸 */
.st-key-aibox{border-color:#f0c9b9 !important;background:#fffaf7}
.st-key-aidetail{border-color:#e4572e !important;background:#fff}
.hff-ai-tag{font-size:.78rem;color:#9a8f86;margin-left:.4rem;font-weight:400}
.hff-ai-src{font-size:.82rem;color:#8a8077;margin:.4rem 0 .1rem}
.hff-ai-kind{font-size:.75rem;color:#e4572e;border:1px solid #f0c9b9;border-radius:4px;padding:0 .3rem;margin-right:.3rem}
.hff-label{font-size:.875rem;margin-bottom:.25rem;color:inherit}
.hff-kpi{background:#f7f4f1;padding:.6rem .9rem}
.hff-kpi .n{font-size:1.45rem;font-weight:800}
.hff-login{max-width:460px;margin:8vh auto 0;padding:2rem 2.2rem;border:1px solid #ebe5df;border-radius:14px;
  background:#fff;box-shadow:0 6px 24px rgba(38,34,31,.08)}
/* 메뉴 카드: 모두 같은 높이, '열기'는 맨 아래 */
[class*="st-key-card_"]{min-height:10.5rem;justify-content:space-between}
.hff-kpi .l{font-size:.8rem;color:#6b7684}
</style>""").replace("LOGO_SMALL_URI", "data:image/png;base64," + base64.b64encode(
    (pathlib.Path(__file__).parent / "assets" / "logo_dark_small.png").read_bytes()).decode()), unsafe_allow_html=True)


ASSETS = food.ROOT / "assets"
LOGO_DARK, LOGO_LIGHT, LOGO_MARK = ASSETS / "logo_dark.png", ASSETS / "logo_light.png", ASSETS / "logo_mark.png"


@st.cache_data
def logo_data_uri(path) -> str:
    return "data:image/png;base64," + base64.b64encode(open(path, "rb").read()).decode()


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
        self.vocab: dict[str, str] = {}  # 일반식품 자동완성 목록 주소 (만들어지면 채워짐)
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self) -> None:
        try:
            have = food.LOCAL_VERSION.read_text().strip() if food.LOCAL_VERSION.exists() else ""
            if not food.DB.exists() or have != self.version:
                food.download_db(self.version, progress=lambda x: setattr(self, "progress", x))
            self.con = food.open_food()
        except Exception as e:  # noqa: BLE001
            self.error = f"{type(e).__name__}: {e}"
            return
        try:  # 자동완성 목록 (몇 초 걸림, 그동안은 추천 없이 검색만)
            c = food.open_food()
            raw = vocab.terms_from((r[0] for r in c.execute("SELECT raw FROM foods")), min_count=10)
            types = vocab.distinct(r[0] for r in c.execute("SELECT food_type FROM foods"))
            comps = vocab.distinct((r[0] for r in c.execute("SELECT company FROM foods")), min_count=5)
            v = self.version
            self.vocab = {"f_raw": vocab.write("f_raw", v, raw), "f_type": vocab.write("f_type", v, types),
                          "f_company": vocab.write("f_company", v, comps),
                          "f_all": vocab.write("f_all", v, vocab.merge(raw, types)),
                          "_raw_top": raw[:6000]}
        except Exception:  # noqa: BLE001 (추천이 없어도 검색은 된다)
            pass


@st.cache_resource
def get_food(version: str) -> FoodLoader:
    return FoodLoader(version)


@st.cache_resource(show_spinner=False)
def hff_vocab(version: str) -> dict:
    c = get_con(version)
    raw = vocab.terms_from(x for r in c.execute("SELECT raw_materials, indiv_raw, etc_raw, cap_raw FROM products")
                           for x in r)
    cats = vocab.distinct(r[0] for r in c.execute("SELECT category FROM products"))
    shapes_ = vocab.distinct(r[0] for r in c.execute("SELECT shape FROM products"))
    comps = vocab.distinct(r[0] for r in c.execute("SELECT company FROM products"))
    names = vocab.distinct(r[0] for r in c.execute("SELECT name FROM notified"))
    rnames = vocab.distinct(r[0] for t in ("recognized", "individual") for r in c.execute(f"SELECT raw_name FROM {t}"))
    w = lambda n, words: vocab.write(n, version, words)  # noqa: E731
    return {"p_raw": w("p_raw", raw), "p_cat": w("p_cat", cats), "p_shape": w("p_shape", shapes_),
            "p_company": w("p_company", comps), "p_all": w("p_all", vocab.merge(raw, cats)),
            "n_name": w("n_name", names), "r_name": w("r_name", rnames),
            "_raw": raw, "_names": names}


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


def vocab_url(table: str, label: str) -> str | None:
    name = FIELD_VOCAB.get((table, label))
    if not name:
        return None
    if name.startswith("f_"):
        return food_loader.vocab.get(name) if food_loader else None
    return hff_vocab(VERSION).get(name)


def home_vocab_url() -> str:
    """통합검색: 건강기능식품 원재료 + 고시형 원료 + (준비됐으면) 일반식품 원재료 자주 쓰는 것."""
    hv = hff_vocab(VERSION)
    fv = food_loader.vocab.get("_raw_top", []) if food_loader else []
    key = VERSION + ("f" + FOOD_VERSION if fv else "")
    return vocab.write("home", key[:10] + str(len(fv)), vocab.merge(hv["_raw"], hv["_names"], fv))


FOOD_VERSION = food.VERSION_FILE.read_text().strip() if food.VERSION_FILE.exists() else ""
food_loader = get_food(FOOD_VERSION) if FOOD_VERSION else None


def con_for(table: str):
    if table == "foods":
        return food_loader.con if food_loader else None
    return con

# 표 → (메뉴 묶음, 화면 이름, 설명)
TABS = {
    "products": ("건강기능식품", "제품 검색", "건강기능식품 제품의 기능성·섭취방법·원재료·기준규격"),
    "notified": ("건강기능식품", "고시형 원료 (공전)", "고시형 원료의 기능성·1일 섭취량과 공전 기준·규격"),
    "recognized": ("건강기능식품", "기능성 원료 인정현황", "개별인정 원료의 인정 기능성·1일 섭취량"),
    "individual": ("건강기능식품", "개별인정형 원료", "개별인정형 원료의 기능성·섭취량 상하한"),
    "foods": ("일반식품", "제품 검색", "일반식품 109만 건의 식품유형·원재료·소비기한·용법"),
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
                 "cap_raw": "캡슐 원재료", "standard": "기준규격", "packaging": "포장재질",
                 "packaging_method": "포장방법"},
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
        if re.fullmatch(r"[fq]_\w+_\d+|shape|q_home", k):
            _saved()[k] = v
    st.session_state["_ready"] = True


def sync_url(table: str | None) -> None:
    """지금 화면의 조건을 주소(링크)에 담는다. 기본값인 칸은 빼서 주소를 짧게."""
    params = {}
    if table == "home":
        q = st.session_state.get("q_home", "")
        if q:
            params["q_home"] = q
    elif table:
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

def on_query(table: str, qkey: str, value: str) -> None:
    """검색칸에서 확정한 글 → 저장 (화면을 그리기 전에 불림)."""
    if value != _saved().get(qkey, ""):
        set_val(qkey, value)
        _reset_selection(table)


def condition_rows(table: str) -> list[tuple[str, str]]:
    conds = []
    rows = list(st.session_state[f"rows_{table}"])
    for i, rid in enumerate(rows):
        c1, c2, c3 = st.columns([1.2, 5.35, 0.6], vertical_alignment="bottom")
        vis = "visible" if i == 0 else "collapsed"
        fkey, qkey = f"f_{table}_{rid}", f"q_{table}_{rid}"
        restore(fkey, "전체", allowed=list(FIELDS[table]))
        label = c1.selectbox("기준", list(FIELDS[table]), key=fkey, label_visibility=vis)
        text = _saved().get(qkey, st.session_state.get(qkey, ""))
        with c2:
            if i == 0:
                st.markdown("<div class='hff-label'>검색어</div>", unsafe_allow_html=True)
            searchbox(f"sb_{table}_{rid}", text, vocab_url(table, label),
                      on_submit=lambda v, t=table, k=qkey: on_query(t, k, v))
        set_val(qkey, text)
        _saved()[fkey] = label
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
                "standard", "packaging", "packaging_method"] if table == "products" else list(dict.fromkeys([*v["list"], *v["meta"], *v["body"]]))
    labels = {**v["list"], **v["meta"], **v["body"], "report_no": "신고번호", "industry": "업종",
              "shelf_life": "소비기한", "name": "제품명", "company": "업소명", "packaging": "포장재질",
              "packaging_method": "포장방법"}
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
    st.button("＋ 조건 추가", key=f"add_{table}", on_click=on_add, args=(table,))
    shape = None  # 제형은 이제 '기준'에서 고른다
    if not any(t.strip(" ,") for _, t in conds):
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
    contact = secret("contact", default="")  # 연락처는 코드(공개 저장소)가 아니라 Secrets에 둔다
    st.markdown(f"<div class='hff-login'><img src='{logo_data_uri(LOGO_LIGHT)}' alt='{APP_TITLE}' style='height:64px'>"
                "<p style='color:#4b5563;margin:.8rem 0 .4rem'>관리자에게 사용 권한을 받은 뒤,<br>"
                "구글 계정으로 로그인해 주세요.</p>"
                + (f"<p style='color:#8a94a3;font-size:.85rem;margin:0'>문의: {contact}</p>" if contact else "")
                + "</div>", unsafe_allow_html=True)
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


def admin_unlocked(title: str) -> bool:
    """관리 메뉴는 관리자라도 비밀번호를 한 번 더 확인한다 (비밀번호는 Streamlit Secrets의 admin_password)."""
    if st.session_state.get("_admin_ok"):
        return True
    pw = secret("admin_password", default=os.environ.get("HFF_ADMIN_PASSWORD", ""))
    crumb("홈", "관리", title)
    st.subheader("관리자 확인")
    if not pw:
        st.warning("관리 비밀번호가 아직 정해지지 않았어요. Streamlit Secrets에 "
                   "admin_password = \"원하는 비밀번호\" 를 넣어 주세요.")
        return False
    with st.form("admin_pw", border=True):
        typed = st.text_input("관리 비밀번호", type="password")
        if st.form_submit_button("확인", type="primary"):
            if hmac.compare_digest(typed.encode(), str(pw).encode()):
                st.session_state["_admin_ok"] = True
                st.rerun()
            st.error("비밀번호가 맞지 않아요.")
    return False


def store_diagnosis() -> None:
    """설정 저장소 연결 상태를 쉬운 말로 알려 준다 (무엇이 빠졌는지·열쇠가 틀렸는지·권한이 없는지)."""
    store_sec = secret("store", default=None)
    if STORE_OK:
        try:
            store.read(access.PATH)
            return  # 연결 잘 됨 → 아무것도 안 보임
        except Exception as e:  # noqa: BLE001
            code = getattr(e, "code", None)
            why = {401: "열쇠(token)가 틀렸거나 기간이 끝났어요. GitHub에서 새로 만들어 Secrets의 token을 바꿔 주세요.",
                   403: "열쇠(token)가 틀렸거나 권한이 없어요. 열쇠 값을 다시 복사해 넣고, 열쇠 설정에서 "
                        "Repository access에 playground-config, Permissions의 Contents를 'Read and write'로 해 주세요.",
                   404: "저장소를 못 찾았어요. 열쇠의 Repository access에 playground-config가 들어 있는지, "
                        "Secrets의 repo 이름이 flamebear0218-lab/playground-config 인지 확인해 주세요."}.get(
                code, f"연결 중 오류: {type(e).__name__} {code or ''}")
            st.error("설정 저장소에 연결하지 못했어요. " + why)
            return
    if store_sec is None:
        top = []
        try:
            top = [k for k in st.secrets.keys()]
        except Exception:  # noqa: BLE001
            pass
        nested = [k for k in top if hasattr(secret(k, default=None), "keys") and "token" in secret(k)]
        msg = ("설정 저장소가 연결되지 않았어요 — Secrets에 **[store]** 부분이 없어요. "
               "지금은 서버에만 저장돼서, 서버가 다시 켜지면 목록이 사라져요.")
        if nested:
            msg += f"  \n(token이 [{nested[0]}] 묶음 안에 들어가 있어요. [store] 제목 아래로 옮겨 주세요.)"
        st.warning(msg)
        st.caption("Secrets 맨 아래에 아래 3줄을 넣고 Save 하세요 (큰따옴표 포함).")
        st.code('[store]\nrepo = "flamebear0218-lab/playground-config"\ntoken = "github_pat_로 시작하는 열쇠"',
                language="toml")
        if top:
            st.caption("지금 Secrets에서 찾은 항목: " + ", ".join(sorted(top)) + "  (값은 보여 주지 않아요)")
    elif not secret("store", "token"):
        st.warning("Secrets의 [store] 부분에 **token** 줄이 없어요. "
                   'token = "github_pat_..." 를 [store] 아래에 넣어 주세요.')


def users_page() -> None:
    if not admin_unlocked("사용자 관리"):
        return
    crumb("홈", "관리", "사용자 관리")
    st.subheader("사용자 관리")
    st.caption("허용한 이메일만 사이트를 쓸 수 있어요. 구글 계정 이메일로 추가해 주세요.")
    store_diagnosis()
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
        st.markdown("**사용자 추가**")
        c1, c2, c3, c4 = st.columns([3, 2, 1.2, 1], vertical_alignment="bottom")
        email = c1.text_input("이메일", placeholder="name@gmail.com")
        memo = c2.text_input("메모")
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


# ---------- 화면 ----------

def crumb(*parts: str) -> None:
    """위치 표시줄: 홈 › 건강기능식품 › 제품 검색. 마지막(지금 화면)을 뺀 나머지는 누르면 그 화면으로 간다."""
    targets = {"홈": HOME, **GROUP_PAGES}
    with st.container(horizontal=True, gap=None, key="crumb", vertical_alignment="center"):
        for i, label in enumerate(parts):
            if i:
                st.markdown("<span class='hff-sep'>›</span>", unsafe_allow_html=True)
            if i < len(parts) - 1 and label in targets:
                st.page_link(targets[label], label=label)
            else:
                st.markdown(f"<span class='hff-here'>{label}</span>", unsafe_allow_html=True)


def group_page(group: str) -> None:
    """메뉴 묶음 화면 (예: 건강기능식품): 그 묶음의 기능들을 카드로."""
    crumb("홈", group)
    st.title(group)
    items = [(TABS[t][1], TABS[t][2], PAGES[t]) for t, (g, _, _) in TABS.items() if g == group]
    if group == "관리":
        items = [("사용자 관리", "허용한 이메일·권한·접속 기록 관리", USERS_PAGE)]
    cards(items)


def cards(items: list) -> None:
    cols = st.columns(4)
    for i, (title, desc, pg) in enumerate(items):
        with cols[i % 4]:
            with st.container(border=True, key=f"card_{pg.url_path or 'home'}"):
                st.markdown(f"<div class='hff-card' style='border:none;padding:0'><h4>{title}</h4>"
                            f"<p>{desc}</p></div>", unsafe_allow_html=True)
                st.page_link(pg, label="열기 →")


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


# 통합검색에서 함께 찾는 곳: 표 → 결과 묶음 이름
HOME_TABLES = {"products": "건강기능식품 제품", "foods": "일반식품 제품", "notified": "고시형 원료 (공전)"}


def on_clear_home() -> None:
    set_val("q_home", "")


def home_results(q: str) -> None:
    """통합검색: 건강기능식품·일반식품·고시형 원료를 한 번에 찾고, 곳마다 위 5건과 '모두 보기'."""
    for table, name in HOME_TABLES.items():
        if con_for(table) is None:
            st.caption(f"{name}: 데이터를 준비하고 있어요.")
            continue
        ver = FOOD_VERSION if table == "foods" else VERSION
        res = cached_search(ver, table, (("전체", q),), None)
        with st.container(border=True):
            c1, c2 = st.columns([5, 1], vertical_alignment="center")
            c1.markdown(f"**{name}** <span style='color:#6b7684'>{res.total:,}건</span>", unsafe_allow_html=True)
            if res.total:
                c2.button("모두 보기 →", key=f"home_all_{table}", on_click=goto, args=(table, "전체", q),
                          width="stretch")
                rows = res.rows[:5]
                if table == "notified":
                    for r in rows:
                        r["intake"] = intake_text(r)
                v = VIEW[table]["list"]
                st.dataframe(pd.DataFrame([{lab: r.get(c, "") for c, lab in v.items()} for r in rows]),
                             hide_index=True, width="stretch")


# ---------- AI 질의 ----------
AI_TTL = 7 * 24 * 3600  # 같은 질문은 7일 동안 저장해 둔 답을 다시 쓴다


@st.cache_resource(show_spinner=False)
def ai_client():
    if os.environ.get("HFF_FAKE_AI"):  # 내 컴퓨터에서 화면만 시험할 때 (비용 0원)
        return ai.DevFakeClient()
    key = secret("anthropic", "api_key")
    if not key:
        return None
    import anthropic
    return anthropic.Anthropic(api_key=key, timeout=60.0)


@st.cache_resource(show_spinner=False)
def ai_limiter() -> ai.DailyLimit:
    try:
        n = int(secret("ai_daily_limit", default=0))
    except (TypeError, ValueError):
        n = 100
    return ai.DailyLimit(n)


@st.cache_resource(show_spinner=False)
def ai_detail_limiter() -> ai.DailyLimit:
    try:
        n = int(secret("ai_detail_daily_limit", default=0))
    except (TypeError, ValueError):
        n = 20
    return ai.DailyLimit(n)


def detail_model() -> str:
    m = str(secret("ai_detail_model", default=ai.DETAIL_MODEL))
    return m if m in ai.PRICES else ai.DETAIL_MODEL


@st.cache_resource(show_spinner=False)
def ai_saved() -> dict:
    return {}  # (데이터 판, 질문) → (저장 시각, 답)


def ai_answer(q: str, detail: bool = False) -> tuple[ai.Answer, bool]:
    """(답, 저장해 둔 답인지). 같은 질문·같은 데이터면 다시 묻지 않는다 (비용 0원)."""
    import time
    model = detail_model() if detail else ai.MODEL
    key = (VERSION, FOOD_VERSION, vocab.normalize(q), model)
    saved = ai_saved()
    hit = saved.get(key)
    if hit and time.time() - hit[0] < AI_TTL:
        return hit[1], True
    hv = hff_vocab(VERSION)
    terms = ai.extract_terms(q, hv["_raw"] + hv["_names"])
    evidence = ai.gather(con, con_for("foods"), terms)
    ans = ai.ask(ai_client(), q, evidence, terms, ai_detail_limiter() if detail else ai_limiter(),
                 detail=detail, model=model)
    if ans.status in ("answer", "not_in_data", "unclear", "not_found"):
        if len(saved) > 500:
            saved.pop(next(iter(saved)))
        saved[key] = (time.time(), ans)
    return ans, False


def ai_box(q: str) -> None:
    """통합검색 위의 AI 답변 칸. 문장으로 물으면 바로, 단어만이면 버튼을 눌러야 묻는다."""
    if ai_client() is None:
        return
    auto = ai.looks_like_question(q)
    asked = st.session_state.get("_ai_asked") == q
    with st.container(border=True, key="aibox"):
        h1, h2 = st.columns([5, 1.3], vertical_alignment="center")
        h1.markdown("**AI 답변** <span class='hff-ai-tag'>식품안전나라 자료 안에서만 답해요 · 참고용</span>",
                    unsafe_allow_html=True)
        if not (auto or asked):
            if h2.button("AI에게 묻기", key="ai_go", width="stretch"):
                st.session_state["_ai_asked"] = q
                st.rerun()
            st.caption("문장으로 물어보면(예: 비타민D 1일 섭취량이 얼마야?) 바로 AI가 답해요.")
            return
        with st.spinner("근거를 찾고 답을 만드는 중…"):
            ans, cached = ai_answer(q)
        show_ai_answer(ans, cached, "fast")
        # 더 자세하게: 상위 모델이 단계별로 따져 답한다 (비용 더 듦 → 버튼을 눌렀을 때만)
        if ans.status in ("answer", "not_in_data", "unclear") and ans.used:
            if st.session_state.get("_ai_detail") != q:
                name = "Opus" if "opus" in detail_model() else "Sonnet"
                if st.button(f"AI에게 더 자세하게 묻기 ({name})", key="ai_detail_go",
                             help="더 똑똑한 AI가 조건·예외까지 단계별로 따져 답해요. 시간이 조금 더 걸려요."):
                    st.session_state["_ai_detail"] = q
                    st.rerun()
            else:
                with st.container(border=True, key="aidetail"):
                    st.markdown("**자세한 답변** <span class='hff-ai-tag'>단계별로 따져 본 답 · 참고용</span>",
                                unsafe_allow_html=True)
                    with st.spinner("자세히 따져 보는 중… (10~40초)"):
                        dans, dcached = ai_answer(q, detail=True)
                    show_ai_answer(dans, dcached, "detail", left=ai_detail_limiter().left())


def show_ai_answer(ans: ai.Answer, cached: bool, kind: str, left: int | None = None) -> None:
    note = ai.STATUSES.get(ans.status, "")
    if ans.status in ("answer", "not_in_data", "unclear"):
        st.markdown(ans.text)
        if ans.status != "answer" and note and note not in ans.text:
            st.caption(note)
    else:
        st.info(ans.text)
    if ans.used:
        st.markdown("<div class='hff-ai-src'>근거</div>", unsafe_allow_html=True)
        for i, e in enumerate(ans.used):
            c1, c2 = st.columns([6, 1], vertical_alignment="center")
            c1.markdown(f"<span class='hff-ai-kind'>{e.kind}</span> {mark(e.title, [])}", unsafe_allow_html=True)
            c2.button("열기", key=f"ai_open_{kind}_{i}", width="stretch", on_click=goto, args=(e.table, e.field, e.value))
    bits = []
    if ans.terms and kind == "fast":
        bits.append("찾은 말: " + ", ".join(ans.terms))
    if cached:
        bits.append("저장해 둔 답 (다시 묻지 않아 비용 0원)")
    n_left = ai_limiter().left() if kind == "fast" else left
    if n_left is not None:  # 무제한이면 남은 횟수를 보이지 않는다
        bits.append(f"오늘 남은 {'자세한 ' if kind == 'detail' else ''}AI 질문 {n_left}회")
    if ROLE == "admin" and ans.tokens != (0, 0):
        bits.append(f"{ans.model} · 이번 질문 약 {ai.cost_won(ans.model, ans.tokens):.1f}원 "
                    f"(입력 {ans.tokens[0]:,} · 출력 {ans.tokens[1]:,} 토큰)")
    st.caption(" · ".join(bits))


def home() -> None:
    st.markdown(f"<img src='{logo_data_uri(LOGO_LIGHT)}' alt='{APP_TITLE}' class='hff-homelogo'>",
                unsafe_allow_html=True)

    # 통합검색
    with st.container(border=True):
        st.markdown("**통합검색**")
        q = _saved().get("q_home", st.session_state.get("q_home", ""))
        c1, c2 = st.columns([8, 1], vertical_alignment="center")
        with c1:
            searchbox("sb_home", q, home_vocab_url(), label="통합검색", on_submit=lambda v: set_val("q_home", v))
        c2.button("검색", type="primary", width="stretch", key="home_go")  # 엔터로도 찾아진다
    sync_url("home")
    if q.strip(" ,"):
        ai_box(q)
        search_q = q
        if ai.looks_like_question(q):  # 문장으로 물었으면 아래 결과는 질문에서 뽑은 말로 찾는다
            hv = hff_vocab(VERSION)
            terms = ai.extract_terms(q, hv["_raw"] + hv["_names"])
            if terms:
                search_q = ", ".join(terms)
                st.caption(f"아래 검색 결과는 질문에서 뽑은 말 **{search_q}**(으)로 찾았어요.")
        home_results(search_q)

    # 메뉴 카드 (묶음 이름은 누르면 그 묶음 화면으로)
    groups: dict[str, list[str]] = {}
    for t, (g, _, _) in TABS.items():
        groups.setdefault(g, []).append(t)
    for g, tables in groups.items():
        with st.container(key=f"grp_{GROUP_SLUG[g]}"):
            st.page_link(GROUP_PAGES[g], label=g)
        cards([(TABS[t][1], TABS[t][2], PAGES[t]) for t in tables])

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
        if days >= 5:  # 월·목에 갱신하므로 5일 넘게 비면 멈춘 것
            st.warning(f"일반식품 자동 갱신이 {days}일째 멈춰 있어요. 7일을 넘기면 CSV로 다시 만들어야 해요 "
                       "(GitHub → Actions → '일반식품 갱신' 확인).")
    st.caption(f"갱신: 건강기능식품 {_built_at()} (매주 월요일 새벽 3시) · 일반식품 {fm} (매주 월·목 새벽 3시)")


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
if ROLE == "admin":
    menu["관리"] = [USERS_PAGE]
# 묶음 화면(위치 표시줄에서 '건강기능식품'을 누르면 가는 곳). 왼쪽 메뉴에는 안 보이게
GROUP_SLUG = {"건강기능식품": "health", "일반식품": "food", "관리": "admin"}
GROUP_PAGES = {g: st.Page(lambda g=g: group_page(g), title=g, url_path=slug, visibility="hidden")
               for g, slug in GROUP_SLUG.items() if g in menu}
menu.setdefault("", []).extend(GROUP_PAGES.values())
st.logo(str(LOGO_DARK), size="large", icon_image=str(LOGO_MARK), link=None)

with st.sidebar:
    if EMAIL:
        st.markdown(f"<div class='hff-user'>{EMAIL} ({'관리자' if ROLE == 'admin' else '사용자'})</div>",
                    unsafe_allow_html=True)
        if AUTH_ON:
            st.button("로그아웃", on_click=st.logout, key="logout")
    with st.container(key="logohome"):
        st.page_link(HOME, label="홈으로")
page = st.navigation(menu, position="sidebar", expanded=True)
# 화면 모양(색·크기): theme.json에 저장된 값, 없으면 기본값
st.markdown(theme.css(load_theme()), unsafe_allow_html=True)

# 다른 화면으로 가기 (업소 제품 전체 보기, 원료 화면에서 보기 등)
if "_goto" in st.session_state:
    target, params = st.session_state.pop("_goto")
    st.switch_page(PAGES[target], query_params=params)

page.run()

st.divider()
st.caption("자료: 식품의약품안전처 식품안전나라 Open API. 최신·정확한 정보는 식품안전나라에서 확인하세요.")
