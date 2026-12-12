"""법령 자료 읽기: 법제처 응답(JSON) → 문서 정보 + 단위(조문·부칙·별표·해석) 목록.

응답 모양을 미리 알 수 없어서 필드 '이름'으로 찾는다 (어디에 있든). 읽는 법을 고치면 PARSER를 올린다
→ 서버가 저장된 원본으로 다시 읽는다 (다시 받지 않음, hff/lawstore.reparse).
"""
from __future__ import annotations

import re

WEB = "https://www.law.go.kr"
PARSER = "6"  # 읽는 방법을 바꾸면 올린다
KINDS = {"law": "법령", "admrul": "행정규칙", "mfds_expc": "식약처 법령해석", "expc": "법제처 법령해석례",
         "guide": "식약처 안내서·지침", "fsk_qa": "식품안전나라 유권해석"}


# ---------- 응답 읽기 도우미 (모양을 몰라도 이름으로 찾는다) ----------

def listify(x) -> list:
    if x is None or x == "":
        return []
    return x if isinstance(x, list) else [x]


def walk(obj):
    """안에 든 dict를 모두 (앞에서부터) 돌려준다."""
    if isinstance(obj, dict):
        yield obj
        for v in obj.values():
            yield from walk(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from walk(v)


def owner(obj, key: str) -> dict | None:
    """key를 가진 첫 dict."""
    return next((d for d in walk(obj) if key in d), None)


def find(obj, key: str):
    d = owner(obj, key)
    return None if d is None else d[key]


def g(row: dict | None, *names: str) -> str:
    """여러 이름 중 처음 값이 있는 것 (글자로). 이름의 띄어쓰기는 무시한다 ('법령 ID' = '법령ID')."""
    if not row:
        return ""
    flat = {k.replace(" ", ""): v for k, v in row.items()}
    for n in names:
        v = flat.get(n.replace(" ", ""))
        if v not in (None, "", []):
            return clean(" ".join(texts(v)))
    return ""


def texts(x) -> list[str]:
    """글자 조각을 순서대로 (리스트 안의 리스트까지)."""
    if x is None:
        return []
    if isinstance(x, str):
        return [x]
    if isinstance(x, (int, float)):
        return [str(x)]
    if isinstance(x, list):
        return [t for v in x for t in texts(v)]
    if isinstance(x, dict):
        return [t for k, v in x.items() if k.endswith("내용") or k == "content" for t in texts(v)]
    return []


_TAG = re.compile(r"<[^>]+>")


def clean(s: str) -> str:
    s = _TAG.sub("", s or "").replace("\xa0", " ")
    lines = [" ".join(line.split()) for line in s.splitlines()]
    return "\n".join(line for line in lines if line).strip()


def collect(node) -> list[str]:
    """조문 하나의 글: ○○내용 + 항 → 호 → 목 (적힌 순서대로)."""
    if isinstance(node, (str, int, float)):
        return [str(node)]
    if isinstance(node, list):
        return [t for v in node for t in collect(v)]
    out: list[str] = []
    if isinstance(node, dict):  # 응답 속 순서와 상관없이: 자기 내용 먼저, 그다음 항 → 호 → 목
        out += [t for k, v in node.items() if k.endswith("내용") for t in collect(v)]
        for k in ("항", "호", "목"):
            out += collect(node.get(k))
    return out


def join(parts) -> str:
    return clean("\n".join(p for p in parts if p))


def norm(name: str) -> str:
    """이름 비교용: 띄어쓰기·가운뎃점 무시."""
    return re.sub(r"[\s·ㆍ∙・]", "", name or "")


# ---------- 문서별 읽기 (본문 응답 → 정보 + 단위 목록) ----------
# 단위 = (갈래, 이름표, 글, 파일링크)  예: ("조문", "제3조(정의)", "제3조(정의) 이 법에서…", "")

def _article_label(u: dict) -> str:
    no, br, title = g(u, "조문번호"), g(u, "조문가지번호"), g(u, "조문제목")
    label = f"제{no}조" + (f"의{br}" if br and br != "0" else "") if no else ""
    return f"{label}({title})" if title else label


def _annex(u: dict) -> tuple:
    no, br, kind, title = g(u, "별표번호"), g(u, "별표가지번호"), g(u, "별표구분") or "별표", g(u, "별표제목")
    if no.isdigit() and int(no) == 0:  # 번호 없는 별표 ("0000")
        no = ""
    if len(no) == 6 and no.isdigit():  # 조문번호처럼 번호 4자리 + 가지번호 2자리로 올 때
        no, br = no[:4], br or no[4:]
    try:
        no = str(int(no))
        br = str(int(br)) if br else ""
    except ValueError:
        pass
    head = f"[{kind} {no}" + (f"의{br}" if br and br != "0" else "") + "]" if no else f"[{kind}]"
    # 한글 파일이 줄바꿈이 깔끔해서 먼저, 안 되면 PDF (주소 여러 개는 띄어쓰기로 나눠 적는다 — 주소엔 빈칸이 없다)
    links = [WEB + x if x.startswith("/") else x for x in (g(u, "별표서식파일링크"), g(u, "별표서식PDF파일링크")) if x]
    return ("별표", clean(f"{head} {title}"), join(texts(u.get("별표내용"))), " ".join(dict.fromkeys(links)))


def _addenda(j) -> list[tuple]:
    out = []
    for u in listify(find(j, "부칙단위")):
        if isinstance(u, dict):
            day, no = g(u, "부칙공포일자"), g(u, "부칙공포번호")
            label = "부칙" + (f" <{day}" + (f", 제{no}호" if no else "") + ">" if day else "")
            out.append(("부칙", label, join(texts(u.get("부칙내용"))), ""))
    if not out:  # 행정규칙: 부칙 { 부칙내용: [...] } 꼴
        t = join(texts(find(j, "부칙")))
        if t:
            out.append(("부칙", "부칙", t, ""))
    return out


def parse_law(j) -> tuple[dict, list[tuple]]:
    info = owner(j, "법령명_한글") or owner(j, "법령명한글") or {}
    units = []
    chapter = ""
    for u in listify(find(j, "조문단위")):
        if not isinstance(u, dict):
            continue
        if g(u, "조문여부") == "전문":  # 장·절 제목
            chapter = join(collect(u.get("조문내용")))
            continue
        text = join(collect(u))
        if text:
            units.append(("조문", _article_label(u) or chapter, text, ""))
    units += _addenda(j)
    units += [_annex(u) for u in listify(find(j, "별표단위")) if isinstance(u, dict)]
    meta = {"title": g(info, "법령명_한글", "법령명한글"), "sub": g(info, "법종구분", "법령구분명"),
            "org": g(info, "소관부처", "소관부처명"), "effective": g(info, "시행일자"), "promulgated": g(info, "공포일자")}
    return meta, units


_ITEM = re.compile(r"(?<=[.)])\s*(?=(?:\d{1,2}|[가나다라마바사아자차카타파하])\.\s)")


def split_items(text: str) -> str:
    """행정규칙 조문은 '…같다.1. 수산물…2. …'처럼 호가 붙어 온다 → 호마다 줄을 바꾼다."""
    return _ITEM.sub("\n", text)


_ART = re.compile(r"^\s*(제\s*\d+\s*조(?:\s*의\s*\d+)?(?:\s*\([^)\n]*\))?)")


def parse_admrul(j) -> tuple[dict, list[tuple]]:
    info = owner(j, "행정규칙명") or {}
    units = []
    for s in listify(find(j, "조문내용")):
        text = split_items(join(texts(s)))
        if text:
            m = _ART.match(text)
            units.append(("조문", m.group(1).replace(" ", "") if m else "본문", text, ""))
    units += _addenda(j)
    units += [_annex(u) for u in listify(find(j, "별표단위")) if isinstance(u, dict)]
    for u in listify(find(j, "첨부파일")):
        if isinstance(u, dict):  # {첨부파일명: [ㄱ, ㄴ], 첨부파일링크: [ㄱ, ㄴ]} 처럼 나란히 온다
            for name, link in zip(listify(u.get("첨부파일명")), listify(u.get("첨부파일링크"))):
                name, link = clean(" ".join(texts(name))), clean(" ".join(texts(link)))
                if name:
                    units.append(("첨부", name, "", WEB + link if link.startswith("/") else link))
    meta = {"title": g(info, "행정규칙명"), "sub": g(info, "행정규칙종류"), "org": g(info, "소관부처명"),
            "effective": g(info, "시행일자"), "promulgated": g(info, "발령일자"), "number": g(info, "발령번호")}
    return meta, units


def parse_interp(j) -> tuple[dict, list[tuple]]:
    info = owner(j, "안건명") or {}
    units = [("해석", k, g(info, k), "") for k in ("질의요지", "회답", "이유", "관련법령") if g(info, k)]
    meta = {"title": g(info, "안건명"), "number": g(info, "안건번호"),
            "org": g(info, "해석기관명", "회신기관명"), "promulgated": g(info, "해석일자", "회신일자")}
    return meta, units


def parse_stored(j) -> tuple[dict, list[tuple]]:
    """누리집에서 모은 것(안내서·유권해석): 저장할 때 단위까지 만들어 두었다."""
    return {}, [tuple(u) for u in j.get("units", [])]


PARSERS = {"law": parse_law, "admrul": parse_admrul, "mfds_expc": parse_interp, "expc": parse_interp,
           "guide": parse_stored, "fsk_qa": parse_stored}


def describe(kind: str, row: dict) -> dict:
    """목록 한 줄 → 문서 열쇠·판·본문 요청값·원문 주소."""
    if kind == "law":
        mst, ef, lid = g(row, "법령일련번호"), g(row, "시행일자"), g(row, "법령ID")
        return {"key": f"law:{lid or mst}", "serial": mst, "version": f"{mst}:{ef}",
                "title": g(row, "법령명한글", "법령명_한글"), "sub": g(row, "법령구분명"), "org": g(row, "소관부처명"),
                "effective": ef, "promulgated": g(row, "공포일자"), "number": g(row, "공포번호"),
                "params": {"target": "eflaw", "MST": mst, "efYd": ef},
                "url": f"{WEB}/LSW/lsInfoP.do?lsiSeq={mst}&efYd={ef}"}
    if kind == "admrul":
        s = g(row, "행정규칙일련번호")
        return {"key": f"admrul:{g(row, '행정규칙ID') or s}", "serial": s, "version": s,
                "title": g(row, "행정규칙명"), "sub": g(row, "행정규칙종류"), "org": g(row, "소관부처명"),
                "effective": g(row, "시행일자"), "promulgated": g(row, "발령일자"), "number": g(row, "발령번호"),
                "params": {"target": "admrul", "ID": s}, "url": f"{WEB}/LSW/admRulInfoP.do?admRulSeq={s}"}
    s = g(row, "법령해석일련번호", "법령해석례일련번호")
    target = "mfdsCgmExpc" if kind == "mfds_expc" else "expc"
    return {"key": f"{kind}:{s}", "serial": s, "version": s, "title": g(row, "안건명"),
            "sub": KINDS[kind], "org": g(row, "해석기관명", "회신기관명"), "effective": "",
            "promulgated": g(row, "해석일자", "회신일자"), "number": g(row, "안건번호"),
            "params": {"target": target, "ID": s},
            "url": f"{WEB}/LSW/expcInfoP.do?expcSeq={s}" if kind == "expc" else ""}


def list_rows(j) -> tuple[int, list[dict]]:
    """목록 응답 → (전체 건수, 줄들). totalCnt가 든 상자 안에서 dict 목록을 찾는다."""
    box = owner(j, "totalCnt")
    if box is None:
        return 0, []
    try:
        total = int(str(box.get("totalCnt") or 0).replace(",", ""))
    except ValueError:
        total = 0
    for v in box.values():
        items = listify(v)
        if items and all(isinstance(x, dict) for x in items):
            return total, items
    return total, []
