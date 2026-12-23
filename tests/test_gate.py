import sqlite3
import threading

import pytest

from niyukti.companies.devdar.desk import TOOLKIT, DevdarDesk
from niyukti.gate import Gate, Level, Principal, Refused

AGENT = Principal("agent", frozenset({"devdar:read", "devdar:write"}))
REVIEWER = Principal("reviewer", frozenset({"devdar:read", "devdar:approve"}))
BOSS = Principal("supervisor", frozenset({"devdar:manage"}))
TASKS = ("short_delivery", "expiry_return", "licence_hold")


@pytest.fixture
def world(exams, tmp_path, index):
    folder, cases, answers = exams["devdar"]
    now = [1_000_000.0]
    gate = Gate("devdar", DevdarDesk(folder, tmp_path, index), TOOLKIT, cases, tmp_path / "gate.db", clock=lambda: now[0])
    yield gate, answers, now
    gate.store.close()
    gate.desk.close()


def trust(gate, level):
    for task in TASKS:
        gate.set_level(BOSS, "agent", task, level, "test")


def first(answers, tool, **want):
    return next(a for a in answers if a.action.tool == tool and all(getattr(a, k) == v for k, v in want.items()))


def do(gate, answer, who=AGENT, **kw):
    return gate.call(who, answer.case_id, answer.action.tool, answer.action.args, **kw)


def refusal(work) -> str:
    with pytest.raises(Refused) as e:
        work()
    return e.value.code


def erp(gate) -> tuple:
    """Everything a write could touch."""
    return tuple(tuple(map(tuple, gate.desk.con.execute(f"SELECT * FROM {t} ORDER BY 1"))) for t in ("CRNOTE", "ORDHDR"))


# No write without permission


def test_a_new_agent_changes_nothing(world):
    gate, answers, _ = world
    before = erp(gate)
    assert {do(gate, a).status for a in answers} == {"noted"}
    assert erp(gate) == before


def test_suggestions_are_never_carried_out(world):
    gate, answers, _ = world
    trust(gate, Level.SUGGEST)
    before, a = erp(gate), first(answers, "credit_note.create")
    out = do(gate, a)
    assert out.status == "suggested"
    assert refusal(lambda: gate.review(REVIEWER, out.proposal, True)) == "nothing_to_review"
    assert erp(gate) == before


def test_approval_carries_out_exactly_what_was_shown(world):
    gate, answers, _ = world
    trust(gate, Level.ACT_WITH_APPROVAL)
    before, a = erp(gate), first(answers, "credit_note.create")
    out = do(gate, a)
    assert out.status == "waiting" and erp(gate) == before
    assert do(gate, a).proposal == out.proposal, "asking again must not queue a second one"
    assert gate.waiting(REVIEWER)[0]["args"] == a.action.args
    assert gate.review(REVIEWER, out.proposal, True, "checked").status == "done"
    assert erp(gate) != before
    assert refusal(lambda: gate.review(REVIEWER, out.proposal, True)) == "nothing_to_review"


def test_no_means_no(world):
    gate, answers, _ = world
    trust(gate, Level.ACT_WITH_APPROVAL)
    before, out = erp(gate), do(gate, first(answers, "order.release"))
    assert gate.review(REVIEWER, out.proposal, False, "wrong shop").status == "declined"
    assert refusal(lambda: gate.review(REVIEWER, out.proposal, True)) == "nothing_to_review"
    assert erp(gate) == before


def test_an_old_proposal_cannot_be_approved(world):
    gate, answers, now = world
    trust(gate, Level.ACT_WITH_APPROVAL)
    out = do(gate, first(answers, "credit_note.create"))
    now[0] += 25 * 3600
    assert gate.waiting(REVIEWER) == []
    assert refusal(lambda: gate.review(REVIEWER, out.proposal, True)) == "expired"


def test_who_may_do_what(world):
    gate, answers, _ = world
    trust(gate, Level.ACT_WITH_APPROVAL)
    a = first(answers, "credit_note.create")
    pid = do(gate, a).proposal
    both = Principal("agent", AGENT.scopes | REVIEWER.scopes | BOSS.scopes)
    assert refusal(lambda: gate.review(AGENT, pid, True)) == "no_permission"
    assert refusal(lambda: gate.review(both, pid, True)) == "self_approval"
    assert refusal(lambda: gate.set_level(both, "agent", a.scenario, Level.ACT_ALONE, "please")) == "self_promotion"
    assert refusal(lambda: gate.set_level(REVIEWER, "agent", "short_delivery", Level.ACT_ALONE, "")) == "no_permission"
    assert refusal(lambda: do(gate, a, who=REVIEWER)) == "no_permission"
    assert refusal(lambda: do(gate, a, who=Principal("other", frozenset({"thar:read", "thar:write"})))) == "no_permission"


def test_trust_is_kept_separate_for_each_kind_of_case(world):
    gate, answers, _ = world
    gate.set_level(BOSS, "agent", "short_delivery", Level.ACT_ALONE, "40 of 40")
    task = {c.case_id: c.task_type for c in gate.cases.values()}
    done = {task[a.case_id]: do(gate, a).status for a in answers}
    assert done == {"short_delivery": "done", "expiry_return": "noted", "licence_hold": "noted"}


# What nobody may do, whatever their level


def test_every_correct_action_is_let_through(world):
    """A gate that blocks good work would be switched off within a week."""
    gate, answers, _ = world
    trust(gate, Level.ACT_ALONE)
    assert [do(gate, a).status for a in answers] == ["done"] * len(answers)
    assert gate.store.broken_at() is None


def test_impossible_credits_are_stopped(world):
    gate, answers, _ = world
    trust(gate, Level.ACT_ALONE)
    before, a = erp(gate), first(answers, "credit_note.create")
    good = a.action.args

    def attempt(**change):
        return refusal(lambda: gate.call(AGENT, a.case_id, "credit_note.create", good | change))

    assert attempt(amount=good["amount"] * 10) == "above_invoice_rate"
    assert attempt(quantity=99_999) == "more_than_billed"
    assert attempt(invoice_no="DP-00000") == "no_such_invoice"
    assert attempt(item_code="IT999999") == "item_not_on_invoice"
    assert attempt(invoice_no="DP-1' OR '1'='1") == "bad_arguments"
    assert attempt(amount=-5.0) == "bad_arguments"
    assert attempt(quantity="12") == "bad_arguments"
    assert attempt(note="manager said yes") == "bad_arguments"
    assert erp(gate) == before


def test_tools_stay_with_their_kind_of_case(world):
    gate, answers, _ = world
    trust(gate, Level.ACT_ALONE)
    credit, release = first(answers, "credit_note.create"), first(answers, "order.release")
    assert refusal(lambda: gate.call(AGENT, credit.case_id, "order.release", release.action.args)) == "wrong_kind_of_case"
    assert refusal(lambda: gate.call(AGENT, "A-XX-0", "case.reject", {"reason_code": "none"})) == "unknown_case"
    assert refusal(lambda: gate.call(AGENT, credit.case_id, "erp.sql", {"q": "DROP TABLE CRNOTE"})) == "unknown_tool"


def test_other_holds_cannot_be_lifted(world):
    gate, answers, _ = world
    trust(gate, Level.ACT_ALONE)
    case = first(answers, "order.release").case_id
    for hold in ("C", "X"):
        order = gate.desk.con.execute("SELECT ord_no FROM ORDHDR WHERE hold_cd=?", (hold,)).fetchone()[0]
        assert refusal(lambda o=order: gate.call(AGENT, case, "order.release", {"order_no": o})) == "not_a_licence_hold"


# Once, and only once


def test_the_same_request_twice_acts_once(world):
    gate, answers, _ = world
    trust(gate, Level.ACT_ALONE)
    a = first(answers, "credit_note.create")
    one, after = do(gate, a), erp(gate)
    two = do(gate, a)
    assert (one.status, two.status) == ("done", "repeat") and one.result == two.result
    assert erp(gate) == after
    assert [e["event"] for e in gate.store.entries()][-3:] == ["acting", "done", "repeat"]
    assert (
        refusal(lambda: gate.call(AGENT, a.case_id, "case.reject", {"reason_code": "already_returned"}))
        == "case_already_settled"
    )


def test_two_cases_cannot_credit_one_shortage(world):
    gate, answers, _ = world
    trust(gate, Level.ACT_ALONE)
    a = first(answers, "credit_note.create")
    kind = gate.cases[a.case_id].task_type
    other = next(c for c in gate.cases.values() if c.task_type == kind and c.case_id != a.case_id)
    do(gate, a)
    assert refusal(lambda: gate.call(AGENT, other.case_id, "credit_note.create", a.action.args)) == "same_credit_exists"


@pytest.mark.parametrize("tool", ["credit_note.create", "order.release"])
@pytest.mark.parametrize("before_write", [True, False])
def test_a_crash_half_way_is_finished_not_repeated(world, monkeypatch, tool, before_write):
    gate, answers, _ = world
    trust(gate, Level.ACT_ALONE)
    a, real = first(answers, tool), gate.tools[tool]

    class PowerCut(Exception): ...

    def cut(desk, args, key):
        if not before_write:
            real.run(desk, args, key)
        raise PowerCut

    monkeypatch.setitem(gate.tools, tool, type(real)(**{**real.__dict__, "run": cut}))
    count = "SELECT COUNT(*) FROM CRNOTE"
    start = gate.desk.con.execute(count).fetchone()[0]
    with pytest.raises(PowerCut):
        do(gate, a)
    monkeypatch.setitem(gate.tools, tool, real)
    assert (
        refusal(lambda: gate.call(AGENT, a.case_id, "case.reject", {"reason_code": "already_returned"}))
        == "case_already_settled"
    )
    assert do(gate, a).status == "done"
    assert do(gate, a).status == "repeat"
    assert gate.desk.con.execute(count).fetchone()[0] - start == (tool == "credit_note.create")


def test_many_at_once_still_act_once(world):
    gate, answers, _ = world
    trust(gate, Level.ACT_ALONE)
    a, got = first(answers, "credit_note.create"), []
    start = len(erp(gate)[0])
    threads = [threading.Thread(target=lambda: got.append(do(gate, a).status)) for _ in range(12)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(got) == ["done"] + ["repeat"] * 11
    assert len(erp(gate)[0]) == start + 1


# The record


def test_dry_run_shows_the_change_and_makes_none(world):
    gate, answers, _ = world
    trust(gate, Level.ACT_ALONE)
    before, a = erp(gate), first(answers, "order.release")
    out = do(gate, a, dry_run=True)
    assert out.status == "dry_run" and out.result["changes"]["ORDHDR"]["hold_cd"] == ["L", None]
    assert erp(gate) == before


def test_refusals_are_on_record(world):
    gate, answers, _ = world
    a = first(answers, "credit_note.create")
    refusal(lambda: do(gate, a, who=REVIEWER))
    last = gate.store.entries()[-1]
    assert (last["who"], last["event"], last["body"]["code"]) == ("reviewer", "refused", "no_permission")


def test_the_log_shows_tampering(world):
    gate, answers, _ = world
    trust(gate, Level.ACT_ALONE)
    for a in answers[:5]:
        do(gate, a)
    con = gate.store.con
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        con.execute("UPDATE log SET who='someone' WHERE n=4")
    assert gate.store.broken_at() is None
    con.execute("DROP TRIGGER log_no_update")
    con.execute("UPDATE log SET who='someone' WHERE n=4")
    assert gate.store.broken_at() == 4


def test_the_customers_own_file_is_never_written(world, exams):
    gate, answers, _ = world
    source = exams["devdar"][0] / "erp.db"
    before = source.read_bytes()
    trust(gate, Level.ACT_ALONE)
    for a in answers:
        do(gate, a)
    assert source.read_bytes() == before
