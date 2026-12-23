"""What the agent was told on its first days, taken from discovery and the customer's replies.

A question nobody asked leaves a hole here: the code stays a bare 7, and the agent meets it unprepared.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from niyukti.discovery.fields import words
from niyukti.discovery.profile import PARTS_FIRST
from niyukti.discovery.questions import Question, View, described_codes
from niyukti.discovery.run import Findings

SURE_ENOUGH = 0.5


@dataclass(frozen=True)
class Note:
    table: str  # empty for a note about the documents
    question: str
    answer: str


@dataclass(frozen=True)
class Briefing:
    names: dict[str, str] = field(default_factory=dict)  # GATELOG.qty_r -> quantity_received
    codes: dict[str, dict[str, str]] = field(default_factory=dict)  # CUSTMST.stat_cd -> {7: under dispute ...}
    day_first: tuple[str, ...] = ()
    notes: tuple[Note, ...] = ()

    def name(self, ref: str) -> str:
        return self.names.get(ref, ref.split(".")[-1])

    def value(self, ref: str, value: Any) -> Any:
        """Dates come out year first. Everything else is left as the customer typed it."""
        if ref in self.day_first and isinstance(value, str) and (m := PARTS_FIRST.match(value)):
            return f"{m[3]}-{m[2]}-{m[1]}{value[10:]}"
        return value

    def meaning(self, ref: str, value: Any) -> str | None:
        return self.codes.get(ref, {}).get(str(value))

    def save(self, path: Path) -> None:
        path.write_text(json.dumps(asdict(self), indent=2, ensure_ascii=False) + "\n", "utf-8")

    @staticmethod
    def load(path: Path) -> Briefing:
        raw = json.loads(path.read_text("utf-8"))
        return Briefing(raw["names"], raw["codes"], tuple(raw["day_first"]), tuple(Note(**n) for n in raw["notes"]))


def label(table: str) -> str:
    """GATELOG becomes gate log."""
    return " ".join(words(table))


def brief(found: Findings, reply: Callable[[Question], str | None]) -> Briefing:
    """reply is the customer: an answer, or None when they have nothing to add."""
    view = View(found.systems, {p.ref: p for p in found.profiles}, {m.ref: m for m in found.fields}, found.links)
    names = {m.ref: m.concept for m in found.fields if m.concept and m.confidence >= SURE_ENOUGH}
    codes = {ref: dict(values) for ref, values in described_codes(view).items()}
    day_first, notes = [], []
    tables = {t.name for t in found.systems.tables}
    for q in found.questions:
        answer = reply(q)
        ref, _, code = q.about.partition("=")
        if q.kind == "day_month_order" and "day first" in f"{answer or ''} {q.guess or ''}".lower():
            day_first.append(ref)
        elif q.kind in ("undocumented_code", "rows_that_count") and answer:
            known = codes.setdefault(ref, {}).get(code)
            codes[ref][code] = f"{known}. {_statement(q)} {answer}" if known else answer
        elif answer:
            table = ref.split(".")[0]
            notes.append(Note(table if table in tables else "", q.ask, answer))
    return Briefing(names, codes, tuple(day_first), tuple(notes))


def _statement(q: Question) -> str:
    return re.sub(r"^Do \w+ rows with \w+ = \w+ count", "Do these count", q.ask)
