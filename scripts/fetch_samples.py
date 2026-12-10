"""식품안전나라 Open API에서 서비스별 샘플 몇 건을 받아 data/samples/에 저장한다.

인증키는 환경변수 FOODSAFETY_API_KEY에서 읽는다 (없으면 공개 샘플 키 'sample' 사용).
저장 파일에는 인증키가 들어가지 않는다.
"""
import json
import os
import pathlib
import urllib.request

SERVICES = ["I0030", "I-0040", "C003", "I-0050", "I0960", "I2710", "I1250", "C002"]
BASE = "http://openapi.foodsafetykorea.go.kr/api"
OUT = pathlib.Path(__file__).resolve().parent.parent / "data" / "samples"


def fetch(key: str, service: str, start: int = 1, end: int = 5) -> dict:
    url = f"{BASE}/{key}/{service}/json/{start}/{end}"
    with urllib.request.urlopen(url, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8"))


# 조건을 붙여 받아 보기: 날짜로 '바뀐 것만' 받을 수 있는지 시험 (식품안전나라 주소 끝에 '/항목=값')
PROBES = [
    ("I1250", "CHNG_DT=20261209"),
    ("I1250", "CHNG_DT=20261206"),
    ("I1250", "CHNG_DT=20261204"),
    ("C002", "CHNG_DT=20261209"),
    ("C002", "CHNG_DT=20261204"),
]


def fetch_probe(key: str, service: str, cond: str) -> dict:
    url = f"{BASE}/{key}/{service}/json/1/3/{cond}"
    with urllib.request.urlopen(url, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main() -> None:
    key = os.environ.get("FOODSAFETY_API_KEY") or "sample"
    OUT.mkdir(parents=True, exist_ok=True)
    for service in SERVICES:
        try:
            data = fetch(key, service)
        except Exception as e:  # 한 서비스가 실패해도 나머지는 계속
            data = {"error": f"{type(e).__name__}: {e}".replace(key, "***")}
        data["_used_key"] = "sample" if key == "sample" else "secret"
        block = data.get(service) if isinstance(data.get(service), dict) else {}
        if not block.get("row"):  # 받기 실패(오류 응답)면 예전 샘플을 덮어쓰지 않는다
            print(service, "-> 실패, 예전 샘플 유지:", str(block.get("RESULT") or data.get("error"))[:120])
            continue
        (OUT / f"{service}.json").write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(service, "->", list(data)[:3])
    probes = {}
    for service, cond in PROBES:
        try:
            probes[f"{service} {cond}"] = fetch_probe(key, service, cond)
        except Exception as e:
            probes[f"{service} {cond}"] = {"error": f"{type(e).__name__}: {e}".replace(key, "***")}
    (OUT / "_probes.json").write_text(json.dumps(probes, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
