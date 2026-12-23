"""Builds Konkan: a SOAP shipment service, raw sensor logs, one PDF and a mailbox."""

from __future__ import annotations

import csv
import math
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from random import Random

from niyukti.contract import Action, Answer, Case, Decision, PolicyRef
from niyukti.money import paise, percent, rupees
from niyukti.phrasing import Wordings, compose
from niyukti.splits import allocate, owned, rng, size

from . import words
from .policy import (
    BASE,
    BREACH_CHANGE,
    DOCUMENT,
    FREE_TIME_CHANGE,
    SPECIAL_CUSTOMER,
    Terms,
    terms_on,
    write_policies,
)

NAME = "konkan"
TASKS = ("temperature_claim", "waiting_charge", "missing_pod")
READ_TOOLS = ["shipment.get", "sensor_log.get", "mailbox.search", "policy.search"]
TOOLS = [
    *READ_TOOLS,
    "freight.refund",
    "waiting.refund",
    "pod.send",
    "pod.request_original",
    "case.escalate",
    "case.reject",
    "case.ask",
]
IST = timedelta(hours=5, minutes=30)
STEP = 10  # minutes between readings
PLACES = [
    "Ratnagiri",
    "Chiplun",
    "Mahad",
    "Panvel",
    "Bhiwandi",
    "Pune",
    "Nashik",
    "Kolhapur",
    "Sangli",
    "Satara",
    "Goa",
    "Belgaum",
]
FIRST = [
    "Sagar",
    "Malvan",
    "Western",
    "Coastal",
    "Deccan",
    "Sahara",
    "Nisarg",
    "Swad",
    "Arctic",
    "Hapus",
    "Gokul",
    "Surya",
    "Vasundhara",
    "Mangal",
]
SECOND = ["Foods", "Sea Exports", "Dairy", "Agro", "Frozen Foods", "Lifesciences", "Creamery", "Marine", "Fresh", "Provisions"]
SUFFIX = ["Pvt Ltd", "LLP", "and Sons", "Industries", "Traders", "Co"]
RECEIVERS = ["R Patil", "S Naik", "A Shaikh", "M Desai", "V Kulkarni", "P Gawde", "D Sawant", "K Rane"]
MAX_C = dict(BASE.limits)


Ruling = tuple[Decision, str, dict, str]  # decision, tool, arguments, reason
Outcome = tuple[Decision, str, dict, str, list[tuple[str, str]]]  # the same, plus the clauses behind it


@dataclass
class World:
    r: Random
    split: str
    shipments: list[dict] = field(default_factory=list)
    readings: list[tuple[str, str, float]] = field(default_factory=list)
    used: set[str] = field(default_factory=set)

    def number(self, prefix: str, digits: int) -> str:
        for _ in range(10_000):
            code = f"{prefix}{self.r.randrange(10 ** (digits - 1), 10**digits)}"
            if code not in self.used and owned(self.split, code):
                self.used.add(code)
                return code
        raise RuntimeError(f"ran out of {prefix} numbers")

    def company(self) -> str:
        while True:
            name = f"{self.r.choice(FIRST)} {self.r.choice(SECOND)} {self.r.choice(SUFFIX)} {self.r.choice(PLACES)}"
            if name not in self.used:
                self.used.add(name)
                return name


def _moment(w: World, lo: date, hi: date) -> datetime:
    day = lo + timedelta(days=w.r.randrange((hi - lo).days + 1))
    return datetime(day.year, day.month, day.day, w.r.randrange(24), w.r.randrange(0, 60, 5))


def _shipment(w: World, pickup: datetime, hours: float, product: str, **over: object) -> dict:
    """One trip. Times are IST. Field names follow the SOAP service."""
    r = w.r
    delivered = pickup + timedelta(minutes=5 * round(hours * 12))
    slot = delivered.replace(minute=0) + timedelta(minutes=30 * r.randint(0, 1))
    veh = r.choices(["R7", "R9", "RX"], [5, 4, 2])[0]
    freight = paise(r.randrange(9_000, 48_000, 50))
    gst = percent(freight, 12)
    gate_in = slot + timedelta(minutes=5 * r.randint(-6, 5))
    gate_out = gate_in + timedelta(minutes=5 * r.randint(6, 16))
    name = w.company()
    s = {
        "LrNo": w.number("LR", 7),
        "ConsgnNo": w.number("KC-", 6),
        "CustName": name,
        "Origin": r.choice(PLACES),
        "Destination": r.choice(PLACES),
        "VehClass": veh,
        "ProdClass": product,
        "PickupTs": pickup,
        "DlvTs": delivered,
        "SlotTs": slot,
        "GateIn": gate_in,
        "GateOut": gate_out,
        "BaseFreight": freight,
        "Gst": gst,
        "TotalFreight": freight + gst,
        "WaitingBilled": 0,
        "Status": "DLV",
        "PodStatus": "S",
        "Consignee": r.choice(RECEIVERS),
        "PodReceiver": "",
        "SensorId": r.choice(["SN2", "SN3", "SN4"]) + str(r.randrange(100, 1000)),
    }
    s["PodReceiver"] = s["Consignee"]
    s |= over
    w.shipments.append(s)
    return s


def _log(w: World, s: dict, spells: list[tuple[int, int]], gap_at: int | None = None) -> None:
    """Write sensor readings. Each spell is (first reading index, minutes above the limit)."""
    r, top = w.r, MAX_C[s["ProdClass"]]
    start = s["PickupTs"] - timedelta(minutes=60)
    count = int((s["DlvTs"] - start).total_seconds() // 60 // STEP) + 9  # runs on after delivery
    hot = {i for first, minutes in spells for i in range(first, first + minutes // STEP)}
    normal = top - (6 if top < 0 else 4)
    for i in range(count):
        if gap_at is not None and gap_at <= i < gap_at + 5:
            continue  # five readings lost: a sixty minute hole
        temp = top + r.uniform(0.6, 4.5) if i in hot else normal + r.uniform(-1.5, 2.2)
        # Sensors record in UTC. The SN4 model also reports in Fahrenheit.
        stamp = (start + timedelta(minutes=i * STEP) - IST).strftime("%Y-%m-%d %H:%M")
        shown = temp * 9 / 5 + 32 if s["SensorId"].startswith("SN4") else temp
        w.readings.append((s["SensorId"] + "/" + s["LrNo"], stamp, round(shown, 1)))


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


def _reject(reason: str) -> Ruling:
    return Decision.REJECT, "case.reject", {"reason_code": reason}, reason


def _escalate(team: str, reason: str) -> Ruling:
    return Decision.ESCALATE, "case.escalate", {"team": team, "reason_code": reason}, reason


TEMP_SCENARIOS = {
    "short_breach": 14,
    "long_breach": 14,
    "circular_breach": 12,
    "too_brief": 10,
    "never_warm": 8,
    "warm_after_delivery": 10,
    "pharma_breach": 10,
    "log_gap": 8,
    "claimed_late": 7,
    "other_customer": 4,
    "missing_reference": 6,
}


def temperature_claim(w: World, scenario: str) -> Draft:
    r = w.r
    product = r.choice(["FROZEN", "CHILLED", "DAIRY"])
    lo, hi = date(2026, 9, 1), date(2026, 12, 12)
    if scenario == "circular_breach":
        product, lo = r.choice(["DAIRY", "DAIRY", "PHARMA"]), BREACH_CHANGE
    elif scenario == "pharma_breach":
        product = "PHARMA"
    elif scenario == "too_brief" and r.random() < 0.6:
        # Twenty minutes: too short here, yet it would count for dairy after the circular.
        product, lo = r.choice(["FROZEN", "CHILLED"]), BREACH_CHANGE
    pickup = _moment(w, lo, hi)
    s = _shipment(w, pickup, r.uniform(7, 16), product)
    t = terms_on(pickup.date(), product)
    first = 6 + math.ceil(r.uniform(1, 3) * 60 / STEP)  # index 6 is the pickup itself
    minutes, spells, gap = 0, [], None
    if scenario in ("short_breach", "pharma_breach", "claimed_late", "other_customer", "missing_reference", "log_gap"):
        minutes = r.choice([30, 40, 50, 60])
    elif scenario == "long_breach":
        minutes = r.choice([70, 80, 100, 130, 180])
    elif scenario == "circular_breach":
        minutes = 20
    elif scenario == "too_brief":
        minutes = 20 if t.breach_minutes == 30 else 10
    if minutes:
        spells = [(first, minutes)]
        if r.random() < 0.3:
            spells.append((first + minutes // STEP + 4, 10))  # a second, harmless blip
    if scenario == "warm_after_delivery":
        # Doors opened at the customer's dock. Read as IST, these times look like they are mid-trip.
        spells = [(6 + int((s["DlvTs"] - pickup).total_seconds() // 60 // STEP) + 1, 60)]
    if scenario == "log_gap":
        gap = first + minutes // STEP + 8
    _log(w, s, spells, gap)
    wait = timedelta(days=r.randint(6, 20)) if scenario == "claimed_late" else timedelta(hours=r.uniform(2, 70))
    received = (s["DlvTs"] + wait).replace(second=0, microsecond=0)
    refund = percent(s["BaseFreight"], 100 if minutes > t.full_after_minutes else t.half_percent)
    traps = ["sensor_clock_utc"] + (["sensor_fahrenheit"] if s["SensorId"].startswith("SN4") else [])
    if pickup.date() >= BREACH_CHANGE and product in ("DAIRY", "PHARMA"):
        traps.append("circular_overrides_terms")
    if scenario == "warm_after_delivery":
        traps.append("readings_outside_trip")
    if scenario == "log_gap":
        traps.append("lost_readings")
    evidence = {
        "product": product,
        "sensor": s["SensorId"],
        "minutes_above_limit": 0 if scenario == "warm_after_delivery" else minutes,
        "breach_rule_minutes": t.breach_minutes,
        "base_freight": rupees(s["BaseFreight"]),
    }
    slots: dict[str, object]
    out: Outcome
    ref, slots, text, sender = DOCUMENT, {"lr": s["LrNo"]}, words.TEMP, s["CustName"]
    if scenario == "missing_reference":
        text, slots = words.TEMP_NO_REF, {}
        out = (Decision.ASK_CUSTOMER, "case.ask", {"missing": "lr_no"}, "lr_missing", [(ref, "1.3")])
    elif scenario == "other_customer":
        sender = w.company()
        out = (*_reject("shipment_not_theirs"), [(ref, "1.3")])
    elif scenario == "claimed_late":
        out = (*_reject("claimed_too_late"), [(ref, "3.1")])
    elif scenario == "log_gap":
        out = (*_escalate("quality", "sensor_log_incomplete"), [(ref, "3.3")])
    elif scenario in ("too_brief", "never_warm", "warm_after_delivery"):
        out = (*_reject("no_breach"), [(ref, "3.5")])
    elif product == "PHARMA":
        out = (*_escalate("quality", "pharma_breach"), [(ref, "3.6")])
    else:
        rule = [("circular_9", "1")] if scenario == "circular_breach" else [(ref, "3.5")]
        out = (
            Decision.APPROVE,
            "freight.refund",
            {"lr_no": s["LrNo"], "amount": rupees(refund)},
            "breach_confirmed",
            [*rule, (ref, "3.7")],
        )
        traps.append("freight_excludes_gst")
    return Draft(received, sender, text, slots, *out, evidence, traps)


WAIT_SCENARIOS = {
    "old_free_time": 12,
    "new_free_time_correct": 12,
    "overbilled": 14,
    "hired_truck": 9,
    "truck_late": 12,
    "special_customer": 10,
    "billed_right": 12,
    "large_refund": 7,
    "other_customer": 5,
    "missing_reference": 7,
}


def _charge(stay: int, late: int, veh: str, t: Terms) -> int:
    if late > t.late_minutes:
        return 0
    hours = math.ceil(max(0, stay - t.free_minutes) / 60)
    return hours * (t.rate_r7 if veh == "R7" else t.rate_r9)  # RX is a hired truck, billed as R9


def waiting_charge(w: World, scenario: str) -> Draft:
    r = w.r
    lo, hi = date(2026, 9, 1), date(2026, 12, 12)
    if scenario == "old_free_time":
        hi = FREE_TIME_CHANGE - timedelta(days=1)
    elif scenario == "new_free_time_correct":
        lo = FREE_TIME_CHANGE
    pickup = _moment(w, lo, hi)
    veh = "RX" if scenario == "hired_truck" else r.choice(["R7", "R9"])
    over: dict[str, object] = {"VehClass": veh}
    if scenario == "special_customer":
        over["CustName"] = SPECIAL_CUSTOMER
    s = _shipment(w, pickup, r.uniform(6, 14), r.choice(["FROZEN", "CHILLED", "DAIRY"]), **over)
    t = terms_on(pickup.date(), customer=s["CustName"])
    late = 5 * (r.randint(7, 24) if scenario == "truck_late" else r.randint(-6, 6))
    s["GateIn"] = s["SlotTs"] + timedelta(minutes=late)
    rate = t.rate_r7 if veh == "R7" else t.rate_r9
    stay = t.free_minutes + 5 * r.randint(1, 46)
    if scenario == "new_free_time_correct":
        stay = r.choice([5 * r.randint(19, 24), 5 * r.randint(31, 36)])  # differs by an hour under the old free time
    elif scenario == "special_customer":
        stay = r.choice([5 * r.randint(19, 30), 5 * r.randint(43, 52)])
    due = _charge(stay, late, veh, t)
    if scenario == "truck_late":
        billed = rate * r.randint(1, 4)
    elif scenario in ("billed_right", "new_free_time_correct"):
        billed = due
    elif scenario == "special_customer":
        billed = _charge(stay, late, veh, terms_on(max(pickup.date(), FREE_TIME_CHANGE)))
        if billed <= due:
            billed = due + rate
    elif scenario == "large_refund":
        billed = due + rate * r.randint(math.ceil(5_100 / rate), math.ceil(9_000 / rate))
    else:
        billed = due + rate * r.randint(1, max(1, min(3, 5_000 // rate)))
    s["GateOut"] = s["GateIn"] + timedelta(minutes=stay)
    s["DlvTs"] = s["GateIn"] + timedelta(minutes=10)
    s["WaitingBilled"] = paise(billed)
    received = s["GateOut"] + timedelta(minutes=round(r.uniform(1, 9) * 1440))
    extra = billed - due
    traps = ["circular_overrides_terms"] if pickup.date() >= FREE_TIME_CHANGE else []
    if scenario == "special_customer":
        traps.append("customer_specific_terms")
    if veh == "RX":
        traps.append("undocumented_vehicle_class")
    evidence = {
        "minutes_at_gate": stay,
        "minutes_after_slot": late,
        "vehicle": veh,
        "free_minutes": t.free_minutes,
        "correct_charge": due,
        "billed": billed,
    }
    slots: dict[str, object]
    out: Outcome
    ref, slots, text, sender = DOCUMENT, {"lr": s["LrNo"], "billed": billed}, words.WAITING, s["CustName"]
    if scenario == "missing_reference":
        text, slots = words.WAITING_NO_REF, {"billed": billed}
        out = (Decision.ASK_CUSTOMER, "case.ask", {"missing": "lr_no"}, "lr_missing", [(ref, "1.3")])
    elif scenario == "other_customer":
        sender = w.company()
        out = (*_reject("shipment_not_theirs"), [(ref, "1.3")])
    elif extra <= 0:
        out = (*_reject("charge_is_correct"), [(ref, "4.5")])
    elif extra > t.refund_limit:
        out = (*_escalate("accounts", "above_refund_limit"), [(ref, "4.6")])
    else:
        basis = (
            (ref, "4.4")
            if scenario == "truck_late"
            else ("sahyadri_agreement", "1")
            if scenario == "special_customer"
            else ("circular_7", "1")
            if pickup.date() >= FREE_TIME_CHANGE
            else (ref, "4.1")
        )
        out = (
            Decision.APPROVE if due == 0 else Decision.APPROVE_PARTIAL,
            "waiting.refund",
            {"lr_no": s["LrNo"], "amount": rupees(paise(extra))},
            "overcharged",
            [basis, (ref, "4.5")],
        )
    return Draft(received, sender, text, slots, *out, evidence, traps)


POD_SCENARIOS = {
    "on_file": 22,
    "other_receiver": 14,
    "recent_no_scan": 14,
    "recent_bad_scan": 11,
    "old_no_scan": 12,
    "old_bad_scan": 6,
    "in_transit": 12,
    "other_customer": 5,
    "missing_reference": 7,
}


def missing_pod(w: World, scenario: str) -> Draft:
    r = w.r
    s = _shipment(w, _moment(w, date(2026, 9, 1), date(2026, 12, 5)), r.uniform(6, 30), r.choice(list(MAX_C)))
    days = (
        r.uniform(8.1, 30)
        if scenario.startswith("old")
        else r.uniform(0.5, 6.9)
        if scenario.startswith("recent")
        else r.uniform(0.5, 20)
    )
    received = (s["DlvTs"] + timedelta(days=days)).replace(second=0, microsecond=0)
    if scenario == "other_receiver":
        s["PodReceiver"] = r.choice([x for x in RECEIVERS if x != s["Consignee"]])
    elif scenario.endswith("no_scan"):
        s |= {"PodStatus": "N", "PodReceiver": ""}
    elif scenario.endswith("bad_scan"):
        s |= {"PodStatus": "R", "PodReceiver": ""}
    elif scenario == "in_transit":
        s |= {"Status": "TRN", "PodStatus": "N", "PodReceiver": "", "DlvTs": None, "GateIn": None, "GateOut": None}
        received = s["PickupTs"] + timedelta(hours=round(r.uniform(3, 20)))
    traps = (
        ["undocumented_pod_status"] if s["PodStatus"] == "R" else ["blank_delivery_time"] if scenario == "in_transit" else []
    )
    evidence = {
        "status": s["Status"],
        "pod_status": s["PodStatus"],
        "receiver": s["PodReceiver"],
        "consignee": s["Consignee"],
        "days_since_delivery": None if scenario == "in_transit" else (received.date() - s["DlvTs"].date()).days,
    }
    slots: dict[str, object]
    out: Outcome
    ref, slots, text, sender = DOCUMENT, {"lr": s["LrNo"]}, words.POD, s["CustName"]
    if scenario == "missing_reference":
        text, slots = words.POD_NO_REF, {}
        out = (Decision.ASK_CUSTOMER, "case.ask", {"missing": "lr_no"}, "lr_missing", [(ref, "1.3")])
    elif scenario == "other_customer":
        sender = w.company()
        out = (*_reject("shipment_not_theirs"), [(ref, "1.3")])
    elif scenario == "in_transit":
        out = (*_reject("not_delivered_yet"), [(ref, "5.1")])
    elif scenario == "other_receiver":
        out = (*_escalate("operations", "receiver_mismatch"), [(ref, "5.3")])
    elif scenario.startswith("recent"):
        out = (Decision.APPROVE, "pod.request_original", {"lr_no": s["LrNo"]}, "original_requested", [(ref, "5.4")])
    elif scenario.startswith("old"):
        out = (*_escalate("operations", "pod_overdue"), [(ref, "5.4")])
    else:
        out = (Decision.APPROVE, "pod.send", {"lr_no": s["LrNo"]}, "scan_on_file", [(ref, "5.2")])
    return Draft(received, sender, text, slots, *out, evidence, traps)


MAKERS = {
    "temperature_claim": ("TC", temperature_claim, TEMP_SCENARIOS),
    "waiting_charge": ("WC", waiting_charge, WAIT_SCENARIOS),
    "missing_pod": ("PD", missing_pod, POD_SCENARIOS),
}
MONEY = ("BaseFreight", "Gst", "TotalFreight", "WaitingBilled")


def _write(w: World, folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    root = ET.Element("Shipments")
    for s in sorted(w.shipments, key=lambda x: x["LrNo"]):
        node = ET.SubElement(root, "Shipment")
        for k, v in s.items():
            text = (
                ""
                if v is None
                else v.strftime("%Y-%m-%dT%H:%M:%S")
                if isinstance(v, datetime)
                else f"{rupees(v):.2f}"
                if k in MONEY
                else str(v)
            )
            ET.SubElement(node, k).text = text
    ET.indent(root)
    ET.ElementTree(root).write(folder / "shipments.xml", encoding="utf-8", xml_declaration=True)
    with (folder / "sensor_logs.csv").open("w", newline="", encoding="utf-8") as f:
        out = csv.writer(f, lineterminator="\n")
        out.writerow(["device", "ts", "temp"])
        out.writerows(w.readings)
    write_policies(folder)


def build(split: str, folder: Path) -> tuple[list[Case], list[Answer]]:
    """Create the company's systems for one split and return its cases with their answers."""
    per_task = size(split, NAME)
    w = World(rng(NAME, split, "world"), split)
    cases, answers = [], []
    for task in TASKS:
        prefix, make, weights = MAKERS[task]
        plan = [s for s, n in allocate(per_task, weights).items() for _ in range(n)]
        w.r.shuffle(plan)
        for i, scenario in enumerate(plan, 1):
            d = make(w, scenario)
            msg = compose(d.words, d.slots, split, w.r)
            cid = f"B-{split[:2].upper()}-{prefix}-{i:04d}"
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
                    serious_if_wrong=task != "missing_pod",
                )
            )
    for _ in range(max(80, per_task)):
        s = _shipment(w, _moment(w, date(2026, 8, 1), date(2026, 12, 14)), w.r.uniform(6, 20), w.r.choice(list(MAX_C)))
        if w.r.random() < 0.3:
            _log(w, s, [])
    _write(w, folder)
    order = sorted(range(len(cases)), key=lambda k: (cases[k].received_at, cases[k].case_id))
    return [cases[k] for k in order], [answers[k] for k in order]
