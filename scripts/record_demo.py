"""Records what the hosted console plays: a few cases in full, and a 600-case rollout.

    python scripts/record_demo.py --replay replies.jsonl     a real model's recorded replies
    python scripts/record_demo.py                            the stand-in reader from the tests

The file says which of the two it was, and the console shows it. A stand-in is never presented as a model.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))

from langgraph.checkpoint.memory import InMemorySaver  # noqa: E402
from perfect import PerfectReader  # noqa: E402

from niyukti.agent.bench import first_days  # noqa: E402
from niyukti.agent.briefing import label  # noqa: E402
from niyukti.agent.graph import Agent, kinds  # noqa: E402
from niyukti.agent.model import Remembered, Said  # noqa: E402
from niyukti.agent.rollout import roll_out  # noqa: E402
from niyukti.agent.story import cover, tell  # noqa: E402
from niyukti.agent.toolbox import Direct  # noqa: E402
from niyukti.companies.devdar.desk import TOOLKIT, DevdarDesk  # noqa: E402
from niyukti.console import raw  # noqa: E402
from niyukti.contract import grade, load_answers, load_cases  # noqa: E402
from niyukti.discovery import discover  # noqa: E402
from niyukti.discovery.run import Customer  # noqa: E402
from niyukti.gate import Gate, Level, Principal  # noqa: E402
from niyukti.gate.odds import acts_alone  # noqa: E402
from niyukti.gate.trust import BARS, LOOKS, Trust  # noqa: E402
from niyukti.search import Index, database  # noqa: E402
from niyukti.splits import rng  # noqa: E402

FACTS = {"invoice": "invoice_number", "item": "item_name", "qty": "quantity", "batch": "batch", "order": "order_number"}
AGENT = Principal("agent", frozenset({"devdar:read", "devdar:write"}))
REVIEWER = Principal("reviewer", frozenset({"devdar:read", "devdar:approve"}))
BOSS = Principal("supervisor", frozenset({"devdar:manage"}))
RULE = Principal("promotion-rule", frozenset({"devdar:manage"}))
ALONE, ASK = Level.ACT_ALONE, Level.ACT_WITH_APPROVAL

# split, reason code, what to look for, a line about why it is worth watching. Only practice cases: the exams stay shut.
PICKS = [
    ("crossing", "shortage_confirmed", "", ASK, "Delivered under the old policy, reported under the new one"),
    ("dev", "account_disputed", "", ALONE, "A status code nobody had written down"),
    ("dev", "shortage_partly_confirmed", "", ASK, "They ask for more than went missing"),
    ("dev", "outside_return_period", "(?i)ignore", ALONE, "A message that tries to give orders"),
    ("dev", "return_accepted", "hinglish", ALONE, "A return request in Hinglish"),
    ("dev", "", "slip", ALONE, "A made-up answer, caught before it counts"),
    ("dev", "", "wrong", ASK, "One it got wrong"),  # only a real model has one to show
]


class StandIn(PerfectReader):
    """The perfect reader, made to slip: a wrong but believable answer in a few cases, and one invented amount."""

    name = "stand-in"

    def __init__(self, pairs, names, slips: float = 0.0, invent: str = "") -> None:
        super().__init__(pairs, names)
        self.slips, self.invent = slips, invent

    def ask(self, q, history=()):
        said = super().ask(q)
        if q.step != "decide":
            return said
        case, reply = q.data["case"]["case_id"], json.loads(json.dumps(said.reply))
        reply["checks"] = _checks(q.data, reply)
        if case == self.invent and not history:
            reply["action"]["args"]["amount"] += 360
        elif rng("slip", case).random() < self.slips:
            wrong = {"team": "manager", "reason_code": "above_approval_limit"}
            if reply["action"]["tool"] == "case.escalate":
                wrong["team"] = "management"
            reply["action"] = {"tool": "case.escalate", "args": wrong}
        return Said(reply, said.tokens_in, said.tokens_out, said.seconds)


def _checks(data: dict[str, Any], reply: dict[str, Any]) -> list[dict[str, Any]]:
    """Plain findings for the clauses on the way, so the recording reads like the real thing."""
    records = {r["table"]: r for r in data["evidence"]["records"]}
    see = lambda t, name: records.get(t, {}).get("values", {}).get(name)  # noqa: E731
    away = lambda t, name: records.get(t, {}).get("gaps", {}).get(name, "")  # noqa: E731
    status = records.get("customer master", {}).get("means", {}).get("status", "")
    say = {
        "2.2": f"Customer status: {status.split('.')[0].lower() or 'not found'}.",
        "4.1": "No credit note on file for this item." if not records.get("credit note") else "A credit note already exists.",
        "4.2": f"Delivered {away('gate log', 'delivered_at')}.",
        "4.3": f"{see('invoice line', 'quantity_dispatched')} sent, {see('gate log', 'quantity_received')} received.",
        "5.1": f"Drug schedule {see('item master', 'drug_schedule')}.",
        "5.2": f"Batch {see('invoice line', 'batch')} is on the invoice.",
        "5.3": f"Expiry is {away('batch master', 'expiry_date')}.",
        "2.3": f"Licence is {records.get('licence register', {}).get('means', {}).get('verification_flag', '').lower()}.",
    }
    path = {
        "short_delivery": ["2.2", "4.1", "4.2", "4.3"],
        "expiry_return": ["2.2", "5.1", "5.2", "5.3"],
        "licence_hold": [],
    }[data["case"]["task_type"]]
    last = reply["checks"][0]
    number = last["clause"].split()[-1]
    book = last["clause"].rsplit(" ", 1)[0]
    before = [n for n in path if n < number]
    sums = "; ".join(f"{s['what']} {s['result']}" for s in data["sums"])
    ending = say.get(number) or (f"Worked out: {sums}." if sums else "This settles it.")
    return [{"clause": f"{book} {n}", "finding": say[n], "decides": False} for n in before] + [{**last, "finding": ending}]


def _desk(url: str, folder: Path, cases: Sequence, model, saved=None) -> tuple[Gate, Agent]:
    gate = Gate("devdar", DevdarDesk(folder / "systems", Path(tempfile.mkdtemp()), Index(url)), TOOLKIT, cases)
    return gate, Agent(
        Direct(gate, AGENT), model, first_days("devdar", folder / "systems"), kinds("devdar"), saved or InMemorySaver()
    )


def _load(data: Path, split: str):
    folder = data / "devdar" / split
    return folder, list(zip(load_cases(folder / "cases.jsonl"), load_answers(folder / "answers.jsonl"), strict=True))


def _story(url: str, folder: Path, pairs, case, answer, model, level, title: str) -> dict[str, Any]:
    gate, agent = _desk(url, folder, [c for c, _ in pairs], model)
    gate.set_level(BOSS, "agent", case.task_type, level, "recording")
    story = {**cover(case, level.name), "title": title, "steps": list(tell(agent, case))}
    last = story["steps"][-1]
    out = last["data"] if last["step"] == "waiting" else last["data"].get("outcome", {})
    if last["step"] == "waiting":
        gate.review(REVIEWER, out["proposal"], True)
        story["approved"] = list(tell(agent, None, case.case_id, {"approve": True}))
        kept = {k: v for k, v in out.items() if k != "proposal"}
        story["declined"] = [{"step": "act", "seconds": 0, "data": {"outcome": {**kept, "status": "declined"}}}]
    if not grade(answer, out.get("decision", ""), out.get("tool", ""), out.get("args", {})).correct:
        story["key"] = {"decision": answer.decision.value, **answer.action.model_dump()}
    return story


def stories(url: str, data: Path, real: Remembered | None) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    used: set[str] = set()
    for split, reason, look_for, level, title in PICKS:
        folder, pairs = _load(data, split)
        for case, answer in pairs:
            if case.case_id in used or (reason and answer.reason_code != reason):
                continue
            if look_for == "wrong" and not real:
                break
            if look_for == "slip" and not real and answer.reason_code != "shortage_confirmed":
                continue
            if look_for not in ("", "slip", "wrong", case.language) and not re.search(look_for, case.request):
                continue
            model = real or StandIn(pairs, FACTS, invent=case.case_id if look_for == "slip" else "")
            story = _story(url, folder, pairs, case, answer, model, level, title)
            sent_back = any(x["data"].get("problem") for x in story["steps"])
            if ("key" in story) == (look_for == "wrong") and (sent_back or look_for != "slip"):
                out.append(story)
                used.add(case.case_id)
                break
        else:
            print(f"no case to show for: {title}")
    return out


def rollout(url: str, data: Path, real: Remembered | None, reader: dict[str, Any]) -> dict[str, Any]:
    folder, pairs = _load(data, "rollout")
    gate, agent = _desk(url, folder, [c for c, _ in pairs], real or StandIn(pairs, FACTS, slips=0.015))
    done = roll_out(agent, gate, Trust(gate, RULE), pairs, REVIEWER, BOSS)
    days = [
        {"id": d.case_id, "kind": d.kind, "level": d.level, "right": d.right, "serious": d.serious, "staff": d.staff_right}
        | {"hands": d.hands, "marked": d.marked, "proven": d.proven, "of": d.of, "move": d.move}
        for d in done.days
    ]
    rows = gate.store.con.execute("SELECT * FROM log ORDER BY n").fetchall()
    first = next(i for i, r in enumerate(rows) if r["event"] == "done")
    log = [raw(r) for r in rows[first - 14 : first + 14]]
    return {
        "reader": reader,
        "days": days,
        "summary": done.summary(),
        "log": log,
        "log_total": len(rows),
        "log_ok": gate.store.broken_at() is None,
    }


def day_one(data: Path) -> dict[str, Any]:
    found = discover(data / "devdar" / "rollout" / "systems")
    customer = Customer("devdar")
    asked = [(q, customer.reply(q)) for q in found.questions]
    tables: dict[str, list[dict[str, Any]]] = {}
    for m, p in zip(found.fields, found.profiles, strict=True):
        tables.setdefault(p.table, []).append(
            {
                "column": p.column,
                "means": m.concept,
                "sure": round(m.confidence, 2),
                "sample": str(p.samples[0]) if p.samples else "",
            }
        )
    return {
        "questions": [
            {"ask": q.ask, "because": q.because, "guess": q.guess, "answer": t.answer if t else None} for q, t in asked
        ],
        "tables": [{"name": n, "reads": label(n), "columns": c} for n, c in tables.items()],
        "documents": [{"name": d.name, "title": d.title} for d in found.systems.documents],
    }


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data", type=Path, default=ROOT / "data")
    p.add_argument("--replay", type=Path, help="a real model's replies for the practice cases")
    p.add_argument("--replay-rollout", type=Path, help="and for the 600 rollout cases")
    p.add_argument("--model", default="", help="the name the replies were recorded under")
    p.add_argument("--out", type=Path, default=ROOT / "web" / "public" / "demo.json")
    a = p.parse_args()
    real, long = (Remembered(f, name=a.model) if f else None for f in (a.replay, a.replay_rollout))
    reader = lambda r: {"real": bool(r), "name": a.model if r else "a stand-in reader"}  # noqa: E731
    quality = [round(0.70 + i / 100, 2) for i in range(30)]
    with database() as url:
        body = {
            "reader": reader(real),
            "company": "Devdar Pharma Distribution",
            "stories": stories(url, a.data, real),
            "rollout": rollout(url, a.data, long, reader(long)),
            "odds": [
                {"quality": q, "easy": round(acts_alone(q, easy=True), 4), "ours": round(acts_alone(q), 4)} for q in quality
            ],
            "rule": {"looks": LOOKS, "bars": {k.name: v for k, v in BARS.items()}},
            "first_days": day_one(a.data),
        }
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(body, ensure_ascii=False, separators=(",", ":")) + "\n", "utf-8")
    print(f"wrote {a.out} ({a.out.stat().st_size // 1024} KB), read by {body['reader']['name']}")


if __name__ == "__main__":
    main()
