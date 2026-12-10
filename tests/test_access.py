"""정답지 시험: 사용 권한 · 설정 저장 · 화면 꾸미기."""
import pytest

from hff import access, theme
from hff.store import Conflict, LocalStore

BOOT = ["Boss@Example.com"]


@pytest.fixture
def store(tmp_path):
    return LocalStore(tmp_path)


def test_boot_admin_always_admin(store):
    d = access.load(store)
    assert access.role_of(d, "boss@example.com", BOOT) == "admin"       # 대소문자 무시
    assert access.role_of(d, "someone@example.com", BOOT) is None        # 목록에 없으면 못 씀
    assert access.role_of(d, "", BOOT) is None


def test_add_and_roles(store):
    access.add_user(store, " Kim@Corp.co.kr ", "user", "품질팀", by="boss@example.com")
    access.add_user(store, "lee@corp.co.kr", "admin", "", by="boss@example.com")
    d = access.load(store)
    assert access.role_of(d, "kim@corp.co.kr", BOOT) == "user"
    assert access.role_of(d, "LEE@corp.co.kr", BOOT) == "admin"
    with pytest.raises(ValueError):
        access.add_user(store, "이메일아님", "user", "", by="x")


def test_deactivate_and_delete(store):
    access.add_user(store, "kim@corp.co.kr", "user", "", by="boss@example.com")
    access.add_user(store, "park@corp.co.kr", "user", "", by="boss@example.com")
    rows = [{"email": "kim@corp.co.kr", "role": "user", "active": False, "memo": ""},
            {"email": "park@corp.co.kr", "role": "user", "active": True, "delete": True}]
    access.save_users(store, rows, me="boss@example.com", boot_admins=BOOT)
    d = access.load(store)
    assert access.role_of(d, "kim@corp.co.kr", BOOT) is None     # 사용 중지
    assert access.role_of(d, "park@corp.co.kr", BOOT) is None    # 삭제
    assert [u["email"] for u in d["users"]] == ["kim@corp.co.kr"]


def test_cannot_lock_yourself_out(store):
    access.add_user(store, "lee@corp.co.kr", "admin", "", by="boss@example.com")
    with pytest.raises(ValueError):  # 자기 자신 삭제
        access.save_users(store, [{"email": "lee@corp.co.kr", "role": "admin", "delete": True}],
                          me="lee@corp.co.kr", boot_admins=[])
    with pytest.raises(ValueError):  # 자기 자신 관리자 빼기
        access.save_users(store, [{"email": "lee@corp.co.kr", "role": "user", "active": True}],
                          me="lee@corp.co.kr", boot_admins=[])


def test_requests(store):
    access.request_access(store, "new@corp.co.kr", "신입")
    access.request_access(store, "NEW@corp.co.kr", "신입")  # 두 번 눌러도 한 번
    assert len(access.load(store)["requests"]) == 1
    access.add_user(store, "new@corp.co.kr", "user", "", by="boss@example.com")  # 승인 = 추가
    assert access.load(store)["requests"] == []
    access.request_access(store, "x@corp.co.kr", "")
    access.reject_request(store, "x@corp.co.kr", by="boss@example.com")
    assert access.load(store)["requests"] == []


def test_record_login(store):
    access.add_user(store, "kim@corp.co.kr", "user", "", by="b")
    access.record_login(store, "kim@corp.co.kr")
    access.record_login(store, "kim@corp.co.kr")
    u = access.load(store)["users"][0]
    assert u["logins"] == 2 and u["last_login"]


def test_store_conflict_detected(store):
    store.write("a.json", {"n": 1}, None, "처음")
    _, sha = store.read("a.json")
    store.write("a.json", {"n": 2}, sha, "고침")
    with pytest.raises(Conflict):  # 옛 sha로 덮어쓰려 하면 막는다
        store.write("a.json", {"n": 3}, sha, "옛날 것으로")


def test_theme_merge_and_css():
    t = theme.merged({"menu_bg": "#000000", "font_scale": "500", "radius": "x", "unknown": 1, "highlight": "red"})
    assert t["menu_bg"] == "#000000"
    assert t["font_scale"] == 200          # 너무 크면 최대값
    assert t["radius"] == theme.DEFAULT["radius"]      # 숫자가 아니면 기본값
    assert t["highlight"] == theme.DEFAULT["highlight"]  # 색 모양이 아니면 기본값
    assert "unknown" not in t
    css = theme.css(t)
    assert "#000000" in css and "font-size: 200%" in css
