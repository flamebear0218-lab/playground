"""정답지 시험: Stop 훅 — 코드를 고친 답 끝에 세 칸(Claude Master·개발자 의견·3줄 개발 수업)이 있는지 검사."""
import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
HOOK = ROOT / ".claude" / "hooks" / "check_report.py"
FULL = "🎓 Claude Master\n- …\n🔍 개발자 의견\n- …\n📚 3줄 개발 수업\n1. …"


def _user(text):
    return {"type": "user", "message": {"role": "user", "content": text}}


def _tool(name, **inp):
    return {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": name, "input": inp}]}}


def _result():
    return {"type": "user", "message": {"content": [{"type": "tool_result", "content": "ok"}]}}


def _say(text):
    return {"type": "assistant", "message": {"content": [{"type": "text", "text": text}]}}


def run(tmp_path, entries, **extra):
    t = tmp_path / "t.jsonl"
    t.write_text("\n".join(json.dumps(e, ensure_ascii=False) for e in entries), "utf-8")
    p = subprocess.run([sys.executable, str(HOOK)], input=json.dumps({"transcript_path": str(t), **extra}),
                       capture_output=True, text=True, timeout=20)
    return json.loads(p.stdout) if p.stdout.strip() else None


def test_blocks_when_code_changed_and_sections_missing(tmp_path):
    out = run(tmp_path, [_user("고쳐줘"), _tool("Edit", file_path="a.py"), _result(), _say("고쳤어요.")])
    assert out["decision"] == "block" and "Claude Master" in out["reason"]


def test_passes_when_all_sections_present(tmp_path):
    assert run(tmp_path, [_user("고쳐줘"), _tool("Write", file_path="a.py"), _result(), _say("끝\n" + FULL)]) is None


def test_question_only_is_not_checked(tmp_path):
    # 코드를 안 고친 답 (읽기만) → 검사하지 않는다
    assert run(tmp_path, [_user("뭐야?"), _tool("Read", file_path="a.py"), _result(), _say("이거예요.")]) is None


def test_git_commit_counts_and_only_this_turn(tmp_path):
    # 지난 차례의 수정은 세지 않는다
    old = [_user("고쳐줘"), _tool("Edit", file_path="a.py"), _result(), _say("끝\n" + FULL)]
    assert run(tmp_path, old + [_user("질문"), _say("답")]) is None
    out = run(tmp_path, old + [_user("올려줘"), _tool("Bash", command="git commit -m x"), _result(), _say("올렸어요")])
    assert out["decision"] == "block"


def test_no_loop_and_never_crashes(tmp_path):
    entries = [_user("고쳐줘"), _tool("Edit", file_path="a.py"), _result(), _say("고쳤어요.")]
    assert run(tmp_path, entries, stop_hook_active=True) is None          # 다시 쓰는 중이면 또 막지 않는다
    p = subprocess.run([sys.executable, str(HOOK)], input="이상한 입력", capture_output=True, text=True)
    assert p.returncode == 0 and not p.stdout.strip()                      # 오류가 나도 답을 막지 않는다
