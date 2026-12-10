"""찾은 말을 노란색으로 칠한다.

원래 글에서 맞는 자리(띄어쓰기·대소문자 무시)를 먼저 찾고, 그 다음에 글을 안전하게 바꾼다(escape).
그래서 'amp' 같은 짧은 말이 화면 코드(&amp; 등) 안까지 칠해져 화면이 깨지는 일이 없다.
"""
from __future__ import annotations

import html
import re

from hff.schema import normalize


def _pattern(word: str) -> re.Pattern | None:
    chars = list(normalize(word))
    if not chars:
        return None
    return re.compile(r"\s*".join(re.escape(c) for c in chars), re.IGNORECASE)


def spans(text: str, words: list[str]) -> list[tuple[int, int]]:
    found = []
    for w in words:
        p = _pattern(w)
        if p:
            found += [(m.start(), m.end()) for m in p.finditer(text) if m.end() > m.start()]
    found.sort()
    merged: list[tuple[int, int]] = []
    for s, e in found:
        if merged and s <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else:
            merged.append((s, e))
    return merged


def mark(text: str, words: list[str]) -> str:
    """HTML로 돌려준다. 찾은 자리는 <mark>로 감싼다."""
    text = text or ""
    out, pos = [], 0
    for s, e in spans(text, words):
        out.append(html.escape(text[pos:s]))
        out.append("<mark>" + html.escape(text[s:e]) + "</mark>")
        pos = e
    out.append(html.escape(text[pos:]))
    return "".join(out)
