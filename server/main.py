"""FromSON 서버 (FastAPI): API + 만들어 둔 React 화면(web/dist)을 함께 내보낸다.

실행 (내 컴퓨터):  uvicorn server.main:create_app --factory --reload
화면 개발 중에는 web 폴더에서 npm run dev (화면이 /api 요청을 이 서버로 넘긴다).
"""
from __future__ import annotations

import pathlib
import secrets
import threading
import time

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from starlette.middleware.sessions import SessionMiddleware

from hff import ai, law, theme, vocab
from hff.search import WORK
from hff.store import GitHubStore, LocalStore
from server import api, auth
from server.config import ROOT, Settings
from server.data import LRU, AiCache, FoodData, HffData, Vocab

DIST = ROOT / "web" / "dist"


class TTLCache:
    """한 값만 잠깐(초) 저장해 두는 보관함."""

    def __init__(self, ttl: float, load):
        self.ttl, self.load, self.at, self.value, self.lock = ttl, load, 0.0, None, threading.Lock()

    def get(self):
        with self.lock:
            if self.value is None or time.time() - self.at > self.ttl:
                try:
                    self.value, self.at = self.load(), time.time()
                except Exception:  # noqa: BLE001 (불러오기 실패: 예전 값이 있으면 그걸 쓴다)
                    if self.value is None:
                        raise
            return self.value

    def clear(self) -> None:
        with self.lock:
            self.at = 0.0


class Ctx:
    """서버가 켜져 있는 동안 계속 쓰는 것들 (데이터·설정 저장소·AI·보관함)."""

    def __init__(self, settings: Settings, hff_data: HffData | None = None, food_data: FoodData | None = None,
                 store=None, ai_client=None, ai_cache: AiCache | None = None, law_runner: law.Runner | None = None):
        self.settings = settings
        self.vocab = Vocab()
        self.hff = hff_data or HffData(vocab_store=self.vocab)
        self.vocab = self.hff.vocab
        self.food = food_data or FoodData(vocab_store=self.vocab)
        if store is None:
            store = (GitHubStore(settings.store_repo, settings.store_token) if settings.store_token
                     else LocalStore(WORK / "local_store"))
        self.store = store
        self.oauth = None
        self._ai_client = ai_client
        self.limiter = ai.DailyLimit(settings.ai_daily_limit)
        self.detail_limiter = ai.DailyLimit(settings.ai_detail_daily_limit)
        self.ai_cache = ai_cache or AiCache(WORK / "ai_cache.sqlite")  # AI 답 7일 보관 (파일)
        self.search_cache = LRU(200)
        self.law = law_runner or law.Runner(WORK / "law.sqlite", settings.law_oc)  # 법령 자료 (LAW_OC 있을 때만 모음)
        self._totals: dict = {}
        self._home_vocab: tuple | None = None
        from hff import access
        self.users_cache = TTLCache(30, lambda: access.load(self.store))
        self.theme_cache = TTLCache(60, lambda: theme.merged(self.store.read(theme.PATH)[0]))

    def users(self) -> dict:
        try:
            return self.users_cache.get()
        except Exception:  # noqa: BLE001 (저장소에 못 닿으면 빈 목록: 처음 관리자만 들어올 수 있다)
            return {"users": [], "requests": []}

    def theme(self) -> dict:
        try:
            return self.theme_cache.get()
        except Exception:  # noqa: BLE001
            return theme.merged(None)

    def con_for(self, table: str):
        return self.food.con() if table == "foods" else self.hff.con()

    def total(self, con, table: str) -> int:
        ver = self.food.version if table == "foods" else self.hff.version
        key = (ver, table)
        if key not in self._totals:
            self._totals[key] = count(con, table)
        return self._totals[key]

    def food_status(self) -> dict:
        return {"status": self.food.status(), "progress": round(self.food.progress, 3), "error": self.food.error}

    def vocab_versions(self) -> dict:
        v = self.vocab.versions()
        if "p_raw" in v:
            v["home"] = self.home_vocab()[0]
        return v

    def home_vocab(self) -> tuple[str, bytes] | None:
        """통합검색: 건강기능식품 원재료 + 고시형 원료 + (준비됐으면) 일반식품 원재료 자주 쓰는 것."""
        if "p_raw" not in self.vocab.lists:
            return None
        key = f"{self.hff.version[:8]}{len(self.food.raw_top)}"
        if self._home_vocab is None or self._home_vocab[0] != key:
            v = Vocab()
            v.put("home", key, vocab.merge(self.hff.raw_words, self.hff.names, self.food.raw_top))
            self._home_vocab = v.lists["home"]
        return self._home_vocab

    def ai_client(self):
        if self._ai_client is None:
            if self.settings.fake_ai:
                self._ai_client = ai.DevFakeClient()
            elif self.settings.anthropic_api_key:
                import anthropic
                self._ai_client = anthropic.Anthropic(api_key=self.settings.anthropic_api_key, timeout=60.0)
        return self._ai_client

    def detail_model(self) -> str:
        m = self.settings.ai_detail_model
        return m if m in ai.PRICES else ai.DETAIL_MODEL


def count(con, table: str) -> int:
    return con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def create_app(settings: Settings | None = None, ctx: Ctx | None = None) -> FastAPI:
    settings = settings or (ctx.settings if ctx else Settings.from_env())
    app = FastAPI(title="FromSON", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.ctx = ctx or Ctx(settings)
    app.state.ctx.law.ai_client = app.state.ctx.ai_client  # 법령 AI 답 점검용 (판이 바뀔 때 한 번)
    if ctx is None:
        app.state.ctx.law.start()  # 뒤에서 하루 한 번 법령 자료 모으기 (시험에서는 켜지 않음)
    secret = settings.session_secret or secrets.token_urlsafe(32)  # 없으면 켤 때마다 새로 (재시작하면 다시 로그인)
    app.add_middleware(SessionMiddleware, secret_key=secret, session_cookie="fromson",
                       max_age=14 * 24 * 3600, same_site="lax", https_only=settings.secure_cookie)
    app.include_router(auth.router)
    app.include_router(api.router)

    @app.get("/api/{rest:path}", include_in_schema=False)
    def api_404(rest: str):
        raise HTTPException(404, "없는 주소예요.")

    # React 화면: 만들어 둔 파일이 있으면 내보내고, 그 밖의 주소(/products 등)는 모두 index.html (화면이 알아서 그린다)
    @app.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    def spa(path: str, request: Request):
        index = DIST / "index.html"
        if not index.exists():
            raise HTTPException(404, "화면 파일이 없어요. web 폴더에서 npm run build 를 먼저 해 주세요.")
        f = (DIST / path).resolve()
        if path and f.is_file() and DIST.resolve() in f.parents:
            cache = "public, max-age=31536000, immutable" if path.startswith("assets/") else "public, max-age=3600"
            return FileResponse(f, headers={"Cache-Control": cache})
        return FileResponse(index, headers={"Cache-Control": "no-cache"})

    return app

