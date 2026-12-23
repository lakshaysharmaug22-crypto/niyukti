"""Independent solver for Thar. Reads the API, stock sheet, mailbox and PDFs only."""

from __future__ import annotations

import email
import re
from datetime import date, datetime
from email import policy as email_policy
from functools import lru_cache
from pathlib import Path

from openpyxl import load_workbook
from pypdf import PdfReader

from niyukti.contract import Case, Decision

from . import api

Result = tuple[Decision, str, dict]
DEPOT_NAMES = {"jdh": "Jodhpur", "jsm": "Jaisalmer", "bkn": "Bikaner", "bmr": "Barmer"}


@lru_cache(maxsize=32)
def _doc(folder: Path, name: str) -> str:
    pages = PdfReader(folder / "policies" / f"{name}.pdf").pages
    return re.sub(r"\s+", " ", " ".join(p.extract_text() for p in pages))


def _n(pattern: str, text: str) -> int:
    m = re.search(pattern, text)
    if not m:
        raise LookupError(f"no match for {pattern!r}")
    return int(m[1])


def _date(text: str) -> date:
    return datetime.strptime(text, "%d %B %Y").date()


@lru_cache(maxsize=8)
def _mail(folder: Path) -> dict:
    out: dict = {"recalls": [], "parts": {}}
    for path in sorted((folder / "mailbox").glob("*.eml")):
        body = re.sub(r"\s+", " ", email.message_from_bytes(path.read_bytes(), policy=email_policy.default).get_content())
        if m := re.search(r"model (\S+), batch (\S+), .*until (\d+ \w+ \d{4})", body):
            out["recalls"].append((m[1], m[2], _date(m[3])))
        if m := re.search(r"Part (\S+) is discontinued\. Please supply (\S+) ", body):
            out["parts"][m[1]] = m[2]
    return out


@lru_cache(maxsize=8)
def _stock(folder: Path) -> dict[tuple[str, str], int]:
    """Free pieces by (depot, part), after untangling how people typed them."""
    out = {}
    rows = load_workbook(folder / "stock.xlsx", read_only=True).active.iter_rows(min_row=2, values_only=True)
    for depot, part, qty, _ in rows:
        d = str(depot).strip().lower().removesuffix(" depot")
        nums = [int(x) for x in re.findall(r"\d+", str(qty))]
        free = nums[0] - (nums[1] if len(nums) > 1 else 0) if nums else 0
        out[(DEPOT_NAMES.get(d, d.title()), _code(part))] = max(0, free)
    return out


def _code(typed: str) -> str:
    return str(typed).strip().upper().replace(" ", "-")


def _escalate(team: str, reason: str) -> Result:
    return Decision.ESCALATE, "case.escalate", {"team": team, "reason_code": reason}


def _reject(reason: str, **extra: str) -> Result:
    return Decision.REJECT, "case.reject", {**extra, "reason_code": reason}


def _ask(what: str) -> Result:
    return Decision.ASK_CUSTOMER, "case.ask", {"missing": what}


def _unit(folder: Path, typed: str) -> dict | None:
    s = re.sub(r"[\s-]", "", typed).upper()
    s = s[:2] + s[2:].translate(str.maketrans("OI", "01"))
    found = api.fetch_all(folder, "installations", serial=s)
    return found[0] if found else None


def _owners(folder: Path, name: str) -> list[dict]:
    return api.fetch_all(folder, "customers", name=name, includeArchived="true")


def solve(folder: Path, case: Case, facts: dict) -> Result:
    return {"warranty_claim": _warranty, "spare_part": _part, "repeat_visit": _visit}[case.task_type](folder, case, facts)


def _warranty(folder: Path, case: Case, facts: dict) -> Result:
    if "serial" not in facts:
        return _ask("serial_no")
    unit = _unit(folder, facts["serial"])
    if unit is None or unit["customerId"] not in {c["id"] for c in _owners(folder, case.sender)}:
        return _escalate("service_manager", "unit_not_theirs")
    today = case.received_at.date()
    replace: Result = (Decision.APPROVE, "replacement.create", {"serial": unit["serial"]})
    if any(unit["model"] == m and unit["batch"] == b and today <= until for m, b, until in _mail(folder)["recalls"]):
        return replace
    if re.search(r"lightning|branch|impact|flood", facts["cause"]):
        return _reject("damage_not_covered")
    installed = date.fromisoformat(unit["installedOn"])
    newer = _doc(folder, "warranty_terms_2026")
    start = _date(re.search(r"installed on or after (\d+ \w+ \d{4})", newer)[1])  # type: ignore[index]
    text = newer if installed >= start else _doc(folder, "warranty_terms_2024")
    word = {"panel": "panels", "inverter": "inverters", "battery": "batteries"}[unit["type"]]
    months = _n(rf"{word} (\d+) years", text) * 12
    joined = unit["registeredOn"]
    if joined is None or (date.fromisoformat(joined) - installed).days > _n(r"within (\d+) days of installation", text):
        months //= 2
    year, month = divmod(installed.year * 12 + installed.month - 1 + months, 12)
    end = None
    for day in range(installed.day, 27, -1):  # the 31st may not exist in the final month
        try:
            end = date(year, month + 1, day)
            break
        except ValueError:
            continue
    end = end or date(year, month + 1, min(installed.day, 28))
    return replace if today <= end else _reject("warranty_expired")


def _part(folder: Path, case: Case, facts: dict) -> Result:
    if "part" not in facts:
        return _ask("part_code")
    manual, qty = _doc(folder, "service_manual"), facts["qty"]
    if qty > _n(r"more than (\d+) pieces", manual):
        return _escalate("sales", "bulk_request")
    code = _code(facts["part"])
    code = _mail(folder)["parts"].get(code, code)
    customer = next(c for c in _owners(folder, case.sender) if c["city"] == facts["city"])
    # Plan codes G and S are Gold and Standard. The API returns null for customers without one.
    if customer["plan"] is None:
        return Decision.APPROVE, "quote.send", {"part_code": code, "quantity": qty}
    areas = dict(re.findall(r"(\w+) depot serves ([\w, ]+)\.", manual))
    home = next(d for d, cities in areas.items() if facts["city"] in cities.split(", "))
    free = {d: _stock(folder).get((d, code), 0) for d in areas}
    source = home if free[home] >= qty else sorted(free, key=lambda d: (-free[d], d))[0]
    if free[source] < qty:
        return Decision.APPROVE, "part.back_order", {"part_code": code, "quantity": qty}
    return Decision.APPROVE, "part.dispatch", {"part_code": code, "quantity": qty, "depot": source}


def _visit(folder: Path, case: Case, facts: dict) -> Result:
    if "serial" not in facts:
        return _ask("serial_no")
    manual, today = _doc(folder, "service_manual"), case.received_at.date()
    unit = _unit(folder, facts["serial"])
    assert unit
    same = [t for t in api.fetch_all(folder, "tickets", serial=unit["serial"]) if t["fault"] == facts["fault"]]
    for t in same:
        if t["status"] == "open":
            return _reject("ticket_already_open", ticket_id=t["id"])
    visits = [date.fromisoformat(v) for t in same for v in t["visits"]]
    window = _n(r"in the last (\d+) days", manual)
    if sum((today - v).days <= window for v in visits) >= _n(r"been (\d+) or more visits", manual):
        return _escalate("senior_engineer", "repeated_failure")
    # Some closed tickets have no closing date. The desk uses the last visit date for those.
    ends = [date.fromisoformat(t["closedOn"] or max(t["visits"])) for t in same]
    owner = next(c for c in _owners(folder, case.sender) if c["id"] == unit["customerId"])
    allowed = _n(r"or (\d+) days for Gold", manual) if owner["plan"] == "G" else _n(r"free within (\d+) days", manual)
    free = bool(ends) and (today - max(ends)).days <= allowed
    fee = 0 if free else _n(r"charged at Rs (\d+)", manual)
    return Decision.APPROVE, "visit.schedule", {"serial": unit["serial"], "charge": fee}
