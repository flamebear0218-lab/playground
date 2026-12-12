"""식약처 안내서·질의응답 수집 (2단계).

식약처 누리집(mfds.go.kr)·식품안전나라는 해외 접속을 막아서 서울 서버에서만 열린다 (개발할 때 서버 '정찰'로 구조를 확인했다).
- 누리집은 robots.txt 를 지키고 1초씩 쉬어 가며 연다 (hff.lawapi.Api.web).
"""
from __future__ import annotations

import html
import json
import re

# ---------- 수집 (2단계) ----------
# 식약처 공무원지침서(m_1059)·민원인안내서(m_1060, 자주하는 질문집 포함): 목록 화면에 제목·등록번호·첨부·날짜가 다 있다.
# 식품안전나라 법령 유권해석 모음(menu_no 4108): 목록 boardList.do(JSON)에 질의·답변·근거가 다 들어 있다.
_TAG = re.compile(r"<[^>]+>")
MFDS = "https://www.mfds.go.kr"
FSK = "https://www.foodsafetykorea.go.kr"
BOARDS = {"m_1059": "공무원지침서", "m_1060": "민원인안내서"}
FSK_BOARDS = {"4108": ("MENU_NEW04", "법령 유권해석 모음")}
MAX_LIST_PAGES = 400
FOOD = ("식품", "건강기능", "축산", "영양", "첨가물", "기구", "용기", "포장", "HACCP", "해썹", "위생", "원료", "표시", "광고",
        "수입", "소비기한", "유통기한", "알레르기", "농약", "잔류", "주류", "음료", "급식", "GMO", "유전자변형", "이물",
        "회수", "영업", "품목제조", "자가품질", "미생물", "식중독", "먹는", "곰팡이", "중금속", "자주하는 질문")
NOT_FOOD = ("의약품", "의약외품", "화장품", "의료기기", "마약", "한약", "임상", "인체조직", "백신", "혈액", "세포치료",
            "체외진단", "위생용품")
STRONG = ("식품", "건강기능", "축산물", "HACCP", "해썹", "품목제조")


def is_food(text: str) -> bool:
    t = text.replace("식품의약품안전처", "").replace("식품의약품안전평가원", "").replace("식약처", "")
    if any(w in t for w in STRONG):
        return True
    return any(w in t for w in FOOD) and not any(w in t for w in NOT_FOOD)


def _text(s: str) -> str:
    return " ".join(html.unescape(_TAG.sub(" ", s)).split())


def mfds_items(page: str) -> list[dict]:
    """식약처 안내서 목록 화면 → 글 목록 (번호·제목·등록번호·첨부·날짜)."""
    out = []
    for chunk in re.split(r'<div class="num">', page)[1:]:
        m = re.search(r'href="\./view\.do\?seq=(\d+)[^"]*"[^>]*>(.*?)</a>', chunk, re.S)
        if not m:
            continue
        no = re.search(r"등록번호\s*\|\s*([^<]*)<", chunk)
        date = re.search(r'class="right_column">\s*([\d.-]+)\s*<', chunk)
        files = []
        for name, link in re.findall(
                r'bbs_file_list_header">\s*<span>(.*?)</span>.*?href="(\./down\.do\?[^"]+)"', chunk, re.S):
            files.append((_text(name), html.unescape(link)))
        out.append({"seq": m.group(1), "title": _text(m.group(2)), "number": _text(no.group(1)) if no else "",
                    "date": date.group(1) if date else "", "files": files})
    return out


def hidden_inputs(page: str, form: str = "baseForm") -> dict:
    m = re.search(rf'<form[^>]*name="{form}".*?</form>', page, re.S | re.I)
    box = m.group(0) if m else page
    out = {}
    for tag in re.findall(r"<input\b[^>]*>", box, re.I):
        name = re.search(r'name="([^"]+)"', tag)
        if name and re.search(r'type="hidden"', tag, re.I):
            val = re.search(r'value="([^"]*)"', tag)
            out[name.group(1)] = html.unescape(val.group(1)) if val else ""
    return out


FSK_FIELDS = (("질의", "faq_inquiry_content"), ("답변", "faq_answer_content"), ("요지", "country_titl"),
              ("근거규정", "manufacture_titl"), ("내용", "cn"))


def fsk_text(row: dict) -> str:
    """식품안전나라 유권해석 목록 한 줄 → '질의: … / 답변: … / 요지: … / 근거규정: …'."""
    out = []
    for label, key in FSK_FIELDS:
        v = row.get(key)
        if v:
            t = "\n".join(x for x in (" ".join(line.split()) for line in
                                       html.unescape(_TAG.sub("\n", re.sub(r"<br\s*/?>", "\n", str(v)))).splitlines()) if x)
            if t:
                out.append(f"{label}: {t}")
    return "\n".join(out)


def collect(col, kinds: dict) -> None:
    """law.Collector(col)를 빌려 쓴다: 저장(save_doc)·파일 단계·오류 기록을 같이 쓰려고."""
    from hff import law
    api, con = col.api, col.con
    # 식약처 안내서·지침서
    for board, name in BOARDS.items():
        rows, seen = {}, set()
        for page in range(1, MAX_LIST_PAGES + 1):
            col.progress(f"식약처 {name} 목록", page, 0)
            items = mfds_items(api.web(f"{MFDS}/brd/{board}/list.do?page={page}"))
            new = [x for x in items if x["seq"] not in seen]
            if not new:
                break
            for x in new:
                seen.add(x["seq"])
                if is_food(x["title"] + " " + " ".join(f for f, _ in x["files"])):
                    rows[x["seq"]] = x
        col.stats[f"{name} 전체"] = len(seen)
        col.stats[f"{name} 식품"] = len(rows)
        con.execute("UPDATE docs SET current=0 WHERE kind='guide' AND key LIKE ?", (f"guide:{board}:%",))
        for x in rows.values():
            units = [("첨부", f, "", f"{MFDS}/brd/{board}/{link[2:]}") for f, link in x["files"]]
            d = {"key": f"guide:{board}:{x['seq']}", "serial": x["seq"], "title": x["title"], "sub": name,
                 "org": "식품의약품안전처", "number": x["number"], "effective": "", "promulgated": x["date"].replace("-", ""),
                 "url": f"{MFDS}/brd/{board}/view.do?seq={x['seq']}",
                 "version": x["date"] + "|" + "|".join(f for f, _ in x["files"])}
            old = con.execute("SELECT version FROM docs WHERE key=?", (d["key"],)).fetchone()
            if old and old[0] == d["version"]:
                con.execute("UPDATE docs SET current=1 WHERE key=?", (d["key"],))
                col.stats["guide:그대로"] += 1
                continue
            raw = json.dumps({"item": x, "units": units}, ensure_ascii=False).encode()
            law.save_doc(con, "guide", d, raw, ({}, units))
            col.stats["guide:받음"] += 1
        con.commit()
    # 식품안전나라 유권해석 모음
    for menu_no, (grp, name) in FSK_BOARDS.items():
        page = api.web(f"{FSK}/portal/board/board.do?menu_grp={grp}&menu_no={menu_no}")
        form = hidden_inputs(page)
        form.update(menu_no=menu_no, menu_grp=grp)
        rows, total = {}, None
        for idx in range(1, MAX_LIST_PAGES + 1):
            col.progress(f"식품안전나라 {name} 목록", idx, 0)
            j = json.loads(api.web(f"{FSK}/portal/board/boardList.do", data={**form, "start_idx": str(idx),
                                                                             "show_cnt": "48"}))
            total = j.get("total_cnt", total)
            lst = j.get("list") or []
            new = [r for r in lst if str(r.get("ntctxt_no")) not in rows]
            if not new:
                break
            for r in new:
                rows[str(r.get("ntctxt_no"))] = r
        col.stats[f"{name} 전체"] = len(rows)
        col.stats[f"{name} 전체(누리집 표시)"] = total
        con.execute("UPDATE docs SET current=0 WHERE kind='fsk_qa'")
        bbs = form.get("bbs_no", "")
        for i, (no, r) in enumerate(rows.items()):
            col.progress(f"식품안전나라 {name}", i, len(rows))
            key = f"fsk_qa:{no}"
            # 상세 화면은 글을 나중에 불러와서(빈 틀) 쓸 수 없다 → 목록 응답에 든 질의·답변·근거를 쓴다 (2026-12)
            version = "v2|" + str(r.get("last_updt_dtm") or r.get("cret_dtm") or "")
            old = con.execute("SELECT version FROM docs WHERE key=?", (key,)).fetchone()
            if old and old[0] == version:
                con.execute("UPDATE docs SET current=1 WHERE key=?", (key,))
                col.stats["fsk_qa:그대로"] += 1
                continue
            text = fsk_text(r)
            if not text:
                col.stats["fsk_qa:본문없음"] += 1
            title = _text(str(r.get("titl") or ""))
            units = [("해석", title, text, "")]
            url = f"{FSK}/portal/board/boardDetail.do?menu_grp={grp}&menu_no={menu_no}&bbs_no={bbs}&ntctxt_no={no}"
            d = {"key": key, "serial": no, "title": title, "sub": _text(str(r.get("ctgrynm") or "")),
                 "org": _text(str(r.get("cretr_nm") or "식품안전나라")), "number": "", "effective": "",
                 "promulgated": re.sub(r"\D", "", str(r.get("cret_dtm") or ""))[:8],
                 "url": url, "version": version}
            law.save_doc(con, "fsk_qa", d, json.dumps({"row": r, "units": units}, ensure_ascii=False).encode(),
                         ({}, units))
            con.commit()
            col.stats["fsk_qa:받음"] += 1
    con.commit()
