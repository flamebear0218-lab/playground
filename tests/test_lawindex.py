"""법령 검색 색인 시험: 가짜 법제처 응답으로 모은 자료로 색인을 만들고 찾는다."""
from test_docfile import hwpx
from test_law import FakeApi, routes

from hff import law, lawindex


def _built(tmp_path):
    api = FakeApi(routes())
    api.files = {"https://www.law.go.kr/LSW/flDownload.do?flSeq=9": hwpx(["고시 전문: 원료의 기준은 별도로 정한다."])}
    p = tmp_path / "law.sqlite"
    law.Runner(p, "x", api=api).run_once()
    idx = lawindex.LawIndex(p, tmp_path / "law_index.sqlite")
    assert idx.refresh()
    return idx


def test_query_terms_drop_particles_and_question_words():
    assert lawindex.query_terms("건강기능식품의 기능성 표시는 어떻게 해야 하나요?") == ["건강기능식품", "기능성", "표시"]
    assert lawindex.query_terms("품목제조보고를 언제까지 해야 되나요") == ["품목제조보고"]


def test_split_long_text_with_overlap():
    text = "\n".join(f"{i}번째 줄 " + "가" * 50 for i in range(60))
    parts = lawindex.split(text, size=300, overlap=60)
    assert len(parts) > 5 and all(len(p) <= 360 for p in parts)
    assert parts[1].split("\n")[0] in parts[0]  # 앞 조각과 조금 겹친다
    assert lawindex.split("짧은 글") == ["짧은 글"] and lawindex.split("") == []


def test_build_and_search(tmp_path):
    idx = _built(tmp_path)
    terms, hits = idx.search("건강기능식품의 정의가 뭐야")
    assert terms == ["건강기능식품", "정의"]
    assert ("law", "제3조(정의)") in [(h["kind"], h["label"]) for h in hits[:2]]  # 고시의 제2조(정의)도 맞는 답
    # 첨부파일에서 뽑은 글도 찾아진다
    _, hits = idx.search("고시 전문 원료 기준")
    assert any("고시 전문" in h["text"] for h in hits)
    assert not idx.refresh()  # 자료가 그대로면 다시 만들지 않는다


def test_per_doc_limit(tmp_path):
    idx = _built(tmp_path)
    _, hits = idx.search("법률 고시 식품 해석", limit=50)
    from collections import Counter
    assert max(Counter(h["key"] for h in hits).values()) <= lawindex.PER_DOC


def test_reparse_triggers_rebuild(tmp_path, monkeypatch):
    idx = _built(tmp_path)
    monkeypatch.setattr(law, "PARSER", "새판")
    law.reparse(law.connect(idx.law_db))
    assert idx.refresh()


def test_runner_builds_index_and_scores_eval(tmp_path):
    import json
    api = FakeApi(routes())
    p = tmp_path / "law.sqlite"
    r = law.Runner(p, "x", api=api)
    r.run_once()
    r.eval_path = tmp_path / "eval.json"
    r.eval_path.write_text(json.dumps({"questions": [
        {"q": "건강기능식품 정의", "expect": ["정의"]}, {"q": "우주선 발사", "expect": ["우주"]}]}, ensure_ascii=False))
    r.index_once()
    st = r.status()
    assert st["index"]["index"]["chunks"] > 5
    assert st["index"]["eval"]["score"] == "1/2"
    assert st["index"]["eval"]["rows"][0]["top"][0].startswith("[")


def test_answer_text_drops_internal_source_numbers_but_keeps_article_names():
    # 실제 AI 답에 '(L12)', '(L1, 시행규칙 [별표 2] 가목)'이 그대로 나왔던 문제 (2026-12)
    from hff.lawai import clean_refs
    assert clean_refs("안 됩니다(L1). 다만") == "안 됩니다. 다만"
    assert clean_refs("표시합니다(L1, 시행규칙 [별표 2] 가목).") == "표시합니다(시행규칙 [별표 2] 가목)."
    assert clean_refs("심의 대상입니다(L5, L12). 또한 L3·L4 참고") == "심의 대상입니다. 또한 참고"
    assert clean_refs("제1조(목적) Lab (2024년 해석 기준)") == "제1조(목적) Lab (2024년 해석 기준)"
