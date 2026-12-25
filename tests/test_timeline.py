"""The rules about time, checked on whole sets of statements and in every order."""

import random
from datetime import date, timedelta
from itertools import permutations

import pytest
from conftest import Clock, assistant, user, values, web

from dated_memory_mcp.dates import first
from dated_memory_mcp.store import Store

DAY = timedelta(days=1)


def holds(store, day: date) -> set[tuple[str, str]]:
    """What the store says was true on that day. The day of a change belongs to the later value."""
    return {
        (f.value, f.trust)
        for f in store.history("Sara", "employer")
        if f.status not in ("disputed", "corrected") and first(f.since) <= day and (f.until is None or first(f.until) > day)
    }


def test_a_new_value_ends_the_old_one_and_keeps_it(store, clock):
    store.remember("Sara", "employer", "Acme", user(), since="2026-01")
    w = store.remember("Sara", "employer", "Globex", user(), since="2026-04")
    assert w.outcome == "changed"
    assert [(f.value, f.until, f.status) for f in w.ended] == [("Acme", "2026-04", "ended")]
    assert [(f.value, f.status) for f in store.history("Sara")] == [("Globex", "current"), ("Acme", "ended")]


def test_news_about_the_past_goes_into_the_past(store):
    store.remember("Sara", "employer", "Globex", user(), since="2026-04")
    w = store.remember("Sara", "employer", "Acme", user(), since="2026-01")
    assert (w.outcome, w.fact.until, [f.value for f in w.current]) == ("past", "2026-04", ["Globex"])


def test_the_newest_word_counts_when_nobody_said_when_the_old_one_began(store, clock):
    clock.day = "2026-01-10"
    store.remember("Sara", "employer", "Acme", user("Sara is at Acme"))
    clock.day = "2026-06-10"
    w = store.remember("Sara", "employer", "Globex", user("Sara has been at Globex since November"), since="2025-11")
    assert (w.outcome, w.fact.status, w.fact.until) == ("changed", "current", None)
    assert [(f.value, f.since, f.until) for f in w.ended] == [("Acme", "2026-01-10", "2026-01-10")]
    assert [f.value for f in store.recall("Sara employer", when="2026-03").facts] == ["Globex"]


def test_but_not_on_the_same_day(store):
    """Both in one message: "Sara is at Globex. She was at Acme from January", with the end left out."""
    store.remember("Sara", "employer", "Globex", user())
    assert store.remember("Sara", "employer", "Acme", user(), since="2026-01").outcome == "past"


def test_something_over_ends_nothing(store):
    store.remember("Sara", "employer", "Acme", user(), since="2024")
    w = store.remember("Sara", "employer", "Globex", user(), since="2025-03", until="2025-05")
    assert (w.outcome, w.fact.status) == ("past", "ended")
    assert [f.value for f in w.current] == ["Acme"]


def test_over_since_an_unknown_day(store):
    w = store.remember("Sara", "employer", "Acme", user("She used to work at Acme"), until="unknown")
    assert (w.outcome, w.fact.status, w.fact.until, w.fact.until_said) == ("past", "ended", "2026-06-10", False)


def test_the_same_value_with_an_end_closes_it(store, clock):
    store.remember("Sara", "employer", "Acme", user(), since="2026-01")
    w = store.remember("Sara", "employer", "acme", user("Sara left Acme in May"), until="2026-05")
    assert (w.outcome, w.fact.status, w.fact.until, len(w.fact.sources)) == ("confirmed", "ended", "2026-05", 2)
    assert w.fact.since == "2026-01"


def test_a_date_in_the_future_takes_effect_by_itself(store, clock):
    store.remember("Sara", "employer", "Acme", user(), since="2026-01")
    w = store.remember("Sara", "employer", "Globex", user("From September she is at Globex"), since="2026-09")
    assert w.fact.status == "upcoming"
    assert [f.value for f in store.recall("Sara employer").facts] == ["Acme"]
    clock.day = "2026-09-02"
    assert [f.value for f in store.recall("Sara employer").facts] == ["Globex"]


def test_back_at_an_earlier_value_is_a_period_of_its_own(store, clock):
    for day, value in (("2026-01-10", "Acme"), ("2026-03-10", "Globex"), ("2026-05-10", "Acme")):
        clock.day = day
        store.remember("Sara", "employer", value, user(f"Sara is at {value}"))
    assert [(f.value, f.since, f.until) for f in store.history("Sara")] == [
        ("Acme", "2026-05-10", None),
        ("Globex", "2026-03-10", "2026-05-10"),
        ("Acme", "2026-01-10", "2026-03-10"),
    ]


def test_several_at_a_time_stand_beside_each_other(store):
    store.remember("Sara", "allergy", "peanuts", user(), several=True)
    w = store.remember("Sara", "allergy", "latex", user(), several=True)
    assert w.outcome == "added" and [f.value for f in w.current] == ["peanuts"]


def test_the_order_of_telling_does_not_matter(tmp_path):
    """Two clients may write in any order. The same dated statements must give the same timeline."""
    rng = random.Random(11)
    people = {"user": user, "assistant": assistant, "web": web}
    for case in range(60):
        said = []
        for month in rng.sample(range(1, 13), 4):
            end = min(month + rng.randint(1, 3), 12) if rng.random() < 0.25 else None
            said.append((rng.choice("ABC"), f"2025-{month:02}", f"2025-{end:02}" if end else None, rng.choice(list(people))))
        seen = set()
        for i, order in enumerate(permutations(said)):
            if i % 5:  # every fifth order is plenty
                continue
            s = Store(tmp_path / f"{case}-{i}.db", now=Clock("2026-01-15"))
            for value, since, until, who in order:
                s.remember("Sara", "employer", value, people[who](), since=since, until=until)
            days = [date(2025, 1, 1) + DAY * n for n in range(0, 380, 9)]
            # Of a value that two sources agree on, which one is shown may differ. What is true may not.
            seen.add(tuple(frozenset(v for v, _ in holds(s, d)) for d in days))
        assert len(seen) == 1, said


@pytest.mark.parametrize("until", ["unknown", "2025-11"])
def test_the_order_does_not_matter_either_when_one_of_them_is_told_again_as_over(tmp_path, until):
    rng = random.Random(3)
    for case in range(15):
        said = [(rng.choice("ABC"), f"2025-{month:02}", None) for month in rng.sample(range(1, 11), 3)]
        said.append((*rng.choice(said)[:2], until))
        seen = set()
        for i, order in enumerate(permutations(said)):
            s = Store(tmp_path / f"{case}-{i}.db", now=Clock("2026-01-15"))
            for value, since, end in order:
                s.remember("Sara", "employer", value, user(), since=since, until=end)
            seen.add(tuple(frozenset(holds(s, date(2025, 1, 1) + DAY * n)) for n in range(0, 400, 9)))
        assert len(seen) == 1, said


def test_at_most_one_open_value_whatever_is_written(tmp_path):
    rng = random.Random(5)
    for case in range(150):
        s = Store(tmp_path / f"{case}.db", now=Clock("2026-01-15"))
        for _ in range(8):
            since = rng.choice([None, "2024", f"2025-{rng.randint(1, 12):02}", f"2025-{rng.randint(1, 12):02}-15"])
            until = rng.choice([None, None, None, "unknown", "2025-12"])
            s.remember("Sara", "employer", rng.choice("ABCD"), rng.choice([user, web, assistant])(), since=since, until=until)
            facts = s.history("Sara")
            assert sum(f.status == "current" and f.until is None for f in facts) <= 1
            if rng.random() < 0.2:
                s.forget([rng.choice(facts).id])
            elif rng.random() < 0.2 and (mine := [f for f in facts if f.status != "corrected"]):
                right = rng.choice("ABCD")
                s.correct(rng.choice(mine).id, user(f"No, it was {right}"), value=right)


@pytest.mark.parametrize("until, ends", [("unknown", "2026-09-14"), ("2026-08", "2026-08")])
@pytest.mark.parametrize("how", ["remember", "correct"])
def test_when_something_is_over_the_value_before_it_does_not_come_back(store, clock, until, ends, how):
    clock.day = "2026-01-12"
    store.remember("Orla", "pool", "Eastpool", user("She swims at Eastpool"))
    clock.day = "2026-03-09"
    held = store.remember("Orla", "pool", "Riverside", user("She switched to Riverside this month"), since="2026-03").fact
    clock.day = "2026-09-14"
    if how == "remember":
        store.remember("Orla", "pool", "Riverside", user("She has stopped swimming"), until=until)
    else:
        store.correct(held.id, user("She has stopped swimming"), until=until)
    lived = [(f.value, f.until, f.status) for f in store.history("Orla") if f.status != "corrected"]
    assert lived == [("Riverside", ends, "ended"), ("Eastpool", "2026-03", "ended")]
    assert values(store.recall("Orla pool", when="2026-05")) == ["Riverside"]
    assert "current" not in {f.status for f in store.recall("Orla pool").facts}
    # Forgetting it does not bring the first one back either.
    store.forget([f.id for f in store.history("Orla") if f.value == "Riverside" and f.status != "corrected"])
    assert [(f.value, f.until) for f in store.history("Orla")] == [("Eastpool", "2026-03")]


def test_a_time_that_was_over_when_it_was_told_ends_nothing(store):
    store.remember("Sara", "employer", "Acme", user(), since="2020")
    store.remember("Sara", "employer", "Globex", user(), since="2023-06", until="2023-09")
    assert [(f.value, f.status) for f in store.history("Sara")] == [("Globex", "ended"), ("Acme", "current")]
