import pytest

from dated_memory_mcp.words import alike

STORED = ["Heron project", "Sara Lind", "Dr. Osei", "Apollo 11", "my mother", "سارہ خان", "Room 1", "Tom K."]


@pytest.mark.parametrize(
    ("name", "close"),
    [
        ("Heron", ["Heron project"]),
        ("Heron launch", ["Heron project"]),
        ("the heron project", ["Heron project"]),
        ("Sara", ["Sara Lind"]),
        ("Sara Lind Berg", ["Sara Lind"]),
        ("Sara Khan", []),
        ("Osei", ["Dr. Osei"]),
        ("Apollo 12", []),
        ("mother", ["my mother"]),
        ("سارہ", ["سارہ خان"]),
        ("user", []),
        ("project", ["Heron project"]),
        ("Marta", []),
        ("Room 2", []),
        ("Tom L.", []),
        ("Tom", ["Tom K."]),
    ],
)
def test_names_that_may_be_the_same_person_or_thing(name, close):
    assert alike(name, STORED, proper_names=True) == close


def test_attributes_are_compared_by_all_their_words():
    stored = ["Home address", "swimming venue", "manager"]
    assert alike("Home phone", stored, proper_names=False) == []
    assert alike("swimming", stored, proper_names=False) == ["swimming venue"]
    assert alike("manager", ["project manager"], proper_names=False) == ["project manager"]
