"""Turning text into keys and search words. No model: a stemmer (in SQLite) and one short word list."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable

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


def alike(name: str, names: list[str], *, proper_names: bool) -> list[str]:
    """The stored names that may be the same thing as this new one: Heron and Heron project, Sara and Sara Lind,
    swimming and swimming venue. Not Sara Khan and Sara Lind. In a proper name with capital letters the other
    words only describe it, so Heron project and Heron launch are alike too."""

    def parts(text: str) -> tuple[frozenset[str], frozenset[str]]:
        found = [w for w in re.findall(r"[^\W_]+", clean(text)) if w.casefold() not in STOP | ME | {"s"}]
        every = frozenset(w.casefold() for w in found)
        proper = frozenset(w.casefold() for w in found if proper_names and (w[0].isupper() or w[0].isdigit()))
        return every, proper or every

    mine, my_name = parts(name)
    out = []
    for other in names:
        its, its_name = parts(other)
        if mine and its and (mine <= its or its <= mine or my_name == its_name):
            out.append(other)
    return out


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


def who(query: str, subjects: set[str], known: Callable[[str], bool]) -> tuple[set[str] | None, set[str]]:
    """The stored subjects that a question names, and the words that named them.

    None means that it names nobody. An empty set means that it names somebody who is not stored: "Where does
    Tom work" must not find where Sara works, nor "Sara Byrne" what is known of Sara Kelly. Words side by side
    are taken for one name. Capital letters tell names from other words, if the question uses them at all."""
    said = [(m[0], m[0].casefold(), m.start(), m.end()) for m in re.finditer(r"[^\W_]+", clean(query))]
    content = [w for w in said if w[1] not in STOP and len(w[1]) > 1]
    capital = [w for w in content if w[0][0].isupper()]
    telling = 0 < len(capital) < len(content)
    parts = {w for s in subjects for w in s.split()}
    runs: list[list[str]] = []
    end = -9
    for w in content:
        named = w[1] in parts and (w in capital or not telling)
        if named or (telling and w in capital and not known(w[1])):
            if w[2] - end == 1:
                runs[-1].append(w[1])
            else:
                runs.append([w[1]])
            end = w[3]
    found: set[str] = set()
    used: set[str] = set()
    for run in runs:
        words = set(run)
        fit = {s for s in subjects if words <= set(s.split())} or {s for s in subjects if set(s.split()) <= words}
        found |= fit
        used |= {w for s in fit for w in s.split()} & words
    if found or runs:
        return found, used
    return ({"user"} if ME & {w[1] for w in said} and "user" in subjects else None), set()
