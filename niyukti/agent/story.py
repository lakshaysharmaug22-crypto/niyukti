"""One case as a list of steps a screen can show. The hosted console plays recordings of these; a local one gets
them live from the same function, so what is recorded and what is watched cannot drift apart."""

from __future__ import annotations

import time
from collections.abc import Generator
from typing import Any

from niyukti.contract import Case

from .graph import Agent

Steps = Generator[dict[str, Any], None, None]

SHOWN = {
    "read": ("facts",),
    "look": ("evidence",),
    "version": ("basis", "versions", "clauses"),
    "sums": ("sums",),
    "decide": ("reply",),
    "check": ("problem", "outcome"),
    "act": ("outcome",),
}


def step(name: str, change: dict[str, Any], seconds: float) -> dict[str, Any]:
    data = change if name == "waiting" else {k: change[k] for k in SHOWN[name] if k in change}
    return {"step": name, "seconds": round(seconds, 2), "data": data}


def tell(agent: Agent, case: Case | None, case_id: str = "", review: dict[str, Any] | None = None) -> Steps:
    last = time.perf_counter()
    for name, change in agent.steps(case, case_id, review):
        now = time.perf_counter()
        yield step(name, change, now - last)
        last = now


def cover(case: Case, level: str) -> dict[str, Any]:
    """What is known about a case before any work is done."""
    return {
        "id": case.case_id,
        "kind": case.task_type,
        "received": case.received_at.isoformat(),
        "sender": case.sender,
        "language": case.language,
        "message": case.request,
        "level": level,
    }
