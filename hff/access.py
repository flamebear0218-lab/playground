"""누가 이 사이트를 쓸 수 있나: 관리자가 허용한 이메일만.

users.json 모양:
{"users": [{"email": "a@b.com", "memo": "품질팀", "role": "admin" | "user", "active": true,
            "added_by": "...", "added_at": "2026-12-11 09:00", "last_login": "...", "logins": 3}],
 "requests": [{"email": "c@d.com", "name": "...", "at": "..."}]}
"""
from __future__ import annotations

import datetime as dt

from hff.store import Store

PATH = "users.json"
EMPTY = {"users": [], "requests": []}
KST = dt.timezone(dt.timedelta(hours=9))


def now() -> str:
    return dt.datetime.now(KST).strftime("%Y-%m-%d %H:%M")


def norm(email: str) -> str:
    return (email or "").strip().lower()


def load(store: Store) -> dict:
    data, _ = store.read(PATH)
    return data or {"users": [], "requests": []}


def role_of(data: dict, email: str, boot_admins: list[str]) -> str | None:
    """'admin' / 'user' / None(권한 없음). 처음 관리자(boot_admins)는 목록과 상관없이 늘 관리자."""
    e = norm(email)
    if not e:
        return None
    if e in {norm(a) for a in boot_admins}:
        return "admin"
    for u in data.get("users", []):
        if norm(u["email"]) == e and u.get("active", True):
            return u.get("role", "user")
    return None


def _find(data: dict, email: str) -> dict | None:
    return next((u for u in data["users"] if norm(u["email"]) == norm(email)), None)


def add_user(store: Store, email: str, role: str, memo: str, by: str) -> dict:
    e = norm(email)
    if "@" not in e or "." not in e.split("@")[-1]:
        raise ValueError("이메일 모양이 아니에요.")

    def change(d):
        u = _find(d, e)
        if u:
            u.update(role=role, active=True, memo=memo or u.get("memo", ""))
        else:
            d["users"].append({"email": e, "memo": memo, "role": role, "active": True,
                               "added_by": by, "added_at": now(), "last_login": "", "logins": 0})
        d["requests"] = [r for r in d.get("requests", []) if norm(r["email"]) != e]
        return d
    return store.update(PATH, change, f"사용자 추가: {e} ({role}) by {by}", EMPTY)


def save_users(store: Store, edited: list[dict], me: str, boot_admins: list[str]) -> dict:
    """표에서 고친 내용(권한·사용 여부·메모·삭제)을 저장. 나 자신을 지우거나 관리자에서 빼는 건 막는다."""
    boot = {norm(a) for a in boot_admins}

    def change(d):
        keep = []
        for row in edited:
            e = norm(row["email"])
            if row.get("delete"):
                if e == norm(me):
                    raise ValueError("자기 자신은 지울 수 없어요.")
                continue
            u = _find(d, e)
            if not u:
                continue
            if e == norm(me) and (row.get("role") != "admin" or not row.get("active", True)) and e not in boot:
                raise ValueError("자기 자신의 관리자 권한을 빼거나 사용 중지할 수 없어요.")
            u.update(role=row.get("role", u["role"]), active=bool(row.get("active", True)),
                     memo=row.get("memo", u.get("memo", "")))
            keep.append(u)
        d["users"] = keep
        if not boot and not any(u["role"] == "admin" and u.get("active", True) for u in keep):
            raise ValueError("관리자가 한 명은 있어야 해요.")
        return d
    return store.update(PATH, change, f"사용자 목록 수정 by {me}", EMPTY)


def request_access(store: Store, email: str, name: str) -> None:
    e = norm(email)

    def change(d):
        d.setdefault("requests", [])
        if not any(norm(r["email"]) == e for r in d["requests"]):
            d["requests"].append({"email": e, "name": name or "", "at": now()})
        return d
    store.update(PATH, change, f"사용 요청: {e}", EMPTY)


def reject_request(store: Store, email: str, by: str) -> None:
    def change(d):
        d["requests"] = [r for r in d.get("requests", []) if norm(r["email"]) != norm(email)]
        return d
    store.update(PATH, change, f"사용 요청 거절: {norm(email)} by {by}", EMPTY)


def record_login(store: Store, email: str) -> None:
    def change(d):
        u = _find(d, email)
        if u:
            u["last_login"] = now()
            u["logins"] = int(u.get("logins", 0)) + 1
        return d
    store.update(PATH, change, f"접속 기록: {norm(email)}", EMPTY)
