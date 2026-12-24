import pytest
from perfect import PerfectReader
from test_agent import FACTS, Spoilt, World
from test_gate import BOSS, REVIEWER

from niyukti.agent.model import Said
from niyukti.agent.rollout import roll_out
from niyukti.companies import load
from niyukti.gate import Level, Principal
from niyukti.gate.odds import acts_alone
from niyukti.gate.trust import Trust, cautious, needs_a_look

RULE = Principal("promotion-rule", frozenset({"devdar:manage"}))
KIND = "short_delivery"


@pytest.fixture
def desk(exams, tmp_path, index):
    w = World(*exams["devdar"], tmp_path, index)
    yield w.gate, Trust(w.gate, RULE)
    w.close()


def feed(trust, right, wrong=0, start=0, serious=0):
    """Right ones first, then wrong ones. Returns the moves."""
    marks = [(True, False)] * right + [(False, False)] * wrong + [(False, True)] * serious
    return [m for i, (r, s) in enumerate(marks) if (m := trust.mark("agent", KIND, f"T-{start + i}", r, s))]


def test_what_each_step_takes():
    needs = {b: [next(k for k in range(n + 1) if cautious(k, n) >= b) for n in (40, 80, 120)] for b in (0.75, 0.80, 0.90)}
    assert needs == {0.75: [36, 68, 100], 0.80: [37, 72, 105], 0.90: [40, 78, 115]}


def test_the_climb_and_the_signature(desk):
    gate, trust = desk
    moves = feed(trust, 80)
    assert [(m.was, m.now) for m in moves] == [(Level.OBSERVE, Level.SUGGEST), (Level.SUGGEST, Level.ACT_WITH_APPROVAL)]
    (last,) = feed(trust, 40, start=80)
    assert last.needs_person and gate.level("agent", KIND) is Level.ACT_WITH_APPROVAL  # recommended, not done
    with pytest.raises(ValueError, match="own recommendation"):
        trust.sign(RULE, "agent", last)
    trust.sign(BOSS, "agent", last)
    assert gate.level("agent", KIND) is Level.ACT_ALONE
    assert gate.level("agent", "expiry_return") is Level.OBSERVE  # earned for one kind only
    with pytest.raises(ValueError, match="changed since"):
        trust.sign(BOSS, "agent", last)


def test_ninety_percent_so_far_is_not_enough(desk):
    gate, trust = desk
    gate.set_level(BOSS, "agent", KIND, Level.ACT_WITH_APPROVAL, "test")
    marks = [i % 13 != 0 for i in range(1, 121)]  # 111 of 120 right: 92.5%, spread evenly
    assert not any(trust.mark("agent", KIND, f"T-{i}", ok) for i, ok in enumerate(marks))
    assert gate.level("agent", KIND) is Level.ACT_WITH_APPROVAL


def test_nothing_happens_between_looks(desk):
    gate, trust = desk
    assert feed(trust, 39) == [] and gate.level("agent", KIND) is Level.OBSERVE


def test_a_case_counts_once(desk):
    _, trust = desk
    for _ in range(50):
        trust.mark("agent", KIND, "T-1", True)
    assert trust.standing("agent", KIND).of == 1


def test_a_serious_error_starts_the_count_again(desk):
    gate, trust = desk
    feed(trust, 39, serious=1)
    assert gate.level("agent", KIND) is Level.OBSERVE and trust.standing("agent", KIND).of == 0


def test_a_serious_error_while_alone_costs_two_levels(desk):
    gate, trust = desk
    gate.set_level(BOSS, "agent", KIND, Level.ACT_ALONE, "test")
    (move,) = feed(trust, 5, serious=1)
    assert move.now is Level.SUGGEST and gate.level("agent", KIND) is Level.SUGGEST


def test_an_agent_that_slips_goes_down_one(desk):
    gate, trust = desk
    gate.set_level(BOSS, "agent", KIND, Level.ACT_WITH_APPROVAL, "test")
    (move,) = feed(trust, 10, 4)
    assert "4 wrong in its last 14" in move.why and gate.level("agent", KIND) is Level.SUGGEST


def test_the_rule_beats_the_easy_one():
    """The README quotes these. Worked out exactly, over 200 cases."""
    assert [round(100 * acts_alone(q, easy=True)) for q in (0.85, 0.90, 0.95, 0.97, 0.99)] == [14, 69, 100, 100, 100]
    assert [round(100 * acts_alone(q)) for q in (0.85, 0.90, 0.95, 0.97, 0.99)] == [0, 2, 44, 85, 100]


def test_spot_checks_cannot_be_chosen():
    looked = [needs_a_look(f"A-RO-SD-{i:04d}") for i in range(1000)]
    assert 160 < sum(looked) < 240 and looked == [needs_a_look(f"A-RO-SD-{i:04d}") for i in range(1000)]


# Six hundred cases, start to finish


@pytest.fixture(scope="module")
def rollout_split(tmp_path_factory):
    folder = tmp_path_factory.mktemp("rollout")
    return folder, *load("devdar").build("rollout", folder)


def test_a_good_agent_earns_its_way_up(rollout_split, tmp_path, index):
    w = World(*rollout_split, tmp_path, index)
    from langgraph.checkpoint.memory import InMemorySaver

    done = roll_out(w.agent(saved=InMemorySaver()), w.gate, Trust(w.gate, RULE), w.pairs, REVIEWER, BOSS)
    got = done.summary()
    assert got["agent_right"] == got["cases"] == 600 and got["alone_wrong"] == 0
    assert {w.gate.level("agent", k) for k in ("short_delivery", "expiry_return", "licence_hold")} == {Level.ACT_ALONE}
    assert got["alone"] == 3 * 80  # 120 cases to earn it, 80 left, for each kind
    assert 0.02 < 1 - got["staff_right"] / 600 < 0.07
    assert got["agent_right_if_staff_were_the_key"] == got["staff_right"]  # marked against staff alone, it would look worse
    assert w.gate.store.broken_at() is None
    w.close()


def test_a_poor_agent_never_acts_alone(rollout_split, tmp_path, index):
    """Right about five times in six, and wrong in ways no check can catch: it refuses what it should grant."""
    w = World(*rollout_split, tmp_path, index)

    class Poor(PerfectReader):
        def ask(self, q, history=()):
            said = super().ask(q, history)
            if q.step == "decide" and sum(map(ord, q.data["case"]["case_id"])) % 6 == 0:
                reply = {**said.reply, "action": {"tool": "case.reject", "args": {"reason_code": "outside_return_period"}}}
                return Said(reply)
            return said

    from langgraph.checkpoint.memory import InMemorySaver

    poor = w.agent(Poor(w.pairs, FACTS), InMemorySaver())
    done = roll_out(poor, w.gate, Trust(w.gate, RULE), w.pairs, REVIEWER, BOSS)
    assert done.summary()["alone"] == 0 and done.summary()["agent_right"] < 540
    assert not any(d.status == "done" and not d.right for d in done.days)  # nothing wrong reached the ERP
    w.close()


def test_steps_can_be_watched_one_at_a_time(exams, tmp_path, index):
    from langgraph.checkpoint.memory import InMemorySaver

    w = World(*exams["devdar"], tmp_path, index)
    w.gate.set_level(BOSS, "agent", KIND, Level.ACT_WITH_APPROVAL, "test")
    case, _ = w.case("shortage_confirmed")
    agent = w.agent(Spoilt(w.reader, "never", None), InMemorySaver())
    seen = list(agent.steps(case))
    assert [name for name, _ in seen] == ["read", "look", "version", "sums", "decide", "check", "waiting"]
    w.gate.review(REVIEWER, seen[-1][1]["proposal"], True)
    ((name, change),) = agent.steps(None, case.case_id, {"approve": True})
    assert name == "act" and change["outcome"]["status"] == "repeat"
    w.close()
