"""Opens every record a case points to, without asking a model which.

Each tool says what its arguments are ("invoice number"), and discovery knows which columns hold the same thing.
So the agent can follow the trail by itself: message -> invoice -> item -> batch -> expiry date. That costs no
tokens, never forgets a table, and works at a company it has not seen. The model is kept for what needs judgement.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from itertools import product
from typing import Any

from niyukti.contract import Case
from niyukti.gate import Refused

from .briefing import Briefing, label
from .toolbox import Toolbox, ToolInfo

MOST_CALLS = 24


@dataclass
class Record:
    table: str
    values: dict[str, Any]  # by meaning: quantity_received -> 46
    means: dict[str, str] = field(default_factory=dict)  # what a code stands for
    gaps: dict[str, str] = field(default_factory=dict)  # how far each date is from the request


@dataclass
class Evidence:
    records: list[Record] = field(default_factory=list)
    empty: list[str] = field(default_factory=list)  # tables that were opened and held nothing for this case
    calls: list[str] = field(default_factory=list)


def plain(value: Any) -> str:
    return " ".join(str(value).split()).casefold()


def _moment(value: Any) -> tuple[datetime, bool] | None:
    text = str(value)
    for form, timed in (("%Y-%m-%d %H:%M", True), ("%Y-%m-%dT%H:%M:%S", True), ("%Y-%m-%d", False)):
        try:
            return datetime.strptime(text, form), timed
        except ValueError:
            continue
    return None


def gap(value: Any, request: datetime) -> str | None:
    """How far a date is from the request, worked out here because models are poor at it."""
    found = _moment(value)
    if not found:
        return None
    moment, timed = found
    if timed:
        hours = (request - moment).total_seconds() / 3600
        return f"{abs(hours):.2f} hours {'before' if hours >= 0 else 'after'} the request"
    days = (request.date() - moment.date()).days
    if days == 0:
        return "the day of the request"
    return f"{abs(days)} day{'s' if abs(days) > 1 else ''} {'before' if days > 0 else 'after'} the request"


def read_rows(result: dict[str, Any], told: Briefing, request: datetime) -> tuple[list[Record], list[str]]:
    records, empty = [], []
    for table, rows in result.items():
        if not rows:
            empty.append(label(table))
        for row in rows:
            r = Record(label(table), {})
            for column, raw in row.items():
                ref, name = f"{table}.{column}", told.name(f"{table}.{column}")
                if name == "row_id":
                    continue
                r.values[name] = value = told.value(ref, raw)
                if meaning := told.meaning(ref, raw):
                    r.means[name] = meaning
                if away := gap(value, request):
                    r.gaps[name] = away
            records.append(r)
    return records, empty


def gather(case: Case, facts: dict[str, Any], tools: Iterable[ToolInfo], box: Toolbox, told: Briefing) -> Evidence:
    """facts are what the message states, by meaning. What it states is never widened by what the records hold."""
    stated = {k: {plain(v): v} for k, v in facts.items() if v is not None}
    known: dict[str, dict[str, Any]] = {**stated, "customer_name": {plain(case.sender): case.sender}}
    fixed = set(known)
    usable = [t for t in tools if not t.writes and t.fits(case.task_type) and t.concepts() and all(t.concepts().values())]
    evidence = Evidence()
    done: set[tuple[str, ...]] = set()
    while True:
        fresh = 0
        for tool in usable:
            wants = tool.concepts()
            for values in product(*(list(known.get(c or "", {}).values()) for c in wants.values())):
                key = (tool.name, *map(plain, values))
                if key in done or len(done) >= MOST_CALLS:
                    continue
                done.add(key)
                fresh += 1
                evidence.calls.append(f"{tool.name}({', '.join(map(str, values))})")
                try:
                    result = box.call(case.case_id, tool.name, dict(zip(wants, values, strict=True))).result
                except Refused:  # such as an invoice number typed in a way no tool accepts
                    continue
                records, empty = read_rows(result, told, case.received_at)
                evidence.records += records
                evidence.empty += empty
        if not fresh:
            return evidence
        evidence.records = _about(evidence.records, stated)
        for r in evidence.records:
            for concept, value in r.values.items():
                if value is not None and concept not in fixed:
                    known.setdefault(concept, {})[plain(value)] = value


def _about(records: list[Record], stated: dict[str, dict[str, Any]]) -> list[Record]:
    """When the message names one item and a record gives that name a code, other items' lines are left out."""
    for name in (c for c in stated if c.endswith("_name")):
        code = name.removesuffix("_name") + "_code"
        mine = {plain(r.values[code]) for r in records if code in r.values and plain(r.values.get(name)) in stated[name]}
        if mine:
            records = [r for r in records if code not in r.values or plain(r.values[code]) in mine]
    return records
