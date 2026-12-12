# FromSon 설치 상자 (Docker 이미지)
# 1단계: React 화면을 만든다 (node). 2단계: 파이썬 서버에 만든 화면을 넣는다. 최종 상자에는 node가 없어 가볍다.

FROM node:22-slim AS web
WORKDIR /src/web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
COPY assets/ /src/assets/
RUN npm run build

FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 FROMSON_DATA_DIR=/data
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY hff/ hff/
COPY server/ server/
COPY --from=web /src/web/dist web/dist
# 데이터는 매주 바뀌므로 맨 뒤에 (앞의 층은 다시 만들지 않고 재사용)
COPY data/synonyms.json data/hff.sqlite.xz data/food.version data/law_eval.json data/law_synonyms.json data/
# 관리자 권한 없이 실행 (안전). /data 는 업데이트해도 남는 보관함
RUN useradd --system --uid 1000 app && mkdir -p /data && chown app /data
USER app
EXPOSE 8000
HEALTHCHECK --interval=60s --timeout=5s --start-period=60s CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8000/api/theme',timeout=4)"
CMD ["uvicorn", "server.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
