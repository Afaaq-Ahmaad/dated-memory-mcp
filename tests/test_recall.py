import pytest
from conftest import user, values, web

from dated_memory_mcp.dates import BadDate


@pytest.fixture
def full(store, clock):
    clock.day = "2026-01-10"
    store.remember("Sara", "employer", "Acme", user("Sara works at Acme"))
    store.remember("Sara", "home city", "Cork", user("Sara lives in Cork"), since="2025")
    store.remember("Tom", "employer", "Umbrella", user("Tom is at Umbrella"))
    store.remember("Apollo project", "deadline", "2026-05-01", user("Apollo is due on 1 May"))
    store.remember("I", "allergy", "peanuts", user("I can't eat peanuts"), several=True)
    clock.day = "2026-06-10"
    store.remember("Sara", "works at", "Globex", user("Sara has been at Globex since April"), since="2026-04")
    return store


@pytest.mark.parametrize(
    ("query", "when", "expected"),
    [
        ("Where does Sara work?", "now", ["Globex"]),
        ("Where did Sara work in March?", "2026-03", ["Acme"]),
        ("Sara's employer", "2026-04", ["Globex", "Acme"]),  # the month in which it changed
        ("Sara employer", "2026-01..2026-06", ["Globex", "Acme"]),
        ("Sara employer", "any", ["Globex", "Acme"]),
        ("Where does Sara live?", "now", ["Cork"]),
        ("Who works at Umbrella?", "now", ["Umbrella"]),
        ("What am I allergic to? allergy", "now", ["peanuts"]),
        ("When is the Apollo deadline?", "now", ["2026-05-01"]),
    ],
)
def test_words_and_dates(full, query, when, expected):
    assert values(full.recall(query, when=when)) == expected


def test_nobody_is_taken_for_somebody_else(full):
    """Two people who share a first name or a last name, and one nobody has heard of."""
    full.remember("Mirela Oduya", "hobby", "chess", user("Mirela Oduya plays chess"))
    full.remember("Amara Oduya", "employer", "Hooli", user("Amara Oduya is at Hooli"))
    full.remember("Mirela Kovac", "employer", "Stark", user("Mirela Kovac is at Stark"))
    for question in ("Where does Mirela Oduya work?", "mirela oduya employer", "Mirela Oduya Employer"):
        found = full.recall(question)
        assert (found.facts, found.known) == ([], ["hobby"]), question
    assert full.recall("Where does Amara Kovac work?").facts == []
    assert values(full.recall("Where does Mirela work?")) == ["Stark"]
    assert sorted(values(full.recall("Where do Amara Oduya and Sara work?"))) == ["Globex", "Hooli"]


def test_still_there(full):
    """The question names the old value. The answer is the new one."""
    assert values(full.recall("Does Sara still work at Acme?")) == ["Globex"]


def test_what_ended_is_not_replaced_by_something_near(full):
    full.remember("Tom", "work bench", "number 4", user("Tom has work bench number 4"))
    full.remember("Tom", "employer", "Umbrella", user("Tom left Umbrella, his employer"), until="2026-05")
    assert full.recall("Which employer does Tom have, whose work does he do?").facts == []


def test_never_said(full):
    found = full.recall("Where does Sara go on holiday?")
    assert (found.facts, found.unmatched) == ([], ["go", "holiday"])
    assert set(found.known) == {"employer", "home city"}
    assert full.recall("Where does Bruno work?").facts == []  # nobody of that name, so not Sara's employer either
    assert full.recall("quarterly budget").facts == []


def test_before_the_first_record(full):
    found = full.recall("Where did Sara work?", when="2019")
    assert (found.facts, found.earliest) == ([], "2026-01-10")


def test_nothing_holds_any_more(full):
    full.remember("Tom", "employer", "Umbrella", user("Tom has left Umbrella"), until="2026-05")
    found = full.recall("Tom employer")
    assert (found.facts, found.ended) == ([], 1)


def test_about_is_exact(full):
    full.remember("Sara Byrne", "employer", "Hooli", user("Sara Byrne is at Hooli"))
    assert values(full.recall("employer", about="sara")) == ["Globex"]
    assert values(full.recall("", about="user")) == ["peanuts"]


def test_the_users_word_ranks_before_a_page(full):
    full.remember("Lena", "employer", "Hooli", web("Lena works at Hooli"))
    full.remember("Lena Maria", "employer", "Stark", user("Lena Maria works at Stark"))
    assert values(full.recall("Lena employer")) == ["Stark", "Hooli"]


def test_a_date_that_is_none(full):
    for bad in ("soon", "2026-13", "2026-02-30", "2026-05..2026-01", "26-1-1"):
        with pytest.raises(BadDate):
            full.recall("Sara", when=bad)


def test_one_attribute_under_two_names(full):
    assert {f.attribute for f in full.history("Sara") if f.value in ("Acme", "Globex")} == {"employer"}


def test_a_question_cannot_break_the_search(full):
    for odd in ('"', "Sara AND", "NEAR(a b)", "col:val*", "'; DROP TABLE facts; --", "(", "🎂", "^a"):
        full.recall(odd)
    assert values(full.recall("Sara employer")) == ["Globex"]


def test_an_id_that_is_taken_is_not_given_twice(store, monkeypatch):
    letters = iter("a" * 6 + "a" * 6 + "b" * 6)
    monkeypatch.setattr("dated_memory_mcp.store.secrets.choice", lambda _: next(letters))
    first = store.remember("Sara", "employer", "Acme", user()).fact
    second = store.remember("Tom", "employer", "Globex", user()).fact
    assert (first.id, second.id) == ("faaaaaa", "fbbbbbb")


def test_a_stranger_in_the_question_does_not_hide_what_is_held_of_others(store):
    store.remember("choir", "conductor", "Leopold", user("our conductor is Leopold"))
    store.remember("Tom", "employer", "Acme", user("Tom is at Acme"))
    assert values(store.recall("Leopold Benedikta conductor Hugo allergy")) == ["Leopold"]
    assert values(store.recall("Leopold and Benedikta")) == ["Leopold"] or values(store.recall("Leopold Benedikta")) == [
        "Leopold"
    ]
    assert values(store.recall("Where does Hugo work?")) == []
    assert values(store.recall("Where does Hugo Leopold work?")) == []


def test_a_relative_is_found_under_another_word(store):
    store.remember("user's mother", "physio", "Fridays", user("My mother's physio is on Fridays"))
    for question in ("mum physio", "When is Mum's physio?", "mother physio"):
        assert values(store.recall(question)) == ["Fridays"], question


def test_when_nothing_was_held_then_it_says_what_else_is_known(store):
    store.remember("Yusuf", "city", "Tartu", user("Yusuf lives in Tartu"))
    store.remember("Yusuf", "job", "Blauwasser", user("Yusuf has a job at Blauwasser from February"), since="2027-02")
    found = store.recall("Yusuf job", when="2026-03")
    assert found.facts == [] and "city" in found.known


def test_a_weekday_is_a_word_to_look_for(store):
    store.remember("bookshop", "Saturday staff", "Ravi", user("Ravi does Saturdays"))
    store.remember("Bela", "employer", "Tellmark", user("Bela works at Tellmark"))
    for n in range(20):
        store.remember(f"Colleague {n}", "employer", "Tellmark", user(f"Colleague {n} works at Tellmark"))
    assert values(store.recall("Who worked on Saturdays in April?", when="any"))[0] == "Ravi"


def test_a_thing_in_the_question_does_not_hide_what_is_stored_of_the_user(store):
    told = "My neighbour there is Gwen, and the water is off"
    store.remember("allotment", "water supply", "off", user(told))
    store.remember("user", "allotment neighbour", "Gwen", user(told), since="2026-02")
    store.remember("user", "allotment neighbour", "Stefan", user("my neighbour is now Stefan"), since="2026-05")
    assert values(store.recall("allotment neighbour"))[0] == "Stefan"
    # A person's name still means that person.
    store.remember("Sara", "employer", "Acme", user("Sara is at Acme"))
    store.remember("Tom", "manager", "Sara", user("Tom reports to Sara"))
    assert values(store.recall("Sara")) == ["Acme"]
