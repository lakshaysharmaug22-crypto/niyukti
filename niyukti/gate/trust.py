"""When an agent has earned the next level, and when it loses one.

The tempting rule is to promote an agent once it is right 90% of the time. A running average crosses 90% by luck
sooner or later. Here the *cautious* end of the estimate has to clear the bar, and it is looked at only after 40,
80 and 120 marked cases, so luck gets three tries and not a hundred.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from hashlib import sha256
from math import sqrt
from typing import Any

from .core import Gate, Principal
from .levels import Level

LOOKS = (40, 80, 120)
BARS = {Level.OBSERVE: 0.75, Level.SUGGEST: 0.80, Level.ACT_WITH_APPROVAL: 0.90}
RECENT, TOO_MANY = 20, 4  # four wrong in the last twenty and the agent is slipping
SPOT_CHECK = 5  # an agent that acts alone still has one case in five looked at


def cautious(right: int, of: int, z: float = 1.96) -> float:
    """The low end of the 95% range (Wilson): what a score of right out of `of` proves, not what it suggests."""
    if not of:
        return 0.0
    p, d = right / of, 1 + z * z / of
    return max(0.0, (p + z * z / (2 * of) - z * sqrt(p * (1 - p) / of + z * z / (4 * of * of))) / d)


@dataclass(frozen=True)
class Standing:
    agent: str
    task: str
    level: Level
    right: int
    of: int
    proven: float
    bar: float | None  # None once it acts alone
    next_look: int | None

    def shown(self) -> dict[str, Any]:
        return asdict(self) | {"level": self.level.name, "proven": round(self.proven, 4)}


@dataclass(frozen=True)
class Move:
    task: str
    was: Level
    now: Level
    why: str
    needs_person: bool = False  # the last step is a recommendation until a person signs it


def needs_a_look(case_id: str) -> bool:
    """Which cases of a trusted agent are spot-checked. It follows from the case number, so nobody can choose."""
    return sha256(case_id.encode()).digest()[0] % SPOT_CHECK == 0


class Trust:
    """Keeps the marks and applies the rule. It speaks to the gate as its own account, with the right to manage
    levels and nothing else."""

    def __init__(self, gate: Gate, rule: Principal) -> None:
        self.gate, self.rule = gate, rule
        gate.store.con.execute(
            "CREATE TABLE IF NOT EXISTS marks (n INTEGER PRIMARY KEY, agent TEXT, company TEXT, task TEXT, case_id TEXT, "
            "right INTEGER, serious INTEGER, level INTEGER, counts INTEGER, UNIQUE (agent, company, case_id))"
        )

    def _marks(self, agent: str, task: str, only: str = "1") -> list[Any]:
        return self.gate.store.con.execute(
            f"SELECT right, serious FROM marks WHERE agent=? AND company=? AND task=? AND {only} ORDER BY n",
            (agent, self.gate.company, task),
        ).fetchall()

    def standing(self, agent: str, task: str) -> Standing:
        level, rows = self.gate.level(agent, task), self._marks(agent, task, "counts=1")
        right = sum(r["right"] for r in rows)
        ahead = next((n for n in LOOKS if n > len(rows)), None)
        bar = BARS.get(level)
        return Standing(agent, task, level, right, len(rows), cautious(right, len(rows)), bar, ahead if bar else None)

    def mark(self, agent: str, task: str, case_id: str, right: bool, serious: bool = False) -> Move | None:
        """One settled case. The same case is never counted twice. Returns a move, if this case caused one."""
        level = self.gate.level(agent, task)
        with self.gate.store.locked() as con:
            row = (agent, self.gate.company, task, case_id, int(right), int(serious), int(level))
            new = con.execute(
                "INSERT OR IGNORE INTO marks (agent, company, task, case_id, right, serious, level, counts) "
                "VALUES (?,?,?,?,?,?,?,1)",
                row,
            )
            if not new.rowcount:
                return None
        move = self._move(agent, task, level, serious)
        if move and not move.needs_person:
            self._settle(self.rule, agent, move)
        return move

    def _move(self, agent: str, task: str, level: Level, serious: bool) -> Move | None:
        if serious:
            if level is Level.ACT_ALONE:
                return Move(task, level, Level.SUGGEST, "a serious error while acting alone")
            self._start_again(agent, task)
            return None
        rows = self._marks(agent, task, "counts=1")
        wrong = sum(not r["right"] for r in rows[-RECENT:])
        if level > Level.OBSERVE and wrong >= TOO_MANY:
            return Move(task, level, Level(level - 1), f"{wrong} wrong in its last {min(RECENT, len(rows))}")
        n, bar = len(rows), BARS.get(level)
        if bar is None or n not in LOOKS:
            return None
        right = sum(r["right"] for r in rows)
        proven = cautious(right, n)
        if proven >= bar:
            why = f"{right} of {n} right, which proves at least {proven:.0%}; the bar is {bar:.0%}"
            return Move(task, level, Level(level + 1), why, needs_person=level + 1 == Level.ACT_ALONE)
        if n == LOOKS[-1]:
            self._start_again(agent, task)
        return None

    def _start_again(self, agent: str, task: str) -> None:
        with self.gate.store.locked() as con:
            con.execute("UPDATE marks SET counts=0 WHERE agent=? AND company=? AND task=?", (agent, self.gate.company, task))

    def _settle(self, who: Principal, agent: str, move: Move) -> None:
        self.gate.set_level(who, agent, move.task, move.now, move.why)
        self._start_again(agent, move.task)

    def sign(self, person: Principal, agent: str, move: Move) -> None:
        """A person confirms the step to acting alone. The rule only recommends it."""
        if person.name == self.rule.name:
            raise ValueError("the rule cannot sign its own recommendation")
        if self.gate.level(agent, move.task) is not move.was:
            raise ValueError("the level has changed since this was recommended")
        self._settle(person, agent, move)
