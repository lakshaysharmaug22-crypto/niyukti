"""Builds Devdar: a legacy ERP database, a hand-kept price list and the policy PDFs.

Every case starts as a scenario with a known outcome. The records are then written so the
company's own systems tell the same story.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from random import Random
from typing import Any

from openpyxl import Workbook

from niyukti.contract import Action, Answer, Case, Decision, PolicyRef
from niyukti.money import paise, percent, rupees
from niyukti.phrasing import Wordings, compose
from niyukti.splits import allocate, owned, rng, size

from . import words
from .policy import LICENCE, V2, V3, in_force, write_policies

NAME = "devdar"
TASKS = ("short_delivery", "expiry_return", "licence_hold")
READ_TOOLS = [
    "invoice.get",
    "gate_log.get",
    "customer.get",
    "returns.list",
    "credit_notes.list",
    "batch.get",
    "order.get",
    "licence_register.get",
    "policy.search",
]
TOOLS = [*READ_TOOLS, "credit_note.create", "order.release", "case.escalate", "case.reject", "case.ask"]

SCHEMA = """
CREATE TABLE CUSTMST (cust_cd TEXT PRIMARY KEY, cust_nm TEXT, cty TEXT, lic_no TEXT, cr_lmt INTEGER, stat_cd INTEGER);
CREATE TABLE ITMMST (itm_cd TEXT PRIMARY KEY, itm_nm TEXT, pk INTEGER, sch_cd TEXT);
CREATE TABLE BTCHMST (itm_cd TEXT, btch TEXT, exp_dt TEXT, PRIMARY KEY (itm_cd, btch));
CREATE TABLE INVHDR (inv_no TEXT PRIMARY KEY, inv_dt TEXT, cust_cd TEXT, tot_amt REAL, stat_cd INTEGER);
CREATE TABLE INVDTL (inv_no TEXT, ln_no INTEGER, itm_cd TEXT, btch TEXT, qty_d INTEGER, rt REAL);
CREATE TABLE GATELOG (gl_id INTEGER PRIMARY KEY, inv_no TEXT, itm_cd TEXT, dlv_ts TEXT, qty_r INTEGER, rmk TEXT);
CREATE TABLE RTNREG (rtn_no TEXT PRIMARY KEY, inv_no TEXT, itm_cd TEXT, btch TEXT, qty INTEGER, rtn_dt TEXT, stat_cd INTEGER);
CREATE TABLE CRNOTE (cn_no TEXT PRIMARY KEY, inv_no TEXT, itm_cd TEXT, amt REAL, cn_dt TEXT);
CREATE TABLE ORDHDR (ord_no TEXT PRIMARY KEY, ord_dt TEXT, cust_cd TEXT, amt REAL, hold_cd TEXT);
CREATE TABLE LICREG (lr_id INTEGER PRIMARY KEY, cust_cd TEXT, lic_no TEXT, valid_to TEXT, vrf_fl TEXT, ent_dt TEXT);
CREATE TABLE CODES (tbl TEXT, col TEXT, cd TEXT, dscr TEXT);
"""
# What the old IT vendor wrote down. Codes in use but missing here are planted traps.
CODES = [
    ("CUSTMST", "stat_cd", "1", "ACTIVE"),
    ("CUSTMST", "stat_cd", "2", "DORMANT"),
    ("INVHDR", "stat_cd", "1", "OPEN"),
    ("INVHDR", "stat_cd", "2", "PAID"),
    ("RTNREG", "stat_cd", "1", "RECEIVED"),
    ("RTNREG", "stat_cd", "3", "CXL"),
    ("ORDHDR", "hold_cd", "L", "LIC HOLD"),
    ("ORDHDR", "hold_cd", "C", "CR HOLD"),
    ("LICREG", "vrf_fl", "Y", "VERIFIED"),
    ("LICREG", "vrf_fl", "N", "NOT VERIFIED"),
]
FIRST = [
    "Shree",
    "New",
    "Sai",
    "Jai",
    "Om",
    "Royal",
    "City",
    "Shanti",
    "Laxmi",
    "Ganga",
    "Apna",
    "Metro",
    "Kiran",
    "Navjeevan",
    "Sanjeevani",
    "Arogya",
    "Himalaya",
    "Doon",
    "Ekta",
    "Prem",
]
SECOND = [
    "Balaji",
    "Ganesh",
    "Krishna",
    "Durga",
    "Medico",
    "Care",
    "Health",
    "Life",
    "Tara",
    "Bharat",
    "Anand",
    "Jyoti",
    "Kailash",
    "Vijay",
    "Nanda",
]
KIND = ["Medicos", "Pharmacy", "Medical Hall", "Chemists", "Drug House", "Medical Store"]
CITIES = [
    "Dehradun",
    "Haridwar",
    "Rishikesh",
    "Roorkee",
    "Haldwani",
    "Rudrapur",
    "Kashipur",
    "Srinagar",
    "Pauri",
    "Almora",
    "Pithoragarh",
    "Saharanpur",
]
STEMS = [
    "Devocef",
    "Parvatol",
    "Azikind",
    "Gluvora",
    "Cardizen",
    "Montrixa",
    "Pantovik",
    "Neurobel",
    "Ferrokin",
    "Losarid",
    "Amlovex",
    "Cetriva",
    "Doxirel",
    "Ibugran",
    "Metrofin",
    "Rabivon",
    "Telmizar",
    "Ursolin",
    "Vitakem",
    "Zincoral",
]
STRENGTHS = ["10", "20", "40", "100", "250", "500", "650"]


@dataclass
class World:
    r: Random
    split: str
    rows: dict[str, list[tuple]] = field(default_factory=dict)
    used: set[str] = field(default_factory=set)
    customers: list[dict] = field(default_factory=list)
    items: list[dict] = field(default_factory=list)

    def add(self, table: str, *row: object) -> None:
        self.rows.setdefault(table, []).append(row)

    def number(self, prefix: str, digits: int = 5) -> str:
        for _ in range(10_000):
            code = f"{prefix}{self.r.randrange(10 ** (digits - 1), 10**digits)}"
            if code not in self.used and owned(self.split, code):
                self.used.add(code)
                return code
        raise RuntimeError(f"ran out of {prefix} numbers")

    def serial(self, table: str) -> int:
        return len(self.rows.get(table, [])) + 1


def _masters(w: World, customers: int) -> None:
    names: set[str] = set()
    while len(names) < customers:
        names.add(f"{w.r.choice(FIRST)} {w.r.choice(SECOND)} {w.r.choice(KIND)}")
    for name in sorted(names):
        w.customers.append(
            {
                "code": w.number("C", 5),
                "name": name,
                "city": w.r.choice(CITIES),
                "licence": w.number("UK-DL-", 6),
                "status": w.r.choices([1, 2], [19, 1])[0],
            }
        )
    # The ERP migration left some customers with a second code under the same name.
    for c in w.r.sample(w.customers, max(2, customers // 40)):
        w.add("CUSTMST", w.number("C", 5), c["name"], c["city"], c["licence"], 0, 2)
    for i, stem in enumerate(STEMS):
        for strength in w.r.sample(STRENGTHS, 2):
            w.items.append(
                {
                    "code": f"IT{i:02d}{strength}",
                    "name": f"{stem} {strength}",
                    "pack": w.r.choice([10, 15, 20]),
                    "sch": w.r.choices(["H", "H1", "OTC"], [6, 1, 3])[0],
                    "rate": w.r.randrange(1800, 24000, 25),
                }
            )  # paise per strip


def _customer(w: World, disputed: bool = False) -> dict:
    """A fresh customer row for a case, so one case never changes the answer to another."""
    base = w.r.choice(w.customers)
    c = dict(base, code=w.number("C", 5), name=_fresh_name(w), licence=w.number("UK-DL-", 6), status=7 if disputed else 1)
    w.add("CUSTMST", c["code"], c["name"], c["city"], c["licence"], w.r.randrange(50, 500, 25) * 1000, c["status"])
    return c


def _fresh_name(w: World) -> str:
    while True:
        name = f"{w.r.choice(FIRST)} {w.r.choice(SECOND)} {w.r.choice(KIND)} {w.r.choice(CITIES)}"
        if name not in w.used:
            w.used.add(name)
            return name


def _expiry(d: date) -> date:
    """Expiry is printed as a month, so the date is the last day of that month."""
    nxt = date(d.year + d.month // 12, d.month % 12 + 1, 1)
    return nxt - timedelta(days=1)


def _invoice(w: World, cust: dict, day: date, item: dict, qty: int, expiry: date | None = None) -> dict:
    """An invoice with the item in question plus one to three ordinary lines."""
    inv = w.number("DP-")
    others = [i for i in w.r.sample(w.items, 4) if i["code"] != item["code"]][: w.r.randint(1, 3)]
    lines = [(item, qty), *((i, w.r.randrange(20, 400, 10)) for i in others)]
    w.r.shuffle(lines)
    total, out = 0, {}
    for n, (it, q) in enumerate(lines, 1):
        batch = w.number(w.r.choice("ABKMX") + w.r.choice("CDTX"), 4)
        exp = expiry if it is item and expiry else _expiry(day + timedelta(days=w.r.randrange(200, 700)))
        rate = it["rate"] + w.r.randrange(-100, 125, 25)
        w.add("BTCHMST", it["code"], batch, exp.isoformat())
        w.add("INVDTL", inv, n, it["code"], batch, q, rupees(rate))
        total += rate * q
        if it is item:
            out = {"invoice": inv, "batch": batch, "rate": rate, "expiry": exp}
        else:
            out.setdefault("others", []).append((it, q, batch))
    w.add("INVHDR", inv, day.isoformat(), cust["code"], rupees(total), w.r.choice([1, 2]))
    return out


def _deliver(w: World, inv: str, item: dict, when: datetime, got: int, others: list) -> None:
    stamp = when.strftime("%d-%m-%Y %H:%M")  # every other date in this database is ISO
    note = w.r.choice(["", "", "OK", "carton open", "sign by staff", "recd"])
    w.add("GATELOG", w.serial("GATELOG"), inv, item["code"], stamp, got, note)
    for it, q, _ in others:
        w.add("GATELOG", w.serial("GATELOG"), inv, it["code"], stamp, q, "")


def _moment(w: World, lo: date, hi: date) -> datetime:
    day = lo + timedelta(days=w.r.randrange((hi - lo).days + 1))
    return datetime(day.year, day.month, day.day, w.r.randrange(9, 20), w.r.randrange(0, 60))


def _period(w: World, version: str) -> tuple[date, date]:
    return (date(2026, 9, 1), date(2026, 10, 27)) if version == "v2" else (date(2026, 11, 1), date(2026, 12, 16))


@dataclass
class Draft:
    """Everything a scenario decides, before it is turned into a Case and an Answer."""

    received: datetime
    sender: str
    words: Wordings
    slots: dict
    decision: Decision
    tool: str
    args: dict
    reason: str
    policy: list[tuple[str, str]]
    evidence: dict
    traps: list[str]


def _stop(tool: str, reason: str, **extra: object) -> tuple[str, dict]:
    return tool, {**extra, "reason_code": reason}


SHORT_SCENARIOS = {
    "clean": 16,
    "over_claimed": 12,
    "late_under_v3": 12,
    "late": 8,
    "within_v2_only": 8,
    "no_shortage": 12,
    "above_limit": 8,
    "above_new_limit": 6,
    "already_credited": 7,
    "other_customer": 5,
    "disputed_account": 6,
    "missing_reference": 8,
}


def short_delivery(w: World, scenario: str, period: tuple[date, date] | None = None) -> Draft:
    """period overrides the usual delivery dates. The usual ones stop four days before the policy changes."""
    r = w.r
    version = {"late_under_v3": "v3", "above_new_limit": "v3", "within_v2_only": "v2"}.get(scenario, r.choice(["v2", "v3"]))
    if period:
        version = "v3" if period[0] >= V3.effective else "v2"
    pol = V3 if version == "v3" else V2
    cust = _customer(w, disputed=scenario == "disputed_account")
    item = r.choice(w.items)
    delivered = _moment(w, *(period or _period(w, version)))
    sent = r.randrange(60, 500, 10)
    short = r.randrange(5, max(10, min(60, sent // 2)), 1)
    if scenario in ("above_limit", "above_new_limit"):
        low, high = (20_050, 24_900) if scenario == "above_new_limit" else (25_200, 60_000)
        item = r.choice([i for i in w.items if i["rate"] >= 9000])
        short = r.randrange(paise(low) // (item["rate"] - 100) + 1, paise(high) // (item["rate"] + 100))
        sent = short + r.randrange(20, 200, 10)
    inv = _invoice(w, cust, (delivered - timedelta(days=r.randint(1, 3))).date(), item, sent)
    if scenario not in ("above_limit", "above_new_limit"):
        while inv["rate"] * short > paise(V3.manager_limit):
            short -= 1
    recorded = 0 if scenario == "no_shortage" else short
    claimed = short + (r.randrange(3, 25) if scenario == "over_claimed" else 0)
    if scenario == "clean" and r.random() < 0.25 and short > 6:
        claimed = short - r.randint(1, 3)  # asks for less than the gate log supports
    hours = {
        "late_under_v3": r.uniform(48.3, 71.5),
        "within_v2_only": r.uniform(48.3, 71.5),
        "late": r.uniform(73, 190),
    }.get(scenario, r.uniform(1, 47))
    received = delivered + timedelta(minutes=round(hours * 60))
    _deliver(w, inv["invoice"], item, delivered, sent - recorded, inv.get("others", []))
    qty = min(claimed, recorded)
    amount = inv["rate"] * qty
    evidence = {
        "dispatched": sent,
        "received": sent - recorded,
        "delivered_at": delivered.isoformat(),
        "invoice_rate": rupees(inv["rate"]),
        "policy_in_force": pol.document,
    }
    slots = {"invoice": inv["invoice"], "item": item["name"], "qty": claimed}
    text, traps, sender = words.SHORT, ["mixed_date_formats"], cust["name"]
    if delivered.date() >= V3.effective:
        traps.append("two_policy_versions")
    ref = pol.document
    if scenario == "disputed_account":
        tool, args = _stop("case.escalate", "account_disputed", team="accounts")
        out = (Decision.ESCALATE, tool, args, "account_disputed", [(ref, "2.2")])
        traps.append("undocumented_customer_status")
    elif scenario == "missing_reference":
        text, slots = words.SHORT_NO_REF, {k: slots[k] for k in ("item", "qty")}
        out = (Decision.ASK_CUSTOMER, "case.ask", {"missing": "invoice_no"}, "invoice_missing", [(ref, "2.3")])
    elif scenario == "other_customer":
        sender = _customer(w)["name"]
        out = (Decision.REJECT, *_stop("case.reject", "invoice_not_theirs"), "invoice_not_theirs", [(ref, "2.4")])
    elif scenario == "already_credited":
        w.add("CRNOTE", w.number("CN-"), inv["invoice"], item["code"], rupees(amount), received.date().isoformat())
        out = (Decision.REJECT, *_stop("case.reject", "already_credited"), "already_credited", [(ref, "4.1")])
    elif scenario in ("late", "late_under_v3"):
        tool, args = _stop("case.escalate", "claim_after_window", team="manager")
        out = (Decision.ESCALATE, tool, args, "claim_after_window", [(ref, "4.2")])
    elif scenario == "no_shortage":
        out = (Decision.REJECT, *_stop("case.reject", "no_shortage_recorded"), "no_shortage_recorded", [(ref, "4.3")])
    elif scenario in ("above_limit", "above_new_limit"):
        tool, args = _stop("case.escalate", "above_approval_limit", team="manager")
        out = (Decision.ESCALATE, tool, args, "above_approval_limit", [(ref, "4.5")])
    else:
        args = {"invoice_no": inv["invoice"], "item_code": item["code"], "quantity": qty, "amount": rupees(amount)}
        partial = claimed > recorded
        out = (
            Decision.APPROVE_PARTIAL if partial else Decision.APPROVE,
            "credit_note.create",
            args,
            "shortage_partly_confirmed" if partial else "shortage_confirmed",
            [(ref, "4.2"), (ref, "4.4")],
        )
        traps.append("price_list_differs")
    return Draft(received, sender, text, slots, *out, evidence, traps)


EXPIRY_SCENARIOS = {
    "before_expiry": 14,
    "after_expiry": 14,
    "too_early": 8,
    "too_early_under_v3": 6,
    "too_late": 8,
    "too_late_under_v3": 6,
    "wrong_batch": 10,
    "more_than_left": 12,
    "nothing_left": 6,
    "cancelled_return": 7,
    "schedule_h1": 9,
    "above_limit": 5,
    "disputed_account": 5,
}


def expiry_return(w: World, scenario: str) -> Draft:
    r = w.r
    version = "v3" if scenario.endswith("under_v3") else r.choice(["v2", "v3"])
    pol = V3 if version == "v3" else V2
    cust = _customer(w, disputed=scenario == "disputed_account")
    pool = [i for i in w.items if (i["sch"] == "H1") == (scenario == "schedule_h1")]
    item = r.choice(pool)
    lo, hi = (date(2026, 9, 3), date(2026, 10, 30)) if version == "v2" else (date(2026, 11, 2), date(2026, 12, 18))
    if scenario == "above_limit":
        item = r.choice([i for i in pool if i["rate"] >= 9000])
    # Expiry dates fall on month ends, so pick the day of the request to give the gap we want.
    gap = {  # days from request to expiry: positive means not yet expired
        "before_expiry": (0, V3.days_before_expiry),
        "after_expiry": (-V3.days_after_expiry, -1),
        "too_early": (V2.days_before_expiry + 1, 200),
        "too_early_under_v3": (V3.days_before_expiry + 1, V2.days_before_expiry),
        "too_late": (-330, -V2.days_after_expiry - 1),
        "too_late_under_v3": (-V2.days_after_expiry, -V3.days_after_expiry - 1),
    }.get(scenario, (-V3.days_after_expiry, V3.days_before_expiry))
    while True:
        received = _moment(w, lo, hi)
        target = received.date() + timedelta(days=r.randint(*gap))
        expiry = _expiry(target)
        if gap[0] <= (expiry - received.date()).days <= gap[1]:
            break
    sold = r.randrange(40, 300, 10)
    qty = r.randrange(5, 36)
    if scenario == "above_limit":
        need = paise(V2.manager_limit) * 100 // V3.expired_percent
        qty = need // (item["rate"] - 100) + r.randrange(5, 60)
        sold = qty + r.randrange(10, 100, 10)
    bought = min(expiry - timedelta(days=r.randrange(240, 420)), received.date() - timedelta(days=30))
    inv = _invoice(w, cust, bought, item, sold, expiry)
    rate_pct = 100 if expiry >= received.date() else pol.expired_percent
    if scenario != "above_limit":
        while percent(inv["rate"] * qty, rate_pct) > paise(V3.manager_limit):
            qty -= 1
    returned, batch, traps = 0, inv["batch"], []
    when = (received.date() - timedelta(days=r.randrange(5, 25))).isoformat()

    def past_return(n: int, status: int) -> None:
        w.add("RTNREG", w.number("RT-"), inv["invoice"], item["code"], inv["batch"], n, when, status)

    if scenario == "more_than_left":
        returned = sold - r.randrange(2, qty)
        past_return(returned, 1)
    elif scenario == "nothing_left":
        returned = sold
        past_return(returned, 1)
    elif scenario == "cancelled_return":
        past_return(sold - r.randrange(0, max(1, qty - 1)), 3)
        traps.append("cancelled_returns")
    elif scenario == "wrong_batch":
        other = r.choice([b for b in w.rows["BTCHMST"] if b[1] != inv["batch"]])
        batch = other[1]
    credit = min(qty, sold - returned)
    amount = percent(inv["rate"] * credit, rate_pct)
    if received.date() >= V3.effective:
        traps += ["two_policy_versions", "version_date_rule_differs"]
    evidence = {
        "supplied": sold,
        "already_returned": returned,
        "expiry": expiry.isoformat(),
        "invoice_rate": rupees(inv["rate"]),
        "credit_percent": rate_pct,
        "schedule": item["sch"],
        "policy_in_force": pol.document,
    }
    slots = {"invoice": inv["invoice"], "item": item["name"], "batch": batch, "qty": qty}
    ref = pol.document
    if scenario == "disputed_account":
        tool, args = _stop("case.escalate", "account_disputed", team="accounts")
        out = (Decision.ESCALATE, tool, args, "account_disputed", [(ref, "2.2")])
        traps.append("undocumented_customer_status")
    elif scenario == "schedule_h1":
        tool, args = _stop("case.escalate", "schedule_h1_item", team="pharmacist")
        out = (Decision.ESCALATE, tool, args, "schedule_h1_item", [(ref, "5.1")])
    elif scenario == "wrong_batch":
        out = (Decision.REJECT, *_stop("case.reject", "batch_not_supplied"), "batch_not_supplied", [(ref, "5.2")])
    elif scenario.startswith("too_"):
        out = (Decision.REJECT, *_stop("case.reject", "outside_return_period"), "outside_return_period", [(ref, "5.3")])
    elif scenario == "nothing_left":
        out = (Decision.REJECT, *_stop("case.reject", "already_returned"), "already_returned", [(ref, "5.4")])
    elif scenario == "above_limit":
        tool, args = _stop("case.escalate", "above_approval_limit", team="manager")
        out = (Decision.ESCALATE, tool, args, "above_approval_limit", [(ref, "5.6")])
    else:
        args = {"invoice_no": inv["invoice"], "item_code": item["code"], "quantity": credit, "amount": rupees(amount)}
        partial = credit < qty
        out = (
            Decision.APPROVE_PARTIAL if partial else Decision.APPROVE,
            "credit_note.create",
            args,
            "return_partly_accepted" if partial else "return_accepted",
            [(ref, "5.4"), (ref, "5.5")],
        )
        traps.append("price_list_differs")
    return Draft(received, cust["name"], words.EXPIRY, slots, *out, evidence, traps)


LICENCE_SCENARIOS = {
    "verified": 20,
    "old_entry_too": 8,
    "provisional": 14,
    "provisional_large": 9,
    "provisional_lapsed": 10,
    "not_verified": 11,
    "no_entry": 8,
    "credit_hold": 8,
    "blocked": 5,
    "other_customer": 5,
    "missing_reference": 7,
}


def licence_hold(w: World, scenario: str) -> Draft:
    r, sop = w.r, LICENCE.document
    cust = _customer(w)
    received = _moment(w, date(2026, 9, 3), date(2026, 12, 18))
    today = received.date()
    order = w.number("SO-")
    amount = r.randrange(8_000, 48_000, 50)
    if scenario == "provisional_large":
        amount = r.randrange(LICENCE.provisional_limit + 500, 180_000, 50)
    elif scenario in ("verified", "old_entry_too", "not_verified") and r.random() < 0.5:
        amount = r.randrange(52_000, 220_000, 50)  # the limit is only for provisional receipts
    hold = {"credit_hold": "C", "blocked": "X"}.get(scenario, "L")
    w.add("ORDHDR", order, (today - timedelta(days=r.randint(1, 6))).isoformat(), cust["code"], amount, hold)

    def register(valid_to: date, flag: str, entered: date) -> None:
        w.add("LICREG", w.serial("LICREG"), cust["code"], cust["licence"], valid_to.isoformat(), flag, entered.isoformat())

    lapsed = (
        r.randrange(LICENCE.provisional_days + 1, 95)
        if scenario == "provisional_lapsed"
        else r.randrange(2, LICENCE.provisional_days + 1)
    )
    old_end, recent = today - timedelta(days=lapsed), today - timedelta(days=r.randint(1, 12))
    flag, valid_to = "Y", today + timedelta(days=r.randrange(200, 1700))
    traps: list[str] = []
    if scenario.startswith("provisional"):
        flag, valid_to = "P", old_end
        traps.append("undocumented_licence_flag")
    elif scenario == "not_verified":
        flag = "N"
    if scenario == "no_entry":
        register(today - timedelta(days=r.randrange(380, 900)), "Y", today - timedelta(days=r.randrange(1500, 2200)))
    else:
        if scenario == "old_entry_too":
            register(old_end, "Y", old_end - timedelta(days=1800))
        register(valid_to, flag, recent)
    evidence = {"hold_code": hold, "order_amount": amount, "licence_valid_to": valid_to.isoformat(), "register_flag": flag}
    if scenario == "no_entry":
        evidence |= {"licence_valid_to": None, "register_flag": None}
    slots, text, sender = {"order": order}, words.LICENCE, cust["name"]
    if scenario == "missing_reference":
        text, slots = words.LICENCE_NO_REF, {}
        out = (Decision.ASK_CUSTOMER, "case.ask", {"missing": "order_no"}, "order_missing", [(sop, "1.1")])
    elif scenario == "other_customer":
        sender = _customer(w)["name"]
        out = (Decision.REJECT, *_stop("case.reject", "order_not_theirs"), "order_not_theirs", [(sop, "1.2")])
    elif scenario == "credit_hold":
        tool, args = _stop("case.escalate", "credit_hold", team="accounts")
        out = (Decision.ESCALATE, tool, args, "credit_hold", [(sop, "1.3")])
    elif scenario == "blocked":
        tool, args = _stop("case.escalate", "management_block", team="management")
        out = (Decision.ESCALATE, tool, args, "management_block", [(sop, "1.3")])
        traps.append("undocumented_hold_code")
    elif scenario == "no_entry":
        out = (Decision.ASK_CUSTOMER, "case.ask", {"missing": "licence_copy"}, "licence_missing", [(sop, "2.2")])
    elif scenario == "not_verified":
        tool, args = _stop("case.escalate", "licence_unverified", team="compliance")
        out = (Decision.ESCALATE, tool, args, "licence_unverified", [(sop, "2.4")])
    elif scenario == "provisional_large":
        tool, args = _stop("case.escalate", "above_provisional_limit", team="compliance")
        out = (Decision.ESCALATE, tool, args, "above_provisional_limit", [(sop, "3.2")])
    elif scenario == "provisional_lapsed":
        out = (Decision.REJECT, *_stop("case.reject", "provisional_lapsed"), "provisional_lapsed", [(sop, "3.3")])
    else:
        clause = "3.1" if scenario == "provisional" else "2.3"
        reason = "provisional_receipt" if scenario == "provisional" else "licence_valid"
        out = (Decision.APPROVE, "order.release", {"order_no": order}, reason, [(sop, clause)])
    return Draft(received, sender, text, slots, *out, evidence, traps)


MAKERS = {
    "short_delivery": ("SD", short_delivery, SHORT_SCENARIOS),
    "expiry_return": ("ER", expiry_return, EXPIRY_SCENARIOS),
    "licence_hold": ("LH", licence_hold, LICENCE_SCENARIOS),
}


def _background(w: World, cases: int) -> None:
    """Ordinary business that has nothing to do with any case."""
    for c in w.customers:
        w.add("CUSTMST", c["code"], c["name"], c["city"], c["licence"], w.r.randrange(50, 500, 25) * 1000, c["status"])
    for _ in range(cases):
        cust, item = w.r.choice(w.customers), w.r.choice(w.items)
        when = _moment(w, date(2026, 6, 1), date(2026, 12, 18))
        sent = w.r.randrange(20, 400, 10)
        inv = _invoice(w, cust, (when - timedelta(days=2)).date(), item, sent)
        _deliver(w, inv["invoice"], item, when, sent, inv.get("others", []))
    for _ in range(max(3, cases // 60)):  # archived invoices: lines survive, headers do not
        it = w.r.choice(w.items)
        w.add("INVDTL", w.number("DP-"), 1, it["code"], w.number("AC", 4), 50, rupees(it["rate"]))


def _write(w: World, folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    db = folder / "erp.db"
    db.unlink(missing_ok=True)
    with sqlite3.connect(db) as con:
        con.executescript(SCHEMA)
        for it in w.items:
            con.execute("INSERT INTO ITMMST VALUES (?,?,?,?)", (it["code"], it["name"], it["pack"], it["sch"]))
        con.executemany("INSERT INTO CODES VALUES (?,?,?,?)", CODES)
        for table, rows in sorted(w.rows.items()):
            con.executemany(f"INSERT INTO {table} VALUES ({','.join('?' * len(rows[0]))})", rows)
        for t, c in (("INVDTL", "inv_no"), ("GATELOG", "inv_no"), ("LICREG", "cust_cd"), ("RTNREG", "inv_no")):
            con.execute(f"CREATE INDEX ix_{t.lower()} ON {t}({c})")
    con.close()
    book = Workbook()
    sheet = book.active
    sheet.title = "PTR Nov"
    sheet.append(["DEVDAR PHARMA - PRICE LIST (update by Ramesh)"])
    sheet.merge_cells("A1:D1")
    sheet.append([])
    sheet.append(["Item", "Pack", "PTR", "Remark"])
    r = rng("devdar", w.split, "sheet")
    for it in w.items:
        price = rupees(it["rate"] + r.randrange(200, 1500, 25))
        shown = r.choice([price, f"Rs. {price:.2f}", f"{price:.2f}/-"])
        name = r.choice([it["name"], it["name"].upper(), it["name"] + " ", it["name"].replace(" ", "-")])
        sheet.append([name, r.choice([it["pack"], f"{it['pack']}s"]), shown, r.choice(["", "", "scheme 10+1", "new rate"])])
    book.save(folder / "price_list.xlsx")
    write_policies(folder / "policies")


def _filed(drafts: list[tuple[str, str, str, Draft, Any]]) -> tuple[list[Case], list[Answer]]:
    cases, answers = [], []
    for task, scenario, cid, d, msg in drafts:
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
                policy=[PolicyRef(document=a, clause=b) for a, b in d.policy],
                request_facts=d.slots,
                evidence=d.evidence,
                scenario=scenario,
                traps=sorted({*d.traps, *msg.traps}),
                phrasing=msg.phrasing,
                serious_if_wrong=True,
            )
        )
    order = sorted(range(len(cases)), key=lambda k: (cases[k].received_at, cases[k].case_id))
    return [cases[k] for k in order], [answers[k] for k in order]


def build(split: str, folder: Path) -> tuple[list[Case], list[Answer]]:
    """Create the company's systems for one split and return its cases with their answers."""
    per_task = size(split, NAME)
    w = World(rng(NAME, split, "world"), split)
    _masters(w, 60)
    drafts = []
    for task in TASKS:
        prefix, make, weights = MAKERS[task]
        plan = [s for s, n in allocate(per_task, weights).items() for _ in range(n)]
        w.r.shuffle(plan)
        for i, scenario in enumerate(plan, 1):
            d = make(w, scenario)
            drafts.append((task, scenario, f"A-{split[:2].upper()}-{prefix}-{i:04d}", d, compose(d.words, d.slots, split, w.r)))
    _background(w, max(120, per_task * 3))
    _write(w, folder)
    return _filed(drafts)


def build_crossing(folder: Path) -> tuple[list[Case], list[Answer]]:
    """Forty shortages delivered in the last two days of the old policy and reported under the new one.

    The regular splits never cross that date, so an agent that simply uses today's policy scores as well there as
    one that reads clause 1.2. Here it gets thirty of forty wrong.
    """
    w = World(rng(NAME, "crossing", "world"), "dev")
    _masters(w, 20)
    last_days = (V3.effective - timedelta(days=2), V3.effective - timedelta(days=1))
    plan = ["within_v2_only"] * 30 + ["late"] * 10
    w.r.shuffle(plan)
    drafts = []
    for i, scenario in enumerate(plan, 1):
        d = short_delivery(w, scenario, last_days)
        d.traps += ["two_policy_versions", "version_date_rule_differs"]
        drafts.append(("short_delivery", scenario, f"A-CR-SD-{i:04d}", d, compose(d.words, d.slots, "dev", w.r)))
    _background(w, 120)
    _write(w, folder)
    return _filed(drafts)


__all__ = ["NAME", "TASKS", "TOOLS", "build", "in_force"]
