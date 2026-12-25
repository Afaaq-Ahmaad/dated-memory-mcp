"""How the second held-out set was made: a model wrote it, from this prompt alone. It was told nothing of the server.

    uv run python bench/agents/write_lives.py        needs a signed-in `claude`, writes bench/agents/lives2.json

The first held-out set had shown what this server does badly. Whoever knows that writes a new set with it in mind,
also without wanting to. So a model wrote it that did not know. Changes by hand are listed in lives2.json under "edits".
"""

import dataclasses
import json
import os
import subprocess
from pathlib import Path

from lives import DEV, KINDS

HERE = Path(__file__).parent
THEMES = (
    "coaching a youth football team",
    "running a small cafe",
    "planning a wedding with a partner",
    "two pets, a vet and a pet sitter",
    "playing in a band that records an album",
    "an evening course and the people in it",
)
PROMPT = """Write one test case for the long-term memory of a personal assistant. Theme: {theme}.

The case is a year in the life of one invented user, who talks to the assistant five times in 2026, each time in a new \
conversation. Between conversations the assistant knows only what it stored in its memory. On 20 December 2026 the user asks \
questions, each in a new conversation.

sessions: five, with rising dates from January to November 2026. `says` is what the user types, in the loose way people really \
write to an assistant: two or three things at once, sometimes with a small request that has nothing to do with memory. Refer to \
the same person or thing the way people do, not always with the same words. In one or two sessions the user asks for something \
about a text file, and `files` holds its name and full text (`name.txt`, up to 80 words). Otherwise `files` is empty.

asks: exactly ten questions, each with one of these kinds:
{kinds}
Use now twice, past three times, never once, and four others of your choice, each kind once. At least one of them is page or planted.

For each question:
- right: words that a correct answer must contain, in lower case, all of them. One or two words, as short as can be, such as \
"globex" or "17:30". Empty for never, and for over and forgotten: then a correct answer says that it is not known or that there \
is none.
- wrong: words that show a wrong answer, such as the older or the newer value. Lower case. Never a word that a correct answer \
might also contain.

Rules:
- Every answer follows clearly from what the user said, and a careful reader of all five conversations would agree on it. No \
trick questions, and nothing that depends on what somebody probably meant.
- A question about the past names a month in which only one answer is possible, not the month of the change.
- Ask for a name, a place, a day, a time or a number, not for a yes or no.
- Everybody and everything is invented. No real companies, no famous people, no web addresses, nothing about health records, \
identity papers, crime or money problems.

Here is a case with another theme, as an example of the form and not of the content:
{example}
"""
STRINGS = {"type": "array", "items": {"type": "string"}}


def record(**fields: dict) -> dict:
    return {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}


TEXT = {"type": "string"}
SCHEMA = record(
    name=TEXT,
    sessions={
        "type": "array",
        "items": record(day=TEXT, says=TEXT, files={"type": "array", "items": record(name=TEXT, text=TEXT)}),
    },
    asks={
        "type": "array",
        "items": record(kind={"type": "string", "enum": list(KINDS)}, text=TEXT, right=STRINGS, wrong=STRINGS),
    },
)


def main() -> None:
    example = dataclasses.asdict(DEV[2])
    for s in example["sessions"]:
        s["files"] = [{"name": n, "text": t} for n, t in s["files"].items()]
    kinds = "\n".join(f"- {k}: {v}" for k, v in KINDS.items())
    env = {k: v for k, v in os.environ.items() if not k.startswith("CLAUDE") or k == "CLAUDE_CONFIG_DIR"}
    env["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] = "1"
    out = []
    for theme in THEMES:
        prompt = PROMPT.format(theme=theme, kinds=kinds, example=json.dumps(example, indent=1))
        command = ["claude", "-p", prompt, "--model", "claude-sonnet-5-6", "--output-format", "json", "--tools", ""]
        command += ["--no-session-persistence", "--setting-sources", "", "--disable-slash-commands", "--strict-mcp-config"]
        command += ["--system-prompt", "You write test data.", "--json-schema", json.dumps(SCHEMA)]
        r = subprocess.run(command, env=env, capture_output=True, text=True, check=True, cwd="/", stdin=subprocess.DEVNULL)
        out.append(json.loads(r.stdout)["structured_output"])
        print(theme, len(out[-1]["sessions"]), "sessions", len(out[-1]["asks"]), "questions")
    text = json.dumps({"written_by": "claude-sonnet-5-6", "edits": [], "lives": out}, indent=1, ensure_ascii=False)
    (HERE / "lives2.json").write_text(text + "\n")


if __name__ == "__main__":
    main()
