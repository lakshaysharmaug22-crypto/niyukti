import pytest

from niyukti import audit
from niyukti.companies import NAMES, load
from niyukti.splits import SPLITS, allocate, size


@pytest.mark.parametrize("split", ["train", "dev"])
def test_the_unseen_company_refuses_training_data(split, tmp_path):
    with pytest.raises(ValueError, match="unseen company"):
        load("thar").build(split, tmp_path)


def test_same_seed_same_cases(exams, tmp_path):
    for name in NAMES:
        _, cases, answers = exams[name]
        again = load(name).build("exam", tmp_path / name)
        assert again == (cases, answers)


@pytest.mark.parametrize("name", NAMES)
def test_exam_shares_nothing_with_other_splits(name, tmp_path):
    groups = {s: load(name).build(s, tmp_path / s) for s in SPLITS if name in SPLITS[s].per_task}
    assert audit.leaks(groups) == []


def test_leak_check_catches_a_copied_case(exams):
    _, cases, answers = exams["devdar"]
    found = audit.leaks({"exam": (cases, answers), "train": (cases[:5], answers[:5])})
    assert any("reference numbers" in x for x in found) and any("messages" in x for x in found)


def test_allocate_adds_up_and_covers_everything():
    weights = {"a": 10, "b": 1, "c": 1}
    for total in (3, 7, 50, 199):
        got = allocate(total, weights)
        assert sum(got.values()) == total and min(got.values()) >= 1


def test_no_lazy_reply_scores_well(exams):
    for name in NAMES:
        _, cases, answers = exams[name]
        assert max(audit.best_constant(cases, answers).values()) <= 0.35


def test_sizes_match_the_plan():
    assert [size("exam", n) * 3 for n in NAMES] == [150, 150, 300]
