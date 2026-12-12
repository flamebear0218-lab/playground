"""API: React 화면이 부르는 주소들. 모두 저장된 파일에서 찾는다 (AI 질의만 유료, 하루 상한 있음)."""
from __future__ import annotations

import csv
import io

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel

from hff import access, ai, food, vocab
from hff.links import functional_raws, intake_text, row_key
from hff.schema import strip_parens
from hff.search import FIELDS, LIMIT, count, search
from hff.store import GitHubStore
from server import views
from server.auth import User, admin_user, current_user

router = APIRouter(prefix="/api")


def _ctx(request: Request):
    return request.app.state.ctx


def _short(text: str, n: int = 90) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[:n] + "…"


def _go(table: str, field: str, value: str) -> dict:
    """화면 이동 정보: React가 /{table}?f=기준&q=검색어 로 옮긴다."""
    return {"table": table, "field": field, "value": value}


# ---------- 구성 정보 · 현황 ----------

@router.get("/meta")
def meta(request: Request, user: User = Depends(current_user)):
    ctx = _ctx(request)
    return {**views.meta(), "vocab": ctx.vocab_versions(), "ai_on": ctx.ai_client() is not None,
            "law_ai_on": LAW_AI and ctx.ai_client() is not None,
            "food": ctx.food_status(), "role": user.role, "email": user.email}


@router.get("/theme")
def get_theme(request: Request):
    return _ctx(request).theme()


@router.get("/stats")
def stats(request: Request, user: User = Depends(current_user)):
    ctx = _ctx(request)
    con = ctx.hff.con()
    fcon = ctx.food.con()
    through = ctx.food.updated_through()
    stale = None
    if through:
        import datetime as dt
        stale = (food.today_kst() - dt.datetime.strptime(through, "%Y%m%d").date()).days
    return {
        "kpis": [
            {"n": ctx.total(con, "products"), "label": "건강기능식품 제품"},
            {"n": ctx.total(con, "notified"), "label": "고시형 원료"},
            {"n": ctx.total(con, "recognized") + ctx.total(con, "individual"), "label": "인정·개별인정 원료"},
            {"n": ctx.total(fcon, "foods") if fcon is not None else None, "label": "일반식품 제품"},
        ],
        "built_at": ctx.hff.built_at(),
        "food_through": f"{through[:4]}-{through[4:6]}-{through[6:]}" if through else None,
        "food_stale_days": stale,
    }


@router.get("/search-status")
def search_status(request: Request):
    """검색 색인 상태 (로그인 없이). 색인이 준비되기 전에는 느린 예전 방식으로 찾는다."""
    ctx = _ctx(request)
    return {"hff": ctx.hff.gram.status(ctx.hff.version), "food": ctx.food.gram.status(ctx.food.version)}


@router.get("/law/status")
def law_status(request: Request):
    """법령 자료 수집 상태: 로그인 없이 (공개 법령의 건수·마지막 실행·응답 모양만. 비밀값 없음)."""
    return _ctx(request).law.status()


@router.get("/vocab/{name}")
def get_vocab(name: str, request: Request, user: User = Depends(current_user)):
    ctx = _ctx(request)
    item = ctx.home_vocab() if name == "home" else ctx.vocab.lists.get(name)
    if not item:
        raise HTTPException(404, "목록을 만드는 중이에요.")
    return Response(item[1], media_type="application/json",
                    headers={"Cache-Control": "private, max-age=86400"})


# ---------- 검색 ----------

def _conds(table: str, f: list[str], q: list[str]) -> tuple:
    if table not in views.TABS:
        raise HTTPException(404, "없는 화면이에요.")
    conds = []
    for i, text in enumerate(q):
        label = f[i] if i < len(f) else "전체"
        if label not in FIELDS[table]:
            raise HTTPException(400, f"'{label}'은(는) 이 화면의 검색 기준이 아니에요.")
        if text.strip(" ,"):
            conds.append((label, text))
    return tuple(conds)


def _light(table: str, rows: list[dict]) -> list[dict]:
    """목록에 보일 칸만 (상세는 /detail로 따로 받는다 → 주고받는 양을 줄인다)."""
    cols = views.VIEW[table]["list"]
    out = []
    for r in rows:
        if table == "notified":
            r = {**r, "intake": intake_text(r)}
        item = {"_id": r["_id"], **{c: r.get(c) or "" for c in cols}}
        if "_matched" in r:
            item["_matched"] = r["_matched"]
        out.append(item)
    return out


def run_search(ctx, table: str, conds: tuple) -> dict:
    """같은 검색은 저장해 둔 결과를 다시 쓴다. 데이터 판이 바뀌면 열쇠가 달라져 저절로 새로 찾는다."""
    con = ctx.con_for(table)
    if con is None:
        return {"status": "loading", **ctx.food_status()}
    ver = ctx.food.version if table == "foods" else ctx.hff.version
    key = (ver, table, conds)
    hit = ctx.search_cache.get(key)
    if hit is not None:
        return hit
    res = search(con, table, list(conds), use_synonyms=True)  # 다른 이름(동의어): 항상 켬
    out = {
        "status": "ok", "total": res.total, "total_all": ctx.total(con, table), "limit": LIMIT,
        "rows": _light(table, res.rows), "partial": _light(table, res.partial), "need": res.need,
        "terms": [{"label": t.label, "text": t.text, "alts": t.alts} for t in res.terms],
        "words": [a for t in res.terms for a in t.alts],
    }
    ctx.search_cache.put(key, out)
    return out


@router.get("/search/{table}")
def search_api(table: str, request: Request, f: list[str] = Query(default=[]), q: list[str] = Query(default=[]),
               user: User = Depends(current_user)):
    conds = _conds(table, f, q)
    if not conds:
        return {"status": "empty"}
    return run_search(_ctx(request), table, conds)


@router.get("/export/{table}")
def export(table: str, request: Request, f: list[str] = Query(default=[]), q: list[str] = Query(default=[]),
           user: User = Depends(current_user)):
    """검색 결과를 CSV(엑셀에서 열림)로 내려받기."""
    ctx = _ctx(request)
    conds = _conds(table, f, q)
    con = ctx.con_for(table)
    if not conds or con is None:
        raise HTTPException(400, "내려받을 결과가 없어요.")
    res = search(con, table, list(conds), use_synonyms=True)
    cols, labels = views.csv_cols(table), views.csv_labels(table)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([labels.get(c, c) for c in cols])
    for r in res.rows + res.partial:
        if table == "notified":
            r["intake"] = intake_text(r)
        w.writerow([r.get(c) or "" for c in cols])
    from urllib.parse import quote
    name = quote(f"{table}_검색결과.csv")
    return Response(buf.getvalue().encode("utf-8-sig"), media_type="text/csv",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{name}"})


# ---------- 상세 ----------

HIDDEN = {"search_text"}


def _row(con, table: str, rid: int) -> dict:
    r = con.execute(f"SELECT rowid AS _id, * FROM {table} WHERE rowid = ?", (rid,)).fetchone()
    if r is None:
        raise HTTPException(404, "자료를 찾지 못했어요. (데이터가 새로 바뀌었을 수 있어요 — 다시 검색해 주세요)")
    r = {k: v for k, v in dict(r).items() if k not in HIDDEN and not k.startswith("s_")}
    if table == "notified":
        r["intake"] = intake_text(r)
    return r


def _specs(rows: list[dict]) -> list[dict]:
    return [{"test_item": x["test_item"], "spec": x["spec"] or x["spec_value"] or "", "unit": x["unit"] or "",
             "source": x["source"] or ""} for x in rows]


def _raw_info(ctx, r: dict) -> list[dict]:
    """제품의 기능성 원재료 → 원료 화면 연결."""
    out = []
    for raw, keys in functional_raws(r):
        refs = [ref for k in keys for ref in ctx.hff.idx.find(k)]
        if refs:
            lines = []
            for ref in refs:
                intake = ref.row.get("daily_intake") or " ~ ".join(
                    x for x in [ref.row.get("intake_low"), ref.row.get("intake_high")] if x)
                lines.append({"kind": "개별인정형" if ref.table == "individual" else "기능성 원료 인정",
                              "functionality": _short(ref.row.get("functionality")), "intake": _short(intake, 40)})
            out.append({"raw": raw, "lines": lines, "go": _go(refs[0].table, "인정번호", keys[0]),
                        "go_label": "원료 화면에서 보기"})
            continue
        n = ctx.hff.nidx.match(raw)
        if n:
            out.append({"raw": raw, "lines": [{"kind": f"고시형 · {n['name']}",
                                               "functionality": _short(n.get("functionality")),
                                               "intake": intake_text(n)}],
                        "go": _go("notified", "원료명", n["name"]), "go_label": "공전 화면에서 보기"})
        else:
            out.append({"raw": raw, "lines": [], "note": "공전 품목분류에서 찾지 못했어요",
                        "go": _go("products", "원재료", strip_parens(raw).strip()), "go_label": "이 원료 쓴 제품"})
    return out


def _users_link(ctx, table: str, r: dict) -> dict | None:
    """원료 → 이 원료를 쓴 제품 수와 이동 정보."""
    if table == "notified":
        bare = strip_parens(r["name"]).strip()
        n = run_search(ctx, "products", (("원재료", bare),)).get("total", 0)
        return {"count": n, "label": f"원재료에 '{bare}' 들어간 제품 {n:,}건 보기",
                "go": _go("products", "원재료", bare)} if n else None
    key = row_key(r)
    if not key:
        return None
    n = run_search(ctx, "products", (("인정번호", key),)).get("total", 0)
    return {"count": n, "label": f"이 원료를 쓴 제품 {n:,}건 보기" if n else "이 원료를 원재료로 적은 제품을 찾지 못했어요.",
            "go": _go("products", "인정번호", key) if n else None}


@router.get("/detail/{table}/{rid}")
def detail(table: str, rid: int, request: Request, user: User = Depends(current_user)):
    ctx = _ctx(request)
    if table not in views.TABS:
        raise HTTPException(404, "없는 화면이에요.")
    con = ctx.con_for(table)
    if con is None:
        raise HTTPException(503, "데이터를 준비하고 있어요.")
    r = _row(con, table, rid)
    out: dict = {"row": r, "company_go": None, "raw_info": [], "users": None, "specs": []}
    if r.get("company") and table != "individual":
        out["company_go"] = _go("foods" if table == "foods" else "products", "업소명", r["company"])
    if table == "products":
        out["raw_info"] = _raw_info(ctx, r)
    elif table != "foods":
        out["users"] = _users_link(ctx, table, r)
    if table == "notified":
        out["specs"] = _specs(ctx.hff.nidx.specs_for_name(r["name"]))
    elif table in ("recognized", "individual"):
        key = row_key(r)
        if key:
            out["specs"] = _specs(ctx.hff.nidx.specs_for_recog(key))
    return out


# ---------- 통합검색 ----------

def question_terms(ctx, q: str) -> list[str]:
    return ai.extract_terms(q, ctx.hff.raw_words + ctx.hff.names)


@router.get("/home")
def home(request: Request, q: str = "", user: User = Depends(current_user)):
    """건강기능식품·일반식품·고시형 원료를 한 번에 찾고, 곳마다 위 5건."""
    ctx = _ctx(request)
    q = q.strip()
    if not q.strip(" ,"):
        return {"q": q, "groups": []}
    is_q = ai.looks_like_question(q)
    search_q = q
    if is_q:  # 문장으로 물었으면 아래 결과는 질문에서 뽑은 말로 찾는다
        terms = question_terms(ctx, q)
        if terms:
            search_q = ", ".join(terms)
    groups = []
    for table, name in views.HOME_TABLES.items():
        res = run_search(ctx, table, (("전체", search_q),))
        g = {"table": table, "name": name, "status": res["status"]}
        if res["status"] == "ok":
            g.update(total=res["total"], rows=res["rows"][:5], words=res["words"])
        groups.append(g)
    return {"q": q, "is_question": is_q, "search_q": search_q, "groups": groups}


# ---------- AI 질의 ----------

class Turn(BaseModel):
    q: str
    a: str = ""


class AskBody(BaseModel):
    q: str
    detail: bool = False
    prev: list[Turn] = []  # 법령 질의 '이어서 묻기': 앞 질문·답 (최대 2턴만 씀)


@router.post("/ai")
def ask_ai(body: AskBody, request: Request, user: User = Depends(current_user)):
    ctx = _ctx(request)
    client = ctx.ai_client()
    if client is None:
        raise HTTPException(503, "AI가 아직 설정되지 않았어요.")
    q = body.q.strip()[:300]
    if not q:
        raise HTTPException(400, "질문을 넣어 주세요.")
    model = ctx.detail_model() if body.detail else ai.MODEL
    limiter = ctx.detail_limiter if body.detail else ctx.limiter
    key = (ctx.hff.version, ctx.food.version, vocab.normalize(q), model)
    hit = ctx.ai_cache.get(key)  # 7일 동안 저장해 둔 답 (서버를 다시 켜도 남음)
    cached = hit is not None
    if cached:
        ans = hit
    else:
        terms = question_terms(ctx, q)
        evidence = ai.gather(ctx.hff.con(), ctx.food.con(), terms)
        ans = ai.ask(client, q, evidence, terms, limiter, detail=body.detail, model=model)
        if ans.status in ("answer", "not_in_data", "unclear", "not_found"):
            ctx.ai_cache.put(key, ans)
    out = {
        "status": ans.status, "text": ans.text, "note": ai.STATUSES.get(ans.status, ""),
        "used": [{"kind": e.kind, "title": e.title, "go": _go(e.table, e.field, e.value)} for e in ans.used],
        "terms": ans.terms, "cached": cached, "left": limiter.left(), "detail": body.detail,
        "detail_name": "Opus" if "opus" in ctx.detail_model() else "Sonnet",
    }
    if user.role == "admin" and ans.tokens != (0, 0):
        out["cost"] = {"model": ans.model, "won": round(ai.cost_won(ans.model, ans.tokens), 1),
                       "input": ans.tokens[0], "output": ans.tokens[1]}
    return out


# ---------- 법령 질의 ----------
LAW_AI = True  # 법령 AI 답변 (질문마다 Haiku 1~2원). 2026-12 사용자 허락으로 켬

def _law_hit(h: dict) -> dict:
    from hff.lawai import _date
    from hff.lawindex import KIND_NAME
    return {"key": h["key"], "kind": KIND_NAME.get(h["kind"], h["kind"]), "title": h["title"], "label": h["label"],
            "date": _date(h.get("date", "")), "url": h.get("url", ""), "text": _short(h["text"], 400)}


@router.get("/law/search")
def law_search(request: Request, q: str = "", user: User = Depends(current_user)):
    """법령 검색 (AI 없이, 0원)."""
    q = q.strip()[:300]
    if not q:
        raise HTTPException(400, "질문을 넣어 주세요.")
    terms, hits = _ctx(request).law.index.search(q, limit=20)
    return {"terms": terms, "hits": [_law_hit(h) for h in hits], "ready": _ctx(request).law.index.path.exists()}


@router.get("/law/doc")
def law_doc(request: Request, key: str, user: User = Depends(current_user)):
    """문서 전문 (저장해 둔 조문·해석·첨부 글자). 원문 주소가 없는 종류(식약처 법령해석 등)도 여기서 본다."""
    from hff import law, lawstore
    from hff.lawai import _date
    from hff.lawindex import KIND_NAME
    path = _ctx(request).law.path
    if not path.exists():
        raise HTTPException(404, "법령 자료를 모으는 중이에요.")
    con = law.connect(path)
    try:
        d = lawstore.document(con, key)
    finally:
        con.close()
    if d is None:
        raise HTTPException(404, "문서를 찾지 못했어요.")
    d["kind_name"] = KIND_NAME.get(d["kind"], d["kind"])
    d["date"] = _date(d.get("effective") or d.get("promulgated") or "")
    return d


@router.get("/law/library")
def law_library(request: Request, kind: str = "", field: str = "title", q: str = "", page: int = 1, size: int = 20,
                user: User = Depends(current_user)):
    """자료실: 모은 문서 목록 (종류·제목·내용으로 찾기, 쪽 넘기기)."""
    from hff import law
    from hff.lawindex import KIND_NAME, LIB_FIELDS, library
    if field not in LIB_FIELDS:
        raise HTTPException(400, "검색 기준은 제목·내용·제목+내용 중 하나예요.")
    if kind and kind not in KIND_NAME:
        raise HTTPException(400, "없는 종류예요.")
    ctx = _ctx(request)
    if not ctx.law.path.exists():
        raise HTTPException(404, "법령 자료를 모으는 중이에요.")
    con, icon = law.connect(ctx.law.path), ctx.law.index.con()
    try:
        return library(con, icon, kind, field, q.strip()[:100], page, size)
    finally:
        con.close()
        if icon is not None:
            icon.close()


@router.post("/law/ask")
def law_ask(body: AskBody, request: Request, user: User = Depends(current_user)):
    from hff import lawai
    ctx = _ctx(request)
    client = ctx.ai_client()
    if not LAW_AI:
        raise HTTPException(503, "법령 AI 답변은 준비 중이에요. 아래 검색 결과를 봐 주세요.")
    if client is None:
        raise HTTPException(503, "AI가 아직 설정되지 않았어요.")
    q = body.q.strip()[:300]
    if not q:
        raise HTTPException(400, "질문을 넣어 주세요.")
    model = ctx.detail_model() if body.detail else ai.MODEL
    limiter = ctx.detail_limiter if body.detail else ctx.limiter
    prev = [{"q": t.q.strip()[:300], "a": t.a.strip()[:1500]} for t in body.prev[-2:]]
    key = ("law", ctx.law.index.version(), vocab.normalize(q), model,
           *[vocab.normalize(t["q"]) for t in prev])  # 이어서 물은 질문은 앞 질문까지 같아야 같은 답

    ans = ctx.ai_cache.get_raw(key)  # 7일 동안 저장해 둔 답 (색인이 바뀌면 열쇠가 달라져 새로 답함)
    cached = ans is not None
    if not cached:
        search_q = " ".join([t["q"] for t in prev[-1:]] + [q])  # 근거는 앞 질문까지 합쳐서 찾는다
        terms, hits = ctx.law.index.search(search_q, limit=lawai.MAX_EVIDENCE, follow=True)
        ans = lawai.ask(client, q, hits, terms, limiter, detail=body.detail, model=model, prev=prev)
        if ans["status"] in ("answer", "not_in_data", "unclear", "not_found"):
            ctx.ai_cache.put_raw(key, ans)
    out = {"status": ans["status"], "text": lawai.clean_refs(ans["text"]), "note": ai.STATUSES.get(ans["status"], ""),
           "used": ans["used"], "terms": ans["terms"], "cached": cached, "left": limiter.left(), "detail": body.detail,
           "detail_name": "Opus" if "opus" in ctx.detail_model() else "Sonnet"}
    tokens = tuple(ans.get("tokens") or (0, 0))
    if user.role == "admin" and tokens != (0, 0):
        out["cost"] = {"model": ans["model"], "won": round(ai.cost_won(ans["model"], tokens), 1),
                       "input": tokens[0], "output": tokens[1]}
    return out


# ---------- 관리: 사용자 ----------

class NewUser(BaseModel):
    email: str
    role: str = "user"
    memo: str = ""


class UserRows(BaseModel):
    rows: list[dict]


class Email(BaseModel):
    email: str


def store_diagnosis(ctx) -> dict:
    """설정 저장소 연결 상태를 쉬운 말로."""
    if not isinstance(ctx.store, GitHubStore):
        return {"ok": False, "message": "설정 저장소가 연결되지 않았어요. 서버 설정(.env)에 STORE_TOKEN이 없어서, "
                                        "지금은 서버 안에만 저장돼요."}
    try:
        ctx.store.read(access.PATH)
        return {"ok": True, "message": ""}
    except Exception as e:  # noqa: BLE001
        code = getattr(e, "code", None)
        why = {401: "열쇠(STORE_TOKEN)가 틀렸거나 기간이 끝났어요. GitHub에서 새로 만들어 바꿔 주세요.",
               403: "열쇠(STORE_TOKEN)에 권한이 없어요. Repository access에 playground-config, "
                    "Contents를 'Read and write'로 해 주세요.",
               404: "저장소를 못 찾았어요. 열쇠의 Repository access와 STORE_REPO 이름을 확인해 주세요."}.get(
            code, f"연결 중 오류: {type(e).__name__} {code or ''}")
        return {"ok": False, "message": "설정 저장소에 연결하지 못했어요. " + why}


def _store_call(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"저장하지 못했어요: {e}") from e


@router.get("/admin/users")
def admin_users(request: Request, user: User = Depends(admin_user)):
    ctx = _ctx(request)
    ctx.users_cache.clear()
    data = ctx.users()
    return {"users": data.get("users", []), "requests": data.get("requests", []), "store": store_diagnosis(ctx),
            "me": user.email}


@router.post("/admin/users")
def admin_add(body: NewUser, request: Request, user: User = Depends(admin_user)):
    ctx = _ctx(request)
    if body.role not in ("user", "admin"):
        raise HTTPException(400, "권한은 user 또는 admin이에요.")
    _store_call(access.add_user, ctx.store, body.email, body.role, body.memo, by=user.email)
    ctx.users_cache.clear()
    return {"ok": True}


@router.put("/admin/users")
def admin_save(body: UserRows, request: Request, user: User = Depends(admin_user)):
    ctx = _ctx(request)
    _store_call(access.save_users, ctx.store, body.rows, me=user.email, boot_admins=ctx.settings.admins)
    ctx.users_cache.clear()
    return {"ok": True}


@router.post("/admin/requests/reject")
def admin_reject(body: Email, request: Request, user: User = Depends(admin_user)):
    ctx = _ctx(request)
    _store_call(access.reject_request, ctx.store, body.email, by=user.email)
    ctx.users_cache.clear()
    return {"ok": True}

