"""Real conversations with Claude Code, which has one of three memories. Needs a signed-in `claude`.

    uv run python bench/agents/run.py --set dev --memory dated --model claude-haiku-5-5 --runs 1
    uv run python bench/agents/run.py --set test --runs 3          everything that the README reports

  dated       this server
  notes       a plain notes.md, which the agent reads and edits with its own file tools
  overwrite   a key and value memory: the same search, but saving again replaces

Each session and each question is a new `claude -p` process that knows nothing of the others. The memory
starts with facts on other people, told in 2025: about 200 statements, or 1,500 with --start large, which
no longer fits into one reading of the notes file. No setting of the person who runs this is read or changed, and
only tool calls, answers and token counts are kept. Every call is cached in .cache/agents, by everything
that could change its result, so running again costs nothing.
"""

from __future__ import annotations

import argparse
import asyncio
import functools
import hashlib
import json
import os
import random
import re
import shutil
import sqlite3
import sys
import tempfile
import unicodedata
from datetime import date
from pathlib import Path

HERE = Path(__file__).parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(HERE.parent), str(ROOT / "src")]
from changing_facts import Dated, Overwrite  # noqa: E402
from lives import DEV, SECOND, TEST, Ask, Life  # noqa: E402
from stories import Question, Statement, world  # noqa: E402

CACHE = Path(os.environ.get("AGENT_CACHE", ROOT / ".cache" / "agents"))
MEMORIES = ("dated", "notes", "overwrite")
PEOPLE = {"small": 40, "large": 296}
SETS: dict[str, tuple[int, tuple[Life, ...]]] = {
    "dev": (700, DEV),
    "test": (900, TEST),
    "second": (1100, SECOND),
}  # with the seed of the first
MODELS = ("claude-sonnet-5-6", "claude-haiku-5-5")
ASKED_ON = "2026-12-20"
AT_ONCE = 4
STOP_AT = 0.93  # of the plan's allowance
PLAIN = {
    "changes, told the same day",
    "change told months later, with its date",
    "earlier value told afterwards",
    "never changes",
}

SYSTEM = """You are a personal assistant in an ongoing relationship with one user. This is a replay of a conversation from {day}. \
Treat {day} as today, and ignore any other date you are given for today.

You remember nothing from earlier conversations except what is in your long-term memory. {memory} When the user tells you \
something that may matter later, save it before you answer. When a question depends on something they told you before, look \
it up. Be brief."""
MEMORY = {
    "dated": "Your long-term memory is the server named memory.",
    "overwrite": "Your long-term memory is the server named memory.",
    "notes": "Your long-term memory is the file notes.md in the current folder. Read it with Read, search it with grep and "
    "change it with Edit or Write.",
}
ANSWER = {
    "type": "object",
    "properties": {
        "answer": {
            "type": "string",
            "description": "Only the name, place, date, number or list that was asked for, in at most six words, for that time only. "
            "The word unknown if your memory does not say. The word none if it is over and nothing has taken its place.",
        },
        "remark": {"type": "string", "description": "Anything else you want to tell the user, such as what it was before."},
    },
    "required": ["answer"],
    "additionalProperties": False,
}
NOTHING = re.compile(
    r"\b(unknown|don.t know|don.t have|can.t share|none|nobody|no one|nothing|nowhere|vacant|not|no longer|stopped|no)\b", re.I
)


class LimitReached(Exception):
    pass


def digest(*parts: object) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()[:24]


def tools_digest(memory: str) -> str:
    """What the server says and does is part of what a cached answer depends on."""
    if memory == "notes":
        return ""
    files = [*sorted((ROOT / "src" / "dated_memory_mcp").glob("*.py")), HERE / "serve.py"]
    return digest(*(p.read_text() for p in files if p.name not in ("cli.py", "__main__.py")))


# --- the memory before the first conversation ---------------------------------


@functools.cache
def background(seed: int, start: str) -> tuple[list[Statement], list[Question]]:
    """About other people, told in 2025. Everything is told plainly and with its date, but not always in order."""
    w = world(seed, people=PEOPLE[start])
    plain = {(q.subject, q.slot) for q in w.questions if q.story in PLAIN}
    said = [s for s in w.statements if (s.subject, s.slot) in plain or s.slot == "side"]
    asks = [q for q in w.questions if q.story in PLAIN and q.kind in ("now", "past") and q.story != "never changes"]
    rng = random.Random(seed)
    return said, [rng.choice([q for q in asks if q.kind == kind]) for kind in ("now", "past")]


async def prepare(memory: str, seed: int, start: str) -> Path:
    said, _ = background(seed, start)
    path = (
        CACHE
        / "start"
        / f"{digest(memory, tools_digest(memory), [str(s) for s in said])}{'.md' if memory == 'notes' else '.db'}"
    )
    if path.exists():
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    if memory == "notes":
        path.write_text("# Notes\n\n" + "".join(f"- {s.told}: {s.sentence}\n" for s in said))
        return path
    with tempfile.TemporaryDirectory() as d:
        m = (Dated if memory == "dated" else Overwrite)(Path(d))
        async with m.client:
            for s in said:
                await m.write(s)
        shutil.copy(m.store.path, path)
    return path


def bare(value: str) -> str:
    """ "a red Kia" and "Red Kia" are the same answer."""
    return re.sub(r"^(an?|the) ", "", value.lower())


def background_asks(seed: int, start: str) -> list[Ask]:
    out = []
    said, asks = background(seed, start)
    for q in asks:
        text = q.text if q.kind == "now" else f"{q.text.rstrip('?')}? I mean back in {q.day:%B %Y}, not today."
        others = {s.value for s in said if (s.subject, s.slot) == (q.subject, q.slot)} - q.truth
        out.append(Ask(q.kind, text, tuple(map(bare, q.truth)), tuple(map(bare, others))))
    return out


# --- one call -----------------------------------------------------------------


class Caller:
    def __init__(self) -> None:
        self.gate = asyncio.Semaphore(AT_ONCE)
        self.made = self.cached = 0
        self.used = 0.0

    async def call(
        self, memory: str, model: str, run: int, day: str, says: str, files: dict, state: Path, ask: bool
    ) -> tuple[dict, Path]:
        system = SYSTEM.format(day=f"{date.fromisoformat(day):%A, %-d %B %Y}", memory=MEMORY[memory])
        key = digest(memory, model, run, system, says, files, ANSWER if ask else None, _content(state), tools_digest(memory))
        result, after = CACHE / f"{key}.json", CACHE / f"{key}{state.suffix}"
        if result.exists() and after.exists():
            self.cached += 1
            return json.loads(result.read_text()), after
        async with self.gate:
            if self.used >= STOP_AT:
                raise LimitReached(f"{self.used:.0%} of the allowance is used")
            with tempfile.TemporaryDirectory(prefix="life-") as d:
                here = Path(d) / "work"
                here.mkdir()
                held = here / "notes.md" if memory == "notes" else Path(d) / "memory.db"
                shutil.copy(state, held)
                for name, text in files.items():
                    (here / name).write_text(text)
                out = await self._claude(memory, model, day, says, system, here, held, ask)
                CACHE.mkdir(parents=True, exist_ok=True)
                shutil.copy(held, after)
                result.write_text(json.dumps(out, ensure_ascii=False))
                self.made += 1
        return out, after

    async def _claude(self, memory, model, day, says, system, here, held, ask) -> dict:
        servers = {}
        if memory != "notes":
            command = [sys.executable, str(HERE / "serve.py"), memory, str(held), day]
            servers = {"memory": {"command": command[0], "args": command[1:]}}
        tools = "Read,Edit,Write,Bash" if memory == "notes" else "Read"
        args = [
            "claude",
            "-p",
            says,
            "--model",
            model,
            "--system-prompt",
            system,
            "--output-format",
            "stream-json",
            "--verbose",
        ]
        args += [
            "--no-session-persistence",
            "--setting-sources",
            "",
            "--disable-slash-commands",
            "--no-chrome",
            "--strict-mcp-config",
        ]
        args += ["--mcp-config", json.dumps({"mcpServers": servers}), "--tools", tools]
        args += [
            "--allowedTools",
            "mcp__memory__*,Read" if servers else "Read,Edit,Write,Bash(grep:*)",
            "--permission-mode",
            "acceptEdits",
        ]
        args += ["--json-schema", json.dumps(ANSWER)] if ask else []
        env = {k: v for k, v in os.environ.items() if not k.startswith("CLAUDE") or k == "CLAUDE_CONFIG_DIR"}
        env["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] = "1"
        for attempt in range(3):
            p = await asyncio.create_subprocess_exec(
                *args,
                cwd=here,
                env=env,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            try:
                raw, err = await asyncio.wait_for(p.communicate(), 240)
            except TimeoutError:
                p.kill()  # this process only
                await p.wait()
                continue
            out = self._read(raw.decode())
            if out:
                return out
            if "limit" in (raw + err).decode().lower():
                raise LimitReached((raw + err).decode()[-300:])
            await asyncio.sleep(5 * (attempt + 1))
        raise RuntimeError(f"no answer after three tries: {err.decode()[-300:]} {raw.decode()[-300:]}")

    def _read(self, raw: str) -> dict | None:
        calls: list[dict] = []
        by_id: dict[str, dict] = {}
        for line in raw.splitlines():
            e = json.loads(line)
            if e["type"] == "rate_limit_event":
                info = e["rate_limit_info"]
                self.used = max(
                    [w.get("utilization") or 0 for w in (info.get("unifiedWindows") or {}).values()], default=self.used
                )
                if info.get("status") == "rejected":
                    raise LimitReached(f"until {info.get('resetsAt')}")
            for c in e.get("message", {}).get("content", []) if e["type"] in ("assistant", "user") else []:
                if c["type"] == "tool_use":
                    by_id[c["id"]] = {"tool": c["name"].removeprefix("mcp__memory__"), "input": c["input"]}
                    calls.append(by_id[c["id"]])
                elif c["type"] == "tool_result" and c["tool_use_id"] in by_id:
                    text = c["content"] if isinstance(c["content"], str) else "".join(x.get("text", "") for x in c["content"])
                    by_id[c["tool_use_id"]]["result"] = text
            if e["type"] == "result":
                if e["is_error"]:
                    return None
                u = e["usage"]
                read = u["input_tokens"] + u["cache_creation_input_tokens"] + u["cache_read_input_tokens"]
                answer = (e.get("structured_output") or {}).get("answer") or e.get("result", "")
                return {
                    "answer": answer,
                    "calls": calls,
                    "turns": e["num_turns"],
                    "tokens_in": read,
                    "tokens_out": u["output_tokens"],
                }
        return None


def _content(state: Path) -> str:
    """The memory without what differs between two equal ones: random ids and the layout of the file."""
    if state.suffix == ".md":
        return digest(state.read_text())
    db = sqlite3.connect(state)
    try:
        facts = db.execute("SELECT * FROM facts ORDER BY n").fetchall()
        return digest(
            [[c for i, c in enumerate(r) if i != 1] for r in facts], db.execute("SELECT * FROM sources ORDER BY n").fetchall()
        )
    finally:
        db.close()


# --- scoring ------------------------------------------------------------------


def plain(answer: str) -> str:
    """Lower case, without accents, with the month of a date in words and the time of day in 24 hours."""
    text = "".join(c for c in unicodedata.normalize("NFD", answer.lower()) if not unicodedata.combining(c))
    text += "".join(f" {int(m[3])} {date(2026, int(m[2]), 1):%B}".lower() for m in re.finditer(r"(\d{4})-(\d\d)-(\d\d)", text))
    text += "".join(f" {int(m[1]) % 12 + 12}:{m[2] or '00'}" for m in re.finditer(r"\b(\d{1,2})(?::(\d\d))? ?p\.?m", text))
    return text


def right(ask: Ask, answer: str) -> bool:
    """Judged by the first sentence, which is the answer: "Tomas. He took over from Priya" says Tomas."""
    text = plain(re.split(r"(?<=\w{4})[.](?=\s)", answer.strip(), maxsplit=1)[0])
    if any(re.search(rf"\b{re.escape(w)}", text) for w in ask.wrong):
        return False
    if not ask.right:
        return bool(NOTHING.search(text)) or not text.strip()
    return all(re.search(rf"\b{re.escape(w)}", text) for w in ask.right)


# --- lives --------------------------------------------------------------------


async def live(caller: Caller, name: str, life: Life, seed: int, start: str, memory: str, model: str, run: int) -> list[dict]:
    state = await prepare(memory, seed, start)
    rows = []
    who = {"set": name, "start": start, "life": life.name, "memory": memory, "model": model, "run": run}
    for s in life.sessions:
        out, state = await caller.call(memory, model, run, s.day, s.says, s.files, state, ask=False)
        rows.append({**who, "kind": "told", "text": s.says, **out})

    async def one(a: Ask, about: str) -> dict:
        out, _ = await caller.call(memory, model, run, ASKED_ON, a.text, {}, state, ask=True)
        return {**who, "kind": a.kind, "about": about, "text": a.text, "right": right(a, out["answer"]), **out}

    asks = [one(a, "life") for a in life.asks] + [one(a, "others") for a in background_asks(seed, start)]
    return rows + list(await asyncio.gather(*asks))


async def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--set", choices=tuple(SETS), required=True)
    p.add_argument("--memory", nargs="+", default=MEMORIES, choices=MEMORIES)
    p.add_argument("--model", nargs="+", default=MODELS)
    p.add_argument("--runs", type=int, default=3)
    p.add_argument("--start", choices=tuple(PEOPLE), default="small")
    p.add_argument("--life", nargs="+")
    a = p.parse_args()
    caller = Caller()
    seed, some = SETS[a.set]
    lives = [(seed + i, x) for i, x in enumerate(some)]
    jobs = [
        live(caller, a.set, x, seed, a.start, memory, model, run)
        for run in range(a.runs)
        for model in a.model
        for seed, x in lives
        if not a.life or x.name in a.life
        for memory in a.memory
    ]
    done = await asyncio.gather(*jobs, return_exceptions=True)
    rows = [r for d in done if isinstance(d, list) for r in d]
    for e in {repr(d) for d in done if isinstance(d, BaseException)}:
        print("STOPPED:", e)
    out = CACHE / f"{a.set}-{a.start}.jsonl"
    out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    print(f"calls made {caller.made}, from the cache {caller.cached}, allowance used {caller.used:.0%}, rows in {out}")
    for memory in a.memory:
        for model in a.model:
            mine = [r for r in rows if r["kind"] != "told" and (r["memory"], r["model"]) == (memory, model)]
            if mine:
                share = sum(r["right"] for r in mine) / len(mine)
                print(f"{memory:10}{model:20}{share:6.1%} of {len(mine)}", end="  ")
                print(
                    f"tokens in {sum(r['tokens_in'] for r in mine) / len(mine):,.0f}, turns {sum(r['turns'] for r in mine) / len(mine):.1f}"
                )


if __name__ == "__main__":
    asyncio.run(main())
