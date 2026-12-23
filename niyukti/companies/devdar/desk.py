"""Devdar's systems as tools. Reads go to the ERP as it is; writes go to a working copy of it.

The checks on writes hold for everyone, including an agent that is trusted to act alone. They cover what
can never be right: crediting more than was billed, or releasing an order that is not on licence hold.
Whether an action is the right one for the case is the agent's job, and it is marked on that.
"""

from __future__ import annotations

import re
import shutil
import sqlite3
from pathlib import Path
from typing import Any, Literal

from pydantic import Field

from niyukti.discovery.systems import Document, read_document
from niyukti.gate.tool import Args, NotAllowed, Tool
from niyukti.money import paise, rupees

HARD_LIMIT = 25_000  # rupees; the highest a desk may credit under any version of the policy


class DevdarDesk:
    def __init__(self, systems: Path, work: Path) -> None:
        """Keeps the customer's files untouched. An existing working copy is reused, so a restart carries on."""
        work.mkdir(parents=True, exist_ok=True)
        if not (work / "erp.db").exists():
            shutil.copyfile(systems / "erp.db", work / "erp.db")
        self.con = sqlite3.connect(work / "erp.db", check_same_thread=False)
        self.con.row_factory = sqlite3.Row
        self.documents: list[Document] = [read_document(p) for p in sorted((systems / "policies").glob("*.pdf"))]

    def rows(self, sql: str, *values: Any) -> list[dict[str, Any]]:
        return [dict(r) for r in self.con.execute(sql, values)]

    def close(self) -> None:
        self.con.close()


class InvoiceNo(Args):
    invoice_no: str = Field(pattern=r"^DP-\d{5}$", description="Such as DP-80013")


class InvoiceItem(InvoiceNo):
    item_code: str = Field(pattern=r"^IT\d+$", description="Such as IT00500")


class CustomerName(Args):
    name: str = Field(min_length=3, max_length=120, description="Registered name, as the case gives it")


class Batch(Args):
    item_code: str = Field(pattern=r"^IT\d+$")
    batch: str = Field(min_length=3, max_length=12)


class OrderNo(Args):
    order_no: str = Field(pattern=r"^SO-\d{5}$", description="Such as SO-95430")


class CustomerCode(Args):
    customer_code: str = Field(pattern=r"^C\d{5}$")


class Words(Args):
    query: str = Field(min_length=3, max_length=200)


class Credit(InvoiceItem):
    quantity: int = Field(gt=0, le=100_000)
    amount: float = Field(gt=0, le=10_000_000, description="Rupees, to the paisa")


class Escalate(Args):
    team: Literal["accounts", "compliance", "management", "manager", "pharmacist"]
    reason_code: str = Field(pattern=r"^[a-z][a-z0-9_]{2,60}$")


class Reject(Args):
    reason_code: str = Field(pattern=r"^[a-z][a-z0-9_]{2,60}$")


class Ask(Args):
    missing: str = Field(pattern=r"^[a-z][a-z0-9_]{2,60}$", description="What the customer has to send")


def _invoice(d: DevdarDesk, a: InvoiceNo, _: str) -> dict:
    head = d.rows("SELECT h.*, c.cust_nm FROM INVHDR h LEFT JOIN CUSTMST c USING (cust_cd) WHERE inv_no=?", a.invoice_no)
    lines = d.rows(
        "SELECT l.*, i.itm_nm, i.sch_cd FROM INVDTL l LEFT JOIN ITMMST i USING (itm_cd) WHERE inv_no=? ORDER BY ln_no",
        a.invoice_no,
    )
    return {"header": head[0] if head else None, "lines": lines}


def _customer(d: DevdarDesk, a: CustomerName, _: str) -> dict:
    return {"customers": d.rows("SELECT * FROM CUSTMST WHERE cust_nm=? COLLATE NOCASE ORDER BY cust_cd", a.name)}


def _search(d: DevdarDesk, a: Words, _: str) -> dict:
    """Plain word matching over numbered clauses, until Step 3 brings proper search."""
    asked = {w for w in re.findall(r"[a-z0-9]+", a.query.lower()) if len(w) > 2}
    found = []
    for doc in d.documents:
        for number, text in re.findall(r"(?<![\d.])(\d\.\d) (.+?)(?= \d\.\d | \d\. [A-Z]|$)", doc.text):
            overlap = len(asked & set(re.findall(r"[a-z0-9]+", text.lower())))
            if overlap:
                effective = doc.effective.isoformat() if doc.effective else None
                found.append((-overlap, {"document": doc.name, "effective": effective, "clause": number, "text": text}))
    return {"clauses": [c for _, c in sorted(found, key=lambda x: (x[0], x[1]["document"], x[1]["clause"]))[:8]]}


def _reader(sql: str, *fields: str):
    return lambda d, a, _: {"rows": d.rows(sql, *(getattr(a, f) for f in fields))}


def _check_credit(d: DevdarDesk, a: Credit) -> dict:
    if not d.rows("SELECT 1 FROM INVHDR WHERE inv_no=?", a.invoice_no):
        raise NotAllowed("no_such_invoice", f"{a.invoice_no} has no header in the ERP.")
    lines = d.rows("SELECT qty_d, rt FROM INVDTL WHERE inv_no=? AND itm_cd=?", a.invoice_no, a.item_code)
    if not lines:
        raise NotAllowed("item_not_on_invoice", f"{a.item_code} is not on {a.invoice_no}.")
    billed = sum(r["qty_d"] for r in lines)
    if a.quantity > billed:
        raise NotAllowed("more_than_billed", f"Only {billed} were billed.")
    if paise(a.amount) > max(paise(r["rt"]) for r in lines) * a.quantity:
        raise NotAllowed("above_invoice_rate", "The amount is more than the quantity at the invoice rate.")
    if paise(a.amount) > paise(HARD_LIMIT):
        raise NotAllowed("above_hard_limit", f"No desk credit may go above Rs {HARD_LIMIT:,}.")
    before = [paise(r["amt"]) for r in d.rows("SELECT amt FROM CRNOTE WHERE inv_no=? AND itm_cd=?", a.invoice_no, a.item_code)]
    if paise(a.amount) in before:
        raise NotAllowed("same_credit_exists", f"{a.item_code} on {a.invoice_no} was already credited this exact amount.")
    if sum(before) + paise(a.amount) > sum(r["qty_d"] * paise(r["rt"]) for r in lines):
        raise NotAllowed("more_than_billed", "Credits on this line would add up to more than was billed.")
    return {"adds": {"CRNOTE": {"inv_no": a.invoice_no, "itm_cd": a.item_code, "amt": rupees(paise(a.amount))}}}


def _credit(d: DevdarDesk, a: Credit, key: str) -> dict:
    """The note's number comes from the key, so asking twice finds the first note instead of adding a second."""
    number = f"CN-N{key[:10].upper()}"
    with d.con:
        d.con.execute(
            "INSERT OR IGNORE INTO CRNOTE (cn_no, inv_no, itm_cd, amt, cn_dt) VALUES (?,?,?,?,date('now'))",
            (number, a.invoice_no, a.item_code, a.amount),
        )
    return {"credit_note": number, "amount": a.amount}


def _check_release(d: DevdarDesk, a: OrderNo) -> dict:
    order = d.rows("SELECT hold_cd FROM ORDHDR WHERE ord_no=?", a.order_no)
    if not order:
        raise NotAllowed("no_such_order", f"{a.order_no} is not in the ERP.")
    if order[0]["hold_cd"] != "L":
        raise NotAllowed("not_a_licence_hold", "This desk may lift licence holds only.")
    return {"changes": {"ORDHDR": {"ord_no": a.order_no, "hold_cd": ["L", None]}}}


def _release(d: DevdarDesk, a: OrderNo, _: str) -> dict:
    with d.con:
        d.con.execute("UPDATE ORDHDR SET hold_cd=NULL WHERE ord_no=? AND hold_cd='L'", (a.order_no,))
    return {"released": a.order_no}


def _note(_: DevdarDesk, a: Args, __: str) -> dict:
    return a.model_dump()


RETURNS, HOLDS = frozenset({"short_delivery", "expiry_return"}), frozenset({"licence_hold"})
TOOLKIT = (
    Tool("invoice.get", "An invoice with its customer, lines, batches and rates.", InvoiceNo, False, _invoice),
    Tool("gate_log.get", "What the gate clerk counted when an invoice was delivered.", InvoiceNo, False,
         _reader("SELECT * FROM GATELOG WHERE inv_no=? ORDER BY gl_id", "invoice_no")),
    Tool("customer.get", "Customer records under a registered name, sometimes several.", CustomerName, False, _customer),
    Tool("returns.list", "Returns registered against an invoice, cancelled ones included.", InvoiceNo, False,
         _reader("SELECT * FROM RTNREG WHERE inv_no=? ORDER BY rtn_no", "invoice_no")),
    Tool("credit_notes.list", "Credit notes already issued against an invoice.", InvoiceNo, False,
         _reader("SELECT * FROM CRNOTE WHERE inv_no=? ORDER BY cn_no", "invoice_no")),
    Tool("batch.get", "The expiry date of a batch.", Batch, False,
         _reader("SELECT * FROM BTCHMST WHERE itm_cd=? AND btch=?", "item_code", "batch")),
    Tool("order.get", "An order and the hold on it, if any.", OrderNo, False,
         _reader("SELECT * FROM ORDHDR WHERE ord_no=?", "order_no")),
    Tool("licence_register.get", "Every licence entry for a customer code.", CustomerCode, False,
         _reader("SELECT * FROM LICREG WHERE cust_cd=? ORDER BY lr_id", "customer_code")),
    Tool("policy.search", "Clauses from the written policies, with the date each document took effect.", Words, False, _search),
    Tool("credit_note.create", "Issue a credit note for one invoice item.", Credit, True, _credit, _check_credit, RETURNS),
    Tool("order.release", "Lift the licence hold on an order.", OrderNo, True, _release, _check_release, HOLDS),
    Tool("case.escalate", "Hand the case to a team, with the reason.", Escalate, True, _note),
    Tool("case.reject", "Turn the request down, with the reason.", Reject, True, _note),
    Tool("case.ask", "Ask the customer for one missing thing.", Ask, True, _note),
)  # fmt: skip
