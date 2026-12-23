"""Works out what each column means from its name, its table and its values.

This is the plain, rule-based reader. It is the baseline a language model has to beat.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

from .profile import Profile

SURE = 0.75


@dataclass(frozen=True)
class Meaning:
    ref: str
    concept: str | None
    confidence: float
    runner_up: str | None


@lru_cache(maxsize=1)
def _glossary() -> dict:
    return yaml.safe_load((Path(__file__).parent / "glossary.yaml").read_text("utf-8"))


def words(name: str) -> list[str]:
    """CUSTMST becomes customer, master. Names are cut greedily into known abbreviations."""
    known = _glossary()["abbreviations"]
    out: list[str] = []
    for part in re.findall(r"[a-z]+", name.lower()):
        while part:
            cut = next((n for n in range(len(part), 1, -1) if part[:n] in known), len(part))
            piece, part = part[:cut], part[cut:]
            out += known.get(piece, piece).split()
    return out


def _fit(concept: dict, column: list[str], table: list[str], kind: str) -> float:
    """How well a column's own words cover the idea, with the table's words as weaker support."""
    hits, used = 0.0, set()
    for need in concept["words"]:
        options = set(need.split("|"))
        if own := options & set(column):
            hits += 1
            used |= own
        elif options & set(table):
            hits += 0.7
    covered = hits / len(concept["words"])
    explained = len(used) / len(set(column)) if column else 0.0
    if not used:
        return 0.0
    return (0.55 * covered + 0.45 * explained) * (1.0 if kind in concept["kinds"] else 0.55)


def read_fields(profiles: list[Profile]) -> list[Meaning]:
    concepts = _glossary()["concepts"]
    out = []
    for p in profiles:
        column, table = words(p.column), words(p.table)
        ranked = sorted(((_fit(c, column, table, p.kind), len(c["words"]), name) for name, c in concepts.items()), reverse=True)
        best, second = ranked[0], ranked[1]
        found = best[0] > 0
        out.append(Meaning(p.ref, best[2] if found else None, round(best[0], 2), second[2] if second[0] > 0 else None))
    return out
