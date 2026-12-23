"""The questions a careful new hire would bring to the first meeting.

Each check looks for one kind of thing that does not add up. None of them knows which company
it is looking at. A question carries what was seen and, where the data allows one, a best guess,
because "is it X?" gets a faster answer than "what is this?".
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from statistics import median

from .fields import Meaning, words
from .links import Link
from .profile import PARTS_FIRST, Profile, is_month_end, iso, number
from .systems import Document, Systems, Table

Codes = dict[str, dict[str, str]]  # "TABLE.column" -> code -> description


@dataclass(frozen=True)
class Question:
    kind: str
    about: str
    ask: str
    because: str
    guess: str | None = None


@dataclass(frozen=True)
class View:
    systems: Systems
    profiles: dict[str, Profile]
    meanings: dict[str, Meaning]
    links: list[Link]

    def concept(self, ref: str) -> str | None:
        return self.meanings[ref].concept

    def columns(self, table: Table, *concepts: str) -> list[str]:
        return [c for c in table.columns if self.concept(f"{table.name}.{c}") in concepts]


def _some(values, n: int = 3) -> str:
    seen = [str(v) for v in values]
    return ", ".join(seen[:n]) + (f" and {len(seen) - n} more" if len(seen) > n else "")


def _plain(name: object) -> str:
    return re.sub(r"[^a-z0-9]", "", str(name).lower())


def described_codes(v: View) -> Codes:
    """Finds the table that explains codes: one of its columns lists table names, another lists column names."""
    names = {t.name for t in v.systems.tables}
    every = {c for t in v.systems.tables for c in t.columns}
    out: Codes = defaultdict(dict)
    for t in v.systems.tables:
        tables = [c for c in t.columns if set(t.column(c)) <= names]
        columns = [c for c in t.columns if set(t.column(c)) <= every]
        value, text = v.columns(t, "code_value"), v.columns(t, "code_description")
        if tables and columns and value and text:
            for a, b, c, d in zip(*(t.column(x[0]) for x in (tables, columns, value, text)), strict=True):
                out[f"{a}.{b}"][str(c)] = str(d)
    return out


def codes_without_meaning(v: View) -> Iterator[Question]:
    known = described_codes(v)
    for ref, p in v.profiles.items():
        table = v.systems.table(p.table)
        if p.kind != "category" or not {"code", "flag", "status"} & set(words(p.column)) or p.table in _code_tables(v):
            continue
        used: dict[str, int] = defaultdict(int)
        for x in table.column(p.column):
            if x not in (None, ""):
                used[str(x)] += 1
        if ref not in known:
            yield Question(
                "unexplained_column", ref, f"What do the values {_some(used, 6)} in {ref} mean?", "No code table explains them."
            )
            continue
        for code in sorted(set(used) - set(known[ref])):
            rest = ", ".join(f"{k} is {d}" for k, d in sorted(known[ref].items()))
            yield Question(
                "undocumented_code",
                f"{ref}={code}",
                f"What does {ref} = {code} mean, and what should I do when I see it?",
                f"{used[code]} rows use it, but the code table only says {rest}.",
            )


def _code_tables(v: View) -> set[str]:
    return {t.name for t in v.systems.tables if v.columns(t, "code_value") and v.columns(t, "code_description")}


def rows_that_may_not_count(v: View) -> Iterator[Question]:
    """A status described only by an abbreviation, on rows that carry a quantity someone will add up."""
    for ref, codes in described_codes(v).items():
        table = v.systems.table(ref.split(".")[0])
        amounts = [c for c in table.columns if "quantity" in words(c)]
        for code, text in sorted(codes.items()):
            if amounts and any(not re.search(r"[AEIOUY]", w) for w in text.upper().split()):
                yield Question(
                    "rows_that_count",
                    f"{ref}={code}",
                    f"Do {table.name} rows with {ref.split('.')[1]} = {code} count when I add up {amounts[0]}?",
                    f"The code table says only “{text}”.",
                    "They do not count." if text.upper().startswith(("CXL", "CNCL")) else None,
                )


def dates_read_two_ways(v: View) -> Iterator[Question]:
    normal = [p for p in v.profiles.values() if p.kind == "date" and iso(p.samples[0])]
    for ref, p in v.profiles.items():
        if p.kind not in ("date", "time") or iso(p.samples[0]) or not normal:
            continue
        cells = [str(x) for x in v.systems.table(p.table).column(p.column) if x]
        parts = [(int(m[1]), int(m[2])) for x in cells if (m := PARTS_FIRST.fullmatch(x))]
        unclear = next((x for x, (a, b) in zip(cells, parts, strict=True) if a <= 12 and b <= 12 and a != b), None)
        if unclear is None:
            continue
        first, second = any(a > 12 for a, _ in parts), any(b > 12 for _, b in parts)
        yield Question(
            "day_month_order",
            ref,
            f"In {ref}, is {unclear[:10]} day first or month first?",
            f"The other {len(normal)} date columns are year-month-day. This one is typed differently.",
            None if first == second else ("Day first, because some values start above 12." if first else "Month first."),
        )


def _family(d: Document) -> str:
    return _plain(re.sub(r"\(v\d+\)|\bv\d+\b|\b20\d\d\b", "", d.title))


def more_than_one_version(v: View) -> Iterator[Question]:
    families: dict[str, list[Document]] = defaultdict(list)
    for d in v.systems.documents:
        families[_family(d)].append(d)
    for group in families.values():
        if len(group) < 2:
            continue
        group.sort(key=lambda d: (d.effective is None, d.effective))
        last, before = group[-1], group[-2]
        changed = sorted(set(re.findall(r"[^.]*\d[^.]*\.", last.text)) - set(re.findall(r"[^.]*\d[^.]*\.", before.text)))
        start = f"{last.effective.day} {last.effective:%B %Y}" if last.effective else None
        yield Question(
            "document_versions",
            last.name,
            f"{_some([d.name for d in group])} are all on file. Which one applies, and from when?",
            f"{len(changed)} statements with numbers differ between the last two.",
            f"{last.name} from {start}, the earlier one before that." if start else None,
        )
        rules = re.findall(r"For ([\w ]+?), use the version in force on (.+?)\.", last.text)
        yield Question(
            "version_date",
            last.name,
            "Which date decides the version for a case: when it happened, or when we were told?",
            "A case can start under one version and reach us under the next.",
            "; ".join(f"{what}: {when}" for what, when in rules).capitalize() + "." if rules else None,
        )


def two_sources_disagree(v: View) -> Iterator[Question]:
    """A hand-kept sheet and the main system both give a price for the same things, and they differ."""
    for sheet in (t for t in v.systems.tables if t.typed_by_hand):
        prices = [c for c in sheet.columns if v.profiles[f"{sheet.name}.{c}"].kind == "money"]
        for name in (c for c in sheet.columns if v.profiles[f"{sheet.name}.{c}"].kind == "text"):
            home = _home_of_names(v, sheet, name)
            if home is None:
                continue
            table, column = home
            exact = set(sheet.column(name)) & set(table.column(column))
            ways = {re.sub(r"[\d,]+(\.\d+)?", "#", str(x)) for p in prices for x in sheet.column(p) if x is not None}
            if len(exact) < len(sheet.rows) or len(ways) > 1:
                yield Question(
                    "typed_by_hand",
                    f"{sheet.name}.{name}",
                    f"Who keeps “{sheet.name}” in {sheet.source}, and could it carry the codes from {table.name}?",
                    f"Only {len(exact)} of {len(sheet.rows)} names match {table.name}.{column} exactly, "
                    f"and prices are typed in {len(ways)} different ways.",
                )
            if prices:
                yield from _compare(v, sheet, name, prices[0], table, column)


def _home_of_names(v: View, sheet: Table, column: str) -> tuple[Table, str] | None:
    mine = {_plain(x) for x in sheet.column(column) if x}
    for t in v.systems.tables:
        if t.typed_by_hand:
            continue
        for c in t.columns:
            if v.profiles[f"{t.name}.{c}"].kind == "text" and len(mine & {_plain(x) for x in t.column(c)}) >= 0.6 * len(mine):
                return t, c
    return None


def _compare(v: View, sheet: Table, name: str, price: str, home: Table, column: str) -> Iterator[Question]:
    key = next(
        c for c in home.columns if v.profiles[f"{home.name}.{c}"].unique and v.profiles[f"{home.name}.{c}"].kind == "key"
    )
    code = {_plain(n): k for n, k in zip(home.column(column), home.column(key), strict=True)}
    listed = {code.get(_plain(n)): number(p) for n, p in zip(sheet.column(name), sheet.column(price), strict=True)}
    best: tuple[float, str, int, int] | None = None
    for child in (x.child for x in v.links if x.parent == f"{home.name}.{key}"):
        t = v.systems.table(child.split(".")[0])
        for c in (c for c in t.columns if v.profiles[f"{t.name}.{c}"].kind == "money"):
            pairs = [
                (listed[k], x) for k, x in zip(t.column(child.split(".")[1]), t.column(c), strict=True) if listed.get(k) and x
            ]
            if len(pairs) < 10:
                continue
            far = abs(median(a / b for a, b in pairs) - 1)
            differ = sum(abs(a - b) > 0.005 for a, b in pairs)
            if best is None or far < best[0]:
                best = (far, f"{t.name}.{c}", differ, len(pairs))
    if best and best[2] > 0.2 * best[3]:
        yield Question(
            "rival_values",
            best[1],
            f"When {best[1]} and the price in “{sheet.name}” differ, which one do I use?",
            f"They differ on {best[2]} of {best[3]} lines.",
        )


def same_thing_twice(v: View) -> Iterator[Question]:
    for t in v.systems.tables:
        key = next(
            (c for c in t.columns if v.profiles[f"{t.name}.{c}"].unique and v.profiles[f"{t.name}.{c}"].kind == "key"), None
        )
        names = [c for c in t.columns if "name" in words(c)]
        others = [c for c in t.columns if c != key and v.profiles[f"{t.name}.{c}"].kind == "key"]
        if not (key and names and others):
            continue
        groups: dict[tuple, list[str]] = defaultdict(list)
        for code, *same in zip(t.column(key), t.column(names[0]), t.column(others[0]), strict=True):
            groups[tuple(same)].append(code)
        twice = {k: c for k, c in groups.items() if len(c) > 1}
        if twice:
            (who, shared), codes = next(iter(twice.items()))
            yield Question(
                "duplicate_entity",
                f"{t.name}.{key}",
                f"Are {' and '.join(codes)} the same customer? Both are “{who}” with {shared}.",
                f"{len(twice)} names in {t.name} have more than one code.",
                "The same one, entered twice.",
            )


def rows_without_a_parent(v: View) -> Iterator[Question]:
    for x in v.links:
        if x.missing:
            yield Question(
                "missing_parent",
                x.child,
                f"Where are the {x.parent.split('.')[0]} records for {_some(x.missing)}?",
                f"{len(x.missing)} of {x.distinct} values in {x.child} have no match in {x.parent}.",
            )


def always_month_end(v: View) -> Iterator[Question]:
    for ref, p in v.profiles.items():
        if p.kind != "date" or p.distinct < 5:
            continue
        days = [d for x in v.systems.table(p.table).column(p.column) if (d := iso(x))]
        if days and all(is_month_end(d) for d in days):
            yield Question(
                "month_end",
                ref,
                f"Does {ref} include the last day itself, or does it end the day before?",
                f"All {len(days)} dates fall on the last day of a month, so only the month is really known.",
            )


def columns_i_cannot_read(v: View) -> Iterator[Question]:
    for ref, m in v.meanings.items():
        if m.confidence < 0.5:
            p = v.profiles[ref]
            yield Question(
                "unclear_column",
                ref,
                f"What is {ref}?",
                f"It holds {_some(p.samples)}.",
                m.concept and m.concept.replace("_", " "),
            )


CHECKS = (
    codes_without_meaning,
    more_than_one_version,
    dates_read_two_ways,
    rows_that_may_not_count,
    two_sources_disagree,
    same_thing_twice,
    rows_without_a_parent,
    always_month_end,
    columns_i_cannot_read,
)


def questions(v: View) -> list[Question]:
    return [q for check in CHECKS for q in check(v)]
