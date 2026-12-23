"""Konkan's service terms, plus the circulars that quietly change them."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime
from email.message import EmailMessage
from email.utils import format_datetime
from pathlib import Path

from niyukti.pdfs import write_pdf

DOCUMENT = "service_terms_2026"


@dataclass(frozen=True)
class Terms:
    limits: tuple[tuple[str, int], ...] = (("FROZEN", -15), ("CHILLED", 8), ("DAIRY", 8), ("PHARMA", 8))
    breach_minutes: int = 30
    full_after_minutes: int = 60
    half_percent: int = 50
    claim_days: int = 5
    max_gap_minutes: int = 40
    free_minutes: int = 120
    late_minutes: int = 30
    refund_limit: int = 5_000
    rate_r7: int = 600
    rate_r9: int = 900
    pod_days: int = 7


BASE = Terms()
FREE_TIME_CHANGE = date(2026, 10, 15)
BREACH_CHANGE = date(2026, 11, 15)
FREE_TIME_NEW, BREACH_NEW = 90, 20
SPECIAL_CUSTOMER, SPECIAL_FREE = "Sahyadri Fresh Foods", 150


def terms_on(day: date, product: str = "", customer: str = "") -> Terms:
    """The terms that really apply to a pickup on this day, circulars included."""
    t = BASE
    if day >= FREE_TIME_CHANGE:
        t = replace(t, free_minutes=FREE_TIME_NEW)
    if day >= BREACH_CHANGE and product in ("DAIRY", "PHARMA"):
        t = replace(t, breach_minutes=BREACH_NEW)
    if customer == SPECIAL_CUSTOMER:
        t = replace(t, free_minutes=SPECIAL_FREE)
    return t


def _mail(folder: Path, name: str, when: datetime, sender: str, to: str, subject: str, body: str) -> None:
    m = EmailMessage()
    m["From"], m["To"], m["Subject"], m["Date"] = sender, to, subject, format_datetime(when)
    m.set_content(body)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_bytes(m.as_bytes())


def write_policies(folder: Path) -> None:
    t = BASE
    write_pdf(
        folder / "policies" / f"{DOCUMENT}.pdf",
        "Service Terms 2026",
        "Konkan Coldline Logistics. Effective 1 January 2026.",
        [
            (
                "1. General",
                [
                    (
                        "1.1",
                        "The terms on the day of pickup apply to the whole trip. Circulars issued by the operations head change these terms from the date given in the circular.",
                    ),
                    ("1.2", "Checks are done in the order written. Stop at the first one that decides the case."),
                    (
                        "1.3",
                        "If the LR number is missing, ask the customer for it. If the LR belongs to someone else, reject the request.",
                    ),
                    ("1.4", "Refunds are calculated on base freight, without GST."),
                ],
            ),
            (
                "3. Temperature",
                [
                    (
                        "3.1",
                        f"A temperature claim must reach us within {t.claim_days} days of delivery. Count calendar days. Later claims are rejected.",
                    ),
                    ("3.2", "Only readings between pickup and delivery count."),
                    (
                        "3.3",
                        f"If two readings in a row are more than {t.max_gap_minutes} minutes apart, the log is incomplete. Escalate to the quality team.",
                    ),
                    ("3.4", f"Highest allowed temperature: frozen {-15} C, chilled 8 C, dairy 8 C, pharma 8 C."),
                    (
                        "3.5",
                        f"A breach is a stretch above the limit lasting {t.breach_minutes} minutes or more, measured from the first reading above the limit to the first reading back within it. If there is no breach, reject the claim.",
                    ),
                    ("3.6", "Any breach on a pharma load is escalated to the quality team."),
                    (
                        "3.7",
                        f"For other loads, refund {t.half_percent}% of base freight if the longest breach is up to {t.full_after_minutes} minutes, and 100% if it is longer.",
                    ),
                ],
            ),
            (
                "4. Waiting charges",
                [
                    ("4.1", f"Free waiting time is {t.free_minutes} minutes from gate in."),
                    ("4.2", "After that, waiting is charged for every started hour."),
                    ("4.3", f"Rate per hour: R7 vehicles Rs {t.rate_r7}, R9 vehicles Rs {t.rate_r9}."),
                    (
                        "4.4",
                        f"If the vehicle reached more than {t.late_minutes} minutes after the booked slot, no waiting charge is payable.",
                    ),
                    (
                        "4.5",
                        "If the customer was billed more than the correct charge, refund the difference. If not, reject the request.",
                    ),
                    ("4.6", f"A refund above Rs {t.refund_limit:,} is escalated to accounts."),
                ],
            ),
            (
                "5. Proof of delivery",
                [
                    ("5.1", "If the load has not been delivered yet, reject the request."),
                    ("5.2", "If a clear scan is on file and the receiver is the consignee on the LR, send the copy."),
                    ("5.3", "If the receiver on the scan is someone else, escalate to operations."),
                    (
                        "5.4",
                        f"If there is no clear scan and delivery was within the last {t.pod_days} days, ask the driver for the original. After that, escalate to operations.",
                    ),
                ],
            ),
        ],
    )
    box, ops, everyone = (
        folder / "mailbox",
        "Operations Head <ops@konkancoldline.example>",
        "All Desks <desks@konkancoldline.example>",
    )
    _mail(
        box,
        "2026-01-19_parking.eml",
        datetime(2026, 1, 19, 10, 5),
        "Admin <admin@konkancoldline.example>",
        everyone,
        "Parking at Bhiwandi yard",
        "Please park two-wheelers near gate 2 only.\n",
    )
    _mail(
        box,
        "2026-03-02_sahyadri.eml",
        datetime(2026, 3, 2, 17, 40),
        "Sales <sales@konkancoldline.example>",
        everyone,
        f"{SPECIAL_CUSTOMER} - agreed terms",
        f"As agreed with {SPECIAL_CUSTOMER}, their free waiting time is {SPECIAL_FREE} minutes on all trips this year.\n"
        "This stays the same even if the general free time changes.\n",
    )
    _mail(
        box,
        "2026-10-12_circular_7.eml",
        datetime(2026, 10, 12, 9, 15),
        ops,
        everyone,
        "Circular 7: free waiting time",
        f"From pickups on {FREE_TIME_CHANGE.day} October 2026, free waiting time is reduced to {FREE_TIME_NEW} minutes for all customers\n"
        "without a separate agreement. Rates per hour do not change.\n",
    )
    _mail(
        box,
        "2026-10-29_diwali.eml",
        datetime(2026, 10, 29, 12, 0),
        "HR <hr@konkancoldline.example>",
        everyone,
        "Diwali holidays",
        "The office will be closed from 7 to 10 November. Control room works as usual.\n",
    )
    _mail(
        box,
        "2026-11-11_circular_9.eml",
        datetime(2026, 11, 11, 11, 30),
        ops,
        everyone,
        "Circular 9: temperature breach",
        f"From pickups on {BREACH_CHANGE.day} November 2026, a breach on dairy and pharma loads means {BREACH_NEW} minutes or more\n"
        "above the limit. Frozen and chilled loads stay at the old duration.\n",
    )
