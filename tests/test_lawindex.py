"""법령 검색 색인 시험: 가짜 법제처 응답으로 모은 자료로 색인을 만들고 찾는다."""
from test_docfile import hwpx
from test_law import FakeApi, routes

from hff import law, lawindex, lawparse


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
    monkeypatch.setattr(lawparse, "PARSER", "새판")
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


def test_old_attachment_detection():
    old = "식품등의_표시기준_고시전문_식약처 고시 제2018-108호_'18.12.19.hwp"
    assert lawindex.file_year(old) == 2018 and lawindex.is_old_attachment(old, "20260301")
    assert not lawindex.is_old_attachment("고시 전문(식약처 고시 제2026-50호, 2026.7.13.).hwpx", "20260301")
    assert not lawindex.is_old_attachment("고시 전문.hwp", "20260301")  # 연도 없으면 남긴다
    assert not lawindex.is_old_attachment("고시(제2025-3호).hwp", "20260301")  # 1년 차이는 남긴다


def test_old_attachment_is_not_indexed(tmp_path):
    api = FakeApi(routes())
    old = "https://www.law.go.kr/LSW/flDownload.do?flSeq=9"
    api.files = {old: hwpx(["옛날 기준 전문 내용"])}
    p = tmp_path / "law.sqlite"
    law.Runner(p, "x", api=api).run_once()
    con = law.connect(p)
    con.execute("UPDATE units SET label='고시전문_고시 제2018-108호.hwp' WHERE link=?", (old,))  # 2026년 고시에 붙은 2018년 판
    con.commit()
    idx = lawindex.LawIndex(p, tmp_path / "i.sqlite")
    idx.refresh()
    _, hits = idx.search("옛날 기준 전문 내용")
    assert not any("옛날" in h["text"] for h in hits)
    assert idx.info["old_attachments_skipped"] >= 1  # 같은 고시가 두 길로 들어와 2건일 수 있다


def test_follow_annex_reference(tmp_path):
    import json
    rt = routes()
    body = json.loads(json.dumps(rt[("lawService", "eflaw", "900")]))
    body["법령"]["조문"]["조문단위"].append(
        {"조문번호": "6", "조문여부": "조문", "조문제목": "영양표시", "조문내용": "제6조(영양표시) 영양표시 대상은 별표 1의 식품등으로 한다."})
    rt[("lawService", "eflaw", "900")] = body
    p = tmp_path / "law.sqlite"
    law.Runner(p, "x", api=FakeApi(rt)).run_once()
    idx = lawindex.LawIndex(p, tmp_path / "i.sqlite")
    idx.refresh()
    _, plain = idx.search("영양표시 대상", limit=1)
    assert [h["label"] for h in plain] == ["제6조(영양표시)"]
    _, hits = idx.search("영양표시 대상", limit=1, follow=True)
    assert [h["label"] for h in hits] == ["제6조(영양표시)", "[별표 1] 과태료의 부과기준"] and hits[1]["followed"]


def test_synonym_finds_other_word_but_exact_word_ranks_higher(tmp_path, monkeypatch):
    import json
    rt = routes()
    body = json.loads(json.dumps(rt[("lawService", "eflaw", "900")]))
    body["법령"]["조문"]["조문단위"] += [
        {"조문번호": "20", "조문여부": "조문", "조문제목": "소비기한", "조문내용": "제20조(소비기한) 소비기한은 날짜로 적는다."},
        {"조문번호": "21", "조문여부": "조문", "조문제목": "유통기한", "조문내용": "제21조(유통기한) 유통기한은 예전 제도다."}]
    rt[("lawService", "eflaw", "900")] = body
    p = tmp_path / "law.sqlite"
    law.Runner(p, "x", api=FakeApi(rt)).run_once()
    idx = lawindex.LawIndex(p, tmp_path / "i.sqlite")
    idx.refresh()
    monkeypatch.setattr(lawindex, "_SYN", [["소비기한", "유통기한"]])
    _, hits = idx.search("유통기한", limit=5)
    labels = [h["label"] for h in hits]
    assert labels[:2] == ["제21조(유통기한)", "제20조(소비기한)"]  # 다른 말로도 찾되, 그대로 맞은 것이 위
    monkeypatch.setattr(lawindex, "_SYN", [])
    _, hits = idx.search("유통기한", limit=5)
    assert "제20조(소비기한)" not in [h["label"] for h in hits]


def test_expand_multiword_entry():
    groups = [["1일 섭취량", "일일섭취량"]]
    import hff.lawindex as li
    old, li._SYN = li._SYN, groups
    try:
        assert li.expand("1일 섭취량 표시", ["1일", "섭취량", "표시"])[-1] == ["1일 섭취량", "일일섭취량"]
    finally:
        li._SYN = old


def test_document_full_text_with_file(tmp_path):
    from hff import lawstore
    api = FakeApi(routes())
    api.files = {"https://www.law.go.kr/LSW/flDownload.do?flSeq=9": hwpx(["고시 전문 본문"])}
    p = tmp_path / "law.sqlite"
    law.Runner(p, "x", api=api).run_once()
    d = lawstore.document(law.connect(p), "admrul:A1")
    assert d["title"] == "건강기능식품의 기준 및 규격"
    att = [u for u in d["units"] if u["part"] == "첨부" and u["label"] == "고시 전문.hwp"][0]
    assert att["text"].startswith("고시 전문 본문") and not att["cut"]
    assert lawstore.document(law.connect(p), "없는:문서") is None
