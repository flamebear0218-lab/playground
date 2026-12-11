"""AI 질의: 문장으로 물으면, 무료 검색으로 근거를 모아 그 안에서만 Claude Haiku가 답한다.

순서
1) 질문에서 찾을 말 뽑기 — AI 없이. 원료 이름 목록(자동완성 목록)과 맞춰 보고, 없으면 조사·물음말을 뗀 낱말.
2) 무료 검색으로 근거 모으기 — 고시형 원료·인정 원료·건강기능식품·일반식품에서 몇 건씩. 근거가 0건이면 AI를 부르지 않는다.
3) 근거(E1, E2…)만 주고 '이 안에서만 답하라' — 답은 정해진 틀(JSON)로 받는다: 상태·답·쓴 근거 번호.
4) AI가 실제로 받지 않은 근거 번호를 대면 버린다.
비용: 질문 1번에 AI 호출 1번(Haiku, 생각 깊이 낮게). 같은 질문은 화면 쪽에서 저장해 두고 다시 쓴다.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import threading
from dataclasses import dataclass, field

from hff.links import intake_text
from hff.schema import normalize
from hff.search import search

MODEL = "claude-haiku-5-5"            # 기본: 바로 답 (가장 싸고 빠름)
DETAIL_MODEL = "claude-sonnet-5-5"    # 'AI에게 더 자세하게 묻기' (Secrets ai_detail_model 로 Opus 등으로 바꿀 수 있음)
FALLBACK_BETA = "server-side-fallback-2026-07-01"
# 100만 토큰당 달러 (입력, 출력) — 관리자 화면 비용 표시용
PRICES = {"claude-haiku-5-5": (0.10, 0.50), "claude-sonnet-5-5": (2.0, 10.0), "claude-opus-5-5": (4.0, 20.0)}
MAX_EVIDENCE = 15
SNIPPET = 360  # 근거 하나당 글자 수 (AI에 넘기는 양을 줄여 비용 절약)

STATUSES = {
    "answer": "",
    "not_in_data": "자료에는 이 질문에 대한 내용이 없어요.",
    "not_found": "관련 자료를 찾지 못했어요. 제품명·원료명을 넣어 다시 물어봐 주세요.",
    "unclear": "질문 뜻을 정확히 알기 어려워요. 조금 더 구체적으로 물어봐 주세요.",
}

SCHEMA = {
    "type": "object",
    "properties": {
        "status": {"type": "string", "enum": ["answer", "not_in_data", "unclear"]},
        "answer": {"type": "string"},
        "used": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["status", "answer", "used"],
    "additionalProperties": False,
}

SYSTEM = """너는 식품의약품안전처 식품안전나라 공공데이터를 찾아 주는 도우미다.
사용자의 질문에 아래 [자료]에 적힌 내용만으로 한국어로 짧고 정확하게 답한다.

규칙
- [자료]에 없는 내용은 쓰지 않는다. 기억이나 일반 상식으로 채우지 않는다.
- 숫자·단위·원료 이름·제품명·업소명은 [자료]에 적힌 그대로 쓴다.
- 답에 쓴 자료 번호(E1, E2 …)를 중요한 순서로 최대 5개 used에 넣는다.
- 자료가 여러 건이면 질문에 가장 맞는 것을 고르고, 필요하면 짧은 목록으로 정리한다.
- 질병을 고친다·예방한다 같은 표현은 쓰지 않는다. 기능성은 자료의 문구를 그대로 쓴다.
- 답은 2~6문장 정도. 인사말·맺음말은 쓰지 않는다.
{detail}

status
- answer: [자료]로 답할 수 있음. 일부만 있으면 있는 부분만 답하고, 없는 부분은 "자료에 없음"이라고 쓴다.
- not_in_data: 관련 자료는 있지만 질문한 내용 자체가 자료에 없음. answer에는 자료에서 확인되는 것만 짧게.
- unclear: 질문 뜻을 알기 어렵거나 [자료]가 질문과 전혀 맞지 않음."""

# 질문에서 떼어 낼 말
_PARTICLES = re.compile(r"(으로서|으로|에서|에게|까지|부터|처럼|보다|하고|이랑|랑|은|는|이|가|을|를|에|의|도|와|과|로|만|요|야)$")
_STOP = {
    "뭐", "뭐야", "무엇", "무엇인가요", "어떤", "어떻게", "얼마", "얼마야", "몇", "언제", "왜", "알려줘", "알려", "주세요",
    "있어", "있나", "있나요", "있어요", "되나", "돼", "되나요", "가능", "제품", "제품들", "기준", "중에", "중", "제일",
    "가장", "최근", "거", "것", "좀", "그", "이거", "저", "나", "우리", "들어간", "들어있는", "쓴", "사용한", "해줘",
    "정리", "비교", "차이", "어때", "인가요", "인가", "이야", "건", "개", "종류", "관련", "대해", "대한", "뭔지",
    "같이", "함께", "든", "섭취량", "섭취", "1일", "하루", "기능성", "효능", "효과", "원료", "원재료", "성분", "함량",
    "회사", "업체", "신고", "최신", "얼마나", "어디", "누가", "모두", "전부", "목록", "리스트",
}
_QUESTION = re.compile(r"(\?|？|뭐|무엇|어떤|어떻게|얼마|몇|언제|왜|차이|비교|알려|있어|있나|되나|가능|인가|인지|할까|일까|나요|까요|어요|줘)")


def looks_like_question(text: str) -> bool:
    """문장으로 물은 것처럼 보이면 True (그때만 AI가 자동으로 답한다)."""
    t = (text or "").strip()
    return len(t.split()) >= 2 and bool(_QUESTION.search(t))


def extract_terms(question: str, vocab_words: list[str], limit: int = 4) -> list[str]:
    """질문에서 찾을 말. 원료 이름 목록에 있는 말을 먼저(긴 것 우선, 겹치면 긴 것만), 없으면 낱말."""
    nq = normalize(question)
    hits = []
    for w in vocab_words:
        k = normalize(w)
        if len(k) >= 2 and k in nq:
            hits.append((len(k), w, k))
    hits.sort(reverse=True)
    terms, keys = [], []
    for _, w, k in hits:
        if any(k in kk for kk in keys):
            continue
        terms.append(w)
        keys.append(k)
        if len(terms) >= limit:
            return terms
    if terms:  # 원료 이름을 찾았으면 그것만 (섭취량·효과 같은 말까지 넣으면 제품 검색이 0건이 된다)
        return terms
    for tok in re.split(r"[\s,?.!？]+", question or ""):
        tok = tok.strip()
        if tok in _STOP:
            continue
        while True:
            t2 = _PARTICLES.sub("", tok)
            if t2 == tok:
                break
            if t2 in _STOP or len(t2) < 2:  # '뭐가' → '뭐'(물음말)처럼 떼고 나니 빼야 할 말이면 버린다
                tok = ""
                break
            tok = t2
        k = normalize(tok)
        if len(k) < 2 or tok in _STOP or k in _STOP or any(k in kk or kk in k for kk in keys):
            continue
        terms.append(tok)
        keys.append(k)
        if len(terms) >= limit:
            break
    return terms


def _cut(text: str, n: int = SNIPPET) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[:n] + "…"


@dataclass
class Evidence:
    id: str
    kind: str      # 화면에 보일 종류
    table: str     # 이동할 화면
    field: str     # 이동할 때 검색 기준
    value: str     # 이동할 때 검색어
    title: str
    text: str      # AI에 넘길 글


def _describe(table: str, r: dict) -> tuple[str, str, str, str, str]:
    """(종류, 기준, 검색어, 제목, 본문)"""
    if table == "products":
        body = (f"제품명: {r['name']} / 업소: {r['company']} / 제형: {r['shape']} / 신고일자: {r['permit_date']} / "
                f"신고번호: {r['report_no']} / 기능성: {_cut(r['functionality'], 160)} / 섭취방법: {_cut(r['intake'], 80)} / "
                f"원재료: {_cut(r['raw_materials'], 100)}")
        return "건강기능식품 제품", "신고번호", r["report_no"], f"{r['name']} · {r['company']}", body
    if table == "foods":
        body = (f"제품명: {r['name']} / 업소: {r['company']} / 식품유형: {r['food_type']} / 보고일자: {r['permit_date']} / "
                f"보고번호: {r['report_no']} / 소비기한: {r.get('shelf_life', '')} / 원재료: {_cut(r.get('raw', ''), 140)}")
        return "일반식품 제품", "보고번호", r["report_no"], f"{r['name']} · {r['company']}", body
    if table == "notified":
        body = (f"고시형 원료: {r['name']} / 1일 섭취량: {intake_text(r) or '-'} {r.get('intake_memo') or ''} / "
                f"기능성: {_cut(r['functionality'], 200)} / 주의사항: {_cut(r.get('caution', ''), 100)}")
        return "고시형 원료(공전)", "원료명", r["name"], r["name"], body
    # recognized / individual
    intake = r.get("daily_intake") or " ~ ".join(x for x in [r.get("intake_low"), r.get("intake_high")] if x)
    body = (f"개별인정 원료: {r['raw_name']} / 인정번호: {r['recog_no']} / 1일 섭취량: {intake or '-'} / "
            f"기능성: {_cut(r['functionality'], 200)}")
    kind = "기능성 원료 인정" if table == "recognized" else "개별인정형 원료"
    return kind, "인정번호", r["recog_no"], r["raw_name"], body


def gather(con, food_con, terms: list[str]) -> list[Evidence]:
    """무료 검색으로 근거 모으기 (원료 → 제품 순, 겹치면 하나)."""
    picked: list[tuple[str, dict]] = []
    seen = set()

    def add(table, rows, n):
        for r in rows[:n]:
            key = (table, r.get("report_no") or r.get("recog_no") or r.get("name") or r.get("raw_name"))
            if key not in seen:
                seen.add(key)
                picked.append((table, r))

    for t in terms:
        add("notified", search(con, "notified", [("원료명", t)], use_synonyms=True).rows, 2)
        add("recognized", search(con, "recognized", [("원료명", t)], use_synonyms=True).rows, 2)
        add("individual", search(con, "individual", [("원료명", t)], use_synonyms=True).rows, 1)
    if terms:
        both = [("전체", ", ".join(terms))]
        res = search(con, "products", both, use_synonyms=True)
        add("products", res.rows or res.partial, 6)
        if not res.rows and len(terms) > 1:
            for t in terms:
                add("products", search(con, "products", [("전체", t)], use_synonyms=True).rows, 2)
        if food_con is not None:
            fres = search(food_con, "foods", both, use_synonyms=True)
            add("foods", fres.rows or fres.partial, 4)
    out = []
    for i, (table, r) in enumerate(picked[:MAX_EVIDENCE], 1):
        kind, fld, val, title, body = _describe(table, r)
        out.append(Evidence(f"E{i}", kind, table, fld, val, title, body))
    return out


@dataclass
class Answer:
    status: str
    text: str
    used: list[Evidence] = field(default_factory=list)
    terms: list[str] = field(default_factory=list)
    error: str = ""
    tokens: tuple[int, int] = (0, 0)
    model: str = MODEL


class DailyLimit:
    """하루 AI 질의 횟수 상한 (서버가 켜져 있는 동안 센다. 진짜 돈 상한은 Claude Console의 충전액·월 한도).
    limit이 0 이하면 무제한 (2026-12 사용자 결정: 쓰는 사람이 적어 상한 없음). 무제한이면 left()는 None."""

    def __init__(self, limit: int):
        self.limit, self.day, self.used, self._lock = limit, "", 0, threading.Lock()

    def _today(self) -> str:
        return dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).strftime("%Y%m%d")

    @property
    def unlimited(self) -> bool:
        return self.limit <= 0

    def left(self) -> int | None:
        if self.unlimited:
            return None
        with self._lock:
            if self.day != self._today():
                self.day, self.used = self._today(), 0
            return max(0, self.limit - self.used)

    def take(self) -> bool:
        if self.unlimited:
            return True
        with self._lock:
            if self.day != self._today():
                self.day, self.used = self._today(), 0
            if self.used >= self.limit:
                return False
            self.used += 1
            return True


DETAIL_EXTRA = """
[자세히 답하기]
- 질문에 답하려면 무엇을 확인해야 하는지 단계별로 따져 본 뒤, 결론을 먼저 쓰고 이유를 근거와 함께 쓴다.
- 조건에 따라 답이 달라지면 "~인 경우 가능 / ~인 경우 불가"처럼 조건을 나눠 쓴다.
- 자료끼리 값이 다르면 그 사실과 각각의 값을 밝힌다.
- 답은 길어도 되지만(최대 12문장 또는 짧은 목록) [자료] 밖 내용은 여전히 쓰지 않는다."""


def system_prompt(detail: bool = False) -> str:
    return SYSTEM.replace("{detail}", DETAIL_EXTRA if detail else "")


def cost_won(model: str, tokens: tuple[int, int], won_per_usd: float = 1450) -> float:
    pin, pout = PRICES.get(model, PRICES[MODEL])
    return (tokens[0] * pin + tokens[1] * pout) / 1e6 * won_per_usd


def ask(client, question: str, evidence: list[Evidence], terms: list[str], limiter: DailyLimit,
        detail: bool = False, model: str | None = None) -> Answer:
    """근거가 있으면 AI에게 묻는다. 근거가 없거나 상한을 넘으면 AI를 부르지 않는다.
    detail=False: Haiku로 바로 답. detail=True: 상위 모델(Sonnet/Opus)이 단계별로 따져 자세히 답."""
    if not evidence:
        return Answer("not_found", STATUSES["not_found"], terms=terms)
    if not limiter.take():
        return Answer("limit", "오늘 AI 질문 횟수를 다 썼어요. 내일 다시 물어봐 주세요. (검색 결과는 아래에 그대로 보여요)",
                      terms=terms)
    data = "\n".join(f"{e.id} [{e.kind}] {e.text}" for e in evidence)
    model = model or (DETAIL_MODEL if detail else MODEL)
    req = dict(
        model=model,
        max_tokens=6000 if detail else 1200,
        system=system_prompt(detail),
        output_config={"effort": "medium" if detail else "low",
                       "format": {"type": "json_schema", "schema": SCHEMA}},
        messages=[{"role": "user", "content": f"[자료]\n{data}\n\n[질문]\n{question}"}],
    )
    try:
        if model == MODEL:
            resp = client.messages.create(**req)
        else:  # 상위 모델: 안전 판단으로 답을 거절하면 다른 모델이 이어받게 (권장 설정)
            resp = client.beta.messages.create(betas=[FALLBACK_BETA], fallbacks="default", **req)
    except Exception as e:  # noqa: BLE001 (요금·연결 문제 등: 검색 결과는 그대로 보여 준다)
        return Answer("error", "AI에 연결하지 못했어요. 잠시 뒤 다시 해 주세요. (검색 결과는 아래에 그대로 보여요)",
                      terms=terms, error=f"{type(e).__name__}: {e}"[:300])
    usage = getattr(resp, "usage", None)
    tokens = (getattr(usage, "input_tokens", 0) or 0, getattr(usage, "output_tokens", 0) or 0)
    if getattr(resp, "stop_reason", "") == "refusal":
        return Answer("unclear", STATUSES["unclear"], terms=terms, tokens=tokens)
    text = next((b.text for b in resp.content if getattr(b, "type", "") == "text"), "")
    try:
        out = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        out = None
    if not isinstance(out, dict):
        return Answer("error", "AI 답을 읽지 못했어요. 다시 물어봐 주세요.", terms=terms, tokens=tokens)
    by_id = {e.id: e for e in evidence}
    used = [by_id[i] for i in dict.fromkeys(out.get("used", [])) if i in by_id][:5]  # 받지 않은 번호는 버린다
    status = out.get("status") if out.get("status") in STATUSES else "unclear"
    answer = (out.get("answer") or "").strip() or STATUSES.get(status, "")
    return Answer(status, answer, used=used, terms=terms, tokens=tokens, model=getattr(resp, "model", model) or model)


class DevFakeClient:
    """내 컴퓨터에서 화면만 시험할 때 쓰는 가짜 AI (환경변수 HFF_FAKE_AI=1). 근거 첫 줄을 그대로 답으로 돌려준다."""

    def __init__(self):
        self.messages = self
        self.beta = self

    def create(self, **kw):
        from types import SimpleNamespace
        kw.pop("betas", None), kw.pop("fallbacks", None)
        content = kw["messages"][0]["content"]
        first = content.split("\n")[1] if "\n" in content else ""
        eid = first.split(" ")[0] if first else ""
        body = json.dumps({"status": "answer", "answer": f"(시험용 가짜 답) {first[:120]}", "used": [eid]},
                          ensure_ascii=False)
        return SimpleNamespace(stop_reason="end_turn", usage=SimpleNamespace(input_tokens=1500, output_tokens=150),
                               content=[SimpleNamespace(type="text", text=body)])
