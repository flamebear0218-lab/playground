"""스캔 PDF 글자 읽기 (OCR, 유료): 글자가 없는 PDF(종이를 찍은 것)를 Claude Haiku에게 보여 주고 글자를 받아 적는다.

순서
1) plan(무료): 글자가 없던 PDF(files 표 status='empty', kind='pdf')를 다시 받아 쪽수를 센다 → 예상 비용.
2) run(유료): 장부(hff.paid)에 먼저 적고(판마다 한 번), 5쪽씩 잘라 보낸다. 쓴 돈을 매번 더하고 예산을 넘으면 멈춘다.
   읽은 글은 files 표에 status='ok', kind='pdf-ocr'로 저장 → 검색 색인에 들어간다.
"""
from __future__ import annotations

import base64
import io
import time

PAGES_PER_CALL = 5
WON_PER_PAGE = 1.2  # 예상용 (쪽당 입력 약 2,500 + 출력 약 1,000 토큰, Haiku 5.5)

PROMPT = """첨부한 PDF 쪽들은 식품 관련 법령·고시·안내서를 종이에서 찍은 것이다.
보이는 글자를 그대로 한국어 글로 옮겨 적어라.
- 설명·요약·의견을 덧붙이지 않는다. 글자만.
- 표는 한 줄에 한 행, 칸 사이는 " | "로 나눈다.
- 읽을 수 없는 부분은 [판독 불가]로 적는다.
- 쪽이 바뀌면 빈 줄 하나."""


def targets(con) -> list[str]:
    return [r[0] for r in con.execute("SELECT link FROM files WHERE kind='pdf' AND status='empty'")]


def plan(con, api) -> dict:
    """무료: 글자 없는 PDF의 쪽수와 예상 비용."""
    import pypdf
    files, pages, errors = [], 0, 0
    for link in targets(con):
        try:
            n = len(pypdf.PdfReader(io.BytesIO(api.download(link))).pages)
        except Exception:  # noqa: BLE001
            errors += 1
            continue
        files.append({"link": link, "pages": n})
        pages += n
    return {"files": files, "pages": pages, "errors": errors, "estimate_won": round(pages * WON_PER_PAGE),
            "at": time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(time.time() + 9 * 3600))}


def _chunks(data: bytes, size: int = PAGES_PER_CALL):
    import pypdf
    reader = pypdf.PdfReader(io.BytesIO(data))
    for start in range(0, len(reader.pages), size):
        w = pypdf.PdfWriter()
        for p in reader.pages[start:start + size]:
            w.add_page(p)
        buf = io.BytesIO()
        w.write(buf)
        yield buf.getvalue()


def read_pdf(client, data: bytes, model: str, on_cost) -> str:
    """PDF를 5쪽씩 Claude에게 보여 주고 받아 적은 글을 이어 붙인다. on_cost(원): 요청마다 쓴 돈 (예산 넘으면 멈춤)."""
    from hff import ai
    out = []
    for part in _chunks(data):
        resp = client.messages.create(
            model=model, max_tokens=12000, output_config={"effort": "low"},
            messages=[{"role": "user", "content": [
                {"type": "document", "source": {"type": "base64", "media_type": "application/pdf",
                                                "data": base64.standard_b64encode(part).decode()}},
                {"type": "text", "text": PROMPT}]}])
        u = getattr(resp, "usage", None)
        on_cost(ai.cost_won(model, (getattr(u, "input_tokens", 0) or 0, getattr(u, "output_tokens", 0) or 0)))
        if getattr(resp, "stop_reason", "") == "refusal":
            continue
        out.append("".join(b.text for b in resp.content if getattr(b, "type", "") == "text"))
    return "\n\n".join(x.strip() for x in out if x.strip())


def run(con, api, client, run_ledger, model: str) -> dict:
    """유료: 계획한 파일들을 읽는다. run_ledger: hff.paid.PaidRun (spend로 예산 확인)."""
    from hff import docfile
    done, failed = 0, 0
    for link in targets(con):
        try:
            text = docfile.tidy(read_pdf(client, api.download(link), model, run_ledger.spend))
        except Exception as e:  # noqa: BLE001 (예산 초과는 위로)
            from hff.paid import OverBudget
            if isinstance(e, OverBudget):
                raise
            failed += 1
            continue
        if text:
            con.execute("UPDATE files SET kind='pdf-ocr', status='ok', text=?, note='스캔 PDF를 AI로 읽음', at=?"
                        " WHERE link=?", (text, time.time(), link))
            con.commit()
            done += 1
    return {"done": done, "failed": failed}


def summary(plan_: dict | None) -> dict | None:
    if not plan_:
        return None
    return {k: plan_[k] for k in ("pages", "estimate_won", "errors", "at")} | {"files": len(plan_["files"])}

