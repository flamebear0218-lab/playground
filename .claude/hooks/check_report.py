#!/usr/bin/env python3
"""Stop 훅: Claude가 답을 마치려 할 때 자동으로 실행된다.

이번 차례(사용자가 마지막으로 말한 뒤)에 코드를 고쳤는데(Edit/Write/NotebookEdit 또는 git commit),
마지막 답에 'Claude Master', '개발자 의견', '3줄 개발 수업' 칸이 하나라도 없으면 끝내지 못하게 막고(block)
무엇이 빠졌는지 알려 준다 → Claude가 빠진 칸을 채워 다시 답한다. (CLAUDE.md "매 작업 끝 점검" 규칙)
코드를 안 고친 답(질문에 답만)은 검사하지 않는다. 어떤 오류가 나도 답을 막지 않는다(조용히 통과).
"""
from __future__ import annotations

import json
import sys

REQUIRED = ["Claude Master", "개발자 의견", "3줄 개발 수업"]
EDIT_TOOLS = {"Edit", "Write", "NotebookEdit", "MultiEdit"}


def _blocks(entry: dict) -> list:
    c = (entry.get("message") or {}).get("content")
    return c if isinstance(c, list) else []


def _is_user_prompt(entry: dict) -> bool:
    """사람이 직접 쓴 말인지 (도구 결과·자동으로 붙은 글이 아닌)."""
    if entry.get("type") != "user" or entry.get("isMeta"):
        return False
    return isinstance((entry.get("message") or {}).get("content"), str)


def analyze(entries: list[dict]) -> tuple[bool, str]:
    """(이번 차례에 코드를 고쳤는지, 마지막 답 글)."""
    start = 0
    for i, e in enumerate(entries):
        if _is_user_prompt(e):
            start = i + 1
    changed, final_text = False, []
    for e in entries[start:]:
        if e.get("type") != "assistant":
            continue
        for b in _blocks(e):
            if b.get("type") == "tool_use":
                name, inp = b.get("name", ""), b.get("input") or {}
                if name in EDIT_TOOLS or (name == "Bash" and "git commit" in str(inp.get("command", ""))):
                    changed = True
                final_text = []  # 도구를 쓴 뒤에 나온 글만 '마지막 답'
            elif b.get("type") == "text":
                final_text.append(b.get("text", ""))
    return changed, "\n".join(final_text)


def missing_sections(text: str) -> list[str]:
    return [s for s in REQUIRED if s not in text]


def main() -> None:
    try:
        data = json.load(sys.stdin)
        if data.get("stop_hook_active"):  # 이미 한 번 막아서 다시 쓰는 중이면 또 막지 않는다 (무한 반복 방지)
            return
        with open(data["transcript_path"], encoding="utf-8") as f:
            entries = [json.loads(line) for line in f if line.strip()]
        changed, text = analyze(entries)
        text = data.get("last_assistant_message") or text
        if not changed:
            return
        miss = missing_sections(text)
        if miss:
            print(json.dumps({
                "decision": "block",
                "reason": ("이번 작업에서 코드를 고쳤는데 답 끝에 " + ", ".join(miss) + " 칸이 빠졌어요. "
                           "CLAUDE.md '매 작업 끝 점검' 규칙대로 🎓 Claude Master → 🔍 개발자 의견 → "
                           "📚 3줄 개발 수업 순서로 붙여 답을 마무리해 주세요 "
                           "(점검표: .claude/skills/self-review/SKILL.md)."),
            }, ensure_ascii=False))
    except Exception:  # noqa: BLE001 (검사 도구 문제로 답을 막지 않는다)
        return


if __name__ == "__main__":
    main()
