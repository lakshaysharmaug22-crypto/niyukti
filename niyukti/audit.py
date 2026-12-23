"""Checks that would embarrass us later if we skipped them now."""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

from niyukti.companies import load
from niyukti.contract import Answer, Case, grade
from niyukti.splits import UNSEEN_COMPANY


def disagreements(company: str, systems: Path, cases: list[Case], answers: list[Answer]) -> list[str]:
    """Solve every case a second way and list the ones where the key says something else."""
    solve, out = load(company).solve, []
    for case, answer in zip(cases, answers, strict=True):
        decision, tool, args = solve(systems, case, answer.request_facts)
        if not grade(answer, decision, tool, args).correct:
            out.append(
                f"{case.case_id} ({answer.scenario}): key {answer.decision}/{answer.action.args}, solver {decision}/{args}"
            )
    return out


def _plain(text: str) -> str:
    return re.sub(r"\s+", " ", text.casefold())


def missing_facts(cases: list[Case], answers: list[Answer]) -> list[str]:
    """Every fact the key relies on must actually be written in the message."""
    out = []
    for case, answer in zip(cases, answers, strict=True):
        text = _plain(case.request)
        out += [
            f"{case.case_id}: {k}={v!r} is not in the request"
            for k, v in answer.request_facts.items()
            if _plain(str(v)) not in text
        ]
    return out


def _reference(answer: Answer) -> str | None:
    f = answer.request_facts
    return next((str(f[k]) for k in ("invoice", "order", "lr", "serial") if k in f), None)


def leaks(groups: dict[str, tuple[list[Case], list[Answer]]]) -> list[str]:
    """Compare the exam with every other split of the same company."""
    exam_cases, exam_answers = groups["exam"]
    texts = {_plain(c.request) for c in exam_cases}
    refs = {_reference(a) for a in exam_answers} - {None}
    out = []
    for name, (cases, answers) in groups.items():
        if name == "exam":
            continue
        same_ref = refs & {_reference(a) for a in answers}
        if same_ref:
            out.append(f"{name}: {len(same_ref)} reference numbers also in the exam")
        numbered = {_plain(c.request) for c, a in zip(cases, answers, strict=True) if _reference(a)}
        if texts & numbered:
            out.append(f"{name}: {len(texts & numbered)} messages also in the exam")
        if any(a.phrasing == "exam_only" for a in answers):
            out.append(f"{name}: uses wording reserved for the exam")
    return out


def best_constant(cases: list[Case], answers: list[Answer]) -> dict[str, float]:
    """Score of someone who gives the same reply to every case of a task. The floor to beat."""
    out = {}
    for task in dict.fromkeys(c.task_type for c in cases):
        replies = Counter(
            (a.decision, a.action.tool, tuple(sorted((k, str(v)) for k, v in a.action.args.items())))
            for c, a in zip(cases, answers, strict=True)
            if c.task_type == task
        )
        out[task] = max(replies.values()) / sum(replies.values())
    return out


def unseen_rule(company: str, splits: list[str]) -> list[str]:
    bad = [s for s in splits if s in ("train", "dev")]
    return [f"{company} must not have {s} data" for s in bad] if company == UNSEEN_COMPANY else []
