"""The README quotes real data, and stays true when the data changes."""

import json
import re
from pathlib import Path

from niyukti import audit
from niyukti.cli import EXAMS, ROOT
from niyukti.companies import NAMES
from niyukti.contract import load_answers, load_cases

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
