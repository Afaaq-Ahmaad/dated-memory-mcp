"""What is true when, worked out from what was said. A pure function with no database in it.

A slot is one subject and one attribute, such as (Sara, employer). Everything said about a slot goes
in, and each statement comes out with the day it ended and whether it holds. Because the answer is
always worked out from the whole set, it does not depend on the order in which two clients wrote.

  - A new value ends the older one on the day the new one starts. The start date decides, not the
    order of telling, so "before that she was at Acme, from January" lands in the past.
  - Unless nobody said when the other one started. "She is at Acme", heard in January, says nothing
    about November. If June brings "she has been at Globex since November", the newer word counts.
  - A statement with a stated end, or one of several at a time, ends nothing else. But a value that was told as
    true and is over later has still ended the one before it: "she left Globex" does not bring Acme back.
  - A less trusted source ends nothing that a more trusted one said. Where the two disagree about the
    same days, the less trusted one is kept as a claim. Where they agree, it is one more source.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from .dates import FOREVER, first, last

OVER = "unknown"  # it is over, and nobody said since when


@dataclass(frozen=True)
class Said:
    n: int  # the order of telling, for two that start on the same day
    value: str
    since: str
    until: str | None  # as stated: a date, OVER, or None for "still true"
    trust: int
    several: bool
    heard: str  # the day it was recorded
    since_said: bool = True  # False: `since` is only the day it was first heard
    was_open: bool = False  # it was once told as still true, whatever `until` says now
    cap: str | None = None  # an end that was already known when its cause was forgotten


@dataclass(frozen=True)
class Placed:
    ends: str | None
    claim: bool = False
    echo: int | None = None  # says nothing beyond this more trusted statement


def _after(a: Said, b: Said) -> bool:
    return (first(a.since), a.n) > (first(b.since), b.n)


def _closes(c: Said) -> bool:
    return (c.until is None or c.was_open) and not c.several


def _overruled(s: Said, others: Iterable[Said]) -> bool:
    """Heard without a start, and later somebody said what has been true since before that day."""
    return (
        not s.since_said
        and s.until is None
        and _closes(s)
        and any(
            _closes(o) and o.since_said and o.value != s.value and o.heard > s.heard and first(o.since) < first(s.since)
            for o in others
        )
    )


def _end(s: Said, closers: Iterable[Said]) -> str | None:
    """`closers` are at least as trusted as `s`."""
    if s.until and s.until != OVER:
        return s.until
    ends = [c.since for c in closers if c is not s and _after(c, s)]
    if s.cap:
        ends.append(s.cap)
    if ends:
        return min(ends, key=lambda d: (first(d), last(d)))
    return max(s.heard, s.since, key=first) if s.until == OVER else None


def _against(s: Said, s_ends: str | None, h: Said, h_ends: str | None) -> Placed | None:
    """What becomes of `s` beside `h`, which is held and more trusted. None if they do not meet."""
    same = s.value == h.value
    if s.several and h.several and not same:
        return None
    claim = Placed((s.cap or s.heard) if s.until == OVER else s.until, claim=True)
    a, b = first(s.since), first(s_ends) if s_ends else FOREVER
    c, d = first(h.since), first(h_ends) if h_ends else FOREVER
    if not (a < d and c < b) and a != c:  # the day of a change belongs to the later one
        # Nobody said when `h` began, so its first day does not show that `s` was over by then. If `s` was
        # heard no earlier, the two disagree: about what holds, or about whether it still does.
        news = s.until is None if not same else s.until is not None and not s.since_said
        unclear = news and a < c and not h.since_said and h_ends is None and s.heard >= h.heard
        return claim if unclear else None
    if not same or (s.until and h_ends is None) or b > d:
        return claim  # with the same value: it says "over" or "still true" where the other does not
    return Placed(None, echo=h.n) if a >= c else None


def settle(said: Iterable[Said]) -> dict[int, Placed]:
    said = list(said)
    out: dict[int, Placed] = {}
    held: list[Said] = []
    closers: list[Said] = []
    for level in sorted({s.trust for s in said}, reverse=True):
        mine = [s for s in said if s.trust == level]
        # First against those above, so that a claim does not end anything among its equals.
        for s in mine:
            ends = _end(s, closers)
            met = [p for h in held if (p := _against(s, ends, h, out[h.n].ends))]
            if met:
                out[s.n] = next((p for p in met if p.claim), met[0])
                agreed = [h.since for h in closers if h.value == s.value and _after(h, s)]
                if out[s.n].claim and s.until is None and _closes(s) and agreed:  # the user came to say the same
                    out[s.n] = Placed(min(agreed, key=first), claim=True)
        kept = [s for s in mine if s.n not in out]
        over = [s for s in kept if _overruled(s, held + kept)]
        closers += [s for s in kept if _closes(s) and s not in over]
        for s in kept:
            out[s.n] = Placed(s.since if s in over else _end(s, closers))
        held += kept
    return out
