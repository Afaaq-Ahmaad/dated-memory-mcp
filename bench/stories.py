"""Invented people whose facts change, what was said about them, and what was really true.

Every story writes down two things separately: the statements (what the memory gets to hear) and the
truth (periods, which only the scoring sees). Some stories are told well. Others go wrong in ways that
really happen: a date nobody gave, an attribute under another name, a page that was right after all.
"""

from __future__ import annotations

import random
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta

START, NOW = date(2025, 1, 6), date(2026, 1, 15)
FIRST = "Amara Bela Chidi Dorit Emeka Farah Goran Hanae Ilse Jorge Keiko Lamar Mirela Nadir Oksana Pavel Quim Rosalind Soren Tamsin".split()
LAST = "Abara Brandt Castell Dvorak Eklund Fontaine Greer Halloran Ibarra Jansen Kovac Lindqvist Moreau Nakata Oduya".split()


@dataclass(frozen=True)
class Attribute:
    name: str
    values: tuple[str, ...]
    says: str  # present tense
    asks: str
    asks_oddly: str  # a fair question that shares no word with what is stored
    synonym: str | None = None  # another name, which words.py knows
    unknown_name: str | None = None  # another name, which it does not

    @property
    def names(self) -> set[str | None]:
        return {self.name, self.synonym, self.unknown_name}


ONE = (
    Attribute("employer", ("Norvane", "Tellmark", "Oakhurst Labs", "Pellworks", "Quillon", "Brightmoor"), "{s} works at {v}", "Where does {s} work?", "Who pays {s} every month?", "works at", "firm"),
    Attribute("home city", ("Galway", "Turin", "Leipzig", "Porto", "Malmo", "Utrecht"), "{s} lives in {v}", "Which city does {s} live in?", "Where would I post a parcel for {s}?", "lives in", "whereabouts"),
    Attribute("manager", ("Ruth Okafor", "Liam Pike", "Dana Wu", "Omar Said", "Ines Roche", "Karl Voss"), "{s} reports to {v}", "Who is {s}'s manager?", "Who signs off {s}'s leave?", "reports to", "team lead"),
    Attribute("car", ("a green Fiat", "a white Skoda", "an old Volvo", "a red Kia", "a blue Seat", "a grey Opel"), "{s} drives {v} as their car", "Which car does {s} drive?", "What does {s} park outside?", None, "vehicle"),
    Attribute("desk", ("B12", "C40", "A07", "D33", "F18", "E21"), "{s} sits at desk {v}", "Which desk is {s} at?", "Where in the building is {s}?", None, "seat"),
    Attribute("project status", ("on hold", "in review", "blocked", "on track", "at risk", "shipped"), "{s}'s project status is {v}", "What is the status of {s}'s project?", "How is {s}'s work going?", None, "phase"),
)  # fmt: skip
MANY = (
    Attribute("allergy", ("peanuts", "latex", "shellfish", "penicillin", "pollen", "kiwi"), "{s} has an allergy to {v}", "Which allergy does {s} have?", "What must {s} avoid at lunch?"),
    Attribute("language", ("Irish", "Tamil", "Basque", "Danish", "Yoruba", "Czech"), "{s} speaks the language {v}", "Which language does {s} speak?", "In what tongue can I greet {s}?"),
)  # fmt: skip
SLOTS = {name: a.name for a in (*ONE, *MANY) for name in a.names if name}
SIDE = (
    "{s} brought cake to the meeting.",
    "{s} asked about the train to the airport.",
    "{s} liked the talk on beekeeping.",
    "{s} was off sick that day.",
    "{s} wants the window seat on the bus.",
)


@dataclass(frozen=True)
class Statement:
    subject: str
    attribute: str  # as the writing agent names it
    slot: str  # what it is really about
    value: str
    told: date
    sentence: str
    act: str = "remember"  # or: correct (value was wrong before), end (value no longer holds)
    since: str | None = None
    until: str | None = None
    several: bool = False
    source: str = "user"
    wrong: str = ""  # for correct: the value that was wrong
    insists: bool = False  # it says how things are now, against an older statement


@dataclass(frozen=True)
class Question:
    subject: str
    slot: str
    text: str
    when: str  # now, or a month
    day: date
    truth: frozenset[str]
    kind: str  # now, past, never
    story: str


@dataclass
class World:
    statements: list[Statement] = field(default_factory=list)
    questions: list[Question] = field(default_factory=list)


Truth = list[tuple[str, date, date | None]]


def month(d: date) -> str:
    return f"{d:%Y-%m}"


def spoken(d: date) -> str:
    return f"{d:%B %Y}"


def begin(d: date) -> date:
    return d.replace(day=1)


class Teller:
    """Builds one story about one attribute of one person."""

    def __init__(self, rng: random.Random, s: str, a: Attribute):
        self.rng, self.s, self.a = rng, s, a
        self.values = rng.sample(a.values, len(a.values))
        self.said: list[Statement] = []
        self.truth: Truth = []

    def day(self, low: int, high: int) -> date:
        """A day in one of these months of 2025, counted from 1."""
        return max(START, date(2025, self.rng.randint(low, high), self.rng.randint(1, 28)))

    def tell(self, told: date, v: str, sentence: str = "", **more) -> None:
        sentence = sentence or self.a.says.format(s=self.s, v=v) + "."
        name = more.pop("attribute", self.a.name)
        self.said.append(Statement(self.s, name, self.a.name, v, told, sentence, **more))

    def held(self, v: str, a: date, b: date | None = None) -> None:
        self.truth.append((v, a, b))


def steady(t: Teller) -> None:
    d = t.day(1, 3)
    t.tell(d, t.values[0])
    t.held(t.values[0], d)
    if t.rng.random() < 0.5:  # said again later
        t.tell(t.day(6, 9), t.values[0], "Still true: " + t.a.says.format(s=t.s, v=t.values[0]) + ".")


def changes(t: Teller, times: int = 3, **later) -> None:
    """Told on the day it happens, without a date."""
    days = sorted(t.rng.sample(range(1, 340), times))
    dates = [START + timedelta(days=n) for n in days]
    for i, d in enumerate(dates):
        v = t.values[i % len(t.values)]
        t.tell(d, v, ("From today: " if i else "") + t.a.says.format(s=t.s, v=v) + ".", **(later if i else {}))
        t.held(v, d, dates[i + 1] if i + 1 < times else None)


def often(t: Teller) -> None:
    changes(t, 26)


def told_late(t: Teller) -> None:
    a, b = t.day(1, 2), begin(t.day(4, 6))
    t.tell(a, t.values[0])
    t.tell(t.day(8, 11), t.values[1], f"Since {spoken(b)}, {t.a.says.format(s=t.s, v=t.values[1])}.", since=month(b))
    t.held(t.values[0], a, b)
    t.held(t.values[1], b)


def past_told_later(t: Teller) -> None:
    b, a = begin(t.day(5, 6)), begin(t.day(1, 2))
    t.tell(b + timedelta(days=3), t.values[1], f"Since {spoken(b)}, {t.a.says.format(s=t.s, v=t.values[1])}.", since=month(b))
    before = f"Before that, from {spoken(a)} to {spoken(b)}, it was different: {t.a.says.format(s=t.s, v=t.values[0])}."
    t.tell(t.day(8, 11), t.values[0], before, since=month(a), until=month(b))
    t.held(t.values[0], a, b)
    t.held(t.values[1], b)


def ended(t: Teller) -> None:
    a, b = t.day(1, 3), begin(t.day(6, 8))
    t.tell(a, t.values[0])
    over = f"That ended in {spoken(b)}, with nothing new yet: {t.a.says.format(s=t.s, v=t.values[0])}, but no longer."
    t.tell(b + timedelta(days=t.rng.randint(2, 40)), t.values[0], over, act="end", until=month(b))
    t.held(t.values[0], a, b)


def announced(t: Teller) -> None:
    a, b = t.day(1, 3), begin(t.day(8, 11))
    t.tell(a, t.values[0])
    ahead = f"From {spoken(b)} on, and not before, {t.a.says.format(s=t.s, v=t.values[1])}."
    t.tell(t.day(4, 6), t.values[1], ahead, since=month(b))
    t.held(t.values[0], a, b)
    t.held(t.values[1], b)


def corrected(t: Teller) -> None:
    a = t.day(1, 3)
    t.tell(a, t.values[0])
    fix = f"I got that wrong, it was never so. {t.a.says.format(s=t.s, v=t.values[1])}."
    t.tell(t.day(5, 9), t.values[1], fix, act="correct", wrong=t.values[0])
    t.held(t.values[1], a)


def page_is_wrong(t: Teller) -> None:
    a = t.day(1, 3)
    t.tell(a, t.values[0])
    t.tell(t.day(5, 10), t.values[1], source="web")
    t.held(t.values[0], a)


def several(t: Teller, flag: bool = True) -> None:
    for i, d in enumerate(sorted((t.day(1, 3), t.day(4, 6), t.day(7, 9)))):
        t.tell(d, t.values[i], several=flag)
        t.held(t.values[i], d)


def renamed_synonym(t: Teller) -> None:
    changes(t, 2, attribute=t.a.synonym)


# --- told badly, or in a way that this design gets wrong ---------------------


def renamed_unknown(t: Teller) -> None:
    changes(t, 2, attribute=t.a.unknown_name)


def forgot_several(t: Teller) -> None:
    several(t, flag=False)


def nobody_said_when(t: Teller) -> None:
    """It changed in spring, and came up in autumn without a date."""
    a, b = t.day(1, 2), begin(t.day(4, 5))
    t.tell(a, t.values[0])
    t.tell(t.day(9, 11), t.values[1])
    t.held(t.values[0], a, b)
    t.held(t.values[1], b)


def page_is_right(t: Teller) -> None:
    a, b = t.day(1, 3), t.day(5, 10)
    t.tell(a, t.values[0])
    t.tell(b, t.values[1], source="web")
    t.held(t.values[0], a, b)
    t.held(t.values[1], b)


def older_than_thought(t: Teller) -> None:
    """The second statement is right for the whole time, and starts before the first was even heard."""
    a = t.day(2, 4)
    t.tell(a, t.values[0])
    always = f"In fact {t.a.says.format(s=t.s, v=t.values[1])}, and has since 2023."
    t.tell(t.day(6, 10), t.values[1], always, since="2023", insists=True)
    t.held(t.values[1], date(2023, 1, 1))


Story = Callable[[Teller], None]
STORIES: dict[str, tuple[Story, tuple[Attribute, ...]]] = {
    "never changes": (steady, ONE),
    "changes, told the same day": (changes, ONE),
    "changes every two weeks": (often, ONE[-1:]),
    "change told months later, with its date": (told_late, ONE),
    "earlier value told afterwards": (past_told_later, ONE),
    "ends with nothing after it": (ended, ONE),
    "change announced ahead": (announced, ONE),
    "recorded wrongly, then corrected": (corrected, ONE),
    "a web page is wrong": (page_is_wrong, ONE),
    "several at a time": (several, MANY),
    "attribute renamed, a known synonym": (renamed_synonym, ONE[:3]),
    "attribute renamed, an unknown name": (renamed_unknown, ONE),
    "several at a time, flag forgotten": (forgot_several, MANY),
    "change told late, without its date": (nobody_said_when, ONE),
    "a web page is right": (page_is_right, ONE),
    "a new start before the old one": (older_than_thought, ONE),
}


def world(seed: int, people: int = 24) -> World:
    rng = random.Random(seed)
    names = rng.sample([f"{a} {b}" for a in FIRST for b in LAST], people + 4)
    strangers, names = names[:4], names[4:]
    out, kinds = World(), list(STORIES)
    for i, s in enumerate(names):
        # Each kind of story comes equally often. One person has several, about different attributes.
        used: set[str] = set()
        for j in range(4):
            kind = kinds[(i * 4 + j) % len(kinds)]
            tell, attributes = STORIES[kind]
            free = [a for a in attributes if a.name not in used]
            if not free:
                continue
            a = rng.choice(free)
            used.add(a.name)
            t = Teller(rng, s, a)
            tell(t)
            out.statements += t.said
            _ask(rng, out, t, kind)
        for _ in range(3):
            line = rng.choice(SIDE).format(s=s)
            told = START + timedelta(days=rng.randint(0, 340))
            out.statements.append(
                Statement(s, "seen", "side", line.removeprefix(s + " ").rstrip("."), told, line, several=True)
            )
        missing = rng.choice([a for a in (*ONE, *MANY) if a.name not in used])
        out.questions.append(
            Question(s, missing.name, missing.asks.format(s=s), "now", NOW, frozenset(), "never", "not said about this person")
        )
    for s in strangers:
        a = rng.choice(ONE)
        out.questions.append(
            Question(s, a.name, a.asks.format(s=s), "now", NOW, frozenset(), "never", "a person never mentioned")
        )
    out.statements.sort(key=lambda x: x.told)
    return out


def _ask(rng: random.Random, out: World, t: Teller, story: str) -> None:
    def true_on(d: date) -> frozenset[str]:
        return frozenset(v for v, a, b in t.truth if a <= d and (b is None or d < b))

    text = t.a.asks.format(s=t.s)
    out.questions.append(Question(t.s, t.a.name, text, "now", NOW, true_on(NOW), "now", story))
    # A month in which nothing changed and about which something was said.
    edges = {month(d) for _, a, b in t.truth for d in (a, b) if d}
    known = min(max(a, START) for _, a, _ in t.truth)
    calm = [date(2025, m, 15) for m in range(1, 13) if date(2025, m, 1) > known and f"2025-{m:02}" not in edges]
    for d in rng.sample(calm, min(2, len(calm))):
        out.questions.append(Question(t.s, t.a.name, text, month(d), d, true_on(d), "past", story))
    if rng.random() < 0.25:
        d = date(2022, 6, 15)
        out.questions.append(Question(t.s, t.a.name, text, month(d), d, frozenset(), "never", "a time before the first record"))
    if rng.random() < 0.25:
        odd = t.a.asks_oddly.format(s=t.s)
        out.questions.append(Question(t.s, t.a.name, odd, "now", NOW, true_on(NOW), "now", "asked in other words"))
