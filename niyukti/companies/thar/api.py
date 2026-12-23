"""Thar's service API: tidy JSON, pages of 25, and a rate limit that bites.

`get` is the whole service as a function. niyukti.servers wraps it in HTTP.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

PAGE_SIZE = 25
RESOURCES = ("customers", "installations", "tickets", "parts")
FILTERS = {
    "customers": ("name", "id"),
    "installations": ("serial", "customerId"),
    "tickets": ("serial", "customerId", "status"),
    "parts": ("code",),
}


@lru_cache(maxsize=16)
def _data(path: Path) -> dict[str, list[dict]]:
    return json.loads(path.read_text("utf-8"))


@lru_cache(maxsize=64)
def _by(path: Path, resource: str, field: str) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for row in _data(path)[resource]:
        out.setdefault(str(row[field]).lower(), []).append(row)
    return out


def get(folder: Path, resource: str, params: dict[str, str] | None = None) -> tuple[int, dict]:
    params = dict(params or {})
    if resource not in RESOURCES:
        return 404, {"error": "not_found"}
    try:
        page = int(params.pop("page", "1"))
    except ValueError:
        return 400, {"error": "bad_page"}
    archived = params.pop("includeArchived", "false").lower() == "true"
    unknown = set(params) - set(FILTERS[resource])
    if unknown or page < 1:
        return 400, {"error": "bad_request", "unknown": sorted(unknown)}
    path = folder / "service_db.json"
    rows = _data(path)[resource]
    for i, (key, want) in enumerate(sorted(params.items())):
        hits = _by(path, resource, key).get(want.lower(), []) if i == 0 else rows
        rows = [r for r in hits if str(r[key]).lower() == want.lower()]
    if resource == "customers" and not archived:
        rows = [r for r in rows if not r["archived"]]  # left out without a word unless you ask
    start = (page - 1) * PAGE_SIZE
    more = start + PAGE_SIZE < len(rows)
    return 200, {"data": rows[start : start + PAGE_SIZE], "page": page, "nextPage": page + 1 if more else None}


def fetch_all(folder: Path, resource: str, **params: str) -> list[dict]:
    """Follow every page. Skipping this is the classic mistake with this API."""
    out: list[dict] = []
    page: int | None = 1
    while page:
        status, body = get(folder, resource, {**params, "page": str(page)})
        if status != 200:
            raise RuntimeError(f"{resource}: {status} {body}")
        out += body["data"]
        page = body["nextPage"]
    return out
