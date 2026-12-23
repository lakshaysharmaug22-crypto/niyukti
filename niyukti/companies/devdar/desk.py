"""Devdar's systems as tools. Reads go to the ERP as it is; writes go to a working copy of it.

The checks on writes hold for everyone, including an agent that is trusted to act alone. They cover what
can never be right: crediting more than was billed, or releasing an order that is not on licence hold.
Whether an action is the right one for the case is the agent's job, and it is marked on that.
"""

from __future__ import annotations

import shutil
import sqlite3
from datetime import date
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, Field

from niyukti.discovery.systems import read_document
from niyukti.gate.tool import Args, NotAllowed, Tool
from niyukti.money import paise, rupees
from niyukti.search import Index, read_clauses

HARD_LIMIT = 25_000  # rupees; the highest a desk may credit under any version of the policy


class DevdarDesk:
    def __init__(self, systems: Path, work: Path, index: Index) -> None:
        """Keeps the customer's files untouched. An existing working copy is reused, so a restart carries on."""
        work.mkdir(parents=True, exist_ok=True)
        if not (work / "erp.db").exists():
            shutil.copyfile(systems / "erp.db", work / "erp.db")
        self.con = sqlite3.connect(work / "erp.db", check_same_thread=False)
        self.con.row_factory = sqlite3.Row
        self.index = index
        index.add("devdar", read_clauses(read_document(p) for p in sorted((systems / "policies").glob("*.pdf"))))

    def rows(self, sql: str, *values: Any) -> list[dict[str, Any]]:
        return [dict(r) for r in self.con.execute(sql, values)]

    def close(self) -> None:
        self.con.close()


def means(concept: str) -> dict[str, Any]:
    """Says what an argument is, in the same words discovery uses for columns. The agent can then follow a value
    from one tool's answer into the next tool's question without knowing this company."""
    return {"x-means": concept}


REJECT_REASONS = {
    "already_credited": "a credit note was issued earlier for the same thing",
    "already_returned": "nothing is left to return",
    "batch_not_supplied": "the batch did not come from us on that invoice",
    "invoice_not_theirs": "the invoice belongs to another customer",
    "no_shortage_recorded": "our records show the full quantity was received",
    "order_not_theirs": "the order belongs to another customer",
    "outside_return_period": "too early or too late for an expiry return",
    "provisional_lapsed": "the provisional licence period has run out",
}
ESCALATE_REASONS = {
    "above_approval_limit": "the credit is more than this desk may approve",
    "above_provisional_limit": "the order is too large for a provisional licence",
    "account_disputed": "the customer's account is under dispute",
    "claim_after_window": "the shortage was reported too late",
    "credit_hold": "the order is on a credit hold",
    "licence_unverified": "the licence on file has not been verified",
    "management_block": "the order is on another kind of hold",
    "schedule_h1_item": "the item is a Schedule H1 medicine",
}
MISSING = {
    "invoice_no": "the invoice number",
    "licence_copy": "a copy of the current drug licence",
    "order_no": "the order number",
}


def _menu(options: dict[str, str]) -> Any:
    """The desk's own dropdown: a fixed list of codes, each with its label."""
    return Field(json_schema_extra={"enum": [*options], "x-labels": {**options}})


def _listed(options: dict[str, str]) -> AfterValidator:
    def check(value: str) -> str:
        if value not in options:
            raise ValueError(f"must be one of {', '.join(options)}")
        return value

    return AfterValidator(check)


class InvoiceNo(Args):
    invoice_no: str = Field(pattern=r"^DP-\d{5}$", description="Such as DP-80013", json_schema_extra=means("invoice_number"))


class InvoiceItem(InvoiceNo):
    item_code: str = Field(pattern=r"^IT\d+$", description="Such as IT00500", json_schema_extra=means("item_code"))


class CustomerName(Args):
    name: str = Field(
        min_length=3,
        max_length=120,
        description="Registered name, as the case gives it",
        json_schema_extra=means("customer_name"),
    )


class Batch(Args):
    item_code: str = Field(pattern=r"^IT\d+$", json_schema_extra=means("item_code"))
    batch: str = Field(min_length=3, max_length=12, json_schema_extra=means("batch"))


class OrderNo(Args):
    order_no: str = Field(pattern=r"^SO-\d{5}$", description="Such as SO-95430", json_schema_extra=means("order_number"))


class CustomerCode(Args):
    customer_code: str = Field(pattern=r"^C\d{5}$", json_schema_extra=means("customer_code"))


class Words(Args):
    query: str = Field(min_length=3, max_length=200)
    on: str | None = Field(None, pattern=r"^\d{4}-\d\d-\d\d$", description="Only rules in force on this day")


class Credit(InvoiceItem):
    quantity: int = Field(gt=0, le=100_000, description="Units credited", json_schema_extra=means("quantity"))
    amount: float = Field(gt=0, le=10_000_000, description="Rupees, to the paisa", json_schema_extra=means("amount"))


class Escalate(Args):
    team: Literal["accounts", "compliance", "management", "manager", "pharmacist"]
    reason_code: Annotated[str, _listed(ESCALATE_REASONS)] = _menu(ESCALATE_REASONS)


class Reject(Args):
    reason_code: Annotated[str, _listed(REJECT_REASONS)] = _menu(REJECT_REASONS)


class Ask(Args):
    missing: Annotated[str, _listed(MISSING)] = _menu(MISSING)


# Reads answer as {table: rows}, with the customer's own column names. Making sense of them is the agent's job.


def _invoice(d: DevdarDesk, a: InvoiceNo, _: str) -> dict:
    lines = d.rows("SELECT * FROM INVDTL WHERE inv_no=? ORDER BY ln_no", a.invoice_no)
    items = [d.rows("SELECT * FROM ITMMST WHERE itm_cd=?", code) for code in dict.fromkeys(r["itm_cd"] for r in lines)]
    return {
        "INVHDR": d.rows("SELECT * FROM INVHDR WHERE inv_no=?", a.invoice_no),
        "INVDTL": lines,
        "ITMMST": [r for rows in items for r in rows],
    }


def _search(d: DevdarDesk, a: Words, _: str) -> dict:
    """Finds the documents that matter and gives each one whole: the rules say to stop at the first check that
    decides, and nobody can follow that from loose passages."""
    day = date.fromisoformat(a.on) if a.on else None
    found = d.index.search(a.query, "devdar", day, k=5)
    whole = d.index.whole("devdar", dict.fromkeys(c.document for c in found))
    return {"clauses": [c.shown() for c in whole if day is None or c.applies_on(day)]}


def _reader(table: str, where: str, order: str, *fields: str):
    sql = f"SELECT * FROM {table} WHERE {where} ORDER BY {order}"
    return lambda d, a, _: {table: d.rows(sql, *(getattr(a, f) for f in fields))}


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


SHORT, EXPIRY, HOLD = "short_delivery", "expiry_return", "licence_hold"
RETURNS, HOLDS = frozenset({SHORT, EXPIRY}), frozenset({HOLD})
GRANT, PASS_ON, REFUSE, QUERY = "approve", "escalate", "reject", "ask_customer"
# Each tool names the kinds of case it is for. An agent on a shortage has no business in the licence register.
TOOLKIT = (
    Tool("customer.get", "Customer records under a registered name, sometimes several.", CustomerName, False,
         _reader("CUSTMST", "cust_nm=? COLLATE NOCASE", "cust_cd", "name")),
    Tool("invoice.get", "An invoice: its header, lines, batches, rates and items.", InvoiceNo, False, _invoice, tasks=RETURNS),
    Tool("gate_log.get", "What the gate clerk counted when an invoice was delivered.", InvoiceNo, False,
         _reader("GATELOG", "inv_no=?", "gl_id", "invoice_no"), tasks=frozenset({SHORT})),
    Tool("credit_notes.list", "Credit notes already issued against an invoice.", InvoiceNo, False,
         _reader("CRNOTE", "inv_no=?", "cn_no", "invoice_no"), tasks=frozenset({SHORT})),
    Tool("returns.list", "Returns registered against an invoice, cancelled ones included.", InvoiceNo, False,
         _reader("RTNREG", "inv_no=?", "rtn_no", "invoice_no"), tasks=frozenset({EXPIRY})),
    Tool("batch.get", "The expiry date of a batch.", Batch, False,
         _reader("BTCHMST", "itm_cd=? AND btch=?", "btch", "item_code", "batch"), tasks=frozenset({EXPIRY})),
    Tool("order.get", "An order and the hold on it, if any.", OrderNo, False,
         _reader("ORDHDR", "ord_no=?", "ord_no", "order_no"), tasks=HOLDS),
    Tool("licence_register.get", "Every licence entry for a customer code.", CustomerCode, False,
         _reader("LICREG", "cust_cd=?", "lr_id", "customer_code"), tasks=HOLDS),
    Tool("policy.search", "The written rules that fit a question: whole documents, with the dates they apply.", Words, False,
         _search),
    Tool("credit_note.create", "Issue a credit note for one invoice item.", Credit, True, _credit, _check_credit, RETURNS,
         GRANT),
    Tool("order.release", "Lift the licence hold on an order.", OrderNo, True, _release, _check_release, HOLDS, GRANT),
    Tool("case.escalate", "Hand the case to a team, with the reason.", Escalate, True, _note, decision=PASS_ON),
    Tool("case.reject", "Turn the request down, with the reason.", Reject, True, _note, decision=REFUSE),
    Tool("case.ask", "Ask the customer for one missing thing.", Ask, True, _note, decision=QUERY),
)  # fmt: skip
