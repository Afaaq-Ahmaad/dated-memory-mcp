"""Dates as people say them: a day, a month or a year, kept as precisely as they were given.

"2026-03" is stored as "2026-03", not as the first of March. `first` and `last` give the days it
could mean, and a period covers another when those days overlap.
"""

from __future__ import annotations

import re
from calendar import monthrange
from datetime import date

FOREVER = date.max
_SHAPE = re.compile(r"(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?")


class BadDate(ValueError):
    pass


def partial(text: str) -> str:
    """Check a date and return it as YYYY, YYYY-MM or YYYY-MM-DD."""
    text = text.strip()
    m = _SHAPE.fullmatch(text)
    if m:
        try:
            date(int(m[1]), int(m[2] or 1), int(m[3] or 1))
            return text
        except ValueError:
            pass
    raise BadDate(f"{text[:40]!r} is not a date. Write 2026-03-14, 2026-03 or 2026.")


def first(text: str) -> date:
    return date.fromisoformat(text + "-01-01"[len(text) - 4 :])


def last(text: str) -> date:
    start = first(text)
    if len(text) == 4:
        return start.replace(month=12, day=31)
    return start.replace(day=monthrange(start.year, start.month)[1]) if len(text) == 7 else start


def period(text: str) -> tuple[date, date]:
    """The days meant by "2026", "2026-03", "2026-03-14" or "2026-03..2026-06"."""
    start, dots, end = text.partition("..")
    a = partial(start)
    b = partial(end) if dots else a
    if last(b) < first(a):
        raise BadDate(f"{text[:40]!r} ends before it begins.")
    return first(a), last(b)
