"""Turning text into keys and search words. No model: a stemmer (in SQLite) and one short word list."""

from __future__ import annotations

import re
import unicodedata

# The same thing under different names. Used in two places: to see that "works at" and "employer"
# are one attribute, and to find "employer" when somebody asks where she works. Only near-synonyms
# belong here, because two different attributes under one name would end each other.
SAME: tuple[tuple[str, ...], ...] = (
    ("employer", "works at", "works for", "employed by", "workplace", "company"),
    ("job title", "role", "position", "occupation", "profession"),
    ("home city", "lives in", "city of residence", "residence", "current city"),
    ("phone number", "phone", "mobile", "mobile number", "telephone"),
    ("email address", "email", "e mail"),
    ("partner", "spouse", "married to"),
    ("birthday", "date of birth", "born on"),
    ("manager", "boss", "line manager", "reports to"),
    ("deadline", "due date", "due", "due by"),
    ("status", "state", "current status"),
    ("salary", "pay", "wage"),
    ("rent", "monthly rent"),
)
# Extra words that a question may use for one of the attributes above.
ASKED = {
    "employer": ("work", "job", "employed"),
    "job title": ("job",),
    "home city": ("live", "city", "home", "based"),
    "salary": ("earn", "paid"),
    "birthday": ("born",),
    "manager": ("report",),
}
_CANON = {name: group[0] for group in SAME for name in group}

STOP = frozenset(
    """a about also am an and any anyone anything are as at be been before being but by can could currently did do does
    doing done ever for from get got had has have he her hers him his how i if in into is it its just know known latest
    like many me most much my need new no nor not now of on one or our out over please said say she should so some still
    tell than that the their them then there these they thing things this those to told too under up us use used using
    was we were what when where which while who whom whose why will with would you your yours user users
    january february march april may june july august september october november december
    monday tuesday wednesday thursday friday saturday sunday today yesterday tomorrow week month year last next
    ago since until during""".split()
)
ME = frozenset(["i", "me", "my", "mine", "myself", "user", "we", "our", "us"])

# Characters that a reader cannot see: controls, zero-width, direction marks, and the "tag" block that
# can carry a whole hidden sentence. They have no place in a fact.
_UNSEEN = {"Cc", "Cf", "Co", "Cs", "Cn"}


def clean(text: str) -> str:
    """One line of visible characters."""
    text = unicodedata.normalize("NFC", re.sub(r"\s+", " ", text))
    return "".join(c for c in text if unicodedata.category(c) not in _UNSEEN).strip()


def key(text: str) -> str:
    return re.sub(r"[\W_]+", " ", clean(text).casefold()).strip()


def subject_key(text: str) -> str:
    k = key(text)
    return "user" if k in ME or k in ("the user", "user s", "owner") else k


def attribute_key(text: str) -> str:
    k = re.sub(r"^(?:(?:the|current|currently|is|has|new)\s+)+", "", key(text))
    return _CANON.get(k, k)


def tokens(text: str) -> list[str]:
    return re.findall(r"[^\W_]+", clean(text).casefold())


def concepts(query: str) -> list[list[str]]:
    """The words of a question that carry meaning, each with the other names it goes by."""
    out: list[list[str]] = []
    said = [t for t in tokens(query) if t not in STOP and (len(t) > 1 or t.isdigit())]
    for t in dict.fromkeys(said):
        names = [t]
        for group in SAME:
            asked = ASKED.get(group[0], ())
            if _near(t, [w for n in group for w in n.split() if w not in STOP] + list(asked)):
                names += [n for n in group if n not in STOP]
        if not any(t in earlier for earlier in out):
            out.append(list(dict.fromkeys(names)))
    return out


def _near(word: str, names: list[str]) -> bool:
    """work, works, worked, working."""
    return any(word == n or (len(n) > 3 and re.fullmatch(f"{n.rstrip('e')}(?:e|s|es|ed|d|ing)?", word)) for n in names)
