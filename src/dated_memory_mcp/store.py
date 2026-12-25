"""Facts with dates and sources, in one SQLite file that several programs may open at once."""

from __future__ import annotations

import json
import os
import secrets
import sqlite3
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from .dates import first, last, partial, period
from .naming import Slot, may_be, sort_of
from .timeline import OVER, Said, settle
from .words import attribute_key, clean, concepts, key, subject_key, tokens, who

USER, ASSISTANT, OUTSIDE = 2, 1, 0
TRUST = {"user": USER, "assistant": ASSISTANT}  # every other kind of source is outside
TRUST_NAMES = {USER: "user", ASSISTANT: "assistant", OUTSIDE: "outside"}
CUT = "[forgotten]"  # in place of a sentence that also held something that was forgotten
LONGEST = {"subject": 80, "attribute": 60, "value": 300, "quote": 500, "ref": 300}
WAIT = 30  # seconds that one program waits for another to finish writing

SCHEMA = """
CREATE TABLE IF NOT EXISTS facts (
  n INTEGER PRIMARY KEY, id TEXT NOT NULL UNIQUE,
  subject TEXT NOT NULL, attribute TEXT NOT NULL, value TEXT NOT NULL,
  subject_key TEXT NOT NULL, attribute_key TEXT NOT NULL, value_key TEXT NOT NULL,
  trust INTEGER NOT NULL, several INTEGER NOT NULL,
  since TEXT NOT NULL, since_said INTEGER NOT NULL, until TEXT, was_open INTEGER NOT NULL, cap TEXT,
  ends TEXT, claim INTEGER NOT NULL DEFAULT 0, corrected_by INTEGER,
  recorded TEXT NOT NULL
) STRICT;
CREATE INDEX IF NOT EXISTS slot ON facts (subject_key, attribute_key);
-- The last line of defence: whatever the code above does, one attribute has one open value.
CREATE UNIQUE INDEX IF NOT EXISTS one_open ON facts (subject_key, attribute_key)
  WHERE ends IS NULL AND several = 0 AND claim = 0 AND corrected_by IS NULL;
CREATE TABLE IF NOT EXISTS sources (
  n INTEGER PRIMARY KEY, fact INTEGER NOT NULL REFERENCES facts (n) ON DELETE CASCADE,
  kind TEXT NOT NULL, ref TEXT, quote TEXT NOT NULL, recorded TEXT NOT NULL
) STRICT;
CREATE INDEX IF NOT EXISTS of_fact ON sources (fact);
CREATE VIRTUAL TABLE IF NOT EXISTS search USING fts5
  (subject, attribute, value, quote, tokenize = 'porter unicode61 remove_diacritics 2');
"""


class Refused(ValueError):
    """Something the caller can put right. The message says how."""


class Unsure(Exception):
    """Nothing was stored, because this may be something that is stored under another name."""

    def __init__(self, similar: Sequence[Slot]):
        super().__init__("may be stored under another name")
        self.similar = list(similar)


@dataclass(frozen=True)
class Source:
    kind: str
    quote: str
    ref: str | None = None
    recorded: str = ""


@dataclass(frozen=True)
class Fact:
    id: str
    subject: str
    attribute: str
    value: str
    since: str
    since_said: bool
    until: str | None
    until_said: bool
    status: str  # current, ended, upcoming, disputed, corrected
    trust: str
    sources: tuple[Source, ...]
    n: int = 0


@dataclass(frozen=True)
class Written:
    outcome: str  # added, changed, confirmed, past, claim, corrected
    fact: Fact
    ended: list[Fact] = field(default_factory=list)
    current: list[Fact] = field(default_factory=list)
    other_attributes: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Found:
    facts: list[Fact]
    unmatched: list[str]  # words of the question that nothing stored about its subject contains
    known: list[str]  # what is stored about the subject, when the question did not match it in full
    total: int = 0  # how many fit, also those beyond the limit
    earliest: str | None = None  # the first date on record, when the asked period lies before it
    ended: int = 0  # facts that fit the question and are over, when nothing holds now


@dataclass(frozen=True)
class Forgotten:
    facts: int
    sources: int
    mentioned_in: list[Fact]
    risen: list[Fact]  # claims that count now, because what they disputed is gone
    cut: int  # other facts that came from the same sentence. They stay, and the sentence goes there too


def default_path() -> Path:
    base = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share"
    return Path(base) / "dated-memory" / "memory.db"


class Store:
    def __init__(self, path: str | Path, *, now: Callable[[], datetime] | None = None, ceiling: str = "user"):
        self.path = Path(path).expanduser()
        self.now = now or (lambda: datetime.now().astimezone())
        self.ceiling = next(k for k, v in TRUST_NAMES.items() if v == ceiling)
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if not self.path.exists():
            os.close(os.open(self.path, os.O_CREAT | os.O_WRONLY, 0o600))
        with self._write() as db:
            for statement in SCHEMA.split(";\n"):
                if statement.strip():
                    db.execute(statement)

    # --- the file ----------------------------------------------------------
    def _open(self) -> sqlite3.Connection:
        """A connection for one call. Opening costs well under a millisecond, and nothing is then shared
        between threads or left behind when a client is killed."""
        db = sqlite3.connect(self.path, timeout=WAIT, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        # Deleted text is overwritten with zeros, not just marked as free space.
        db.execute("PRAGMA secure_delete = ON")
        # Not WAL: that keeps old pages in a second file until a checkpoint, which a reader can hold up.
        db.execute("PRAGMA journal_mode = DELETE")
        return db

    @contextmanager
    def _write(self) -> Iterator[sqlite3.Connection]:
        db = self._open()
        try:
            db.execute("BEGIN IMMEDIATE")  # wait for the other writer here, before reading anything
            try:
                yield db
                db.execute("COMMIT")
            except BaseException:
                if db.in_transaction:
                    db.execute("ROLLBACK")
                raise
        finally:
            db.close()

    @contextmanager
    def _read(self) -> Iterator[sqlite3.Connection]:
        db = self._open()
        try:
            db.execute("BEGIN")
            yield db
            db.execute("COMMIT")
        finally:
            db.close()

    # --- reading one row ----------------------------------------------------
    def _status(self, r: sqlite3.Row) -> str:
        """Worked out when asked, so that a date in the future takes effect by itself."""
        today = self.now().date()
        if r["corrected_by"] is not None:
            return "corrected"
        if r["claim"]:
            return "disputed"
        if first(r["since"]) > today:
            return "upcoming"
        return "ended" if r["ends"] and first(r["ends"]) <= today else "current"

    def _fact(self, db: sqlite3.Connection, r: sqlite3.Row) -> Fact:
        rows = db.execute("SELECT * FROM sources WHERE fact = ? ORDER BY n DESC", (r["n"],))
        return Fact(
            id=r["id"],
            subject=r["subject"],
            attribute=r["attribute"],
            value=r["value"],
            since=r["since"],
            since_said=bool(r["since_said"]),
            until=r["ends"],
            until_said=r["until"] not in (None, OVER),
            status=self._status(r),
            trust=TRUST_NAMES[r["trust"]],
            sources=tuple(Source(s["kind"], s["quote"], s["ref"], s["recorded"]) for s in rows),
            n=r["n"],
        )

    def _slot(self, db: sqlite3.Connection, subject: str, attribute: str) -> list[sqlite3.Row]:
        return db.execute(
            "SELECT * FROM facts WHERE subject_key = ? AND attribute_key = ? AND corrected_by IS NULL ORDER BY n",
            (subject, attribute),
        ).fetchall()

    def _get(self, db: sqlite3.Connection, fact_id: str) -> sqlite3.Row:
        r = db.execute("SELECT * FROM facts WHERE id = ?", (fact_id.strip(),)).fetchone()
        if r is None:
            raise Refused(f"There is no fact {fact_id[:20]!r}. Use recall or history to find the id.")
        return r

    # --- writing ------------------------------------------------------------
    def _settle(self, db: sqlite3.Connection, subject: str, attribute: str, n: int = 0) -> int:
        """Work the slot out again. Returns where statement `n` is now: with another fact, if it only repeats it."""
        rows = self._slot(db, subject, attribute)
        placed = settle(
            Said(
                n=r["n"],
                value=r["value_key"],
                since=r["since"],
                until=r["until"],
                trust=r["trust"],
                several=bool(r["several"]),
                heard=r["recorded"][:10],
                cap=r["cap"],
                was_open=bool(r["was_open"]),
                since_said=bool(r["since_said"]),
            )
            for r in rows
        )
        for m, p in placed.items():
            if p.echo is not None:
                db.execute("UPDATE sources SET fact = ? WHERE fact = ?", (p.echo, m))
                db.execute("DELETE FROM facts WHERE n = ?", (m,))
                db.execute("DELETE FROM search WHERE rowid = ?", (m,))
                self._index(db, p.echo)
                n = p.echo if m == n else n
        moved = [(p.ends, int(p.claim), m) for m, p in placed.items() if p.echo is None]
        # Those that end first, so that the unique index never sees two open values on the way.
        moved.sort(key=lambda m: m[0] is None and not m[1])
        db.executemany("UPDATE facts SET ends = ?, claim = ? WHERE n = ?", moved)
        return n

    def _index(self, db: sqlite3.Connection, n: int) -> None:
        db.execute("DELETE FROM search WHERE rowid = ?", (n,))
        db.execute(
            "INSERT INTO search (rowid, subject, attribute, value, quote) SELECT f.n, "
            "CASE f.subject_key WHEN 'user' THEN 'user' ELSE f.subject END, f.attribute || ' ' || f.attribute_key, "
            "f.value, (SELECT group_concat(quote, ' ') FROM sources WHERE fact = f.n) FROM facts f WHERE n = ?",
            (n,),
        )

    def _source(self, db: sqlite3.Connection, n: int, source: Source, recorded: str) -> None:
        same = db.execute(
            "SELECT 1 FROM sources WHERE fact = ? AND kind = ? AND ref IS ? AND quote = ?",
            (n, source.kind, source.ref, source.quote),
        ).fetchone()
        if not same:
            db.execute(
                "INSERT INTO sources (fact, kind, ref, quote, recorded) VALUES (?, ?, ?, ?, ?)",
                (n, source.kind, source.ref, source.quote, recorded),
            )

    def _checked(self, name: str, text: str) -> str:
        text = clean(text)
        if not text or (name in ("subject", "attribute") and not key(text)):
            raise Refused(f"{name} is empty.")
        if len(text) > LONGEST[name]:
            raise Refused(f"{name} has {len(text)} characters. At most {LONGEST[name]} are kept, so shorten it.")
        return text

    def _checked_source(self, source: Source) -> tuple[Source, int]:
        ref = self._checked("ref", source.ref) if source.ref and source.ref.strip() else None
        if source.kind not in TRUST and not ref:
            raise Refused("Say where it came from: the page's address, the sender or the file name, in source_ref.")
        trust = min(TRUST.get(source.kind, OUTSIDE), self.ceiling)
        return Source(source.kind, self._checked("quote", source.quote), ref), trust

    def remember(
        self,
        subject: str,
        attribute: str,
        value: str,
        source: Source,
        *,
        since: str | None = None,
        until: str | None = None,
        several: bool = False,
        is_new: bool = True,
    ) -> Written:
        """With is_new=False, a name that is close to a stored one is not taken without asking: see Unsure."""
        subject, attribute, value = (
            self._checked(k, v) for k, v in (("subject", subject), ("attribute", attribute), ("value", value))
        )
        source, trust = self._checked_source(source)
        since = partial(since) if since else None
        until = OVER if until and until.strip().lower() == OVER else partial(until) if until else None
        now = self.now().isoformat(timespec="seconds")
        since_said = since is not None
        # Something that is over by a known day began before it, whenever that was.
        since = since or min(now[:10], until or now[:10], key=lambda d: first(d) if d != OVER else date.max)
        if until and until != OVER and last(until) < first(since):
            raise Refused(f"It cannot end ({until}) before it began ({since}).")
        s, a, v = subject_key(subject), attribute_key(attribute), key(value) or value

        with self._write() as db:
            before = {r["n"]: r for r in self._slot(db, s, a)}
            others = self._others(db, s) if not before else []
            if not before and not is_new:
                self._ask(db, subject, attribute, value, source.quote, now[:10])
            n = self._same(before.values(), v, trust, since, since_said, until)
            new = n is None
            if n is None:
                if before:  # one attribute, one name for it
                    subject, attribute = next(iter(before.values()))["subject"], next(iter(before.values()))["attribute"]
                n = db.execute(
                    "INSERT INTO facts (id, subject, attribute, value, subject_key, attribute_key, value_key, trust, "
                    "several, since, since_said, until, was_open, claim, recorded) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,1,?)",
                    (
                        _new_id(db),
                        subject,
                        attribute,
                        value,
                        s,
                        a,
                        v,
                        trust,
                        several,
                        since,
                        since_said,
                        until,
                        until is None,
                        now,
                    ),
                ).lastrowid
                assert n is not None
            else:
                self._refine(db, before[n], since if since_said else None, until, now[:10])
            self._source(db, n, source, now)
            self._index(db, n)
            n = self._settle(db, s, a, n)
            after = {r["n"]: r for r in self._slot(db, s, a)}
            fact = self._fact(db, after[n])
            ended = [
                self._fact(db, r)
                for m, r in after.items()
                if m != n and m in before and r["ends"] and r["ends"] != before[m]["ends"] and not r["claim"]
            ]
            current = [f for m, r in after.items() if m != n and (f := self._fact(db, r)).status == "current"]
            if fact.status == "disputed":
                outcome = "claim"
            elif not new or n in before:
                outcome = "confirmed"
            elif fact.status == "ended":
                outcome = "past"
            else:
                outcome = "changed" if ended else "added"
            return Written(outcome, fact, ended, current, others)

    def _same(self, rows, value: str, trust: int, since: str, since_said: bool, until: str | None) -> int | None:
        """The row that this statement repeats, if there is one. The same value with another stated start is not
        a repetition but a period of its own, whichever of the two is told first."""
        c, d = first(since), last(until) if until and until != OVER else date.max
        for r in rows:
            if r["value_key"] != value or r["trust"] != trust:
                continue
            a, b = first(r["since"]), last(r["ends"]) if r["ends"] else date.max
            if since_said and r["since_said"]:
                same = since.startswith(r["since"]) or r["since"].startswith(since)  # 2026 and 2026-03
            elif since_said or until:
                same = c <= b and (a <= d or not r["since_said"])
            else:  # "she is at Acme": the same as before if that still holds
                same = a <= c and (r["ends"] is None or first(r["ends"]) > c)
            if same:
                return r["n"]
        return None

    def _refine(self, db: sqlite3.Connection, r: sqlite3.Row, since: str | None, until: str | None, today: str) -> None:
        """The same value again, with a date that was missing or is more exact."""
        start = since if since and (not r["since_said"] or len(since) > len(r["since"])) else r["since"]
        said = int(bool(since) or r["since_said"])
        if until and until != OVER and last(until) < first(start):
            if said:
                raise Refused(f"It cannot end ({until}) before it began ({start}).")
            start = until  # it was only known to be true by then
        # Over, and nobody said since when: all that is known is that it was over by today.
        cap = r["cap"] or (today if until == OVER and r["until"] is None else None)
        db.execute(
            "UPDATE facts SET since = ?, since_said = ?, until = ?, was_open = ?, cap = ? WHERE n = ?",
            (start, said, until or r["until"], r["was_open"] or until is None, cap, r["n"]),
        )

    def _others(self, db: sqlite3.Connection, s: str) -> list[str]:
        """The attributes that are stored for this subject, latest first."""
        return [
            r[0]
            for r in db.execute(
                "SELECT attribute FROM facts WHERE subject_key = ? AND corrected_by IS NULL GROUP BY attribute_key "
                "ORDER BY max(n) DESC LIMIT 12",
                (s,),
            )
        ]

    def _ask(self, db: sqlite3.Connection, subject: str, attribute: str, value: str, quote: str, today: str) -> None:
        """See naming.py. Of each attribute, what holds now, or else what was told last."""
        slots: dict[tuple[str, str], Slot] = {}
        told = db.execute(
            "SELECT f.*, (SELECT json_group_array(quote) FROM sources WHERE fact = f.n) AS quotes FROM facts f "
            "WHERE corrected_by IS NULL AND claim = 0 ORDER BY ends IS NULL DESC, n DESC"
        )
        for r in told:
            slot = Slot(r["subject"], r["attribute"], r["value"], tuple(json.loads(r["quotes"])), r["recorded"][:10] >= today)
            slots.setdefault(_slot(r), slot)
        if similar := may_be(subject, attribute, value, quote, slots.values()):
            raise Unsure(similar[:5])

    def correct(
        self,
        fact_id: str,
        source: Source,
        *,
        value: str | None = None,
        since: str | None = None,
        until: str | None = None,
    ) -> Written:
        """It was recorded wrongly and was never true. The wrong version stays only in the history."""
        if not (value or since or until):
            raise Refused("Say what is right: a value, since or until. To remove the fact, use forget.")
        source, trust = self._checked_source(source)
        now = self.now().isoformat(timespec="seconds")
        with self._write() as db:
            old = self._get(db, fact_id)
            if old["corrected_by"] is not None:
                raise Refused(f"Fact {fact_id} was already corrected. Use history to find the version that counts.")
            if trust < old["trust"]:
                raise Refused(
                    f"Fact {fact_id} came from the {TRUST_NAMES[old['trust']]}, and this source is less trusted, so nothing "
                    "was changed. Use remember to keep it beside the fact as a claim, or ask the user."
                )
            value = str(self._checked("value", value) if value else old["value"])
            told = db.execute("SELECT quote FROM sources WHERE fact = ?", (old["n"],)).fetchall()
            if key(value) != old["value_key"] and key(source.quote) in {key(q) for (q,) in told}:
                if f" {key(value)} " not in f" {key(source.quote)} ":
                    raise Refused("Nothing was changed. This is the sentence that was wrong. Quote the one that corrects it.")
            new_since = partial(since) if since else old["since"]
            new_until = (OVER if until.strip().lower() == OVER else partial(until)) if until else old["until"]
            if new_until and new_until != OVER and last(new_until) < first(new_since):
                raise Refused(f"It cannot end ({new_until}) before it began ({new_since}).")
            before = {r["n"]: r["ends"] for r in self._slot(db, old["subject_key"], old["attribute_key"])}
            n = db.execute(
                "INSERT INTO facts (id, subject, attribute, value, subject_key, attribute_key, value_key, trust, several, "
                "since, since_said, until, was_open, cap, claim, recorded) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,1,?)",
                (_new_id(db), old["subject"], old["attribute"], value, old["subject_key"], old["attribute_key"],
                 key(value) or value, trust, old["several"], new_since, 1 if since else old["since_said"], new_until,
                 old["was_open"], old["cap"], now),
            ).lastrowid  # fmt: skip
            assert n is not None
            db.execute("UPDATE facts SET corrected_by = ? WHERE n = ?", (n, old["n"]))
            db.execute("DELETE FROM search WHERE rowid = ?", (old["n"],))
            self._source(db, n, source, now)
            self._index(db, n)
            self._settle(db, old["subject_key"], old["attribute_key"])
            after = {r["n"]: r for r in self._slot(db, old["subject_key"], old["attribute_key"])}
            ended = [self._fact(db, r) for m, r in after.items() if m in before and r["ends"] != before[m] and r["ends"]]
            current = [f for m, r in after.items() if m != n and (f := self._fact(db, r)).status == "current"]
            return Written("corrected", self._fact(db, after[n]), ended, current)

    def forget(self, fact_ids: Sequence[str] = (), subject: str | None = None) -> Forgotten:
        """Remove facts with their sentences, their wrong earlier versions, and the same value told again by
        another source. The dates they gave to their neighbours stay, so an old value does not come back."""
        with self._write() as db:
            if subject:
                rows = db.execute("SELECT * FROM facts WHERE subject_key = ?", (subject_key(subject),)).fetchall()
                if not rows:
                    raise Refused(f"Nothing is stored about {clean(subject)[:80]!r}.")
            else:
                rows = [self._get(db, i) for i in dict.fromkeys(fact_ids)]
            gone: dict[int, sqlite3.Row] = {}
            while rows:
                r = rows.pop()
                if r["n"] in gone:
                    continue
                if r["trust"] > self.ceiling:
                    raise Refused(
                        f"Fact {r['id']} came from the {TRUST_NAMES[r['trust']]}. This server was started with "
                        f"--max-trust {TRUST_NAMES[self.ceiling]} and cannot remove it. Nothing was removed."
                    )
                gone[r["n"]] = r
                rows += db.execute(
                    "SELECT * FROM facts WHERE corrected_by = ? OR (subject_key = ? AND attribute_key = ? AND value_key = ?)",
                    (r["n"], r["subject_key"], r["attribute_key"], r["value_key"]),
                )
            slots = {(r["subject_key"], r["attribute_key"]) for r in gone.values()}
            claims = {r["n"] for s, a in slots for r in self._slot(db, s, a) if r["claim"]}
            for s, a in slots:
                db.execute(
                    "UPDATE facts SET cap = ends WHERE subject_key = ? AND attribute_key = ? AND claim = 0 "
                    "AND ends IS NOT NULL AND (until IS NULL OR until = ?)",
                    (s, a, OVER),
                )
            marks = ",".join("?" * len(gone))
            told = db.execute(f"SELECT count(*) FROM sources WHERE fact IN ({marks})", tuple(gone)).fetchone()[0]
            cut = self._cut(db, gone)
            db.execute(f"DELETE FROM facts WHERE n IN ({marks})", tuple(gone))  # its sources go with it
            db.execute(f"DELETE FROM search WHERE rowid IN ({marks})", tuple(gone))
            for s, a in slots:
                self._settle(db, s, a)
            # The search index keeps the words of deleted rows until it is written again.
            db.execute("INSERT INTO search (search) VALUES ('rebuild')")
            left = self._mentions(db, list(gone.values()), subject)
            risen = [self._fact(db, r) for s, a in slots for r in self._slot(db, s, a) if r["n"] in claims and not r["claim"]]
        return Forgotten(len(gone), told, left, risen, len(cut))

    def _cut(self, db: sqlite3.Connection, gone: dict[int, sqlite3.Row]) -> set[int]:
        """People say several things in one sentence. The other facts from it stay, without the sentence."""
        sources = db.execute("SELECT n, fact, quote, recorded FROM sources").fetchall()
        lost = [
            (f" {key(q['quote'])} ", f" {gone[q['fact']]['value_key']} ", q["recorded"][:10])
            for q in sources
            if q["fact"] in gone
        ]
        cut = set()
        for q in sources:
            text = f" {key(q['quote'])} "
            if q["fact"] not in gone and any(
                text in quote or quote in text or (value in text and q["recorded"][:10] == day) for quote, value, day in lost
            ):
                db.execute("UPDATE sources SET quote = ? WHERE n = ?", (CUT, q["n"]))
                cut.add(q["fact"])
        for n in cut:
            if not db.execute("SELECT corrected_by FROM facts WHERE n = ?", (n,)).fetchone()[0]:
                self._index(db, n)
        return cut

    def _mentions(self, db: sqlite3.Connection, gone: list[sqlite3.Row], subject: str | None) -> list[Fact]:
        """Other facts whose words still name what was forgotten: "left Acme for Globex"."""
        names = {subject_key(subject)} - {"user"} if subject else {r["value_key"] for r in gone}
        names = {f" {n} " for n in names if len(n) > 2}
        out = []
        for r in db.execute("SELECT * FROM facts ORDER BY n DESC").fetchall():
            f = self._fact(db, r)
            text = " ".join([f.subject, f.value, *(s.quote for s in f.sources)])
            if any(n in f" {key(text)} " for n in names):
                out.append(f)
        return out[:10]

    # --- finding ------------------------------------------------------------
    def history(self, subject: str, attribute: str | None = None) -> list[Fact]:
        """Everything ever recorded, newest period first, with claims and corrected mistakes."""
        with self._read() as db:
            rows = db.execute(
                "SELECT * FROM facts WHERE subject_key = ? AND (? IS NULL OR attribute_key = ?)",
                (subject_key(subject), attribute, attribute_key(attribute) if attribute else None),
            ).fetchall()
            facts = [self._fact(db, r) for r in rows]
        return sorted(facts, key=lambda f: (first(f.since), f.n), reverse=True)

    def attributes(self, subject: str) -> list[str]:
        with self._read() as db:
            return self._others(db, subject_key(subject))

    def recall(self, query: str = "", *, about: str | None = None, when: str = "now", limit: int = 50) -> Found:
        """Facts that answer the question for that time, best first. Nothing, rather than something about
        the right person and the wrong matter."""
        when = when.strip().lower() or "now"
        days = None if when in ("now", "any") else period(when)
        with self._read() as db:
            rows = {r["n"]: r for r in db.execute("SELECT * FROM facts WHERE corrected_by IS NULL")}
            ranked, unmatched, known = self._ranked(db, rows, query, about)
            if when == "now":
                here = self._now({n: rows[n] for n in ranked})
            elif days:
                here = {n for n in ranked if _covers(rows[n], *days)}
            else:
                here = set(ranked)
            best: dict[tuple, float] = {}
            for n, score in ranked.items():
                best[_slot(rows[n])] = max(best.get(_slot(rows[n]), 0), round(score, 3))

            def order(n: int):
                """The best attribute first. A claim comes right after what it disputes. Without a question
                there is no best, and the newest comes first."""
                r, day = rows[n], -first(rows[n]["since"]).toordinal()
                return -best[_slot(r)], 0 if best[_slot(r)] else day, _slot(r), r["claim"], day, -n

            facts = [self._fact(db, rows[n]) for n in sorted(here, key=order)[:limit]]
        starts = [rows[n]["since"] for n in ranked if not rows[n]["claim"]]
        start = min(starts, key=first) if starts else None
        return Found(
            facts,
            unmatched,
            known if unmatched or not here else [],
            total=len(here),
            earliest=start if start and days and not here and first(start) > days[1] else None,
            ended=len(ranked) if when == "now" and not here else 0,
        )

    def _now(self, rows: dict[int, sqlite3.Row]) -> set[int]:
        """What holds today, with the claims that say something else about today: another value, or that it
        is over."""
        today = self.now().date()
        current = {n for n, r in rows.items() if self._status(r) == "current"}
        values = {(*_slot(rows[n]), rows[n]["value_key"]) for n in current}
        claims = {n: r for n, r in rows.items() if r["claim"]}
        other = {n for n, r in claims.items() if not r["ends"] or first(r["ends"]) > today}
        over = {n for n, r in claims.items() if r["until"] and (*_slot(r), r["value_key"]) in values}
        return current | other | over

    def _ranked(self, db, rows, query, about) -> tuple[dict[int, float], list[str], list[str]]:
        """Facts of the attributes that fit the question best, for all times, with their scores."""
        asked = [(c, self._hits(db, c)) for c in concepts(query)]
        if about:
            named: set[str] | None = {subject_key(about)}
            used, also = set(tokens(about)), set()
        else:
            hits = {c[0]: h for c, h in asked}
            named, used, also = who(query, {r["subject_key"] for r in rows.values()}, lambda w: bool(hits.get(w)))
        what = [(c[0], h) for c, h in asked if c[0] not in used]
        unmatched = [w for w, h in what if not h]
        theirs = {n for n, r in rows.items() if named is None or r["subject_key"] in named}
        if used and any(sort_of(rows[n]["subject"]) == "thing" for n in theirs):
            # "allotment neighbour" is about the allotment, and may be stored as the user's allotment neighbour.
            theirs |= set(rows).intersection(*(h for c, h in asked if c[0] in used))
        found = self._best(rows, theirs, what)
        if not found and named:  # not said about them. Is it said of somebody else that has to do with them?
            theirs = set(rows).intersection(*(h for c, h in asked if c[0] in used)) if used else set()
            found = self._best(rows, theirs, what)
        if not found and also:  # "Leopold Benedikta conductor": one is a stranger, but what is held of the other helps
            theirs = {n for c, h in asked if c[0] in also for n in h}
            rest = [(w, h) for w, h in what if w not in also]
            found = self._best(rows, theirs, rest) or ({} if any(h for _, h in rest) else dict.fromkeys(theirs, 0.0))
        known: dict[str, str] = {}
        for n in sorted(rows, reverse=True) if named else ():
            if rows[n]["subject_key"] in named:
                known.setdefault(rows[n]["attribute_key"], rows[n]["attribute"])
        return found, unmatched, list(known.values())[:12]

    def _best(self, rows, among: set[int], what: list[tuple[str, dict[int, float]]]) -> dict[int, float]:
        """All facts of the slots in which one fact has the most words of the question. Whole slots, because
        "does she still work at Acme" is answered by where she works now."""
        if not what:
            return dict.fromkeys(among, 0.0)
        words = {n: sum(n in h for _, h in what) for n in among}
        most: dict[tuple, int] = {}
        for n, count in words.items():
            most[_slot(rows[n])] = max(most.get(_slot(rows[n]), 0), count)
        top = max(most.values(), default=0)
        if not top:
            return {}
        return {
            n: sum(h.get(n, 0.0) for _, h in what) * (1.0 if rows[n]["trust"] else 0.7)
            for n in among
            if most[_slot(rows[n])] == top
        }

    def _hits(self, db: sqlite3.Connection, names: list[str]) -> dict[int, float]:
        match = " OR ".join('"' + n.replace('"', "") + '"' for n in names)
        found = db.execute("SELECT rowid, -bm25(search, 3, 4, 2, 1) FROM search WHERE search MATCH ?", (match,))
        # In a small store a common word has almost no weight, or a negative one. It still counts as found, and
        # for more if the fact itself has it and not only its sentence, which may be about other things as well.
        weights = {n: max(score, 0.01) for n, score in found}
        for (n,) in db.execute("SELECT rowid FROM search WHERE search MATCH ?", (f"{{attribute value}} : ({match})",)):
            weights[n] += 0.05
        return weights


def _slot(r: sqlite3.Row) -> tuple[str, str]:
    return r["subject_key"], r["attribute_key"]


def _covers(r: sqlite3.Row, a: date, b: date) -> bool:
    return first(r["since"]) <= b and (r["ends"] is None or last(r["ends"]) >= a)


def _new_id(db: sqlite3.Connection) -> str:
    """Short, because a model has to copy it. Short ones clash now and then, so look first."""
    while True:
        new = "f" + "".join(secrets.choice("23456789abcdefghjkmnpqrstuvwxyz") for _ in range(6))
        if not db.execute("SELECT 1 FROM facts WHERE id = ?", (new,)).fetchone():
            return new
