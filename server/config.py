"""서버 설정: 환경변수(서버에서는 .env 파일)에서 읽는다.

API 키·비밀번호는 코드나 저장소에 넣지 않는다. 서버의 .env 파일(git 제외)에만 둔다.
빠진 값이 있으면 그 기능만 꺼진다 (예: 구글 로그인 값이 없으면 로그인 없이 열림 — 내 컴퓨터 시험용).
"""
from __future__ import annotations

import os
import pathlib
from dataclasses import dataclass, field

ROOT = pathlib.Path(__file__).resolve().parent.parent


def load_dotenv(path: pathlib.Path) -> None:
    """KEY=값 꼴의 .env 파일을 읽어 환경변수로 (이미 있는 값은 그대로 둔다)."""
    if not path.exists():
        return
    for line in path.read_text("utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        v = v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
            v = v[1:-1]
        os.environ.setdefault(k.strip(), v)


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


def _list(name: str) -> list[str]:
    return [x.strip() for x in os.environ.get(name, "").split(",") if x.strip()]


@dataclass
class Settings:
    public_url: str = ""              # 예: https://fromson.co.kr (구글 로그인 돌아올 주소에 씀)
    session_secret: str = ""          # 로그인 쿠키 서명용 긴 무작위 글자
    google_client_id: str = ""
    google_client_secret: str = ""
    dev_user: str = ""                # 내 컴퓨터에서 시험할 때만: 가짜 로그인 이메일
    admins: list[str] = field(default_factory=list)   # 처음 관리자 (목록과 상관없이 늘 관리자)
    admin_password: str = ""          # 관리 메뉴 비밀번호
    contact: str = ""                 # 로그인 화면 문의처 (공개 저장소에 넣지 않으려고 설정으로)
    store_repo: str = "flamebear0218-lab/playground-config"
    store_token: str = ""             # 설정 저장소(비공개 GitHub 저장소) 열쇠
    anthropic_api_key: str = ""
    fake_ai: bool = False             # 시험용 가짜 AI (비용 0원)
    ai_daily_limit: int = 0           # 0 = 무제한 (사용자 결정). 다시 걸려면 .env에 숫자
    ai_detail_daily_limit: int = 0
    ai_detail_model: str = "claude-sonnet-5-5"
    law_oc: str = ""                  # 법제처 Open API 인증값 (있으면 법령 자료를 하루 한 번 모은다)

    @property
    def auth_on(self) -> bool:
        return bool(self.google_client_id and self.google_client_secret)

    @property
    def secure_cookie(self) -> bool:
        return self.public_url.startswith("https://")

    @classmethod
    def from_env(cls) -> "Settings":
        load_dotenv(ROOT / ".env")
        e = os.environ.get
        return cls(
            public_url=e("PUBLIC_URL", "").rstrip("/"),
            session_secret=e("SESSION_SECRET", ""),
            google_client_id=e("GOOGLE_CLIENT_ID", ""),
            google_client_secret=e("GOOGLE_CLIENT_SECRET", ""),
            dev_user=e("HFF_DEV_USER", ""),
            admins=_list("ADMINS") + _list("HFF_ADMINS"),
            admin_password=e("ADMIN_PASSWORD", e("HFF_ADMIN_PASSWORD", "")),
            contact=e("CONTACT", ""),
            store_repo=e("STORE_REPO", "flamebear0218-lab/playground-config"),
            store_token=e("STORE_TOKEN", ""),
            anthropic_api_key=e("ANTHROPIC_API_KEY", ""),
            fake_ai=bool(e("HFF_FAKE_AI", "")),
            ai_daily_limit=_int("AI_DAILY_LIMIT", 0),
            ai_detail_daily_limit=_int("AI_DETAIL_DAILY_LIMIT", 0),
            ai_detail_model=e("AI_DETAIL_MODEL", "claude-sonnet-5-5"),
            law_oc=e("LAW_OC", ""),
        )
