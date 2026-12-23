"""Scores the agent on a split, and shows at which step the wrong ones went wrong."""

from __future__ import annotations

import json
import tempfile
import time
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from math import sqrt
from pathlib import Path
from typing import Any

from niyukti.contract import Answer, Case, grade
from niyukti.discovery import discover
from niyukti.discovery.questions import Question
from niyukti.discovery.run import Customer
from niyukti.gate import Gate, Principal
from niyukti.search import Index, database

from .briefing import Briefing, brief
from .check import deciding
from .gather import plain
from .graph import Agent, State, kinds
from .model import Model, ModelError
from .plain import PlainAgent
from .toolbox import Direct

STEPS = ("facts", "rules", "clause", "decision", "action")


def first_days(company: str, systems: Path) -> Briefing:
    """Discovery, then the customer's answers. In a real posting a person answers; here the planted list does."""
    customer = Customer(company)

    def reply(q: Question) -> str | None:
        known = customer.reply(q)
        return known.answer if known else None

    return brief(discover(systems), reply)


@contextmanager
def posted(
    company: str, folder: Path, cases: Iterable[Case], model: Model, told: Briefing | None = None, plain_loop: bool = False
) -> Iterator[Agent | PlainAgent]:
    """An agent at its desk. It starts at Observe, so whatever it decides, nothing changes."""
    if company != "devdar":
        raise SystemExit(f"{company} has no tools behind the gate yet")
    from niyukti.companies.devdar.desk import TOOLKIT, DevdarDesk

    with database() as url, tempfile.TemporaryDirectory() as work:
        index = Index(url)
        gate = Gate(company, DevdarDesk(folder / "systems", Path(work), index), TOOLKIT, cases)
        box = Direct(gate, Principal("agent", frozenset({f"{company}:read", f"{company}:write"})))
        try:
            if plain_loop:
                yield PlainAgent(box, model)
            else:
                yield Agent(box, model, told if told is not None else first_days(company, folder / "systems"), kinds(company))
        finally:
            gate.store.close()
            gate.desk.close()
            index.close()


def interval(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% Wilson interval: what a score of k out of n is really worth."""
    if not n:
        return 0.0, 0.0
    p, d = k / n, 1 + z * z / n
    mid, half = (p + z * z / (2 * n)) / d, z * sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return round(max(0.0, mid - half), 3), round(min(1.0, mid + half), 3)


def mark(case: Case, answer: Answer, s: State) -> dict[str, Any]:
    out, used = s.get("outcome") or {}, s.get("calls", [])
    settled = deciding(s.get("reply") or {})
    named = {f"{p.document} {p.clause}" for p in answer.policy}
    if out.get("decision") == "approve" and "facts" not in s:  # the plain agent never says what was asked for
        less = out["args"].get("quantity", 0) < answer.request_facts.get("qty", 0)
        out = {**out, "decision": "approve_partial" if less else "approve"}
    got = grade(answer, out.get("decision", ""), out.get("tool", ""), out.get("args", {}))
    facts = sorted(plain(v) for v in s.get("facts", {}).values() if v is not None)
    return {
        "case_id": case.case_id,
        "kind": case.task_type,
        "language": case.language,
        "phrasing": answer.phrasing,
        "facts": facts == sorted(plain(v) for v in answer.request_facts.values()),
        "rules": named <= {f"{c['document']} {c['clause']}" for c in s.get("clauses", [])},
        "clause": settled is not None and settled["clause"] in named,
        "decision": got.decision_ok,
        "action": got.action_ok,
        "correct": got.correct,
        "serious": got.serious_error,
        "handed_over": out.get("status") == "handed_over",
        "tries": len(s.get("history", [])) + 1,
        "calls": len(used),
        "tokens_in": sum(u["in"] for u in used),
        "tokens_out": sum(u["out"] for u in used),
        "seconds": round(sum(u["seconds"] for u in used), 2),
        "want": {"decision": answer.decision.value, **answer.action.model_dump(), "policy": sorted(named)},
        "got": {k: out.get(k) for k in ("status", "decision", "tool", "args", "clause", "why") if k in out},
    }


def score(
    agent: Agent | PlainAgent,
    pairs: list[tuple[Case, Answer]],
    keep: Path | None = None,
    workers: int = 1,
    tell: Callable[[str], None] = print,
) -> list[dict[str, Any]]:
    """Each marked case is written at once, so a run that stops half-way continues from there."""
    done: dict[str, dict[str, Any]] = {}
    if keep and keep.exists():
        for line in keep.read_text("utf-8").splitlines():
            try:
                row = json.loads(line)
                done[row["case_id"]] = row
            except (json.JSONDecodeError, KeyError):
                continue
        keep.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in done.values()), "utf-8")
    todo, started = [p for p in pairs if p[0].case_id not in done], time.time()

    def one(pair: tuple[Case, Answer]) -> dict[str, Any]:
        try:
            return mark(*pair, agent.work(pair[0]))
        except ModelError as e:  # no answer is a wrong answer, never a skipped one
            return mark(*pair, {"outcome": {"status": "handed_over", "why": str(e)}})

    with ThreadPoolExecutor(workers) as pool:
        for i, row in enumerate(pool.map(one, todo), 1):
            done[row["case_id"]] = row
            if keep:
                with keep.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(row, ensure_ascii=False) + "\n")
            if i % 10 == 0 or i == len(todo):
                right = sum(r["correct"] for r in done.values())
                tell(f"  {len(done)}/{len(pairs)} cases, {right} right, {(time.time() - started) / i:.1f}s a case")
    return [done[c.case_id] for c, _ in pairs]


def summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(rows)
    share = lambda some: {"right": sum(r["correct"] for r in some), "of": len(some)}  # noqa: E731
    first = Counter(next((s for s in STEPS if not r[s]), "none") for r in rows if not r["correct"])
    groups = {
        g: {v: share([r for r in rows if r[g] == v]) for v in sorted({r[g] for r in rows})}
        for g in ("kind", "language", "phrasing")
    }
    secs = sorted(r["seconds"] for r in rows)
    right = sum(r["correct"] for r in rows)
    return {
        "cases": n,
        "right": right,
        "accuracy": round(right / n, 4),
        "ci95": interval(right, n),
        "serious_errors": sum(r["serious"] for r in rows),
        "handed_over": sum(r["handed_over"] for r in rows),
        "steps_right": {s: sum(r[s] for r in rows) for s in STEPS},
        "first_step_wrong": dict(first),
        **groups,
        "corrected": sum(r["tries"] > 1 for r in rows),
        "calls_per_case": round(sum(r["calls"] for r in rows) / n, 2),
        "tokens_in": round(sum(r["tokens_in"] for r in rows) / n),
        "tokens_out": round(sum(r["tokens_out"] for r in rows) / n),
        "seconds_p50": secs[n // 2],
        "seconds_p95": secs[int(0.95 * (n - 1))],
    }
