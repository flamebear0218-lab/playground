"""식품안전나라 Open API에서 건강기능식품 데이터를 전부 받아 검색용 파일(SQLite)로 만든다.

- 인증키: 환경변수 FOODSAFETY_API_KEY
- 결과: data/hff.sqlite.xz (압축본, 저장소에 올림)
- 받은 건수가 전체 건수의 95% 미만이면 실패로 보고 기존 파일을 덮어쓰지 않는다.

사용법:
    python scripts/build_db.py                 # API에서 전체 받기
    python scripts/build_db.py --from-samples  # data/samples/*.json으로 시험용 파일 만들기
"""
from __future__ import annotations

import argparse
import json
import lzma
import os
import pathlib
import sqlite3
import sys
import tempfile
import time
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from hff.schema import SERVICES, create_tables, insert_rows  # noqa: E402

BASE = "http://openapi.foodsafetykorea.go.kr/api"
PAGE = 1000  # 식품안전나라 한 번 호출 최대 건수
OUT_XZ = ROOT / "data" / "hff.sqlite.xz"


def _get(key: str, service: str, start: int, end: int) -> dict:
    """한 쪽 받기. '현재 접속 중인 인증키'(INFO-500)나 연결 오류면 점점 오래 기다리며 다시 시도한다."""
    url = f"{BASE}/{key}/{service}/json/{start}/{end}"
    last_err = None
    for pause in [0, 10, 30, 60, 120, 240]:
        time.sleep(pause)
        try:
            with urllib.request.urlopen(url, timeout=120) as resp:
                body = json.loads(resp.read().decode("utf-8"))
        except Exception as e:  # noqa: BLE001
            last_err = str(e).replace(key, "***")
            continue
        block = body[service]
        code = block.get("RESULT", {}).get("CODE")
        if code in ("INFO-000", "INFO-200"):  # 200 = 데이터 없음
            return block
        last_err = f"응답 코드 {code}: {block.get('RESULT')}"
        if code != "INFO-500":
            break
    raise RuntimeError(f"{service} {start}-{end} 받기 실패: {last_err}")


def fetch_all(key: str, service: str) -> list[dict]:
    first = _get(key, service, 1, PAGE)
    total = int(first.get("total_count", 0))
    rows = list(first.get("row", []))
    calls = 1
    for start in range(PAGE + 1, total + 1, PAGE):
        rows += _get(key, service, start, start + PAGE - 1).get("row", [])
        calls += 1
    print(f"{service}: 전체 {total}건 중 {len(rows)}건 받음 (호출 {calls}회)")
    if total and len(rows) < total * 0.95:
        raise RuntimeError(f"{service}: 받은 건수가 너무 적음 ({len(rows)}/{total})")
    return rows


def load_samples(folder: pathlib.Path | None = None) -> dict[str, list[dict]]:
    folder = folder or ROOT / "data" / "samples"
    out = {}
    for service in SERVICES:
        data = json.loads((folder / f"{service}.json").read_text("utf-8"))
        out[service] = data[service]["row"]
    return out


def build(rows_by_service: dict[str, list[dict]], db_path: pathlib.Path) -> None:
    con = sqlite3.connect(db_path)
    create_tables(con)
    for service, rows in rows_by_service.items():
        insert_rows(con, service, rows)
    import datetime as _dt
    con.execute("CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT)")
    kst = _dt.datetime.now(_dt.timezone(_dt.timedelta(hours=9)))
    con.execute("INSERT OR REPLACE INTO meta VALUES ('built_at', ?)", (kst.strftime("%Y-%m-%d %H:%M"),))
    con.commit()
    con.execute("VACUUM")
    con.close()


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--from-samples", action="store_true")
    p.add_argument("--out", type=pathlib.Path, default=OUT_XZ)
    args = p.parse_args()

    if args.from_samples:
        rows = load_samples()
    else:
        key = os.environ.get("FOODSAFETY_API_KEY")
        if not key:
            sys.exit("FOODSAFETY_API_KEY 환경변수가 없습니다.")
        rows = {s: fetch_all(key, s) for s in SERVICES}

    with tempfile.TemporaryDirectory() as tmp:
        db = pathlib.Path(tmp) / "hff.sqlite"
        build(rows, db)
        raw = db.read_bytes()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(lzma.compress(raw, preset=9))
    print(f"저장: {args.out} (원본 {len(raw)/1e6:.1f}MB → 압축 {args.out.stat().st_size/1e6:.1f}MB)")


if __name__ == "__main__":
    main()
