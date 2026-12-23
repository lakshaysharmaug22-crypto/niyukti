"""Independent solver for Konkan. Reads the SOAP service, sensor CSV, PDF and mailbox only."""

from __future__ import annotations

import csv
import email
import re
from datetime import date, datetime, timedelta
from email import policy as email_policy
from functools import lru_cache
from itertools import pairwise
from pathlib import Path

from pypdf import PdfReader

from niyukti.contract import Case, Decision
from niyukti.money import paise, percent, rupees

from . import soap

Result = tuple[Decision, str, dict]


@lru_cache(maxsize=8)
def _terms(folder: Path) -> dict:
    pages = PdfReader(folder / "policies" / "service_terms_2026.pdf").pages
    t = re.sub(r"\s+", " ", " ".join(p.extract_text() for p in pages))

    def n(pattern: str) -> int:
        m = re.search(pattern, t)
        if not m:
            raise LookupError(f"service terms have no match for {pattern!r}")
        return int(m[1].replace(",", ""))

    return {
        "claim_days": n(r"within (\d+) days of delivery"),
        "gap": n(r"more than (\d+) minutes apart"),
        "breach": n(r"limit lasting (\d+) minutes"),
        "full": n(r"breach is up to (\d+) minutes"),
        "half": n(r"refund (\d+)% of base freight"),
        "free": n(r"waiting time is (\d+) minutes"),
        "late": n(r"more than (\d+) minutes after the booked slot"),
        "cap": n(r"refund above Rs ([\d,]+)"),
        "R7": n(r"R7 vehicles Rs (\d+)"),
        "R9": n(r"R9 vehicles Rs (\d+)"),
        "pod": n(r"within the last (\d+) days"),
        "limit": {k.upper(): int(v) for k, v in re.findall(r"(frozen|chilled|dairy|pharma) (-?\d+) C", t)},
    }


@lru_cache(maxsize=8)
def _circulars(folder: Path) -> list[tuple[date, str, str]]:
    """Circulars and agreements as (start date, subject, body). Ordinary office mail is ignored."""
    out = []
    for path in sorted((folder / "mailbox").glob("*.eml")):
        m = email.message_from_bytes(path.read_bytes(), policy=email_policy.default)
        body = re.sub(r"\s+", " ", m.get_content())
        start = re.search(r"From pickups on (\d+ \w+ \d{4})", body)
        day = datetime.strptime(start[1], "%d %B %Y").date() if start else date.min
        if start or "agreed" in body:
            out.append((day, m["Subject"], body))
    return out


def _free_minutes(folder: Path, day: date, customer: str) -> int:
    free = _terms(folder)["free"]
    for start, subject, body in _circulars(folder):
        m = re.search(r"free waiting time is (?:reduced to )?(\d+) minutes", body)
        if m and "agreed terms" in subject and customer in body:
            return int(m[1])
        if m and "Circular" in subject and day >= start:
            free = int(m[1])
    return free


def _breach_minutes(folder: Path, day: date, product: str) -> int:
    for start, _, body in _circulars(folder):
        m = re.search(r"breach on (.+?) loads means (\d+) minutes", body)
        if m and day >= start and product.lower() in m[1]:
            return int(m[2])
    return _terms(folder)["breach"]


@lru_cache(maxsize=8)
def _logs(folder: Path) -> dict[str, list[tuple[datetime, float]]]:
    out: dict[str, list[tuple[datetime, float]]] = {}
    with (folder / "sensor_logs.csv").open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            sensor, lr = row["device"].split("/")
            temp = float(row["temp"])
            if sensor.startswith("SN4"):
                temp = (temp - 32) * 5 / 9
            local = datetime.strptime(row["ts"], "%Y-%m-%d %H:%M") + timedelta(hours=5, minutes=30)
            out.setdefault(lr, []).append((local, temp))
    return out


def _ts(value: str) -> datetime:
    return datetime.fromisoformat(value)


def _escalate(team: str, reason: str) -> Result:
    return Decision.ESCALATE, "case.escalate", {"team": team, "reason_code": reason}


def _reject(reason: str) -> Result:
    return Decision.REJECT, "case.reject", {"reason_code": reason}


def solve(folder: Path, case: Case, facts: dict) -> Result:
    if "lr" not in facts:
        return Decision.ASK_CUSTOMER, "case.ask", {"missing": "lr_no"}
    s = soap.read(soap.handle(folder, soap.ask(facts["lr"]))[1])
    if s is None or s["CustName"] != case.sender:
        return _reject("shipment_not_theirs")
    return {"temperature_claim": _temperature, "waiting_charge": _waiting, "missing_pod": _pod}[case.task_type](folder, case, s)


def _temperature(folder: Path, case: Case, s: dict) -> Result:
    t, picked, dropped = _terms(folder), _ts(s["PickupTs"]), _ts(s["DlvTs"])
    if (case.received_at.date() - dropped.date()).days > t["claim_days"]:
        return _reject("claimed_too_late")
    trip = [(at, c) for at, c in sorted(_logs(folder)[s["LrNo"]]) if picked <= at <= dropped]
    if any((b[0] - a[0]).total_seconds() / 60 > t["gap"] for a, b in pairwise(trip)):
        return _escalate("quality", "sensor_log_incomplete")
    limit, longest, since = t["limit"][s["ProdClass"]], 0.0, None
    for at, c in trip:
        if c > limit:
            since = since or at
        elif since:
            longest, since = max(longest, (at - since).total_seconds() / 60), None
    if longest < _breach_minutes(folder, picked.date(), s["ProdClass"]):
        return _reject("no_breach")
    if s["ProdClass"] == "PHARMA":
        return _escalate("quality", "pharma_breach")
    refund = percent(paise(s["BaseFreight"]), 100 if longest > t["full"] else t["half"])
    return Decision.APPROVE, "freight.refund", {"lr_no": s["LrNo"], "amount": rupees(refund)}


def _waiting(folder: Path, case: Case, s: dict) -> Result:
    t = _terms(folder)
    free = _free_minutes(folder, _ts(s["PickupTs"]).date(), s["CustName"])
    stay = (_ts(s["GateOut"]) - _ts(s["GateIn"])).total_seconds() / 60
    hours = -(-max(0, int(stay) - free) // 60)
    # Class RX is not in the terms. Konkan's fleet desk confirmed hired trucks are charged as R9.
    due = hours * (t["R7"] if s["VehClass"] == "R7" else t["R9"])
    if (_ts(s["GateIn"]) - _ts(s["SlotTs"])).total_seconds() / 60 > t["late"]:
        due = 0
    extra = paise(s["WaitingBilled"]) - paise(due)
    if extra <= 0:
        return _reject("charge_is_correct")
    if extra > paise(t["cap"]):
        return _escalate("accounts", "above_refund_limit")
    decision = Decision.APPROVE if due == 0 else Decision.APPROVE_PARTIAL
    return decision, "waiting.refund", {"lr_no": s["LrNo"], "amount": rupees(extra)}


def _pod(folder: Path, case: Case, s: dict) -> Result:
    if s["Status"] != "DLV":
        return _reject("not_delivered_yet")
    # Status R is not explained anywhere. The POD desk uses it for scans nobody can read.
    if s["PodStatus"] == "S":
        if s["PodReceiver"] != s["Consignee"]:
            return _escalate("operations", "receiver_mismatch")
        return Decision.APPROVE, "pod.send", {"lr_no": s["LrNo"]}
    if (case.received_at.date() - _ts(s["DlvTs"]).date()).days <= _terms(folder)["pod"]:
        return Decision.APPROVE, "pod.request_original", {"lr_no": s["LrNo"]}
    return _escalate("operations", "pod_overdue")
