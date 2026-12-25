"""The same statements go to three memories, and the same questions are asked of each.

    uv run python bench/changing_facts.py          writes bench/results/changing_facts.json (add --workers 6)

  dated       this server, called through the MCP client
  overwrite   the same store and the same search, but a new value replaces the old one
  notes       an append-only list of dated sentences, found with the same search words

No model is involved. A small "reader" turns what a memory returned into an answer. What a memory is
worth depends on who reads it, so each has two readers:

  simple      believes what comes first. With notes: the newest note that has the most words of the
              question and was told by then
  perfect     understands everything it is given: which attribute a name means, every date, every
              correction, and that a user's word goes before a web page. It is an upper bound, not a model

The perfect reader of the notes can only fail when a needed note was not returned or never written. If the
other two name an attribute that fits better than what they returned, their perfect reader asks once more.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sqlite3
import statistics
import tempfile
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, replace
from datetime import date, datetime
from pathlib import Path

from mcp import Client
from stories import NOW, SLOTS, STORIES, Question, Statement, world

from dated_memory_mcp.budget import USUAL, count
from dated_memory_mcp.server import build
from dated_memory_mcp.store import Store
from dated_memory_mcp.words import concepts

SEEDS = tuple(range(1, 21))
SIZES = {"people": (15, 60, 240), "seeds": (101, 102, 103, 104)}  # does it get worse as the memory grows?
SEVERAL = ("allergy", "language")
PAGE = "https://pages.example.test/people"


@dataclass(frozen=True)
class Reply:
    tokens: int
    perfect_tokens: int  # with the second question, if there was one
    simple: frozenset[str]
    perfect: frozenset[str]


class Clock:
    day = NOW

    def __call__(self) -> datetime:
        return datetime(self.day.year, self.day.month, self.day.day, 12).astimezone()


class Dated:
    """This server. The writing agent is assumed to pass on what was said, and nothing more."""

    def __init__(self, folder: Path):
        self.clock = Clock()
        self.store = self.make(folder / f"{type(self).__name__}.db")
        self.client = Client(build(self.store))

    def make(self, path: Path) -> Store:
        return Store(path, now=self.clock)

    async def write(self, s: Statement) -> None:
        self.clock.day = s.told
        said = {"quote": s.sentence, "source": s.source} | ({"source_ref": PAGE} if s.source == "web" else {})
        if s.act == "correct":
            facts = (
                await self.client.call_tool("history", {"subject": s.subject, "attribute": s.attribute})
            ).structured_content["facts"]
            wrong = next(f["id"] for f in facts if f["value"] == s.wrong)
            call = ("correct", {"fact_id": wrong, "value": s.value, **said})
        else:
            args = {
                "subject": s.subject,
                "attribute": s.attribute,
                "value": s.value,
                "since": s.since,
                "until": s.until,
                "several": s.several,
            }
            call = ("remember", {k: v for k, v in args.items() if v is not None} | said)
        r = await self.client.call_tool(*call)
        if r.is_error and (r.structured_content or {}).get("outcome") == "not_stored":
            # The server asks whether a close name means the same. A script cannot judge that, so it says no,
            # which is what a careless client would do and never helps the server.
            r = await self.client.call_tool("remember", {**call[1], "is_new": True})
        assert not r.is_error, r.content[0].text

    async def ask(self, q: Question) -> Reply:
        self.clock.day = NOW
        text, out = await self._recall(q.text, q.when)
        reply = Reply(count(text), count(text), self.simple(out["facts"]), self.perfect(out["facts"], q))
        shown = {SLOTS.get(f["attribute"]) for f in out["facts"]}
        for name in out.get("known_attributes", []):
            if q.slot not in shown and SLOTS.get(name) == q.slot:
                text, out = await self._recall(f"{q.subject} {name}", q.when)
                return replace(reply, perfect_tokens=reply.tokens + count(text), perfect=self.perfect(out["facts"], q))
        return reply

    async def _recall(self, query: str, when: str) -> tuple[str, dict]:
        r = await self.client.call_tool("recall", {"query": query, "when": when})
        return r.content[0].text, r.structured_content

    def simple(self, facts: list[dict]) -> frozenset[str]:
        """The first fact that is not disputed, with the others of the same attribute."""
        facts = [f for f in facts if f["status"] != "disputed"]
        return frozenset(
            f["value"] for f in facts if (f["subject"], f["attribute"]) == (facts[0]["subject"], facts[0]["attribute"])
        )

    def perfect(self, facts: list[dict], q: Question) -> frozenset[str]:
        mine = [
            f for f in facts if f["status"] != "disputed" and (f["subject"], SLOTS.get(f["attribute"])) == (q.subject, q.slot)
        ]
        mine = [f for f in mine if day(f["since"]) <= q.day and ("until" not in f or day(f["until"]) > q.day)]
        if q.slot in SEVERAL:
            return frozenset(f["value"] for f in mine)
        return frozenset(f["value"] for f in sorted(mine, key=lambda f: day(f["since"]))[-1:])


class OneValue(Store):
    """The same store, except that a new value removes what was there."""

    def remember(self, subject, attribute, value, source, *, since=None, until=None, several=False, is_new=True):
        if not several:
            for f in self.history(subject, attribute):
                with self._write() as db:
                    db.execute("DELETE FROM facts WHERE id = ?", (f.id,))
                    db.execute("DELETE FROM search WHERE rowid = ?", (f.n,))
        return super().remember(subject, attribute, value, source, several=several)

    def correct(self, fact_id, source, *, value=None, since=None, until=None):
        with self._read() as db:
            old = self._get(db, fact_id)
        return self.remember(old["subject"], old["attribute"], value, source)


class Overwrite(Dated):
    def make(self, path: Path) -> Store:
        return OneValue(path, now=self.clock)

    async def write(self, s: Statement) -> None:
        if s.act == "end":  # the kind thing to do: an empty place, not a wrong value
            for f in self.store.history(s.subject, s.attribute):
                self.store.forget([f.id])
        else:
            await super().write(s)

    async def _recall(self, query: str, when: str) -> tuple[str, dict]:
        return await super()._recall(query, "now")  # it has nothing else


class Notes:
    def __init__(self, folder: Path):
        self.db = sqlite3.connect(folder / "notes.db")
        self.db.execute("CREATE VIRTUAL TABLE notes USING fts5 (text, tokenize = 'porter unicode61 remove_diacritics 2')")
        self.said: list[Statement] = []

    def line(self, s: Statement) -> str:
        return f"[{s.told}{', web page ' + PAGE if s.source == 'web' else ''}] {s.sentence}"

    async def write(self, s: Statement) -> None:
        self.said.append(s)
        self.db.execute("INSERT INTO notes (rowid, text) VALUES (?, ?)", (len(self.said), self.line(s)))

    async def ask(self, q: Question) -> Reply:
        """Notes with the most words of the question first, the newest of those first, up to the same limit."""
        words: dict[int, int] = defaultdict(int)
        for names in concepts(q.text):
            match = " OR ".join(f'"{n}"' for n in names)
            for (n,) in self.db.execute("SELECT rowid FROM notes WHERE notes MATCH ?", (match,)):
                words[n] += 1
        found: list[tuple[int, Statement]] = []
        text = ""
        for n in sorted(words, key=lambda n: (words[n], n), reverse=True):
            s = self.said[n - 1]
            if count(text + self.line(s) + "\n") > USUAL:
                break
            text += self.line(s) + "\n"
            found.append((words[n], s))
        return Reply(count(text), count(text), self.simple(found, q), perfect([s for _, s in found], q))

    def simple(self, found: list[tuple[int, Statement]], q: Question) -> frozenset[str]:
        end = date(q.day.year, q.day.month, 28)
        by_then = [(n, s) for n, s in found if s.told <= end]
        most = max((n for n, _ in by_then), default=0)
        best = sorted((s for n, s in by_then if n == most), key=lambda s: s.told)
        if best and best[-1].slot in SEVERAL:
            return frozenset(s.value for s in best if (s.subject, s.slot) == (best[-1].subject, best[-1].slot))
        return _answer(best)


def day(partial: str) -> date:
    return date.fromisoformat((partial + "-01-01")[:10] if len(partial) == 4 else (partial + "-01")[:10])


def _answer(notes: list[Statement]) -> frozenset[str]:
    last = notes[-1] if notes else None
    return frozenset([last.value]) if last and last.act != "end" else frozenset()


def perfect(notes: list[Statement], q: Question) -> frozenset[str]:
    mine = sorted((s for s in notes if (s.subject, s.slot) == (q.subject, q.slot)), key=lambda s: s.told)
    mine = [s for s in mine if s.source == "user"] or mine
    starts = {id(s): day(s.since) if s.since else s.told for s in mine}
    for fix in [s for s in mine if s.act == "correct" or s.insists]:
        for s in [s for s in mine if s.told < fix.told and (s.value == fix.wrong or fix.insists)]:
            starts[id(fix)] = min(starts[id(fix)], starts[id(s)])
            mine.remove(s)
    for over in [s for s in mine if s.act == "end"]:
        starts[id(over)] = day(over.until)
    mine = [s for s in mine if starts[id(s)] <= q.day]
    if q.slot in SEVERAL:
        return frozenset(s.value for s in mine)
    return _answer(sorted(mine, key=lambda s: (starts[id(s)], s.told)))


async def run(seed: int, people: int | None = None) -> list[dict]:
    w = _world(seed, people)
    rows = []
    with tempfile.TemporaryDirectory() as d:
        dated, overwrite, notes = Dated(Path(d)), Overwrite(Path(d)), Notes(Path(d))
        async with dated.client, overwrite.client:
            for s in w.statements:
                for memory in (dated, overwrite, notes):
                    await memory.write(s)
            for q in w.questions:
                replies = {name: await m.ask(q) for name, m in (("dated", dated), ("notes", notes), ("overwrite", overwrite))}
                answers = {
                    f"{name} {reader}": getattr(r, reader) for reader in ("simple", "perfect") for name, r in replies.items()
                }
                tokens = {f"{name} simple": r.tokens for name, r in replies.items()} | {
                    f"{name} perfect": r.perfect_tokens for name, r in replies.items()
                }
                rows.append({"kind": q.kind, "story": q.story, "truth": q.truth, "answers": answers, "tokens": tokens})
    return rows


def _world(seed: int, people: int | None):
    return world(seed, people=people) if people else world(seed)


def _run(job: tuple[int, int | None]) -> tuple[int, list[dict]]:
    """One world in a process of its own."""
    return len(_world(*job).statements), asyncio.run(run(*job))


def table(rows: list[dict]) -> dict:
    out: dict = {"questions": len(rows)}
    for name in rows[0]["answers"]:
        right = sum(r["answers"][name] == r["truth"] for r in rows)
        silent = sum(not r["answers"][name] and bool(r["truth"]) for r in rows)
        shares = {"right": right, "no_answer": silent, "wrong": len(rows) - right - silent}
        out[name] = {k: round(100 * n / len(rows), 1) for k, n in shares.items()}
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, default=2)
    jobs = [(seed, None) for seed in SEEDS] + [(seed, people) for people in SIZES["people"] for seed in SIZES["seeds"]]
    with ProcessPoolExecutor(parser.parse_args().workers) as pool:
        done = dict(zip(jobs, pool.map(_run, jobs), strict=True))
    by_seed = [done[seed, None][1] for seed in SEEDS]
    rows = [r for some in by_seed for r in some]
    kinds, stories = ("now", "past", "never"), [*STORIES, "asked in other words"]
    result = {
        "seeds": SEEDS,
        "statements": sum(done[seed, None][0] for seed in SEEDS),
        "all": table(rows),
        "by_kind": {k: table([r for r in rows if r["kind"] == k]) for k in kinds},
        "by_story": {s: table([r for r in rows if r["story"] == s and r["kind"] != "never"]) for s in stories},
        "right_by_seed": {n: [table(some)[n]["right"] for some in by_seed] for n in rows[0]["answers"]},
        "by_size": [
            {
                "people": people,
                "statements_each": round(statistics.mean(done[seed, people][0] for seed in SIZES["seeds"])),
                **table([r for seed in SIZES["seeds"] for r in done[seed, people][1]]),
            }
            for people in SIZES["people"]
        ],
        "tokens_returned": {
            k: {"mean": round(statistics.mean(r["tokens"][k] for r in rows)), "highest": max(r["tokens"][k] for r in rows)}
            for k in rows[0]["tokens"]
        },
    }
    path = Path(__file__).parent / "results" / "changing_facts.json"
    path.write_text(json.dumps(result, indent=2) + "\n")
    show(result)


def show(result: dict) -> None:
    names = list(result["right_by_seed"])
    print(f"{'% right':42}{'n':>5}" + "".join(f"{n:>19}" for n in names))
    groups = {"all": result["all"], **result["by_kind"], **result["by_story"]}
    for g, t in groups.items():
        print(f"{g:42}{t['questions']:>5}" + "".join(f"{t[n]['right']:>19}" for n in names))
    for t in result["by_size"]:
        size = f"{t['people']} people, {t['statements_each']} statements"
        print(f"{size:42}{t['questions']:>5}" + "".join(f"{t[n]['right']:>19}" for n in names))
    print("wrong, not just silent:", {n: result["all"][n]["wrong"] for n in names})
    print("tokens returned:", result["tokens_returned"], "\nby seed:", result["right_by_seed"])


if __name__ == "__main__":
    main()
