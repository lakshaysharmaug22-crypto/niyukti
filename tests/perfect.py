"""A reader that never misreads, answering only from what a prompt contains.

It scores the pipeline, not a model. If it is wrong on a case, the records, the rules or the sums that the agent
gathered were not enough to decide it, and no model could have done better.
"""

import re

from niyukti.agent.model import Said


class PerfectReader:
    name = "perfect"

    def __init__(self, answers, names):
        self.facts = {}
        for case, a in answers:
            self.facts[case.request] = {names[k]: str(v) for k, v in a.request_facts.items()}

    def ask(self, q, history=()):
        assert not history, history[-1][1]
        return Said(getattr(self, f"_{q.step}")(q.data), 1, 1, 0.01)

    def _read(self, d):
        return {name: self.facts[d["message"]].get(name) for name in d["facts"]}

    def _version(self, d):
        text = " ".join(c["text"] for c in d["clauses"])
        kind = {"short_delivery": "short deliveries", "expiry_return": "expiry returns"}[d["kind"]]
        day = re.search(rf"For {kind}, use the version in force on the day (?:of )?(\w+)", text)[1]
        want = {"delivery": "delivered_at", "the": "received_at"}[day]
        return {"why": "", "date": next(n for n in d["dates"] if n.startswith(want))}

    def _sums(self, d):
        return {"sums": Desk(d).sums()}

    def _decide(self, d):
        return Desk(d).decide(d["sums"])


class Desk:
    def __init__(self, d):
        self.facts, self.clauses = d["facts"], {c["clause"]: c for c in d["clauses"]}
        self.records, self.kind = d["evidence"]["records"], d["case"]["task_type"]

    def rows(self, table):
        return [r for r in self.records if r["table"] == table]

    def one(self, table):
        return next(iter(self.rows(table)), None)

    def number(self, clause, pattern):
        return int(re.search(pattern, self.clauses[clause]["text"])[1].replace(",", ""))

    @staticmethod
    def away(record, name):
        """Days or hours before the request; negative means after."""
        text = record["gaps"][name]
        if text.startswith("the day"):
            return 0.0
        n = float(text.split()[0])
        return n if "before" in text else -n

    def sums(self):
        line, asked = self.one("invoice line"), self.facts.get("quantity")
        if self.kind == "licence_hold" or not line or asked is None:
            return []
        v = line["values"]
        if self.kind == "short_delivery":
            gate = self.one("gate log")
            left = f"{v['quantity_dispatched']} - {gate['values']['quantity_received']}"
            rate = ""
        else:
            back = [
                r["values"]["quantity_returned"] for r in self.rows("return register") if "count" not in r["means"]["status"]
            ]
            left = " - ".join(map(str, [v["quantity_dispatched"], *back]))
            batch = self.one("batch master")
            late = bool(batch) and self.away(batch, "expiry_date") > 0
            rate = str(self.number("5.5", r"and (\d+)% after")) if late else ""
        amount = f"min({asked}, {left}) * {v['rate']}"
        return [
            {"what": "quantity", "formula": f"min({asked}, {left})"},
            {"what": "amount", "formula": f"percent({amount}, {rate})" if rate else amount},
        ]

    def settle(self, clause, tool, **args):
        c = self.clauses[clause]
        check = {"clause": f"{c['document']} {clause}", "finding": "", "decides": True}
        return {"checks": [check], "quote": c["text"], "action": {"tool": tool, "args": args}}

    def up(self, clause, team, why):
        return self.settle(clause, "case.escalate", team=team, reason_code=why)

    def no(self, clause, why):
        return self.settle(clause, "case.reject", reason_code=why)

    def decide(self, sums):
        if self.kind == "licence_hold":
            return self.licence()
        customers = self.rows("customer master")
        if any("dispute" in r["means"].get("status", "") for r in customers):
            return self.up("2.2", "accounts", "account_disputed")
        if self.facts["invoice_number"] is None:
            return self.settle("2.3", "case.ask", missing="invoice_no")
        head = self.one("invoice header")
        if head is None or head["values"]["customer_code"] not in {r["values"]["customer_code"] for r in customers}:
            return self.no("2.4", "invoice_not_theirs")
        got = {s["what"]: float(s["result"]) for s in sums}
        return self.short(got) if self.kind == "short_delivery" else self.expiry(got)

    def credit(self, clause, limit, got):
        if got["amount"] > self.number(limit, r"above Rs ([\d,]+)"):
            return self.up(limit, "manager", "above_approval_limit")
        line = self.one("invoice line")["values"]
        return self.settle(
            clause,
            "credit_note.create",
            invoice_no=self.facts["invoice_number"],
            item_code=line["item_code"],
            quantity=int(got["quantity"]),
            amount=got["amount"],
        )

    def short(self, got):
        if self.rows("credit note"):
            return self.no("4.1", "already_credited")
        if self.away(self.one("gate log"), "delivered_at") > self.number("4.2", r"within (\d+) hours"):
            return self.up("4.2", "manager", "claim_after_window")
        if got["quantity"] <= 0:
            return self.no("4.3", "no_shortage_recorded")
        return self.credit("4.4", "4.5", got)

    def expiry(self, got):
        if self.one("item master")["values"]["drug_schedule"] == "H1":
            return self.up("5.1", "pharmacist", "schedule_h1_item")
        line = self.one("invoice line")
        if line is None or line["values"]["batch"] != self.facts["batch"]:
            return self.no("5.2", "batch_not_supplied")
        past = self.away(self.one("batch master"), "expiry_date")
        if past > self.number("5.3", r"until (\d+) days after") or -past > self.number("5.3", r"from (\d+) days before"):
            return self.no("5.3", "outside_return_period")
        if got["quantity"] <= 0:
            return self.no("5.4", "already_returned")
        return self.credit("5.4", "5.6", got)

    def licence(self):
        if self.facts["order_number"] is None:
            return self.settle("1.1", "case.ask", missing="order_no")
        order, codes = self.one("order header"), {r["values"]["customer_code"] for r in self.rows("customer master")}
        if order is None or order["values"]["customer_code"] not in codes:
            return self.no("1.2", "order_not_theirs")
        hold = order["means"].get("hold_code", "")
        if hold == "CR HOLD":
            return self.up("1.3", "accounts", "credit_hold")
        if hold != "LIC HOLD":
            return self.up("1.3", "management", "management_block")
        mine = [r for r in self.rows("licence register") if r["values"]["customer_code"] == order["values"]["customer_code"]]
        recent = [r for r in mine if self.away(r, "entered_on") <= 365]
        if not recent:
            return self.settle("2.2", "case.ask", missing="licence_copy")
        last = max(recent, key=lambda r: r["values"]["valid_until"])
        release = {"order_no": self.facts["order_number"]}
        if last["means"]["verification_flag"] == "NOT VERIFIED":
            return self.up("2.4", "compliance", "licence_unverified")
        if last["means"]["verification_flag"] == "VERIFIED":
            return self.settle("2.3", "order.release", **release)
        if self.away(last, "valid_until") > self.number("3.1", r"up to (\d+) days"):
            return self.no("3.3", "provisional_lapsed")
        if order["values"]["amount"] > self.number("3.2", r"up to Rs ([\d,]+)"):
            return self.up("3.2", "compliance", "above_provisional_limit")
        return self.settle("3.1", "order.release", **release)
