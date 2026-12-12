"""법령 AI 질의: 질문 → 무료 검색(법령 색인)으로 조각 몇 개 → 그 안에서만 Claude Haiku가 근거를 붙여 답한다.

- 근거는 L1, L2 … 번호로 넘기고, 답에 쓴 번호만 돌려받는다 (받지 않은 번호를 대면 버림).
- 법령 위계를 알려 준다: 법률 > 시행령 > 시행규칙 > 고시 > 해석·안내서·유권해석. 서로 다르면 위의 것이 우선이라고 밝힌다.
- 해석·안내서는 작성일 기준이라 바뀌었을 수 있다고 알린다.
- 비용: 질문 1번에 AI 1번 (Haiku, 근거 12조각 안팎 ≈ 입력 6~8천 토큰 ≈ 1~2원).
"""
from __future__ import annotations

import json
import re

from hff import ai
from hff.lawindex import KIND_NAME

SNIPPET = 700
MAX_EVIDENCE = 12

SYSTEM = """너는 한국 식품 관련 법령·고시·유권해석을 찾아 주는 도우미다. 사용자는 식품·건강기능식품 회사의 실무자다.
아래 [자료]에 적힌 내용만으로 한국어로 정확하게 답한다.

규칙
- [자료]에 없는 내용은 쓰지 않는다. 기억이나 일반 상식으로 채우지 않는다. 조문 번호·기한·숫자는 자료 그대로 쓴다.
- 결론을 먼저 한두 문장으로 쓰고, 이어서 근거 조문·기준을 짧게 설명한다.
- 자료의 위계: 법률 > 시행령 > 시행규칙 > 고시 > 법령해석·유권해석·안내서. 내용이 서로 다르면 위의 것을 따르고 그 사실을 밝힌다.
- 법령해석·유권해석·안내서를 근거로 쓸 때는 "(○○년 해석 기준)"처럼 날짜가 있으면 함께 쓴다. 이후 바뀌었을 수 있다.
- 조건에 따라 답이 달라지면 조건을 나눠 쓴다.
- 답에 쓴 자료 번호(L1, L2 …)를 중요한 순서로 최대 6개 used에 넣는다. 답 글(answer) 안에는 L번호를 쓰지 말고
  법령·고시 이름과 조문(예: 식품위생법 시행규칙 제45조)으로 쓴다.
- 답은 3~10문장 또는 짧은 목록. 인사말·맺음말·면책 문구는 쓰지 않는다(화면에 따로 나온다).
{detail}

status
- answer: [자료]로 답할 수 있음. 일부만 있으면 있는 부분만 답하고, 없는 부분은 "자료에 없음"이라고 쓴다.
- not_in_data: 관련 자료는 있지만 질문한 내용 자체가 자료에 없음. answer에는 자료에서 확인되는 것만 짧게.
- unclear: 질문 뜻을 알기 어렵거나 [자료]가 질문과 전혀 맞지 않음."""

SCHEMA = ai.SCHEMA


def _cut(text: str, n: int = SNIPPET) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[:n] + "…"


def _date(d: str) -> str:
    d = "".join(ch for ch in (d or "") if ch.isdigit())
    return f"{d[:4]}.{d[4:6]}.{d[6:8]}" if len(d) >= 8 else ""


_LNUM = re.compile(r"\bL\d+\b")


def clean_refs(text: str) -> str:
    """답 글에 남은 내부 근거 번호(L1 등)를 지운다. 괄호 안의 조문 이름은 남긴다: '(L1, 시행규칙 제5조)' → '(시행규칙 제5조)'."""
    def paren(m: re.Match) -> str:
        inner = _LNUM.sub("", m.group(1))
        inner = re.sub(r"^[\s,·]+|[\s,·]+$", "", re.sub(r"\s*[,·]\s*(?=[,·]|$)", "", inner))
        return f"({inner})" if inner else ""
    text = re.sub(r"\(([^()]*\bL\d+\b[^()]*)\)", paren, text or "")
    text = re.sub(r"\bL\d+(?:\s*[,·]\s*L\d+)*\b[,·]?\s*", "", text)
    return re.sub(r"\s+([.,)])", r"\1", re.sub(r" {2,}", " ", text)).strip()


def history(prev: list[dict] | None) -> str:
    """이어서 묻기: 앞 질문·답 (최대 2턴, 짧게). 지금 질문이 앞 대화를 이어받는 것임을 AI가 알게."""
    if not prev:
        return ""
    lines = [f"Q: {_cut(t.get('q', ''), 300)}\nA: {_cut(t.get('a', ''), 1200)}" for t in prev[-2:]]
    return "[앞 대화 — 지금 질문은 이 대화를 이어서 묻는 것이다. 답의 근거는 여전히 [자료]만]\n" + "\n".join(lines) + "\n\n"


def evidence(hits: list[dict]) -> list[dict]:
    out = []
    for i, h in enumerate(hits[:MAX_EVIDENCE + 3], 1):  # +3: 조문이 가리켜 따라온 별표
        out.append({"id": f"L{i}", "key": h.get("key", ""), "kind": KIND_NAME.get(h["kind"], h["kind"]),
                    "title": h["title"], "label": h["label"],
                    "date": _date(h.get("date", "")), "url": h.get("url", ""), "text": _cut(h["text"])})
    return out


def ask(client, question: str, hits: list[dict], terms: list[str], limiter: ai.DailyLimit,
        detail: bool = False, model: str | None = None, prev: list[dict] | None = None) -> dict:
    """근거가 있으면 AI에게 묻는다 → {status, text, used, terms, tokens, model, error}."""
    base = {"terms": terms, "used": [], "tokens": [0, 0], "model": model or ai.MODEL, "error": ""}
    ev = evidence(hits)
    if not ev:
        return {**base, "status": "not_found", "text": "관련 법령 자료를 찾지 못했어요. 법령 용어(예: 품목제조보고, 표시기준)로 다시 물어봐 주세요."}
    if not limiter.take():
        return {**base, "status": "limit", "text": "오늘 AI 질문 횟수를 다 썼어요. 아래 검색 결과는 그대로 보여요."}
    data = "\n".join(f"{e['id']} [{e['kind']}] {e['title']} {e['label']}" + (f" ({e['date']})" if e["date"] else "")
                     + f"\n{e['text']}" for e in ev)
    model = model or (ai.DETAIL_MODEL if detail else ai.MODEL)
    req = dict(
        model=model,
        max_tokens=6000 if detail else 1800,
        system=SYSTEM.replace("{detail}", ai.DETAIL_EXTRA if detail else ""),
        output_config={"effort": "medium" if detail else "low",
                       "format": {"type": "json_schema", "schema": SCHEMA}},
        messages=[{"role": "user", "content": f"[자료]\n{data}\n\n{history(prev)}[질문]\n{question}"}],
    )
    try:
        if model == ai.MODEL:
            resp = client.messages.create(**req)
        else:  # 상위 모델: 안전 판단으로 거절하면 다른 모델이 이어받게 (권장 설정)
            resp = client.beta.messages.create(betas=[ai.FALLBACK_BETA], fallbacks="default", **req)
    except Exception as e:  # noqa: BLE001
        return {**base, "status": "error", "text": "AI에 연결하지 못했어요. 잠시 뒤 다시 해 주세요. (검색 결과는 아래에 그대로 보여요)",
                "error": f"{type(e).__name__}: {e}"[:300]}
    usage = getattr(resp, "usage", None)
    tokens = [getattr(usage, "input_tokens", 0) or 0, getattr(usage, "output_tokens", 0) or 0]
    if getattr(resp, "stop_reason", "") == "refusal":
        return {**base, "status": "unclear", "text": ai.STATUSES["unclear"], "tokens": tokens}
    text = next((b.text for b in resp.content if getattr(b, "type", "") == "text"), "")
    try:
        out = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        out = None
    if not isinstance(out, dict):
        return {**base, "status": "error", "text": "AI 답을 읽지 못했어요. 다시 물어봐 주세요.", "tokens": tokens}
    by_id = {e["id"]: e for e in ev}
    used = [{k: v for k, v in by_id[i].items() if k != "text"} for i in dict.fromkeys(out.get("used", []))
            if i in by_id][:6]
    status = out.get("status") if out.get("status") in ai.STATUSES else "unclear"
    answer = clean_refs(out.get("answer") or "") or ai.STATUSES.get(status, "")
    return {**base, "status": status, "text": answer, "used": used, "tokens": tokens,
            "model": getattr(resp, "model", model) or model}
