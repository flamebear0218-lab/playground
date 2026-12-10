"""자동완성(연관 검색어) 목록 만들기.

검색칸에 '비타민'만 쳐도 '비타민 A', '비타민 D'… 가 뜨게 하려면, 미리 '찾을 만한 말' 목록이 있어야 한다.
- 원재료 이름: 제품 원재료 칸을 쉼표로 나눠 모은다. 자주 나오는 것만 (한두 번 나온 오타·특이 표기는 뺀다).
- 띄어쓰기만 다른 같은 말('비타민C' / '비타민 C')은 가장 많이 쓰인 모양 하나만 남긴다.
목록은 서버가 켜질 때 한 번 만들어 static/ 폴더에 JSON 파일로 두고, 브라우저가 한 번만 받아 그 안에서 바로 거른다.
"""
from __future__ import annotations

import collections
import json
import pathlib
from typing import Iterable

from hff.links import split_top
from hff.schema import normalize, strip_parens

ROOT = pathlib.Path(__file__).resolve().parent.parent
STATIC = ROOT / "static"


def terms_from(texts: Iterable[str], min_count: int = 2, max_len: int = 40) -> list[str]:
    """쉼표로 이어진 원재료 글들 → 자주 나오는 이름 목록 (많이 나온 순)."""
    counts: collections.Counter = collections.Counter()
    shapes: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    for text in texts:
        for part in split_top(text or ""):
            name = " ".join(strip_parens(part).split()).strip(" .·")
            if not (2 <= len(name) <= max_len):
                continue
            key = normalize(name)
            counts[key] += 1
            shapes[key][name] += 1
    return [shapes[k].most_common(1)[0][0] for k, n in counts.most_common() if n >= min_count]


def distinct(values: Iterable[str], min_count: int = 1) -> list[str]:
    """그대로의 값 목록(업소명·식품유형 등): 많이 나온 순, 띄어쓰기만 다른 것은 하나로."""
    return terms_from((v for v in values if v and "," not in v), min_count=min_count, max_len=60)


def merge(*lists: list[str], limit: int | None = None) -> list[str]:
    seen, out = set(), []
    for lst in lists:
        for v in lst:
            k = normalize(v)
            if k and k not in seen:
                seen.add(k)
                out.append(v)
    return out[:limit] if limit else out


def write(name: str, version: str, words: list[str]) -> str:
    """static/vocab_{name}_{version}.json 으로 저장하고, 브라우저가 받을 주소를 돌려준다."""
    STATIC.mkdir(exist_ok=True)
    fname = f"vocab_{name}_{version[:10]}.json"
    path = STATIC / fname
    if not path.exists():
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(words, ensure_ascii=False, separators=(",", ":")), "utf-8")
        tmp.replace(path)
    return f"/app/static/{fname}"
