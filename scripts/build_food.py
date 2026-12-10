"""일반식품 검색 파일 만들기 / 매일 고치기 (GitHub Actions에서 돈다).

  python scripts/build_food.py full     # food-raw에 올린 전체 CSV로 새로 만들고, 최근 변경분까지 반영
  python scripts/build_food.py update   # 어제 만든 파일을 받아 바뀐 것만 반영 (매일)

식품안전나라는 '바뀐 것만 받기'(CHNG_DT)를 최근 7일까지만 허락한다.
그래서 7일 넘게 갱신이 멈추면 고칠 수 없다 → 실패로 끝내고, CSV를 다시 받으라고 알린다.
"""
from __future__ import annotations

import datetime as dt
import hashlib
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

from hff import food  # noqa: E402

BASE = "http://openapi.foodsafetykorea.go.kr/api"
PAGE = 1000
WINDOW = 6  # 안전하게 7일보다 하루 짧게


def api_changed(key: str, service: str, since: str) -> list[dict]:
    """since(YYYYMMDD) 이후 바뀐 줄 전부."""
    rows, start, total, calls = [], 1, None, 0
    while total is None or start <= total:
        url = f"{BASE}/{key}/{service}/json/{start}/{start + PAGE - 1}/CHNG_DT={since}"
        block = get_block(url, key, service)
        code = block.get("RESULT", {}).get("CODE")
        if code == "INFO-200":  # 데이터 없음
            break
        total = int(block.get("total_count") or 0)
        rows += block.get("row", [])
        calls += 1
        start += PAGE
    print(f"{service}: {since} 이후 바뀐 {len(rows)}건 (호출 {calls}회)")
    return rows


RETRY_WAIT = [10, 30, 60, 120, 240]  # 초. '현재 접속 중인 인증키'(INFO-500)는 다른 작업이 끝날 때까지 기다린다


def get_block(url: str, key: str, service: str, wait=RETRY_WAIT) -> dict:
    """한 쪽 받기. 연결 오류나 '현재 접속 중' 응답이면 점점 오래 기다리며 다시 시도한다."""
    err = ""
    for pause in [0, *wait]:
        time.sleep(pause)
        try:
            with urllib.request.urlopen(url, timeout=120) as resp:
                block = json.loads(resp.read().decode("utf-8"))[service]
        except Exception as e:  # noqa: BLE001
            err = str(e).replace(key, "***")
            continue
        code = block.get("RESULT", {}).get("CODE")
        if code in ("INFO-000", "INFO-200"):
            return block
        err = f"응답 {code}: {block.get('RESULT', {}).get('MSG')}"
        if code != "INFO-500":  # 기다려도 안 풀리는 오류는 바로 멈춘다
            break
    raise RuntimeError(f"{service} 받기 실패: {err}")


def download(url: str, path: pathlib.Path) -> None:
    with urllib.request.urlopen(url, timeout=300) as resp, open(path, "wb") as out:
        while chunk := resp.read(1 << 20):
            out.write(chunk)


def apply_changes(con: sqlite3.Connection, key: str, since: str) -> None:
    n1 = food.upsert_products(con, api_changed(key, "I1250", since))
    n2 = food.upsert_raws(con, api_changed(key, "C002", since))
    print(f"반영: 제품 {n1}건, 원재료 {n2}건")


def main() -> None:
    mode = (sys.argv[1] if len(sys.argv) > 1 else "update").strip()
    key = os.environ.get("FOODSAFETY_API_KEY")
    if not key:
        sys.exit("FOODSAFETY_API_KEY 환경변수가 없습니다.")
    today = food.today_kst()
    oldest = today - dt.timedelta(days=WINDOW)
    work = pathlib.Path(tempfile.mkdtemp())
    db = work / "food.sqlite"

    if mode == "full":
        for name in ("I1250.csv.gz", "C002.csv.gz"):
            download(food.release_url(food.RAW_TAG, name), work / name)
        con = sqlite3.connect(db)
        con.execute("PRAGMA journal_mode=OFF")
        con.execute("PRAGMA synchronous=OFF")
        a, b = food.build_from_csv(con, work / "I1250.csv.gz", work / "C002.csv.gz")
        print(f"CSV로 만듦: 제품 {a}건, 원재료 {b}건")
        since = oldest  # CSV가 언제 만들어졌는지 모르니, 받을 수 있는 가장 옛날부터 다시 반영
    else:
        dec = lzma.LZMADecompressor()
        with urllib.request.urlopen(food.release_url(food.DB_TAG, "food.sqlite.xz"), timeout=300) as resp, \
                open(db, "wb") as out:
            while chunk := resp.read(1 << 20):
                out.write(dec.decompress(chunk))
        con = sqlite3.connect(db)
        last = food.get_meta(con, "updated_through")
        if not last:
            sys.exit("검색 파일에 마지막 갱신일이 없습니다. 'full'로 다시 만들어 주세요.")
        last_d = dt.datetime.strptime(last, "%Y%m%d").date()
        since = max(last_d - dt.timedelta(days=1), oldest)  # 하루 겹쳐 받아 빠짐을 막는다
        if last_d < oldest:
            sys.exit(f"마지막 갱신({last})이 7일보다 오래되어 바뀐 것만 받을 수 없습니다. "
                     "식품안전나라에서 I1250·C002 CSV를 다시 받아 food-raw에 올리고 'full'로 실행해 주세요.")

    apply_changes(con, key, since.strftime("%Y%m%d"))
    food.set_meta(con, "updated_through", today.strftime("%Y%m%d"))
    con.commit()
    count = con.execute("SELECT COUNT(*) FROM foods").fetchone()[0]
    if count < 1_000_000:
        sys.exit(f"건수가 너무 적습니다 ({count}). 저장하지 않습니다.")
    con.execute("VACUUM")
    con.close()

    out = ROOT / "data" / "food.sqlite.xz"
    h = hashlib.sha1()
    with open(db, "rb") as src, lzma.open(out, "wb", preset=6) as dst:
        while chunk := src.read(1 << 22):
            h.update(chunk)
            dst.write(chunk)
    version = f"{today.strftime('%Y%m%d')}-{h.hexdigest()[:8]}"
    food.VERSION_FILE.write_text(version + "\n")
    print(f"완료: {count}건, 압축 {out.stat().st_size / 1e6:.0f}MB, 판 {version}")


if __name__ == "__main__":
    main()
