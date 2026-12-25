"""May this new entry be something that is already stored under another name? A pure function, no database in it.

The same thing under two names is the one mistake that nothing later can repair: the old value would stay current.
Guessing would be worse, because a wrong guess ends a true fact. So each sign leads to a question to the caller.

  the same subject      a close attribute name (launch, launch date), a word that both attributes share (physio day,
                        physio appointment), or a sentence with the value that is held under the other name
                        ("Tomas took over from Priya")
  another subject       a close subject name (Heron, Heron project), a sentence that joins the two ("my brother
                        Callum"), or the same matter under something that has no name of its own: the closing time of
                        the bookshop, and the shop closing time of the user. For a new thing that is only described
                        also a shared word or value: "Saturday shift", and the Saturday cover of the bookshop

Two people with names of their own are never taken for one, however alike the facts about them are.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

from .words import KIN, STOP, alike, attribute_key, key, subject_key, tokens

# Words that say what sort of value it is, and not what it is about.
GENERIC = frozenset(
    """date day time name number status state type kind place place location details info information note notes new
    old current main own first second start end list plan plans person people""".split()
)
_NOT_A_NAME = re.compile(r"^(?:The|My|Our|User\W?s?)\b|\b(?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)days?\b")
FEW = 3  # a matter that more subjects than this have, such as an employer, says nothing


@dataclass(frozen=True)
class Slot:
    """One attribute of one subject, with what is held there now."""

    subject: str
    attribute: str
    value: str
    quotes: tuple[str, ...] = ()
    today: bool = False  # told today. One sentence can hold two facts, so the weaker signs do not count


def may_be(subject: str, attribute: str, value: str, quote: str, slots: Iterable[Slot]) -> list[Slot]:
    slots = list(slots)
    s = subject_key(subject)
    mine = [x for x in slots if subject_key(x.subject) == s]
    others = [x for x in slots if subject_key(x.subject) != s]
    if found := _same_subject(attribute, quote, mine):
        return found
    if not mine:
        close = set(alike(subject, list(dict.fromkeys(x.subject for x in others)), proper_names=True))
        close |= {x.subject for x in others if _joined(subject, x.subject, (quote, *x.quotes))}
        if close:
            theirs = [x for x in others if x.subject in close]
            return _same_subject(attribute, quote, theirs) or list(
                {subject_key(x.subject): x for x in reversed(theirs)}.values()
            )
    same = [x for x in others if not x.today and _shared(attribute, x.attribute) and _nameless(subject, x.subject)]
    if not mine and not same and sort_of(subject) == "thing":
        # A new thing, "Saturday shift", where the shop has a "Saturday cover". Or the same company does "the joinery"
        # that is stored as the builder of the kitchen.
        things = [x for x in others if not x.today and sort_of(x.subject) in ("thing", "user")]
        same = [x for x in things if _shared(subject, x.attribute) or _same_value(value, x.value)]
    return same if len(same) <= FEW else []


def _same_subject(attribute: str, quote: str, slots: list[Slot]) -> list[Slot]:
    close = alike(attribute, [x.attribute for x in slots], proper_names=False)
    said = f" {key(quote)} "

    def sign(x: Slot) -> bool:
        if x.attribute in close:
            return True
        held = key(x.value)
        return not x.today and (_shared(attribute, x.attribute) or (len(held) > 2 and f" {held} " in said))

    return [x for x in slots if sign(x)]


def _shared(a: str, b: str) -> bool:
    a, b = attribute_key(a), attribute_key(b)
    return a == b or bool((set(tokens(a)) & set(tokens(b))) - GENERIC - STOP)


def _same_value(a: str, b: str) -> bool:
    mine, its = (frozenset(w for w in tokens(v) if len(w) > 3 and w.isalpha() and w not in GENERIC | STOP) for v in (a, b))
    return bool(mine and its) and (mine <= its or its <= mine)


def sort_of(subject: str) -> str:
    """user, relative (my brother), named (Sara, Heron project) or thing (the choir)."""
    k = subject_key(subject)
    if k == "user":
        return "user"
    if set(k.split()) & set(KIN.values()):
        return "relative"
    return "named" if re.search(r"\b[A-Z0-9]", _NOT_A_NAME.sub("", subject)) else "thing"


def _nameless(a: str, b: str) -> bool:
    """One of the two is a thing that is only described, so that the other may be its name or another description.
    Relatives are not things: that a sister and a Callum both have an employer says nothing."""
    sorts = {sort_of(a), sort_of(b)}
    return "thing" in sorts and "relative" not in sorts


def _joined(a: str, b: str, quotes: Iterable[str]) -> bool:
    """ "My brother Callum", "a beagle called Pickle", "Rosa is our pet sitter"."""
    if {sort_of(a), sort_of(b)} not in ({"thing", "named"}, {"relative", "named"}):
        return False
    name, other = (a, b) if sort_of(a) == "named" else (b, a)
    first, last = tokens(name)[:1], [w for w in subject_key(other).split() if w not in STOP and len(w) > 1][-1:]
    if not first or not last:
        return False
    gap = r"(?: \w+){0,3} "
    pattern = rf" {re.escape(last[0])}{gap}{re.escape(first[0])} | {re.escape(first[0])}{gap}{re.escape(last[0])} "
    return any(re.search(pattern, f" {' '.join(KIN.get(w, w) for w in tokens(q))} ") for q in quotes)
