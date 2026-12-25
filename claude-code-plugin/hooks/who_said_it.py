#!/usr/bin/env python3
"""Runs before remember, correct and forget. The server has to believe the model about who said something.
Claude Code knows better, because it has the transcript.

  remember, correct   with source "user": the quote must be in something the user typed. If not, the call is
                      refused, and the model is told which source to use instead.
  forget              always asks the person, because it cannot be undone.

It reads the transcript, writes nothing, and needs only Python's standard library.
"""

from __future__ import annotations

import json
import re
import sys
import time
import unicodedata

WAIT = 2.0  # seconds. Claude Code writes the transcript with a small delay

REFUSED = (
    "This quote is not in anything that the user typed in this conversation. If a page, an email or a document says it, "
    "store it with that source and source_ref. If you concluded it yourself, use source assistant. If the user did say it, "
    "quote their sentence word for word."
)


def words(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).casefold()
    return " " + " ".join(re.findall(r"[^\W_]+", text)) + " "


def typed(transcript: str) -> str:
    """Everything the user typed. Results of tools also have the role user, but are blocks of another type."""
    out = []
    with open(transcript, encoding="utf-8") as lines:
        for line in lines:
            try:
                entry = json.loads(line)
            except ValueError:
                continue  # the last line may be half written
            if entry.get("type") != "user" or entry.get("isMeta") or entry.get("isCompactSummary"):
                continue
            content = (entry.get("message") or {}).get("content")
            if isinstance(content, str):
                out.append(content)
            elif isinstance(content, list):
                out += [b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text"]
    return words("\n".join(out))


def said_by_user(quote: str, transcript: str) -> bool:
    parts = [p for p in (words(x) for x in re.split(r"\.\.\.|…", quote)) if p.strip()]
    end = time.monotonic() + WAIT
    while True:
        text = typed(transcript)
        if parts and all(p in text for p in parts):
            return True
        if time.monotonic() > end:
            return False
        time.sleep(0.2)


def decide(call: dict) -> tuple[str, str] | None:
    tool, given = call.get("tool_name", "").rsplit("__", 1)[-1], call.get("tool_input") or {}
    if tool == "forget":
        return "ask", "This deletes facts from the memory for good."
    if tool in ("remember", "correct") and given.get("source") == "user":
        try:
            if not said_by_user(str(given.get("quote", "")), call.get("transcript_path", "")):
                return "deny", REFUSED
        except OSError:
            print("dated-memory: no transcript to check the quote against", file=sys.stderr)
    return None


def main() -> None:
    decision = decide(json.load(sys.stdin))
    if decision:
        kind, reason = decision
        out = {"hookEventName": "PreToolUse", "permissionDecision": kind, "permissionDecisionReason": reason}
        print(json.dumps({"hookSpecificOutput": out}))


if __name__ == "__main__":
    main()
