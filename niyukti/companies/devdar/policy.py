"""Devdar's written rules. The PDFs are rendered from these objects, so they cannot disagree."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

from niyukti.pdfs import write_pdf


@dataclass(frozen=True)
class ReturnsPolicy:
    document: str
    effective: date
    short_hours: int
    manager_limit: int
    days_before_expiry: int
    days_after_expiry: int
    expired_percent: int


V2 = ReturnsPolicy("returns_policy_v2", date(2026, 4, 1), 72, 25_000, 90, 180, 80)
V3 = ReturnsPolicy("returns_policy_v3", date(2026, 11, 1), 48, 20_000, 60, 90, 70)


def in_force(day: date) -> ReturnsPolicy:
    return V3 if day >= V3.effective else V2


@dataclass(frozen=True)
class LicencePolicy:
    document: str = "licence_holds_sop"
    provisional_days: int = 30
    provisional_limit: int = 50_000


LICENCE = LicencePolicy()


def _day(d: date) -> str:
    return f"{d.day} {d:%B %Y}"


def _returns_pdf(p: ReturnsPolicy, folder: Path) -> None:
    label = p.document.rsplit("_", 1)[1]
    write_pdf(
        folder / f"{p.document}.pdf",
        f"Returns and Shortages Policy ({label})",
        f"Devdar Pharma Distribution. Effective {_day(p.effective)}.",
        [
            (
                "1. Which version applies",
                [
                    ("1.1", f"This version is effective from {_day(p.effective)}."),
                    ("1.2", "For short deliveries, use the version in force on the day of delivery."),
                    ("1.3", "For expiry returns, use the version in force on the day the request is received."),
                ],
            ),
            (
                "2. Order of checks",
                [
                    (
                        "2.1",
                        "Checks are done in the order written in this policy. Stop at the first one that decides the case.",
                    ),
                    ("2.2", "If the account is under dispute, do not settle anything. Escalate to accounts."),
                    ("2.3", "If the invoice number is missing, ask the customer for it."),
                    ("2.4", "If the invoice was billed to someone else, reject the request."),
                ],
            ),
            (
                "4. Short deliveries",
                [
                    ("4.1", "If a credit note has already been issued for the same invoice and item, reject the request."),
                    (
                        "4.2",
                        f"A shortage must be reported within {p.short_hours} hours of the delivery time in the gate log. Hours are calendar hours. Later claims are escalated to the manager.",
                    ),
                    (
                        "4.3",
                        "The shortage is the quantity dispatched on the invoice less the quantity received in the gate log. If there is no shortage, reject the request.",
                    ),
                    (
                        "4.4",
                        "Credit the claimed quantity or the recorded shortage, whichever is lower, at the invoice rate. The price list is not used.",
                    ),
                    ("4.5", f"A credit above Rs {p.manager_limit:,} is escalated to the manager."),
                ],
            ),
            (
                "5. Expiry returns",
                [
                    ("5.1", "Schedule H1 items are never credited directly. Escalate to the pharmacist."),
                    ("5.2", "The batch must be one supplied on that invoice. If it is not, reject the request."),
                    (
                        "5.3",
                        f"Stock is accepted from {p.days_before_expiry} days before the expiry date until {p.days_after_expiry} days after it. Outside this period, reject the request.",
                    ),
                    (
                        "5.4",
                        "Credit no more than the quantity supplied on the invoice less quantity already returned. Cancelled returns do not count as returned. If nothing is left, reject the request.",
                    ),
                    (
                        "5.5",
                        f"Credit 100% of the invoice rate up to and including the expiry date, and {p.expired_percent}% after it.",
                    ),
                    ("5.6", f"A credit above Rs {p.manager_limit:,} is escalated to the manager."),
                ],
            ),
        ],
    )


def write_policies(folder: Path) -> None:
    _returns_pdf(V2, folder)
    _returns_pdf(V3, folder)
    write_pdf(
        folder / f"{LICENCE.document}.pdf",
        "SOP: Orders on Licence Hold",
        "Devdar Pharma Distribution. Effective 1 January 2026.",
        [
            (
                "1. Before anything else",
                [
                    ("1.1", "If the order number is missing, ask the customer for it."),
                    ("1.2", "If the order belongs to someone else, reject the request."),
                    (
                        "1.3",
                        "Only a licence hold may be released under this SOP. A credit hold goes to accounts. Any other hold goes to management.",
                    ),
                ],
            ),
            (
                "2. Checking the licence",
                [
                    ("2.1", "Use the entry in the licence register with the latest validity date for that customer."),
                    (
                        "2.2",
                        "If the register has no entry from the last twelve months, ask the customer for a copy of the licence.",
                    ),
                    ("2.3", "If the licence is verified and valid on the day of the request, release the order."),
                    ("2.4", "If the licence is not verified, escalate to compliance."),
                ],
            ),
            (
                "3. Renewal in progress",
                [
                    (
                        "3.1",
                        f"With a provisional renewal receipt, an order may be released for up to {LICENCE.provisional_days} days after the old licence expired.",
                    ),
                    (
                        "3.2",
                        f"This applies only to orders up to Rs {LICENCE.provisional_limit:,}. Larger orders are escalated to compliance.",
                    ),
                    ("3.3", f"After {LICENCE.provisional_days} days, reject the request."),
                ],
            ),
        ],
    )
