# FromSON (프롬손) — 일반식품·건강기능식품 검색

식품안전나라 공공데이터(건강기능식품 품목제조신고·기능성 원료·고시형 원료·공전 기준규격, 일반식품 109만 건)를
검색하고, 자연어로 질문하면 AI가 **검색된 자료 안에서만** 근거와 함께 답하는 웹 서비스.

## 구조

```
[브라우저] React 화면 (web/)            ← 클릭하면 바로 반응, 자동완성은 브라우저에서 바로 거름
    │  /api/...
[서버] FastAPI (server/)                ← 검색·상세·AI·로그인 API
    │
[검색 핵심] hff/                         ← 검색·동의어·원료 연결·AI 근거 모으기 (화면과 상관없이 재사용)
[데이터] SQLite 파일 (data/)             ← GitHub Actions가 식품안전나라에서 받아 매주 갱신 (비용 0원)
```

| 폴더 | 내용 |
|---|---|
| `hff/` | 검색(쉼표 AND·동의어·철자 별명·일부 일치 보충), 제품↔원료 연결, 자동완성 목록, AI 질의(Claude Haiku 기본) |
| `server/` | FastAPI: `api.py`(검색·상세·통합검색·AI·관리), `auth.py`(구글 로그인·허용 목록·관리 비밀번호), `data.py`(데이터 파일·캐시) |
| `web/` | React + TypeScript + Vite: 홈(통합검색·AI 답변), 검색 화면(조건 줄·결과·상세·비교), 사용자 관리 |
| `scripts/` | 데이터 만들기·갱신 (GitHub Actions에서 실행) |
| `tests/` | 정답지 시험 (pytest). 화면 쪽 시험은 `web/src/*.test.ts` (vitest) |
| `app.py` | 예전 Streamlit 화면. 새 서버로 옮기면 지운다 |

## 내 컴퓨터에서 실행

```bash
pip install -r requirements-server.txt pytest
cd web && npm install && npm run build && cd ..
HFF_DEV_USER=me@example.com HFF_ADMINS=me@example.com HFF_FAKE_AI=1 uvicorn server.main:create_app --factory --port 8000
```

- `HFF_DEV_USER`: 구글 로그인 없이 이 이메일로 로그인한 것처럼 (시험용)
- `HFF_FAKE_AI=1`: 가짜 AI (비용 0원)
- 화면을 고치면서 볼 때: 위 서버를 켜 둔 채 `cd web && npm run dev` → http://localhost:5173

## 시험

```bash
python -m pytest -q        # 서버·검색 정답지
cd web && npm test         # 화면 계산 정답지
```

## 설정

`.env.example`을 복사해 `.env`로 만들고 값을 채운다. `.env`는 git에 올라가지 않는다.

## 서버 배포 (AWS EC2 서울 · t4g.small · fromson.co.kr)

| 파일 | 역할 |
|---|---|
| `Dockerfile` | 설치 상자: React 화면을 만들고 파이썬 서버에 넣는다 (2단계 빌드) |
| `compose.yaml` | 상자 두 개를 함께 켠다: `app`(FromSON) + `caddy`(https 자동 발급·www 이동·보안 머리글) |
| `deploy/Caddyfile` | 도메인 → 앱 연결 설정 |
| `deploy/setup-server.sh` | 새 서버에서 한 번만: 스왑·Docker 설치·코드 받기·`.env` 묻기·켜기·자동 업데이트 등록 |
| `deploy/update.sh` | 5분마다 저절로: 저장소에 새 코드(또는 매주 데이터)가 있으면 받아서 다시 켠다 |
| `.github/workflows/test.yml` | 코드를 올릴 때마다 자동 시험 (pytest·vitest·화면 빌드·Docker 빌드) |

```bash
curl -fsSL https://raw.githubusercontent.com/flamebear0218-lab/playground/<브랜치>/deploy/setup-server.sh -o setup.sh
bash setup.sh <브랜치>
```

검색 파일은 Docker 보관함(`/data`, 환경변수 `FROMSON_DATA_DIR`)에 두어 업데이트해도 다시 받지 않는다.
