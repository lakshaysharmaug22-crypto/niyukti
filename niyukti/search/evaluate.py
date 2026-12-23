"""Does search put the clause that decides a case in front of the agent?

Every case in the answer key names its clauses, so each one is a labelled question. Three ways are compared.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

import niyukti.companies as companies
from niyukti.contract import Answer, Case
from niyukti.discovery.systems import open_systems

from .clauses import Clause, read_clauses
from .index import Index

WAYS = {
    "top 5 clauses for the message": "message",
    "top 5 clauses for the kind of case": "kind",
    "find the documents, then read them whole": "whole",
}


@dataclass(frozen=True)
class Found:
    company: str
    way: str
    cases: int
    complete: int  # every clause the key names was there
    words: int  # average length of what the agent has to read


def _gold(company: str, answer: Answer) -> set[tuple[str, str]]:
    key = yaml.safe_load((Path(companies.__file__).parent / company / "key.yaml").read_text("utf-8"))
    alias = key.get("documents", {})
    return {(alias.get(p.document, p.document), p.clause) for p in answer.policy}


def evaluate(index: Index, company: str, systems: Path, pairs: list[tuple[Case, Answer]], how: str = "both") -> list[Found]:
    index.add(company, read_clauses(open_systems(systems).documents))
    gold = [_gold(company, a) for _, a in pairs]
    out = []
    for name, way in WAYS.items():
        complete = words = 0
        known: dict[str, list[Clause]] = {}
        for (case, _), want in zip(pairs, gold, strict=True):
            query = case.request if way == "message" else case.task_type.replace("_", " ")
            if query not in known:
                got = index.search(query, company, k=5, how=how)
                known[query] = index.whole(company, {c.document for c in got}) if way == "whole" else got
            complete += want <= {(c.document, c.number) for c in known[query]}
            words += sum(len(c.text.split()) for c in known[query])
        out.append(Found(company, name, len(pairs), complete, round(words / len(pairs))))
    return out
