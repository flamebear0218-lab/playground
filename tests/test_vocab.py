"""정답지 시험: 자동완성 목록."""
from hff import vocab


def test_terms_from_counts_and_merges_spacing():
    texts = ["비타민 C, 아연", "비타민C, 홍삼농축액(고시형)", "비타민 C", "아연, 홍삼농축액", "오타원료"]
    words = vocab.terms_from(texts, min_count=2)
    assert words[0] == "비타민 C"            # 가장 많이 나온 것 먼저, 띄어쓰기만 다른 것은 하나로(많이 쓴 모양)
    assert "비타민C" not in words
    assert "홍삼농축액" in words              # 괄호 설명은 뺀다
    assert "오타원료" not in words            # 한 번만 나온 것은 뺀다
    assert vocab.terms_from(["a, 가"], min_count=1) == []  # 한 글자는 뺀다


def test_split_keeps_paren_commas():
    assert vocab.terms_from(["가르시니아(HCA, 60%), 녹차"], min_count=1) == ["가르시니아", "녹차"]


def test_merge_dedupes():
    assert vocab.merge(["비타민 C", "아연"], ["비타민C", "셀렌"]) == ["비타민 C", "아연", "셀렌"]
    assert vocab.merge(["a1", "b1", "c1"], limit=2) == ["a1", "b1"]


def test_write(tmp_path, monkeypatch):
    monkeypatch.setattr(vocab, "STATIC", tmp_path)
    url = vocab.write("p_raw", "abcdef1234567", ["비타민 C"])
    assert url == "/app/static/vocab_p_raw_abcdef1234.json"
    assert (tmp_path / "vocab_p_raw_abcdef1234.json").read_text("utf-8") == '["비타민 C"]'
