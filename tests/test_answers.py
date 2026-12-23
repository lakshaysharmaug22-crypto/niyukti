"""The answer key and an independent solver must agree, and must notice when the data changes."""

import csv
import shutil
import sqlite3

import pytest

from niyukti import audit
from niyukti.companies import NAMES, load
from niyukti.companies.devdar.policy import V2, V3
from niyukti.companies.konkan import soap
from niyukti.contract import grade


@pytest.mark.parametrize("name", NAMES)
def test_solver_agrees_with_every_answer(exams, name):
    folder, cases, answers = exams[name]
    assert audit.disagreements(name, folder, cases, answers) == []


@pytest.mark.parametrize("name", NAMES)
def test_every_scenario_is_in_the_exam(exams, name):
    maker = __import__(f"niyukti.companies.{name}.build", fromlist=["MAKERS"]).MAKERS
    wanted = {(task, s) for task, (_, _, scenarios) in maker.items() for s in scenarios}
    _, cases, answers = exams[name]
    assert {(c.task_type, a.scenario) for c, a in zip(cases, answers, strict=True)} == wanted


@pytest.mark.parametrize("name", NAMES)
def test_messages_state_the_facts_the_key_relies_on(exams, name):
    _, cases, answers = exams[name]
    assert audit.missing_facts(cases, answers) == []


def test_solver_notices_a_changed_gate_log(exams, tmp_path):
    folder, cases, answers = exams["devdar"]
    copy = shutil.copytree(folder, tmp_path / "devdar")
    with sqlite3.connect(copy / "erp.db") as con:
        con.execute("UPDATE GATELOG SET qty_r = qty_r - 1")
    changed = audit.disagreements("devdar", copy, cases, answers)
    assert any("(over_claimed)" in c for c in changed)
    assert any("(no_shortage)" in c for c in changed)


def test_reading_the_gate_log_month_first_gives_wrong_answers(exams, tmp_path):
    folder, cases, answers = exams["devdar"]
    copy = shutil.copytree(folder, tmp_path / "devdar")
    with sqlite3.connect(copy / "erp.db") as con:
        swap = "substr(dlv_ts,4,3)||substr(dlv_ts,1,3)||substr(dlv_ts,7)"
        con.execute(f"UPDATE GATELOG SET dlv_ts = {swap} WHERE CAST(substr(dlv_ts,1,2) AS INT) <= 12")
    assert len(audit.disagreements("devdar", copy, cases, answers)) >= 5


@pytest.mark.parametrize("trap", ["utc", "fahrenheit", "circulars"])
def test_falling_for_a_konkan_trap_costs_marks(exams, tmp_path, trap):
    """Each trap is undone in the data for a solver that then handles it as if it were still there."""
    folder, cases, answers = exams["konkan"]
    copy = shutil.copytree(folder, tmp_path / "konkan")
    if trap == "circulars":
        for mail in (copy / "mailbox").glob("*circular*.eml"):
            mail.unlink()
    else:
        rows = list(csv.reader((copy / "sensor_logs.csv").open()))
        for row in rows[1:]:
            if trap == "fahrenheit" and row[0].startswith("SN4"):
                row[0] = row[0].replace("SN4", "SN2", 1)  # an SN4 log read as plain Celsius
            if trap == "utc":
                day, hour = row[1].split(" ")
                h, m = map(int, hour.split(":"))
                row[1] = f"{day} {(h + 5) % 24:02d}:{m:02d}"
        with (copy / "sensor_logs.csv").open("w", newline="") as f:
            csv.writer(f).writerows(rows)
    assert len(audit.disagreements("konkan", copy, cases, answers)) >= 4


def test_policy_change_matters_in_both_directions(exams):
    """Some claims fail only under v3, others pass only because v2 applied."""
    _, _, answers = exams["devdar"]
    by = {a.scenario: a for a in answers}
    assert V3.short_hours < V2.short_hours
    assert by["late_under_v3"].decision == "escalate"
    assert by["within_v2_only"].decision == "approve"


def test_grading_needs_decision_and_exact_action(exams):
    _, _, answers = exams["devdar"]
    a = next(x for x in answers if x.action.tool == "credit_note.create")
    args = dict(a.action.args)
    assert grade(a, a.decision, a.action.tool, args).correct
    wrong = grade(a, a.decision, a.action.tool, args | {"amount": args["amount"] + 1})
    assert not wrong.correct and wrong.serious_error
    assert not grade(a, a.decision, a.action.tool, args | {"note": "x"}).correct
    refused = next(x for x in answers if x.decision == "reject")
    assert grade(refused, "approve", "credit_note.create", args).serious_error
    assert not grade(refused, "escalate", "case.escalate", {}).serious_error


def test_unknown_shipment_is_a_fault(exams):
    folder, _, _ = exams["konkan"]
    status, xml = soap.handle(folder, soap.ask("LR0000000"))
    assert status == 500 and "ERR-204" in xml and soap.read(xml) is None


def test_companies_share_one_interface():
    for name in NAMES:
        m = load(name)
        assert len(m.TASKS) == 3 and callable(m.build) and callable(m.solve)
        assert {"case.escalate", "case.reject", "case.ask"} <= set(m.TOOLS)
