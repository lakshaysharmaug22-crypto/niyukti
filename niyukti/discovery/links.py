"""Which column points at which, judged by the values they share."""

from __future__ import annotations

from dataclasses import dataclass

from .profile import Profile
from .systems import Systems


@dataclass(frozen=True)
class Link:
    child: str
    parent: str
    missing: tuple[str, ...]  # values in the child that the parent does not have
    distinct: int


def find_links(systems: Systems, profiles: list[Profile]) -> list[Link]:
    keys = [p for p in profiles if p.kind == "key"]
    values = {p.ref: set(systems.table(p.table).column(p.column)) - {None, ""} for p in keys}
    out = []
    for parent in (p for p in keys if p.unique):
        for child in keys:
            if child.table == parent.table or not values[child.ref]:
                continue
            missing = values[child.ref] - values[parent.ref]
            if len(missing) <= 0.1 * child.distinct:
                out.append(Link(child.ref, parent.ref, tuple(sorted(missing)), child.distinct))
    return sorted(_without_coincidences(out), key=lambda x: (x.child, x.parent))


def _without_coincidences(links: list[Link]) -> list[Link]:
    """Two tables that both point at customers also seem to point at each other. Keep only the real owner."""

    def table(ref: str) -> str:
        return ref.split(".")[0]

    owners = {t: {table(x.parent) for x in links if table(x.child) == t} for t in {table(x.child) for x in links}}
    pairs = {(x.child, x.parent) for x in links}

    def backwards(x: Link) -> bool:
        return (x.parent, x.child) in pairs and len(owners.get(table(x.parent), ())) > len(owners[table(x.child)])

    kept = [x for x in links if not backwards(x)]
    pairs = {(x.child, x.parent) for x in kept}
    return [x for x in kept if not any(c == x.child and p != x.parent and (x.parent, p) in pairs for c, p in pairs)]
