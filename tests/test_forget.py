import sqlite3

import pytest
from conftest import user, values, web

from dated_memory_mcp.store import Refused


def on_disk(store) -> bytes:
    return b"".join(p.read_bytes() for p in store.path.parent.iterdir()).lower()


def test_the_text_is_gone_from_the_file(store):
    for i in range(300):
        store.remember(f"Person {i}", "hobby", f"chess {i}", user(f"Person {i} plays chess"))
    fact = store.remember("Sara", "clinic", "Zanzibarrow", user("Sara goes to the Zanzibarrow clinic on Quixotestreet")).fact
    store.correct(fact.id, user("No, it is the Vermillionade clinic"), value="Vermillionade")
    (now, _wrong) = store.history("Sara")
    assert b"zanzibarrow" in on_disk(store) and b"vermillionad" in on_disk(store)
    gone = store.forget([now.id])
    assert (gone.facts, gone.sources) == (2, 2)
    left = on_disk(store)
    for word in (b"zanzibarrow", b"zanzibar", b"quixotestreet", b"vermillionad", b"sara"):
        assert word not in left
    assert store.recall("person 7 hobby").facts


def test_the_text_is_gone_while_another_program_is_reading(store):
    fact = store.remember("Sara", "clinic", "Zanzibarrow", user("Sara goes to the Zanzibarrow clinic")).fact
    reader = sqlite3.connect(store.path)
    reader.execute("SELECT * FROM facts").fetchall()
    store.forget([fact.id])
    assert b"zanzibarrow" not in on_disk(store)
    reader.close()


def test_an_old_value_does_not_come_back(store):
    store.remember("Sara", "employer", "Acme", user(), since="2026-01")
    fact = store.remember("Sara", "employer", "Globex", user(), since="2026-04").fact
    store.forget([fact.id])
    assert store.recall("Sara employer").facts == []
    store.remember("Sara", "hobby", "chess", user())
    store.remember("Sara", "employer", "Hooli", user(), since="2025")
    assert [(f.value, f.until) for f in store.history("Sara", "employer")] == [("Acme", "2026-04"), ("Hooli", "2026-01")]


def test_the_same_value_from_another_source_goes_too(store):
    store.remember("Sara", "employer", "Globex", web(), since="2020")
    fact = store.remember("Sara", "employer", "Globex", user()).fact
    assert store.forget([fact.id]).facts == 2


def test_it_says_where_the_name_is_still_mentioned(store, clock):
    fact = store.remember("Sara", "employer", "Acme", user("Sara works at Acme"), since="2026-01").fact
    clock.day = "2026-06-20"
    store.remember("Sara", "employer", "Globex", user("Sara left Acme for Globex"), since="2026-04")
    assert [f.value for f in store.forget([fact.id]).mentioned_in] == ["Globex"]


def test_a_whole_subject(store):
    store.remember("Sara", "employer", "Acme", user("Sara works at Acme"))
    store.remember("Sara", "home city", "Cork", user("Sara lives in Cork"))
    store.remember("Tom", "manager", "Sara", user("Tom reports to Sara"))
    gone = store.forget(subject="sara")
    assert (gone.facts, [f.subject for f in gone.mentioned_in]) == (2, ["Tom"])
    found = store.recall("Sara employer")  # all that is left is that Tom reports to her
    assert (values(found), found.unmatched) == (["Sara"], ["employer"])


def test_all_or_nothing(store):
    fact = store.remember("Sara", "employer", "Acme", user()).fact
    with pytest.raises(Refused, match="no fact"):
        store.forget([fact.id, "fnothere"])
    assert store.recall("Sara employer").facts
    with pytest.raises(Refused, match="Nothing is stored"):
        store.forget(subject="Bruno")


def test_forgetting_says_when_a_page_now_has_the_last_word(store):
    held = store.remember("Sara", "employer", "Globex", user()).fact
    store.remember("Sara", "employer", "Initech", web(), since="2026-06")
    gone = store.forget([held.id])
    assert [(f.value, f.status, f.trust) for f in gone.risen] == [("Initech", "current", "outside")]
    assert store.forget([gone.risen[0].id]).risen == []


def test_a_sentence_with_several_facts_is_removed_from_all_of_them(tmp_path, store):
    whole = "Our neighbour is Gwen, the plot is 14, and the gate key is under the blue pot."
    store.remember("allotment", "neighbour", "Gwen", user(whole))
    store.remember("allotment", "plot", "14", user("the plot is 14, and the gate key is under the blue pot"))
    store.remember("allotment", "fee", "40 euro", user("The fee is 40 euro"))
    held = store.remember("allotment", "gate key", "under the blue pot", user(whole)).fact
    gone = store.forget([held.id])
    assert (gone.facts, gone.cut, gone.mentioned_in) == (1, 2, [])
    assert {(f.value, f.sources[0].quote) for f in store.history("allotment")} == {
        ("Gwen", "[forgotten]"),
        ("14", "[forgotten]"),
        ("40 euro", "The fee is 40 euro"),
    }
    assert store.recall("blue pot").facts == []
    assert all(b"blue" not in p.read_bytes() for p in tmp_path.rglob("*") if p.is_file())


def test_a_sentence_from_another_day_is_named_and_not_changed(store, clock):
    held = store.remember("Sara", "employer", "Acme", user("Sara is at Acme")).fact
    clock.day = "2026-06-20"
    store.remember("Tom", "customer", "Acme since May", user("Tom sells to Acme"))
    gone = store.forget([held.id])
    assert gone.cut == 0 and [f.subject for f in gone.mentioned_in] == ["Tom"]
