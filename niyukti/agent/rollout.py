"""Walks an agent through its first months: 600 cases in the order they arrived, beside staff who make mistakes too.

The staff here are simulated. They get a set share of cases wrong, because a real desk does, and an agent that is
marked only against them would be marked down for being right. When the two disagree, a reviewer settles it.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any

from niyukti.contract import Answer, Case
from niyukti.gate import Gate, Level, Principal
from niyukti.gate.trust import Move, Trust, needs_a_look
from niyukti.splits import rng

from .bench import mark
from .graph import Agent, State
from .model import ModelError

STAFF_SLIP = 0.04
AGENT = "agent"


@dataclass
class Day:
    """One case on the way from Observe to Act alone."""

    case_id: str
    kind: str
    level: str
    right: bool
    serious: bool
    staff_right: bool
    hands: str  # who had to touch it: staff, reviewer, spot check or nobody
    status: str
    marked: bool
    proven: float
    of: int
    move: dict[str, Any] | None = None


@dataclass
class Rollout:
    days: list[Day] = field(default_factory=list)

    def summary(self) -> dict[str, Any]:
        n = len(self.days)
        alone = [d for d in self.days if d.level == Level.ACT_ALONE.name]
        only_staff = sum(d.right and d.staff_right for d in self.days)
        return {
            "cases": n,
            "agent_right": sum(d.right for d in self.days),
            "agent_right_if_staff_were_the_key": only_staff,
            "staff_right": sum(d.staff_right for d in self.days),
            "alone": len(alone),
            "alone_wrong": sum(not d.right for d in alone),
            "no_hands": sum(d.hands == "nobody" for d in self.days),
            "moves": [{"case": i, **d.move} for i, d in enumerate(self.days, 1) if d.move],
        }


def roll_out(
    agent: Agent,
    gate: Gate,
    trust: Trust,
    pairs: Iterable[tuple[Case, Answer]],
    reviewer: Principal,
    supervisor: Principal,
    seen: Callable[[Day, State], None] | None = None,
) -> Rollout:
    out, dice = Rollout(), rng("staff", gate.company)
    for case, answer in pairs:
        level = gate.level(AGENT, case.task_type)
        staff_right = dice.random() >= STAFF_SLIP
        try:
            s = agent.work(case)
        except ModelError as e:
            s = {"outcome": {"status": "handed_over", "why": str(e)}}
        if waiting := s.get("__interrupt__"):
            shown = waiting[0].value  # type: ignore[index]
            row = mark(case, answer, {**s, "outcome": shown})
            gate.review(reviewer, shown["proposal"], row["correct"], "" if row["correct"] else "not what the rules say")
            s = agent.carry_on(case.case_id, {"approve": row["correct"], "note": "settled by the reviewer"})
        else:
            row = mark(case, answer, s)
        looked = level is not Level.ACT_ALONE or needs_a_look(case.case_id)
        move: Move | None = None
        if looked:
            move = trust.mark(AGENT, case.task_type, case.case_id, row["correct"], row["serious"])
            if move and move.needs_person:
                trust.sign(supervisor, AGENT, move)
        now = trust.standing(AGENT, case.task_type)
        day = Day(
            case_id=case.case_id,
            kind=case.task_type,
            level=level.name,
            right=row["correct"],
            serious=row["serious"],
            staff_right=staff_right,
            hands=_hands(level, looked, row["handed_over"], row["correct"] and staff_right),
            status=(s.get("outcome") or {}).get("status", ""),
            marked=looked,
            proven=round(now.proven, 4),
            of=now.of,
            move={"task": move.task, "from": move.was.name, "to": move.now.name, "why": move.why} if move else None,
        )
        out.days.append(day)
        if seen:
            seen(day, s)
    return out


def _hands(level: Level, looked: bool, handed_over: bool, agree: bool) -> str:
    if handed_over:
        return "staff"
    if level is Level.ACT_ALONE:
        return "spot check" if looked else "nobody"
    if level is Level.ACT_WITH_APPROVAL:
        return "reviewer"
    return "staff" if agree else "staff and reviewer"
