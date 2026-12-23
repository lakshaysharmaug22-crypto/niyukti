from datetime import date

import pytest

from niyukti.companies import NAMES
from niyukti.discovery.systems import open_systems
from niyukti.search import read_clauses
from niyukti.search.evaluate import _gold, evaluate


@pytest.fixture(scope="module")
def rules(exams):
    return {name: read_clauses(open_systems(exams[name][0]).documents) for name in NAMES}


def test_every_clause_the_answer_key_names_was_read(exams, rules):
    for name in NAMES:
        here = {(c.document, c.number) for c in rules[name]}
        assert {g for a in exams[name][2] for g in _gold(name, a)} <= here


def test_dates_are_read_the_way_each_document_states_them(rules):
    window = {c.document: (c.starts, c.ends) for name in NAMES for c in rules[name]}
    assert window["returns_policy_v2"] == (date(2026, 4, 1), date(2026, 10, 31))  # its own text never says it ended
    assert window["returns_policy_v3"] == (date(2026, 11, 1), None)
    assert window["warranty_terms_2024"] == (None, date(2025, 12, 31))  # "installed before 1 January 2026"
    assert window["2026-10-12_circular_7"] == (date(2026, 10, 15), None)  # sent on the 12th, applies from the 15th
    assert window["2026-06-18_recall"] == (date(2026, 6, 18), date(2027, 3, 31))


def test_search_keeps_to_the_rules_in_force(rules, index):
    index.add("devdar", rules["devdar"])
    ask = "time limit to report a short delivery"
    october = {c.document for c in index.search(ask, "devdar", date(2026, 10, 31))}
    november = {c.document for c in index.search(ask, "devdar", date(2026, 11, 1))}
    assert "returns_policy_v2" in october and "returns_policy_v3" not in october
    assert "returns_policy_v3" in november and "returns_policy_v2" not in november
    assert index.search(ask, "devdar", date(2026, 11, 1))[0].ref == "returns_policy_v3 4.2"


def test_companies_do_not_see_each_other(rules, index):
    for name in NAMES:
        index.add(name, rules[name])
    assert index.search("free waiting time for vehicles", "devdar", how="words", k=20) == [
        c
        for c in index.search("free waiting time for vehicles", "devdar", how="words", k=20)
        if "policy" in c.document or "sop" in c.document
    ]
    assert {c.document for c in index.search("free waiting time", "konkan")} & {c.document for c in rules["devdar"]} == set()


def test_a_withdrawn_document_is_gone_after_the_next_load(rules, index):
    index.add("devdar", rules["devdar"])
    index.add("devdar", [c for c in rules["devdar"] if c.document != "returns_policy_v2"])
    assert index.whole("devdar", ["returns_policy_v2"]) == []


def test_odd_queries_are_only_words(rules, index):
    index.add("devdar", rules["devdar"])
    for query in ("'; DROP TABLE clauses; --", "a & b | !c:*", "of the and", "“40%”"):
        index.search(query, "devdar")
    assert index.whole("devdar", ["licence_holds_sop"])


def test_meaning_finds_what_shared_words_do_not(rules, postgres):
    """A tiny stand-in for an embedding model: it knows that lapsed and expired are the same idea."""
    from niyukti.search import Index

    ideas = [{"lapsed", "expired", "expiry"}, {"licence", "permit"}, {"shortage", "missing"}]

    def embed(texts):
        return [[0.1] + [float(sum(w in idea for w in t.lower().replace(".", " ").split())) for idea in ideas] for t in texts]

    index = Index(postgres, embed)
    index.add("devdar", rules["devdar"])
    ask = "lapsed permit"
    assert index.search(ask, "devdar", how="words") == []
    assert index.search(ask, "devdar", how="meaning", k=1)[0].ref == "licence_holds_sop 3.1"
    assert index.search(ask, "devdar", k=1)[0].ref == "licence_holds_sop 3.1"
    index.close()


def test_reading_the_whole_document_beats_loose_clauses(exams, index):
    """The reason the agent finds documents and then reads them. The README quotes these numbers."""
    got = {}
    for name in NAMES:
        folder, cases, answers = exams[name]
        got[name] = [
            round(100 * f.complete / f.cases) for f in evaluate(index, name, folder, list(zip(cases, answers, strict=True)))
        ]
    assert got == {"devdar": [27, 44, 100], "konkan": [31, 42, 90], "thar": [21, 50, 97]}
