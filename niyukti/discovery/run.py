"""Runs discovery on a folder, puts the questions to the customer, and marks the result."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

import niyukti.companies as companies
from niyukti.companies.traps import Trap, traps

from .fields import Meaning, read_fields
from .links import Link, find_links
from .profile import Profile, profile
from .questions import Question, View, questions
from .systems import Systems, open_systems


@dataclass(frozen=True)
class Findings:
    systems: Systems
    profiles: list[Profile]
    fields: list[Meaning]
    links: list[Link]
    questions: list[Question]


def discover(folder: Path) -> Findings:
    """Everything here comes from the customer's files. The company's name is never passed in."""
    systems = open_systems(folder)
    return examine(systems)


def examine(systems: Systems) -> Findings:
    profiles = [p for t in systems.tables for p in profile(t)]
    fields, links = read_fields(profiles), find_links(systems, profiles)
    view = View(systems, {p.ref: p for p in profiles}, {m.ref: m for m in fields}, links)
    return Findings(systems, profiles, fields, links, questions(view))


def _key(company: str) -> dict:
    return yaml.safe_load((Path(companies.__file__).parent / company / "key.yaml").read_text("utf-8"))


class Customer:
    """Answers what is asked and nothing more. What the agent fails to ask about, it never learns."""

    def __init__(self, company: str) -> None:
        self.known = {t.id: t for t in traps(company)}
        self.about = {tuple(v): k for k, v in _key(company)["questions"].items()}

    def reply(self, q: Question) -> Trap | None:
        found = self.about.get((q.kind, q.about))
        return self.known[found] if found else None


@dataclass(frozen=True)
class Score:
    fields_right: int
    fields: int
    wrong: list[tuple[str, str | None, str]]
    asked: list[str]
    missed: list[str]
    extra: list[Question]


def score(found: Findings, company: str) -> Score:
    truth: dict[str, str] = _key(company)["fields"]
    got = {m.ref: m.concept for m in found.fields}
    wrong = [(ref, got.get(ref), want) for ref, want in truth.items() if got.get(ref) != want]
    customer = Customer(company)
    replies = [(q, customer.reply(q)) for q in found.questions]
    asked = [t.id for t in customer.known.values() if any(r and r.id == t.id for _, r in replies)]
    return Score(
        fields_right=len(truth) - len(wrong),
        fields=len(truth),
        wrong=wrong,
        asked=asked,
        missed=[t for t in customer.known if t not in asked],
        extra=[q for q, r in replies if r is None],
    )
