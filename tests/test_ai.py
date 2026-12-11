"""정답지 시험: AI 질의 (실제 AI 대신 가짜 응답으로 — 비용 0원)."""
import json
from types import SimpleNamespace

from hff import ai


class FakeClient:
    """messages.create를 흉내 낸다. 받은 요청을 기록하고 정해 둔 답을 돌려준다."""

    def __init__(self, reply=None, stop="end_turn", fail=False):
        self.calls, self.reply, self.stop, self.fail = [], reply, stop, fail
        self.messages = self
        self.beta = self

    def create(self, **kw):
        self.calls.append(kw)
        if self.fail:
            raise RuntimeError("연결 실패")
        return SimpleNamespace(stop_reason=self.stop, usage=SimpleNamespace(input_tokens=900, output_tokens=120),
                               content=[SimpleNamespace(type="text", text=json.dumps(self.reply, ensure_ascii=False))])


def test_looks_like_question():
    assert ai.looks_like_question("비타민D 1일 섭취량이 얼마야?")
    assert ai.looks_like_question("홍삼 제품 중에 최근 거 알려줘")
    assert not ai.looks_like_question("홍삼")              # 한 단어는 그냥 검색
    assert not ai.looks_like_question("홍삼, 피로")         # 단어 나열도 그냥 검색


def test_extract_terms_uses_vocab_longest_first():
    vocab = ["비타민 D", "비타민D3", "홍삼", "홍삼농축액", "아연"]
    assert ai.extract_terms("비타민 D 1일 섭취량 기준이 얼마야?", vocab) == ["비타민 D"]
    assert ai.extract_terms("홍삼농축액 들어간 제품 알려줘", vocab) == ["홍삼농축액"]   # '홍삼'은 품고 있어서 뺌
    assert set(ai.extract_terms("홍삼이랑 아연 같이 든 거 있어?", vocab)) == {"홍삼", "아연"}


def test_extract_terms_fallback_words():
    # 목록에 없으면 조사·물음말·흔한 말을 뗀 낱말만
    assert ai.extract_terms("한국인삼공사 제품은 뭐가 있어?", []) == ["한국인삼공사"]
    assert ai.extract_terms("루테인이랑 지아잔틴 같이 든 거 있어?", []) == ["루테인", "지아잔틴"]


def test_gather_finds_evidence(con):
    ev = ai.gather(con, None, ["홍삼"])
    kinds = {e.kind for e in ev}
    assert "건강기능식품 제품" in kinds
    assert all(e.id.startswith("E") for e in ev) and len(ev) <= ai.MAX_EVIDENCE
    assert any("홍삼" in e.text for e in ev)


def test_no_evidence_no_ai_call():
    client = FakeClient()
    a = ai.ask(client, "없는거 알려줘?", [], ["없는거"], ai.DailyLimit(5))
    assert a.status == "not_found" and client.calls == []      # 근거가 없으면 AI를 부르지 않는다 (0원)


def _ev():
    return [ai.Evidence("E1", "고시형 원료(공전)", "notified", "원료명", "비타민D", "비타민D", "1일 섭취량: 1.5 ~ 10 μg"),
            ai.Evidence("E2", "건강기능식품 제품", "products", "신고번호", "123", "A제품", "제품명: A")]


def test_answer_and_unknown_ids_dropped():
    client = FakeClient({"status": "answer", "answer": "1일 1.5 ~ 10 μg입니다.", "used": ["E1", "E9", "E1"]})
    a = ai.ask(client, "비타민D 섭취량 얼마야?", _ev(), ["비타민D"], ai.DailyLimit(5))
    assert a.status == "answer" and "1.5" in a.text
    assert [e.id for e in a.used] == ["E1"]                     # 받지 않은 E9는 버림, 겹친 E1은 하나
    kw = client.calls[0]
    assert kw["model"] == "claude-haiku-5-5"
    assert kw["output_config"]["effort"] == "low"
    assert "E1 [고시형 원료(공전)]" in kw["messages"][0]["content"]


def test_daily_limit():
    lim = ai.DailyLimit(1)
    client = FakeClient({"status": "answer", "answer": "x", "used": []})
    assert ai.ask(client, "q?", _ev(), [], lim).status == "answer"
    a = ai.ask(client, "q?", _ev(), [], lim)
    assert a.status == "limit" and len(client.calls) == 1        # 상한을 넘으면 부르지 않는다
    assert lim.left() == 0


def test_errors_are_handled():
    assert ai.ask(FakeClient(fail=True), "q?", _ev(), [], ai.DailyLimit(5)).status == "error"
    assert ai.ask(FakeClient({"x": 1}, stop="refusal"), "q?", _ev(), [], ai.DailyLimit(5)).status == "unclear"
    bad = FakeClient()
    bad.reply = None
    assert ai.ask(bad, "q?", _ev(), [], ai.DailyLimit(5)).status in ("error", "unclear")


def test_detail_uses_bigger_model_with_fallback():
    client = FakeClient({"status": "answer", "answer": "조건부 가능: …", "used": ["E2"]})
    a = ai.ask(client, "유산균 주표시면에 써도 돼?", _ev(), [], ai.DailyLimit(5), detail=True)
    kw = client.calls[0]
    assert kw["model"] == "claude-sonnet-5-5" and kw["output_config"]["effort"] == "medium"
    assert kw["betas"] == [ai.FALLBACK_BETA] and kw["fallbacks"] == "default"   # 거절하면 다른 모델이 이어받기
    assert "[자세히 답하기]" in kw["system"] and "[자세히 답하기]" not in ai.system_prompt(False)
    assert a.status == "answer" and [e.id for e in a.used] == ["E2"]
    ai.ask(client, "q?", _ev(), [], ai.DailyLimit(5), detail=True, model="claude-opus-5-5")
    assert client.calls[1]["model"] == "claude-opus-5-5"


def test_cost_won():
    assert round(ai.cost_won("claude-haiku-5-5", (1_000_000, 0), 1000)) == 100
    assert round(ai.cost_won("claude-sonnet-5-5", (0, 1_000_000), 1000)) == 10000


def test_zero_limit_means_unlimited():
    """상한 0 = 무제한 (사용자 결정: 쓰는 사람이 적어 상한 없음). 몇 번을 물어도 막지 않는다."""
    lim = ai.DailyLimit(0)
    assert all(lim.take() for _ in range(500))
    assert lim.unlimited and lim.left() is None
