"""Thar's warranty terms, service manual and the supplier notices sitting in its mailbox."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from email.message import EmailMessage
from email.utils import format_datetime
from pathlib import Path

from niyukti.pdfs import write_pdf


@dataclass(frozen=True)
class Warranty:
    document: str
    effective: date
    years: tuple[tuple[str, int], ...]


W24 = Warranty("warranty_terms_2024", date(2018, 1, 1), (("panel", 10), ("inverter", 5), ("battery", 3)))
W26 = Warranty("warranty_terms_2026", date(2026, 1, 1), (("panel", 12), ("inverter", 7), ("battery", 5)))
MANUAL = "service_manual"
REGISTER_DAYS = 60
FREE_VISIT_DAYS, FREE_VISIT_DAYS_GOLD, VISIT_FEE = 30, 45, 750
SENIOR_AFTER, SENIOR_WINDOW_DAYS = 3, 180
BULK_ABOVE = 5
RECALL_MODEL, RECALL_BATCH, RECALL_UNTIL = "TS-5K", "B24-07", date(2027, 3, 31)
OLD_PART, NEW_PART = "FAN-120", "FAN-120B"
DEPOTS = {
    "Jodhpur": ["Jodhpur", "Pali", "Nagaur"],
    "Jaisalmer": ["Jaisalmer", "Pokaran"],
    "Bikaner": ["Bikaner", "Churu", "Ganganagar"],
    "Barmer": ["Barmer", "Balotra"],
}


def terms_for(installed: date) -> Warranty:
    """Warranty follows the installation date, not the date of the claim."""
    return W26 if installed >= W26.effective else W24


def _day(d: date) -> str:
    return f"{d.day} {d:%B %Y}"


def _warranty_pdf(w: Warranty, folder: Path) -> None:
    y = dict(w.years)
    scope = (
        f"This document covers systems installed on or after {_day(W26.effective)}."
        if w is W26
        else f"This document covers systems installed before {_day(W26.effective)}."
    )
    write_pdf(
        folder / f"{w.document}.pdf",
        f"Warranty Terms {w.document[-4:]}",
        "Thar Sunworks solar service.",
        [
            (
                "1. Scope",
                [
                    ("1.1", scope),
                    ("1.2", "Checks are done in the order written. Stop at the first one that decides the case."),
                    (
                        "1.3",
                        "If the serial number is missing, ask the customer for it. If the unit is registered to someone else, escalate to the service manager.",
                    ),
                ],
            ),
            (
                "2. Cover",
                [
                    ("2.1", "A unit under an active supplier recall is replaced free, whatever its age or fault."),
                    ("2.2", "Damage from lightning, impact or flooding is not covered. Reject the claim."),
                    (
                        "2.3",
                        f"Cover runs from the installation date: panels {y['panel']} years, inverters {y['inverter']} years, batteries {y['battery']} years. The last day of cover is the same date in the final year.",
                    ),
                    (
                        "2.4",
                        f"If the system was not registered within {REGISTER_DAYS} days of installation, the cover period is halved. A missing registration date means it was not registered.",
                    ),
                    ("2.5", "Inside the cover period, approve a replacement. After it, reject the claim."),
                ],
            ),
        ],
    )


def _mail(folder: Path, name: str, when: datetime, sender: str, subject: str, body: str) -> None:
    m = EmailMessage()
    m["From"], m["To"], m["Subject"], m["Date"] = (
        sender,
        "Service Desk <service@tharsunworks.example>",
        subject,
        format_datetime(when),
    )
    m.set_content(body)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_bytes(m.as_bytes())


def write_policies(folder: Path) -> None:
    pdfs, box = folder / "policies", folder / "mailbox"
    _warranty_pdf(W24, pdfs)
    _warranty_pdf(W26, pdfs)
    areas = " ".join(f"{d} depot serves {', '.join(c)}." for d, c in DEPOTS.items())
    write_pdf(
        pdfs / f"{MANUAL}.pdf",
        "Service Desk Manual",
        "Thar Sunworks solar service. Effective 1 January 2026.",
        [
            (
                "3. Spare parts",
                [
                    ("3.1", "If the part code is missing, ask the customer for it."),
                    ("3.2", f"Requests for more than {BULK_ABOVE} pieces are escalated to sales."),
                    ("3.3", "Customers without a service plan get a quote first. Do not send the part."),
                    ("3.4", "Reserved pieces are not available. Free stock is the count less the reserved pieces."),
                    (
                        "3.5",
                        "Send from the customer's own depot if it has enough free stock. Otherwise send from the depot with the most free stock, provided that depot can supply the full quantity. If two are equal, take the first by name.",
                    ),
                    ("3.6", "If no depot can supply the full quantity, place a back order."),
                    ("3.7", areas),
                ],
            ),
            (
                "4. Repeat visits",
                [
                    ("4.1", "If the serial number is missing, ask the customer for it."),
                    ("4.2", "If a ticket for the same fault is still open, reject the request and quote the open ticket."),
                    (
                        "4.3",
                        f"If there have been {SENIOR_AFTER} or more visits for the same fault in the last {SENIOR_WINDOW_DAYS} days, escalate to the senior engineer.",
                    ),
                    (
                        "4.4",
                        f"A return visit for the same fault is free within {FREE_VISIT_DAYS} days of the last closed visit, or {FREE_VISIT_DAYS_GOLD} days for Gold plan customers.",
                    ),
                    ("4.5", f"Any other visit is charged at Rs {VISIT_FEE}."),
                ],
            ),
        ],
    )
    supplier = "Suncrest Inverters <notices@suncrest.example>"
    _mail(
        box,
        "2026-02-10_holi.eml",
        datetime(2026, 2, 10, 11, 0),
        "HR <hr@tharsunworks.example>",
        "Holi leave list",
        "Please add your names by Friday.\n",
    )
    _mail(
        box,
        "2026-06-18_recall.eml",
        datetime(2026, 6, 18, 15, 25),
        supplier,
        f"Recall notice: {RECALL_MODEL} batch {RECALL_BATCH}",
        f"Inverters of model {RECALL_MODEL}, batch {RECALL_BATCH}, can overheat. Replace them free of charge until {_day(RECALL_UNTIL)}.\n"
        "Other batches are not affected.\n",
    )
    _mail(
        box,
        "2026-08-04_part_change.eml",
        datetime(2026, 8, 4, 9, 50),
        supplier,
        "Part code change",
        f"Part {OLD_PART} is discontinued. Please supply {NEW_PART} in its place. The price is the same.\n",
    )
    _mail(
        box,
        "2026-09-21_newsletter.eml",
        datetime(2026, 9, 21, 8, 0),
        supplier,
        "Suncrest newsletter: summer results",
        "Dealers in the north grew 14% this quarter.\n",
    )
