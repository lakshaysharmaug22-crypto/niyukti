"""The README quotes real data, and stays true when the data changes."""

import json
import re
from pathlib import Path

from niyukti import audit
from niyukti.cli import EXAMS, ROOT
from niyukti.companies import NAMES, load
from niyukti.contract import load_answers, load_cases
from niyukti.discovery import discover, score
from niyukti.discovery.report import markdown
from niyukti.search.evaluate import evaluate

README = (ROOT / "README.md").read_text("utf-8")


def _exam(name: str):
    return load_cases(Path(EXAMS / name / "cases.jsonl")), load_answers(Path(EXAMS / name / "answers.jsonl"))


def test_example_case_is_in_the_exam():
    shown = json.loads(re.search(r"```json\n(.*?)\n```", README, re.S)[1])
    cases, answers = _exam(shown["company"])
    i = next(i for i, c in enumerate(cases) if c.case_id == shown["case_id"])
    real = cases[i].model_dump(mode="json")
    assert {k: real[k] for k in shown} == shown
    assert answers[i].scenario == "late_under_v3"


def test_quoted_floor_is_right():
    low, high = map(int, re.search(r"between (\d+)% and (\d+)%", README).groups())
    scores = [s for n in NAMES for s in audit.best_constant(*_exam(n)).values()]
    assert (round(min(scores) * 100), round(max(scores) * 100)) == (low, high)


def test_quoted_discovery_results_are_right(tmp_path):
    """The same rollout systems that `niyukti discover` reads."""
    for name in NAMES:
        load(name).build("rollout", tmp_path / name)
        found = discover(tmp_path / name)
        s = score(found, name)
        assert re.search(rf"\| {name.title()},[^|]*\| {len(s.asked)} of 12 \|", README), name
        if s.fields:
            assert f"{s.fields_right} of Devdar's {s.fields} fields" in README
            assert (ROOT / "docs" / f"discovery-{name}.md").read_text("utf-8") == markdown(found, name, load(name).TITLE)


def test_quoted_exam_size_is_right():
    assert f"All {len(_exam('devdar')[0])} correct actions" in README


def test_quoted_totals_and_search_results_are_right(exams, crossing, index):
    total = sum(json.loads((ROOT / "exams" / "LOCK.json").read_text("utf-8"))["splits"][k]["cases"] for k in _locked())
    assert f"{total:,} cases, 0 disagreements" in README
    rows = {name: [] for name in NAMES}
    for name in NAMES:
        folder, cases, answers = exams[name]
        rows[name] = evaluate(index, name, folder, list(zip(cases, answers, strict=True)))
    for i, start in enumerate(
        ("Top 5 passages for the customer's message", "Top 5 passages for the kind of case", "**Find the documents")
    ):
        line = next(x for x in README.splitlines() if x.startswith(f"| {start}"))
        shown = [int(n) for n in re.findall(r"(\d+)%", line)]
        assert shown == [round(100 * rows[n][i].complete / rows[n][i].cases) for n in NAMES]
    low, high = map(int, re.search(r"costs (\d+) to (\d+) words", README).groups())
    words = [rows[n][2].words for n in NAMES]
    assert (min(words), max(words)) == (low, high)


def _locked():
    return json.loads((ROOT / "exams" / "LOCK.json").read_text("utf-8"))["splits"]
