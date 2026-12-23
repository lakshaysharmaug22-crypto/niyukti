"""What the values in a column look like, whatever the column is called."""

from __future__ import annotations

import calendar
import re
from dataclasses import dataclass
from datetime import date
from typing import Any

from .systems import Table

ISO = re.compile(r"(\d{4})-(\d\d)-(\d\d)")
PARTS_FIRST = re.compile(r"(\d\d)[-/.](\d\d)[-/.](\d{4})(?: \d\d:\d\d)?")
NUMBER_IN_TEXT = re.compile(r"\d+(?:\.\d+)?")


@dataclass(frozen=True)
class Profile:
    table: str
    column: str
    kind: str  # key, date, time, money, count, category, text or empty
    filled: int
    distinct: int
    samples: tuple[Any, ...]
    unique: bool

    @property
    def ref(self) -> str:
        return f"{self.table}.{self.column}"


def number(value: Any) -> float | None:
    """The number in a cell, including one typed as 'Rs. 70.25' or '49.50/-'."""
    if isinstance(value, int | float):
        return float(value)
    found = NUMBER_IN_TEXT.findall(str(value).replace(",", "")) if value is not None else []
    return float(found[0]) if len(found) == 1 else None


def iso(value: Any) -> date | None:
    m = ISO.fullmatch(str(value))
    return date(int(m[1]), int(m[2]), int(m[3])) if m else None


def is_month_end(d: date) -> bool:
    return d.day == calendar.monthrange(d.year, d.month)[1]


def _kind(values: list[Any], distinct: int) -> str:
    if not values:
        return "empty"
    text = [v for v in values if isinstance(v, str)]
    if len(text) == len(values):
        if all(ISO.fullmatch(v) for v in text):
            return "date"
        if all(PARTS_FIRST.fullmatch(v) for v in text):
            return "time" if all(":" in v for v in text) else "date"
        if distinct <= 12 and all(len(v) <= 4 for v in text):
            return "category"
        if all(re.fullmatch(r"[A-Z]{1,3}[-A-Z]*\d+", v) for v in text):
            return "key"
        return "text"
    if not text:
        if any(isinstance(v, float) and v != int(v) for v in values):
            return "money"
        if distinct <= 6 and max(values) < 10:
            return "category"
        return "count"
    return "money" if sum(number(v) is not None for v in values) > 0.8 * len(values) else "text"


def profile(table: Table) -> list[Profile]:
    out = []
    for name in table.columns:
        values = [v for v in table.column(name) if v is not None and v != ""]
        seen = sorted(set(values), key=str)
        out.append(
            Profile(
                table=table.name,
                column=name,
                kind=_kind(values, len(seen)),
                filled=len(values),
                distinct=len(seen),
                samples=tuple(seen[:: max(1, len(seen) // 4)][:4]),
                unique=len(seen) == len(table.rows) > 0,
            )
        )
    return out
