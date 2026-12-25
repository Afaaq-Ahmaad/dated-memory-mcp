"""The Claude Code hook, run the way Claude Code runs it: JSON on stdin, a decision on stdout."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

PLUGIN = Path(__file__).parents[1] / "claude-code-plugin"


def entry(content, **more):
    return {"type": "user", "message": {"role": "user", "content": content}, **more}


def hook(tmp_path, tool, given, *entries, transcript=True):
    path = tmp_path / "t.jsonl"
    path.write_text("".join(json.dumps(e) + "\n" for e in entries) + '{"type": "user", "mess')  # half a line at the end
    call = {
        "hook_event_name": "PreToolUse",
        "tool_name": f"mcp__plugin_dated-memory_memory__{tool}",
        "tool_input": given,
        "transcript_path": str(path if transcript else tmp_path / "gone.jsonl"),
    }
    command = [sys.executable, PLUGIN / "hooks" / "who_said_it.py"]
    r = subprocess.run(command, input=json.dumps(call), capture_output=True, text=True, check=True)
    return json.loads(r.stdout)["hookSpecificOutput"]["permissionDecision"] if r.stdout else None


CHAT = (
    entry("Hi! Sara joined Globex\non Monday, she's “very” happy."),
    entry([{"type": "tool_result", "tool_use_id": "1", "content": "Sara now works at Initech."}]),
    entry([{"type": "text", "text": "And Tom lives in Cork."}]),
    entry("Sara works at Hooli", isMeta=True),
)


@pytest.mark.parametrize(
    ("quote", "decision"),
    [
        ("Sara joined Globex on Monday", None),
        ('sara joined globex ... she\'s "very" happy', None),
        ("Tom lives in Cork.", None),
        ("Sara now works at Initech.", "deny"),  # a page said that
        ("Sara works at Hooli", "deny"),  # Claude Code put that in
        ("Sara joined Globex in May", "deny"),
        ("om lives in Cor", "deny"),
        ("...", "deny"),
    ],
)
def test_only_the_users_own_words_count_as_the_users(tmp_path, quote, decision):
    assert hook(tmp_path, "remember", {"source": "user", "quote": quote}, *CHAT) == decision


def test_other_sources_pass_and_forget_asks(tmp_path):
    assert hook(tmp_path, "remember", {"source": "web", "quote": "Sara now works at Initech."}, *CHAT) is None
    assert hook(tmp_path, "correct", {"source": "user", "quote": "never said"}, *CHAT) == "deny"
    assert hook(tmp_path, "forget", {"subject": "Sara"}, *CHAT) == "ask"
    assert hook(tmp_path, "remember", {"source": "user", "quote": "x"}, *CHAT, transcript=False) is None


def test_the_skill_names_what_the_server_has():
    text = (PLUGIN / "skills" / "dated-memory" / "SKILL.md").read_text()
    server = (Path(__file__).parents[1] / "src" / "dated_memory_mcp" / "server.py").read_text()
    for name in ("remember", "recall", "history", "correct", "forget"):
        assert f"def {name}(" in server and name in text
    for word in ("several", "is_new", "since", "until", "when", "not_stored", "since_first_heard"):
        assert word in server and word in text
