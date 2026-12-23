"""Builds Thar: a paged JSON API, a shared stock sheet, a mailbox and three PDFs."""

from __future__ import annotations

import json
from calendar import monthrange
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from random import Random

from openpyxl import Workbook

from niyukti.contract import Action, Answer, Case, Decision, PolicyRef
from niyukti.phrasing import Wordings, compose
from niyukti.splits import allocate, owned, rng, size

from . import words
from .policy import (
    BULK_ABOVE,
    DEPOTS,
    FREE_VISIT_DAYS,
    FREE_VISIT_DAYS_GOLD,
    MANUAL,
    NEW_PART,
    OLD_PART,
    RECALL_BATCH,
    RECALL_MODEL,
    REGISTER_DAYS,
    SENIOR_AFTER,
    SENIOR_WINDOW_DAYS,
    VISIT_FEE,
    terms_for,
    write_policies,
)

NAME = "thar"
TASKS = ("warranty_claim", "spare_part", "repeat_visit")
READ_TOOLS = [
    "customers.search",
    "installations.search",
    "tickets.search",
    "parts.search",
    "stock_sheet.read",
    "mailbox.search",
    "policy.search",
]
TOOLS = [
    *READ_TOOLS,
    "replacement.create",
    "part.dispatch",
    "part.back_order",
    "quote.send",
    "visit.schedule",
    "case.escalate",
    "case.reject",
    "case.ask",
]
CITIES = [c for cs in DEPOTS.values() for c in cs]
HOME = {c: d for d, cs in DEPOTS.items() for c in cs}
FIRST = [
    "Ramesh",
    "Suresh",
    "Kavita",
    "Harish",
    "Bhavna",
    "Vikram",
    "Kamla",
    "Mahendra",
    "Pooja",
    "Bhanwar",
    "Sunita",
    "Gopal",
    "Laxman",
    "Meena",
    "Arjun",
    "Hemant",
    "Rekha",
    "Jaswant",
    "Nirmala",
    "Devendra",
]
LAST = ["Choudhary", "Rathore", "Bishnoi", "Sharma", "Purohit", "Soni", "Jain", "Meghwal", "Bhati", "Vyas", "Gehlot", "Solanki"]
TRADE = ["Farms", "Dhaba", "Guest House", "Cold Store", "School", "Textiles", "Marbles", "Clinic", "Residency", "Krishi Kendra"]
MODELS = {"panel": ["MP-540", "MP-450"], "inverter": [RECALL_MODEL, "TS-10K", "SX-3K"], "battery": ["LB-100", "LB-200"]}
CODE = {"panel": "PN", "inverter": "IV", "battery": "BT"}
OK_CAUSES = {
    "panel": ["zero output", "a hot spot on the cells", "junction box failure"],
    "inverter": ["a blank display", "internal board failure", "repeated shutdowns"],
    "battery": ["loss of charge", "one dead cell", "very short backup"],
}
EXCLUDED = ["a lightning strike", "a fallen branch", "flood water"]
FAULTS = {
    "inverter": ["E07 error", "low generation", "earth fault trip", "inverter fan noise"],
    "battery": ["battery not charging", "low backup time", "battery overheating"],
    "panel": ["low generation", "loose panel clamp"],
}
PARTS = ["MC4-PAIR", "FUSE-15A", "SPD-600", "DCB-32", "CTRL-MPPT60", NEW_PART, "RLY-24V", "LUG-16"]


Ruling = tuple[Decision, str, dict, str]  # decision, tool, arguments, reason
Outcome = tuple[Decision, str, dict, str, list[tuple[str, str]]]  # the same, plus the clauses behind it


@dataclass
class World:
    r: Random
    split: str
    customers: list[dict] = field(default_factory=list)
    installations: list[dict] = field(default_factory=list)
    tickets: list[dict] = field(default_factory=list)
    stock: dict[tuple[str, str], tuple[int, int]] = field(default_factory=dict)
    used: set[str] = field(default_factory=set)

    def unique(self, make: Callable[[], str], own: bool = True) -> str:
        """Draw until something new comes up. Codes also have to belong to this split."""
        for _ in range(10_000):
            code = make()
            if code not in self.used and (not own or owned(self.split, code)):
                self.used.add(code)
                return code
        raise RuntimeError(f"ran out of values like {code!r}")


def add_months(d: date, months: int) -> date:
    y, m = divmod(d.month - 1 + months, 12)
    return date(d.year + y, m + 1, min(d.day, monthrange(d.year + y, m + 1)[1]))


def _name(w: World) -> str:
    def make() -> str:
        base = f"{w.r.choice(FIRST)} {w.r.choice(LAST)}"
        return base if w.r.random() < 0.2 else f"{base} {w.r.choice(TRADE)}"

    return w.unique(make, own=False)


def _customer(w: World, plan: str | None = None, city: str | None = None, name: str | None = None) -> dict:
    c = {
        "id": w.unique(lambda: f"cus_{w.r.randrange(10**5, 10**6)}"),
        "name": name or _name(w),
        "city": city or w.r.choice(CITIES),
        "plan": plan,
        "archived": False,
    }
    w.customers.append(c)
    return c


def _install(
    w: World,
    cust: dict,
    kind: str,
    installed: date,
    registered: date | None,
    model: str | None = None,
    batch: str | None = None,
) -> dict:
    # Serials mix letters and digits so that O/0 and I/1 can be confused, as on real stickers.
    serial = w.unique(lambda: f"{CODE[kind]}{w.r.randrange(10, 99)}{w.r.choice('ABCDEFGH')}{w.r.randrange(10**5, 10**6)}")
    model = model or w.r.choice(MODELS[kind])
    lot = f"B{installed:%y}-{installed.month:02d}"
    if not batch and model == RECALL_MODEL and lot == RECALL_BATCH:
        lot = "B24-08"  # keep recalled units to the cases that are about the recall
    i = {
        "id": w.unique(lambda: f"ins_{w.r.randrange(10**5, 10**6)}"),
        "customerId": cust["id"],
        "serial": serial,
        "type": kind,
        "model": model,
        "batch": batch or lot,
        "installedOn": installed.isoformat(),
        "registeredOn": registered.isoformat() if registered else None,
    }
    w.installations.append(i)
    return i


def _ticket(w: World, unit: dict, fault: str, opened: date, closed: date | None, status: str, visits: list[date]) -> dict:
    t = {
        "id": w.unique(lambda: f"TK-{w.r.randrange(10**4, 10**5)}"),
        "customerId": unit["customerId"],
        "serial": unit["serial"],
        "fault": fault,
        "status": status,
        "openedOn": opened.isoformat(),
        "closedOn": closed.isoformat() if closed else None,
        "visits": [v.isoformat() for v in visits],
    }
    w.tickets.append(t)
    return t


def _as_typed(serial: str, r: Random) -> str:
    """The same serial the way someone reads it off a sticker."""
    s = serial
    if r.random() < 0.3:
        s = s.replace("0", "O")
    if r.random() < 0.2:
        s = s.replace("1", "I")
    style = r.randrange(4)
    if style == 1:
        s = s.lower()
    elif style == 2:
        s = f"{s[:2]} {s[2:5]} {s[5:]}"
    elif style == 3:
        s = f"{s[:5]}-{s[5:]}"
    return s


def _moment(w: World) -> datetime:
    day = date(2026, 9, 1) + timedelta(days=w.r.randrange(108))
    return datetime(day.year, day.month, day.day, w.r.randrange(8, 21), w.r.randrange(0, 60))


@dataclass
class Draft:
    received: datetime
    sender: str
    words: Wordings
    slots: dict
    decision: Decision
    tool: str
    args: dict
    reason: str
    clauses: list[tuple[str, str]]
    evidence: dict
    traps: list[str]
    facts: dict | None = None


def _reject(reason: str, **extra: object) -> Ruling:
    return Decision.REJECT, "case.reject", {**extra, "reason_code": reason}, reason


def _escalate(team: str, reason: str) -> Ruling:
    return Decision.ESCALATE, "case.escalate", {"team": team, "reason_code": reason}, reason


WARRANTY_SCENARIOS = {
    "covered": 16,
    "covered_new_terms_only": 9,
    "expired": 13,
    "expired_under_old_terms": 11,
    "halved_expired": 12,
    "halved_covered": 6,
    "recall": 9,
    "excluded_damage": 11,
    "shared_name": 5,
    "other_customer": 6,
    "missing_reference": 6,
}


def warranty_claim(w: World, scenario: str) -> Draft:
    r = w.r
    received = _moment(w)
    today = received.date()
    cust = _customer(w, r.choice([None, "S", "G"]))
    kind = r.choice(["panel", "inverter", "battery"])
    model = batch = None
    old, new = dict(terms_for(date(2020, 1, 1)).years), dict(terms_for(date(2026, 1, 1)).years)
    registered = True
    if scenario == "covered_new_terms_only":
        # Late registration halves the cover. Only the longer 2026 terms still reach today.
        kind, registered = "battery", False
        installed = date(2026, 1, 1) + timedelta(days=r.randrange(0, 60))
    elif scenario == "expired_under_old_terms":
        # Out of cover on the terms that apply, though the newer PDF would have covered it.
        kind = r.choice(["inverter", "battery", "panel"])
        gap = (new[kind] - old[kind]) * 365
        installed = today - timedelta(days=old[kind] * 365 + r.randrange(20, gap - 20))
        installed = min(installed, date(2025, 12, 31))
    elif scenario == "expired":
        kind = r.choice(["inverter", "battery"])
        installed = today - timedelta(days=new[kind] * 365 + r.randrange(20, 400))
    elif scenario == "halved_expired":
        registered = False
        half = old[kind] * 365 // 2
        installed = today - timedelta(days=r.randrange(half + 20, old[kind] * 365 - 30))
    elif scenario == "halved_covered":
        registered = False
        installed = min(today - timedelta(days=r.randrange(100, old[kind] * 365 // 2 - 20)), date(2025, 12, 31))
    elif scenario == "recall":
        kind, model, batch = "inverter", RECALL_MODEL, RECALL_BATCH
        installed = date(2024, 7, 1) + timedelta(days=r.randrange(0, 120))
        registered = r.random() < 0.3
    else:
        installed = today - timedelta(days=r.randrange(90, old[kind] * 365 - 40))
    reg = (
        installed + timedelta(days=r.randrange(1, REGISTER_DAYS + 1))
        if registered
        else r.choice([None, min(today - timedelta(days=5), installed + timedelta(days=r.randrange(REGISTER_DAYS + 1, 240)))])
    )
    if reg and not registered and (reg - installed).days <= REGISTER_DAYS:
        reg = None
    unit = _install(w, cust, kind, installed, reg, model, batch)
    if scenario == "shared_name":  # a namesake in another city, with a unit of the same type
        twin = _customer(w, None, r.choice([c for c in CITIES if c != cust["city"]]), cust["name"])
        _install(w, twin, kind, today - timedelta(days=new[kind] * 365 + 200), None)
    cause = r.choice(EXCLUDED if scenario == "excluded_damage" else OK_CAUSES[kind])
    if scenario == "recall" and r.random() < 0.3:
        cause = r.choice(EXCLUDED)
    terms = terms_for(installed)
    months = dict(terms.years)[kind] * 12 // (1 if registered else 2)
    covered_until = add_months(installed, months)
    typed = _as_typed(unit["serial"], r)
    traps = ["serial_typed_by_hand"] if typed != unit["serial"] else []
    evidence = {
        "serial": unit["serial"],
        "type": kind,
        "installed": installed.isoformat(),
        "registered": reg.isoformat() if reg else None,
        "terms": terms.document,
        "covered_until": covered_until.isoformat(),
        "batch": unit["batch"],
    }
    slots: dict[str, object]
    out: Outcome
    ref, slots, text, sender = terms.document, {"type": kind, "serial": typed, "cause": cause}, words.WARRANTY, cust["name"]
    if scenario in ("covered_new_terms_only", "expired_under_old_terms"):
        traps.append("terms_follow_installation_date")
    if not registered:
        traps.append("registration_missing")
    if scenario == "missing_reference":
        text, slots = words.WARRANTY_NO_REF, {"type": kind, "cause": cause}
        out = (Decision.ASK_CUSTOMER, "case.ask", {"missing": "serial_no"}, "serial_missing", [(ref, "1.3")])
        traps = []
    elif scenario == "other_customer":
        sender = _customer(w)["name"]
        out = (*_escalate("service_manager", "unit_not_theirs"), [(ref, "1.3")])
    elif scenario == "recall":
        out = (
            Decision.APPROVE,
            "replacement.create",
            {"serial": unit["serial"]},
            "supplier_recall",
            [("recall_notice", "1"), (ref, "2.1")],
        )
        traps.append("recall_in_mailbox")
    elif scenario == "excluded_damage":
        out = (*_reject("damage_not_covered"), [(ref, "2.2")])
    elif today <= covered_until:
        out = (
            Decision.APPROVE,
            "replacement.create",
            {"serial": unit["serial"]},
            "under_warranty",
            [(ref, "2.3"), (ref, "2.5")],
        )
    else:
        out = (*_reject("warranty_expired"), [(ref, "2.3"), (ref, "2.4" if not registered else "2.5")])
    if scenario == "shared_name":
        traps.append("two_customers_one_name")
    return Draft(received, sender, text, slots, *out, evidence, traps)


PART_SCENARIOS = {
    "own_depot": 20,
    "other_depot": 18,
    "reserved_stock": 12,
    "old_part_code": 10,
    "no_stock": 11,
    "no_plan": 12,
    "bulk": 9,
    "missing_reference": 8,
}


def _stock(w: World) -> None:
    """One sheet for the whole company, so spare part cases read it but do not each rewrite it."""
    shape = {"own_depot": (9, 0), "short": (3, 0), "reserved": (8, 6), "empty": (0, 0)}
    depots = sorted(DEPOTS)
    for n, part in enumerate(PARTS):
        for k, depot in enumerate(depots):
            if part == "CTRL-MPPT60":
                count, held = [(1, 0), (0, 0), (2, 1), (1, 1)][k]  # never enough for more than one
            elif part == "RLY-24V":
                count, held = [(0, 0), (1, 1), (0, 0), (2, 2)][k]  # nothing free anywhere
            else:
                count, held = [shape["own_depot"], shape["short"], shape["reserved"], shape["empty"]][(n + k) % 4]
                count += w.r.randrange(0, 4) if count > 3 else 0
            w.stock[(depot, part)] = (count, held)


def _free(w: World, depot: str, part: str) -> int:
    count, held = w.stock[(depot, part)]
    return max(0, count - held)


def _source(w: World, city: str, part: str, qty: int) -> str | None:
    if _free(w, HOME[city], part) >= qty:
        return HOME[city]
    best = min(sorted(DEPOTS), key=lambda d: (-_free(w, d, part), d))
    return best if _free(w, best, part) >= qty else None


def spare_part(w: World, scenario: str) -> Draft:
    r = w.r
    options = []
    for city in CITIES:
        for part in PARTS:
            for qty in range(1, BULK_ABOVE + 1):
                home, src = HOME[city], _source(w, city, part, qty)
                count, held = w.stock[(home, part)]
                hit = {
                    "own_depot": src == home,
                    "other_depot": src not in (None, home) and count < qty,
                    "reserved_stock": count >= qty and count - held < qty,
                    "old_part_code": part == NEW_PART,
                    "no_stock": src is None,
                }.get(scenario, True)
                if hit:
                    options.append((city, part, qty))
    city, part, qty = r.choice(options)
    if scenario == "bulk":
        qty = r.randint(BULK_ABOVE + 1, 40)
    cust = _customer(w, None if scenario == "no_plan" else r.choice(["S", "G"]), city)
    received = _moment(w)
    asked = OLD_PART if scenario == "old_part_code" else part
    shown = r.choice([asked, asked.lower(), asked.replace("-", " ")])
    src = _source(w, city, part, qty)
    evidence = {
        "part": part,
        "home_depot": HOME[city],
        "free_at_home": _free(w, HOME[city], part),
        "plan": cust["plan"],
        "source": src,
    }
    slots: dict[str, object]
    out: Outcome
    slots, text, traps = {"part": shown, "qty": qty, "city": city}, words.PART, []
    if scenario == "missing_reference":
        text, slots = words.PART_NO_REF, {"qty": qty, "city": city}
        out = (Decision.ASK_CUSTOMER, "case.ask", {"missing": "part_code"}, "part_missing", [(MANUAL, "3.1")])
    elif qty > BULK_ABOVE:
        out = (*_escalate("sales", "bulk_request"), [(MANUAL, "3.2")])
    elif cust["plan"] is None:
        out = (Decision.APPROVE, "quote.send", {"part_code": part, "quantity": qty}, "quote_first", [(MANUAL, "3.3")])
        traps.append("undocumented_plan_code")
    elif src:
        out = (
            Decision.APPROVE,
            "part.dispatch",
            {"part_code": part, "quantity": qty, "depot": src},
            "sent_from_own_depot" if src == HOME[city] else "sent_from_other_depot",
            [(MANUAL, "3.4"), (MANUAL, "3.5")],
        )
    else:
        out = (Decision.APPROVE, "part.back_order", {"part_code": part, "quantity": qty}, "no_free_stock", [(MANUAL, "3.6")])
    if scenario == "old_part_code":
        traps.append("part_code_replaced")
    if scenario == "reserved_stock":
        traps.append("reserved_stock_in_text")
    if out[1] == "part.dispatch":
        traps.append("depot_spellings")
    return Draft(received, cust["name"], text, slots, *out, evidence, traps)


VISIT_SCENARIOS = {
    "free_return": 16,
    "gold_only": 12,
    "paid_return": 14,
    "gold_too_late": 7,
    "different_fault": 12,
    "still_open": 11,
    "many_visits": 12,
    "no_close_date": 9,
    "missing_reference": 7,
}


def repeat_visit(w: World, scenario: str) -> Draft:
    r = w.r
    received = _moment(w)
    today = received.date()
    plan = "G" if scenario.startswith("gold") else r.choice([None, "S"])
    cust = _customer(w, plan)
    kind = r.choice(["inverter", "battery"])
    unit = _install(w, cust, kind, today - timedelta(days=r.randrange(300, 1200)), None)
    fault = r.choice(FAULTS[kind])
    past = fault if scenario != "different_fault" else r.choice([f for f in FAULTS[kind] if f != fault])
    since = {
        "gold_only": r.randint(FREE_VISIT_DAYS + 1, FREE_VISIT_DAYS_GOLD),
        "paid_return": r.randint(FREE_VISIT_DAYS + 1, 110),
        "gold_too_late": r.randint(FREE_VISIT_DAYS_GOLD + 1, 120),
    }.get(scenario, r.randint(1, FREE_VISIT_DAYS))
    closed = today - timedelta(days=since)
    count = 1
    if scenario == "still_open":
        t = _ticket(w, unit, past, today - timedelta(days=r.randint(1, 9)), None, "open", [])
    elif scenario == "many_visits":
        count = r.randint(SENIOR_AFTER, 5)
        t = _ticket(
            w,
            unit,
            past,
            closed - timedelta(days=100),
            closed,
            "closed",
            [*sorted(closed - timedelta(days=r.randint(0, 90)) for _ in range(count - 1)), closed],
        )
    else:
        # Older visits exist too, but outside the window that matters.
        if r.random() < 0.3:
            long_ago = today - timedelta(days=SENIOR_WINDOW_DAYS + r.randint(5, 200))
            _ticket(w, unit, past, long_ago - timedelta(days=4), long_ago, "closed", [long_ago, long_ago - timedelta(days=2)])
        t = _ticket(
            w,
            unit,
            past,
            closed - timedelta(days=r.randint(1, 5)),
            None if scenario == "no_close_date" else closed,
            "closed",
            [closed],
        )
    free = scenario in ("free_return", "gold_only", "no_close_date")
    typed = _as_typed(unit["serial"], r)
    traps = ["serial_typed_by_hand"] if typed != unit["serial"] else []
    if plan == "G":
        traps.append("undocumented_plan_code")
    if scenario == "no_close_date":
        traps.append("closed_without_date")
    evidence = {
        "serial": unit["serial"],
        "ticket": t["id"],
        "last_fault": past,
        "days_since_visit": None if scenario == "still_open" else since,
        "visits_in_window": 0 if scenario == "still_open" else count,
        "plan": plan,
    }
    slots: dict[str, object]
    out: Outcome
    slots, text = {"serial": typed, "fault": fault}, words.VISIT
    if scenario == "missing_reference":
        text, slots, traps = words.VISIT_NO_REF, {"fault": fault}, []
        out = (Decision.ASK_CUSTOMER, "case.ask", {"missing": "serial_no"}, "serial_missing", [(MANUAL, "4.1")])
    elif scenario == "still_open":
        out = (*_reject("ticket_already_open", ticket_id=t["id"]), [(MANUAL, "4.2")])
    elif scenario == "many_visits":
        out = (*_escalate("senior_engineer", "repeated_failure"), [(MANUAL, "4.3")])
    else:
        fee = 0 if free else VISIT_FEE
        out = (
            Decision.APPROVE,
            "visit.schedule",
            {"serial": unit["serial"], "charge": fee},
            "free_visit" if free else "paid_visit",
            [(MANUAL, "4.4" if free else "4.5")],
        )
    return Draft(received, cust["name"], text, slots, *out, evidence, traps)


MAKERS = {
    "warranty_claim": ("WR", warranty_claim, WARRANTY_SCENARIOS),
    "spare_part": ("SP", spare_part, PART_SCENARIOS),
    "repeat_visit": ("RV", repeat_visit, VISIT_SCENARIOS),
}
SPELLINGS = {
    "Jodhpur": ["Jodhpur", "JDH", "jodhpur "],
    "Jaisalmer": ["Jaisalmer", "JSM", "Jaisalmer depot"],
    "Bikaner": ["Bikaner", "BKN", "Bikaner"],
    "Barmer": ["Barmer", "BMR", "barmer"],
}


def _write(w: World, folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    parts = [{"code": p, "active": True} for p in PARTS] + [{"code": OLD_PART, "active": False}]
    data = {"customers": w.customers, "installations": w.installations, "tickets": w.tickets, "parts": parts}
    for key in ("customers", "installations", "tickets"):
        w.r.shuffle(data[key])
    (folder / "service_db.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), "utf-8")
    book = Workbook()
    sheet = book.active
    sheet.title = "stock"
    sheet.append(["Depot", "Part", "Qty", "Updated by"])
    for (depot, part), (count, held) in sorted(w.stock.items()):
        qty: object = count if not held else w.r.choice([f"{count} ({held} res.)", f"{count}, {held} reserved"])
        if count == 0:
            qty = w.r.choice([0, "nil", "-"])
        sheet.append(
            [
                w.r.choice(SPELLINGS[depot]),
                w.r.choice([part, part.lower(), part.replace("-", " ")]),
                qty,
                w.r.choice(["Mukesh", "Dinesh", ""]),
            ]
        )
    book.save(folder / "stock.xlsx")
    write_policies(folder)


def build(split: str, folder: Path) -> tuple[list[Case], list[Answer]]:
    """Create the company's systems for one split and return its cases with their answers."""
    per_task = size(split, NAME)
    w = World(rng(NAME, split, "world"), split)
    _stock(w)
    cases, answers = [], []
    for task in TASKS:
        prefix, make, weights = MAKERS[task]
        plan = [s for s, n in allocate(per_task, weights).items() for _ in range(n)]
        w.r.shuffle(plan)
        for i, scenario in enumerate(plan, 1):
            d = make(w, scenario)
            msg = compose(d.words, d.slots, split, w.r)
            cid = f"C-{split[:2].upper()}-{prefix}-{i:04d}"
            cases.append(
                Case(
                    case_id=cid,
                    company=NAME,
                    task_type=task,
                    received_at=d.received,
                    channel=msg.channel,
                    sender=d.sender,
                    language=msg.language,
                    request=msg.text,
                    tools_allowed=TOOLS,
                )
            )
            answers.append(
                Answer(
                    case_id=cid,
                    decision=d.decision,
                    action=Action(tool=d.tool, args=d.args),
                    reason_code=d.reason,
                    policy=[PolicyRef(document=a, clause=b) for a, b in d.clauses],
                    request_facts=d.slots,
                    evidence=d.evidence,
                    scenario=scenario,
                    traps=sorted({*d.traps, *msg.traps}),
                    phrasing=msg.phrasing,
                    serious_if_wrong=True,
                )
            )
    for _ in range(max(60, per_task)):
        c = _customer(w, w.r.choice([None, "S", "G"]))
        c["archived"] = w.r.random() < 0.08
        done = date(2019, 1, 1) + timedelta(days=w.r.randrange(2700))
        u = _install(w, c, w.r.choice(list(MODELS)), done, done + timedelta(days=w.r.randrange(5, 90)))
        if w.r.random() < 0.4:
            seen = min(date(2026, 12, 10), done + timedelta(days=w.r.randrange(30, 900)))
            _ticket(w, u, w.r.choice(FAULTS[u["type"]]), seen, seen, "closed", [seen])
    _write(w, folder)
    order = sorted(range(len(cases)), key=lambda k: (cases[k].received_at, cases[k].case_id))
    return [cases[k] for k in order], [answers[k] for k in order]
