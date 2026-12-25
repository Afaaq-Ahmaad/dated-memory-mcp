"""When the server asks whether a new entry is an old one under another name."""

import pytest

from dated_memory_mcp.naming import Slot, may_be
from dated_memory_mcp.words import subject_key

STORED = [
    Slot("bookshop", "closing time", "18:00"),
    Slot("choir", "conductor", "Leopold", ("our conductor is Leopold",)),
    Slot("user's mother", "physio appointment", "Fridays"),
    Slot("Callum", "employer", "Northgate", ("My brother Callum teaches at Northgate",)),
    Slot("Pickle", "breed", "beagle", ("I've got a beagle called Pickle",)),
    Slot("Heron project", "lead", "Priya", ("Priya leads the Heron project",)),
    Slot("Sara Lind", "manager", "Tom"),
    Slot("Sara Lind", "home city", "Cork"),
    Slot("user", "employer", "Hooli"),
]


@pytest.mark.parametrize(
    ("subject", "attribute", "quote", "asks"),
    [
        ("user", "shop closing time", "we stay open until 19:30", ["bookshop"]),
        ("user's music group", "conductor", "Benedikta conducts from June", ["choir"]),
        ("Mum", "physio day", "Mum's physio moved", ["user's mother"]),
        ("user's brother", "car", "my brother sold the car", ["Callum"]),
        ("user's beagle", "dinner time", "the beagle eats at six", ["Pickle"]),
        ("Heron", "owner", "Tomas took over from Priya", ["Heron project"]),
        ("Sara", "employer", "Sara is at Acme", ["Sara Lind"]),
        # Different people and different matters are not asked about.
        ("Tom", "manager", "Tom reports to Ines", []),
        ("Tom Byrne", "home city", "Tom Byrne lives in Cork", []),
        ("Sara Khan", "employer", "Sara Khan is at Acme", []),
        ("user's sister", "employer", "my sister is at Acme", []),
        ("user's father", "physio appointment", "Dad has physio too", []),
        ("Ines", "employer", "Ines is at Hooli", []),
        ("choir", "membership fee", "the fee is 40", []),
        ("bookshop", "opening time", "we open at nine", []),
    ],
)
def test_asks_only_when_it_may_be_the_same(subject, attribute, quote, asks):
    assert sorted(x.subject for x in may_be(subject, attribute, "Zed", quote, STORED)) == sorted(asks)


def test_a_matter_that_many_have_says_nothing():
    many = [Slot(f"team {x}", "meeting room", "Oak") for x in "abcd"]
    assert may_be("user's group", "meeting room", "Elm", "we meet in Elm", many) == []
    assert len(may_be("user's group", "meeting room", "Elm", "we meet in Elm", many[:3])) == 3


def test_two_facts_of_one_day_are_not_taken_for_one():
    told = [Slot("choir", "rehearsal venue", "St Finn's Hall", today=True)]
    assert may_be("choir", "rehearsal day", "Mondays", "at St Finn's Hall on Mondays", told) == []
    assert may_be("choir", "rehearsal day", "Mondays", "on Mondays", [Slot("choir", "rehearsal venue", "St Finn's Hall")]) != []


def test_a_relative_is_one_person_whatever_they_are_called():
    names = ("Mum", "my mother", "user's mom", "The user's mother", "users mother", "mother")
    assert {subject_key(n) for n in names} == {"user s mother"}
    assert subject_key("Sara's mother") == "sara s mother"
    assert subject_key("Heron project") == "heron project"


def test_a_new_thing_with_a_word_or_a_value_that_is_held_elsewhere():
    stored = [
        Slot("bookshop", "Saturday cover", "Ravi"),
        Slot("kitchen renovation", "builder", "Dunmore & Sons"),
        Slot("Tom", "employer", "Dunmore"),
    ]
    assert [x.value for x in may_be("Saturday shift", "covered by", "Lotte", "Lotte has the Saturdays", stored)] == ["Ravi"]
    assert [x.attribute for x in may_be("joinery work", "contractor", "Dunmore", "We let Dunmore go", stored)] == ["builder"]
    assert may_be("garden", "size", "40 metres", "the garden is 40 metres", stored) == []
    assert may_be("Ines", "employer", "Dunmore", "Ines is at Dunmore", stored) == []
