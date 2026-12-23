"""Splits a customer's written rules into numbered clauses and works out when each one applies."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta

from niyukti.discovery.systems import Document

_DAY = r"(\d{1,2} [A-Z][a-z]+ \d{4})"
_CLAUSE = re.compile(r"(?<![\d.])(\d)\.(\d{1,2}) (?=[A-Z])(.+?)(?= \d\.\d{1,2} [A-Z]| \d\. [A-Z][a-z]|$)")
_HEADING = re.compile(r"(?<![\d.])(\d)\. ([A-Z][A-Za-z ]+?)(?= \d\.\d)")


@dataclass(frozen=True)
class Clause:
    document: str
    number: str
    section: str
    text: str
    starts: date | None = None
    ends: date | None = None  # the last day it applies
    family: str = ""  # the document's title without its version: two versions of one policy share it

    @property
    def ref(self) -> str:
        return f"{self.document} {self.number}"

    def shown(self) -> dict[str, str | None]:
        """The form it travels in, over MCP and into a prompt."""
        return {
            "document": self.document,
            "clause": self.number,
            "section": self.section,
            "text": self.text,
            "starts": self.starts.isoformat() if self.starts else None,
            "ends": self.ends.isoformat() if self.ends else None,
            "family": self.family,
        }

    def applies_on(self, day: date) -> bool:
        return (self.starts is None or self.starts <= day) and (self.ends is None or day <= self.ends)


def _date(text: str) -> date:
    return datetime.strptime(text, "%d %B %Y").date()


def _found(pattern: str, text: str) -> date | None:
    m = re.search(pattern.replace("DAY", _DAY), text)
    return _date(m[1]) if m else None


def _window(doc: Document) -> tuple[date | None, date | None]:
    """The dates a document gives for itself. A mail counts from the day it names, else from the day it was sent."""
    t = doc.text
    before = _found(r"before DAY", t)
    starts = _found(r"on or after DAY", t) or _found(r"From [a-z]+ on DAY", t) or (None if before else doc.effective)
    ends = _found(r"until DAY", t) or (before - timedelta(days=1) if before else None)
    return starts, ends


def _family(doc: Document) -> str:
    return re.sub(r"\W+", " ", re.sub(r"\(?\bv\d+\b\)?|\b20\d\d\b", "", doc.title)).strip().lower()


def split(doc: Document) -> list[Clause]:
    """A document without numbered clauses, such as a mail, is one clause called 1."""
    starts, ends = _window(doc)
    headings = dict(_HEADING.findall(doc.text))
    family = _family(doc)
    found = [
        Clause(doc.name, f"{a}.{b}", headings.get(a, doc.title), text.strip(), starts, ends, family)
        for a, b, text in _CLAUSE.findall(doc.text)
    ]
    return found or [Clause(doc.name, "1", doc.title, doc.text, starts, ends, family)]


def read_clauses(documents: Iterable[Document]) -> list[Clause]:
    """An older version ends the day before the next one starts, even though its own text never says so."""
    families: dict[str, list[list[Clause]]] = defaultdict(list)
    for doc in documents:
        clauses = split(doc)
        families[clauses[0].family].append(clauses)
    out: list[Clause] = []
    for versions in families.values():
        versions.sort(key=lambda c: c[0].starts or date.min)
        for this, following in zip(versions, [*versions[1:], None], strict=True):
            end = this[0].ends
            if following and end is None and following[0].starts:
                end = following[0].starts - timedelta(days=1)
            out += [replace(c, ends=end) for c in this]
    return out
