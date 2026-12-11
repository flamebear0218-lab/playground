"""로그인: 구글 계정으로 로그인 → 관리자가 허용한 이메일만 사용.

- 로그인 정보는 서명된 쿠키(세션)에 담긴다. 서명 열쇠(SESSION_SECRET)가 없으면 위조할 수 없다.
- 구글 로그인 설정이 없으면(내 컴퓨터 시험) HFF_DEV_USER 이메일로 로그인한 것처럼 본다.
- 관리 메뉴는 관리자라도 비밀번호(ADMIN_PASSWORD)를 한 번 더 확인한다.
"""
from __future__ import annotations

import hmac
import time
from dataclasses import dataclass

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel

from hff import access

router = APIRouter()


@dataclass
class User:
    email: str
    role: str          # admin / user / open(로그인 설정이 없어 누구나)
    name: str = ""


def _ctx(request: Request):
    return request.app.state.ctx


def session_email(request: Request) -> str:
    s = _ctx(request).settings
    if s.auth_on:
        return request.session.get("email", "")
    return s.dev_user


def current_user(request: Request) -> User:
    """API를 쓸 수 있는 사람인지 확인. 로그인 안 함 → 401, 허용 안 됨 → 403."""
    ctx = _ctx(request)
    s = ctx.settings
    if not s.auth_on and not s.dev_user:
        return User("", "open")
    email = session_email(request)
    if not email:
        raise HTTPException(401, "로그인이 필요해요.")
    role = access.role_of(ctx.users(), email, s.admins)
    if role is None:
        raise HTTPException(403, "사용 권한이 없어요.")
    if not request.session.get("login_recorded"):
        request.session["login_recorded"] = True
        try:
            access.record_login(ctx.store, email)
            ctx.users_cache.clear()
        except Exception:  # noqa: BLE001 (기록 실패해도 사이트는 쓸 수 있게)
            pass
    return User(email, role, request.session.get("name", ""))


def admin_user(request: Request, user: User = Depends(current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(403, "관리자만 쓸 수 있어요.")
    if not request.session.get("admin_ok"):
        raise HTTPException(423, "관리 비밀번호를 먼저 넣어 주세요.")
    return user


# ---------- 구글 로그인 ----------

def oauth_client(ctx):
    if ctx.oauth is None:
        from authlib.integrations.starlette_client import OAuth
        oauth = OAuth()
        oauth.register("google", client_id=ctx.settings.google_client_id,
                       client_secret=ctx.settings.google_client_secret,
                       server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
                       client_kwargs={"scope": "openid email profile", "prompt": "select_account"})
        ctx.oauth = oauth
    return ctx.oauth.google


@router.get("/api/auth/login")
async def login(request: Request):
    ctx = _ctx(request)
    if not ctx.settings.auth_on:
        return RedirectResponse("/")
    base = ctx.settings.public_url or str(request.base_url).rstrip("/")
    return await oauth_client(ctx).authorize_redirect(request, f"{base}/api/auth/callback")


@router.get("/api/auth/callback")
async def callback(request: Request):
    ctx = _ctx(request)
    try:
        token = await oauth_client(ctx).authorize_access_token(request)
    except Exception:  # noqa: BLE001 (취소·만료 등)
        return RedirectResponse("/?login_error=1")
    info = token.get("userinfo") or {}
    if not info.get("email") or not info.get("email_verified", False):
        return RedirectResponse("/?login_error=1")
    request.session.clear()
    request.session.update(email=access.norm(info["email"]), name=info.get("name", ""))
    return RedirectResponse("/")


@router.post("/api/auth/logout")
def logout(request: Request):
    request.session.clear()
    return {"ok": True}


@router.get("/api/me")
def me(request: Request):
    """지금 누가 로그인했는지 (로그인 안 했어도 오류 없이 알려 준다)."""
    ctx = _ctx(request)
    s = ctx.settings
    out = {"auth_on": s.auth_on, "contact": s.contact, "logged_in": False, "email": "", "role": None,
           "name": request.session.get("name", "")}
    if not s.auth_on and not s.dev_user:
        out.update(logged_in=True, role="open")
        return out
    email = session_email(request)
    if email:
        out.update(logged_in=True, email=email, role=access.role_of(ctx.users(), email, s.admins))
    return out


@router.post("/api/access-request")
def request_access(request: Request):
    ctx = _ctx(request)
    email = session_email(request)
    if not email:
        raise HTTPException(401, "로그인이 필요해요.")
    try:
        access.request_access(ctx.store, email, request.session.get("name", ""))
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"요청을 저장하지 못했어요: {e}") from e
    ctx.users_cache.clear()
    return {"ok": True}


# ---------- 관리 비밀번호 ----------

class Password(BaseModel):
    password: str


@router.get("/api/admin/state")
def admin_state(request: Request, user: User = Depends(current_user)):
    return {"is_admin": user.role == "admin", "unlocked": bool(request.session.get("admin_ok")),
            "has_password": bool(_ctx(request).settings.admin_password)}


@router.post("/api/admin/unlock")
def admin_unlock(body: Password, request: Request, user: User = Depends(current_user)):
    if user.role != "admin":
        raise HTTPException(403, "관리자만 쓸 수 있어요.")
    pw = _ctx(request).settings.admin_password
    if not pw:
        raise HTTPException(400, "관리 비밀번호가 아직 정해지지 않았어요. 서버 설정(.env)에 ADMIN_PASSWORD를 넣어 주세요.")
    if not hmac.compare_digest(body.password.encode(), pw.encode()):
        time.sleep(0.8)  # 마구 넣어 보기 어렵게
        raise HTTPException(400, "비밀번호가 맞지 않아요.")
    request.session["admin_ok"] = True
    return {"ok": True}
