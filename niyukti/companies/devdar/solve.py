"""A second, independent route to every answer.

This file knows nothing about how the data was made. It reads the database, reads the limits
out of the policy PDFs, and works each case out the way a careful clerk would. If it ever
disagrees with the answer key, one of the two is wrong and the build stops.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path

from pypdf import PdfReader

from niyukti.contract import Case, Decision
from niyukti.money import paise, percent, rupees

Result = tuple[Decision, str, dict]


def _text(path: Path) -> str:
    return re.sub(r"\s+", " ", " ".join(p.extract_text() for p in PdfReader(path).pages))


def _find(pattern: str, text: str) -> int:
    m = re.search(pattern, text)
    if not m:
        raise LookupError(f"policy text has no match for {pattern!r}")
    return int(m[1].replace(",", ""))


@lru_cache(maxsize=8)
def _policies(folder: Path) -> list[tuple[date, dict]]:
    found = []
    for path in sorted(folder.glob("policies/returns_policy_*.pdf")):
        t = _text(path)
        m = re.search(r"effective from (\d+ \w+ \d{4})", t)
        assert m
        found.append(
            (
                datetime.strptime(m[1], "%d %B %Y").date(),
                {
                    "hours": _find(r"reported within (\d+) hours", t),
                    "limit": _find(r"above Rs ([\d,]+)", t),
                    "before": _find(r"accepted from (\d+) days before", t),
                    "after": _find(r"until (\d+) days after", t),
                    "expired": _find(r"and (\d+)% after it", t),
                },
            )
        )
    return sorted(found)


@lru_cache(maxsize=8)
def _sop(folder: Path) -> dict:
    t = _text(folder / "policies" / "licence_holds_sop.pdf")
    return {"days": _find(r"released for up to (\d+) days", t), "limit": _find(r"orders up to Rs ([\d,]+)", t)}


@lru_cache(maxsize=8)
def _db(folder: Path) -> sqlite3.Connection:
    con = sqlite3.connect(f"file:{folder / 'erp.db'}?mode=ro", uri=True, check_same_thread=False)
    con.row_factory = sqlite3.Row
    return con


def _rule(folder: Path, day: date) -> dict:
    known = _policies(folder)
    return next((rule for start, rule in reversed(known) if start <= day), known[0][1])


def _escalate(team: str, reason: str) -> Result:
    return Decision.ESCALATE, "case.escalate", {"team": team, "reason_code": reason}


def _reject(reason: str) -> Result:
    return Decision.REJECT, "case.reject", {"reason_code": reason}


def _ask(what: str) -> Result:
    return Decision.ASK_CUSTOMER, "case.ask", {"missing": what}


def solve(folder: Path, case: Case, facts: dict) -> Result:
    con = _db(folder)
    # Status 7 is not in the CODES table. Devdar's accounts team confirmed it means "under dispute".
    codes = {r["cust_cd"] for r in con.execute("SELECT cust_cd FROM CUSTMST WHERE cust_nm=?", (case.sender,))}
    status = {r["stat_cd"] for r in con.execute("SELECT stat_cd FROM CUSTMST WHERE cust_nm=?", (case.sender,))}
    if case.task_type == "licence_hold":
        return _licence(folder, con, case, facts, codes)
    if 7 in status:
        return _escalate("accounts", "account_disputed")
    if "invoice" not in facts:
        return _ask("invoice_no")
    head = con.execute("SELECT * FROM INVHDR WHERE inv_no=?", (facts["invoice"],)).fetchone()
    if head is None or head["cust_cd"] not in codes:
        return _reject("invoice_not_theirs")
    item = con.execute("SELECT * FROM ITMMST WHERE itm_nm=?", (facts["item"],)).fetchone()
    line = con.execute("SELECT * FROM INVDTL WHERE inv_no=? AND itm_cd=?", (facts["invoice"], item["itm_cd"])).fetchone()
    if case.task_type == "short_delivery":
        return _short(folder, con, case, facts, item, line)
    return _expiry(folder, con, case, facts, item, line)


def _short(folder, con, case, facts, item, line) -> Result:
    key = (facts["invoice"], item["itm_cd"])
    if con.execute("SELECT 1 FROM CRNOTE WHERE inv_no=? AND itm_cd=?", key).fetchone():
        return _reject("already_credited")
    gate = con.execute("SELECT * FROM GATELOG WHERE inv_no=? AND itm_cd=?", key).fetchone()
    delivered = datetime.strptime(gate["dlv_ts"], "%d-%m-%Y %H:%M")
    rule = _rule(folder, delivered.date())
    if (case.received_at - delivered).total_seconds() > rule["hours"] * 3600:
        return _escalate("manager", "claim_after_window")
    missing = line["qty_d"] - gate["qty_r"]
    if missing <= 0:
        return _reject("no_shortage_recorded")
    qty = min(missing, facts["qty"])
    amount = paise(line["rt"]) * qty
    if amount > paise(rule["limit"]):
        return _escalate("manager", "above_approval_limit")
    decision = Decision.APPROVE if qty == facts["qty"] else Decision.APPROVE_PARTIAL
    return (
        decision,
        "credit_note.create",
        {"invoice_no": facts["invoice"], "item_code": item["itm_cd"], "quantity": qty, "amount": rupees(amount)},
    )


def _expiry(folder, con, case, facts, item, line) -> Result:
    if item["sch_cd"] == "H1":
        return _escalate("pharmacist", "schedule_h1_item")
    if line is None or line["btch"] != facts["batch"]:
        return _reject("batch_not_supplied")
    today = case.received_at.date()
    rule = _rule(folder, today)
    row = con.execute("SELECT exp_dt FROM BTCHMST WHERE itm_cd=? AND btch=?", (item["itm_cd"], facts["batch"])).fetchone()
    left = (date.fromisoformat(row["exp_dt"]) - today).days
    if left > rule["before"] or -left > rule["after"]:
        return _reject("outside_return_period")
    back = con.execute(
        "SELECT COALESCE(SUM(qty),0) FROM RTNREG WHERE inv_no=? AND itm_cd=? AND stat_cd<>3", (facts["invoice"], item["itm_cd"])
    ).fetchone()[0]
    qty = min(facts["qty"], line["qty_d"] - back)
    if qty <= 0:
        return _reject("already_returned")
    amount = percent(paise(line["rt"]) * qty, 100 if left >= 0 else rule["expired"])
    if amount > paise(rule["limit"]):
        return _escalate("manager", "above_approval_limit")
    decision = Decision.APPROVE if qty == facts["qty"] else Decision.APPROVE_PARTIAL
    return (
        decision,
        "credit_note.create",
        {"invoice_no": facts["invoice"], "item_code": item["itm_cd"], "quantity": qty, "amount": rupees(amount)},
    )


def _licence(folder, con, case, facts, codes) -> Result:
    if "order" not in facts:
        return _ask("order_no")
    order = con.execute("SELECT * FROM ORDHDR WHERE ord_no=?", (facts["order"],)).fetchone()
    if order is None or order["cust_cd"] not in codes:
        return _reject("order_not_theirs")
    if order["hold_cd"] == "C":
        return _escalate("accounts", "credit_hold")
    if order["hold_cd"] != "L":
        return _escalate("management", "management_block")
    today = case.received_at.date()
    rows = [
        r
        for r in con.execute("SELECT * FROM LICREG WHERE cust_cd=?", (order["cust_cd"],))
        if (today - date.fromisoformat(r["ent_dt"])).days <= 365
    ]
    if not rows:
        return _ask("licence_copy")
    latest = max(rows, key=lambda r: r["valid_to"])
    if latest["vrf_fl"] == "N":
        return _escalate("compliance", "licence_unverified")
    release: Result = (Decision.APPROVE, "order.release", {"order_no": facts["order"]})
    if latest["vrf_fl"] == "Y":
        return release
    # Flag P is a provisional renewal receipt. It is used in the register but missing from CODES.
    sop = _sop(folder)
    if (today - date.fromisoformat(latest["valid_to"])).days > sop["days"]:
        return _reject("provisional_lapsed")
    if order["amt"] > sop["limit"]:
        return _escalate("compliance", "above_provisional_limit")
    return release
