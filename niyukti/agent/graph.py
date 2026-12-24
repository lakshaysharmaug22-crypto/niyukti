"""One case, start to finish, as a graph with saved state.

read -> look -> version -> sums -> decide <-> check -> act -> (wait for a person) -> done

Saving after every step is what lets a case wait days for an approval, or survive the machine being switched off.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import asdict
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, TypedDict, cast

import yaml
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

import niyukti.companies as companies
from niyukti.contract import Case
from niyukti.gate import Refused

from . import check, prompts
from .briefing import Briefing, label
from .gather import gather, plain
from .model import Ask, Model, ModelError, Said
from .sums import BadSum, numbers, shown, work_out
from .toolbox import Toolbox
from .trace import span

TRIES = 3  # a first answer and two corrections, then a person takes over


class State(TypedDict, total=False):
    case: dict[str, Any]
    facts: dict[str, Any]
    evidence: dict[str, Any]
    basis: str
    versions: list[dict[str, Any]]
    clauses: list[dict[str, Any]]
    sums: list[dict[str, str]]
    reply: dict[str, Any]
    history: list[Any]
    problem: str
    outcome: dict[str, Any]
    calls: list[dict[str, Any]]


def kinds(company: str) -> dict[str, Any]:
    return yaml.safe_load((Path(companies.__file__).parent / company / "kinds.yaml").read_text("utf-8"))


class Agent:
    def __init__(
        self, box: Toolbox, model: Model, told: Briefing, about: dict[str, Any], saved: BaseCheckpointSaver | None = None
    ) -> None:
        self.box, self.model, self.told, self.about = box, model, told, about
        self.tools = box.tools()
        g = StateGraph(State)
        for name in ("read", "look", "version", "sums", "decide", "check", "act"):
            g.add_node(name, getattr(self, f"_{name}"))
        for a, b in ((START, "read"), ("read", "look"), ("look", "version"), ("version", "sums"), ("sums", "decide")):
            g.add_edge(a, b)
        g.add_edge("decide", "check")
        g.add_conditional_edges("check", self._after_check, {"decide": "decide", "act": "act", "stop": END})
        g.add_edge("act", END)
        self.graph = g.compile(checkpointer=saved)

    # Running a case

    def work(self, case: Case) -> State:
        """Returns the finished state, or a state with __interrupt__ when a person has to approve first."""
        with span(f"case {case.case_id}", {"case": case.case_id, "kind": case.task_type}):
            blank: State = {"calls": [], "history": [], "problem": "", "outcome": {}}  # saved state may hold an earlier run
            start: State = {**blank, "case": case.model_dump(mode="json")}
            return self._run(start, case.case_id)

    def carry_on(self, case_id: str, review: dict[str, Any] | None = None) -> State:
        """After a person's answer, or after a crash, when there is no answer to pass on."""
        return self._run(Command(resume=review) if review is not None else None, case_id)

    def steps(
        self, case: Case | None, case_id: str = "", review: dict[str, Any] | None = None
    ) -> Iterator[tuple[str, dict[str, Any]]]:
        """The same work, one finished step at a time, for a screen that shows it happening. Give a case to start
        one, or a case number and a person's answer to continue one."""
        go: Any = Command(resume=review)
        if case:
            case_id = case.case_id
            go = {"calls": [], "history": [], "problem": "", "outcome": {}, "case": case.model_dump(mode="json")}
        for update in self.graph.stream(go, {"configurable": {"thread_id": case_id}}, stream_mode="updates"):
            for name, change in update.items():
                yield ("waiting", change[0].value) if name == "__interrupt__" else (name, change or {})

    def _run(self, go: Any, case_id: str) -> State:
        return cast(State, self.graph.invoke(go, {"configurable": {"thread_id": case_id}}))

    # Steps

    def _ask(self, s: State, q: Ask, history: Iterable[Any] = ()) -> tuple[Said, list[dict[str, Any]]]:
        """One retry for a reply that was cut off or lost on the way."""
        past = [(h[0], h[1]) for h in history]
        try:
            said = self.model.ask(q, past)
        except ModelError as e:
            if not e.retry:
                raise
            said = self.model.ask(q, [*past, ({}, "That was not usable JSON. Answer again, shorter.")])
        used = {"step": q.step, "in": said.tokens_in, "out": said.tokens_out, "seconds": said.seconds}
        return said, [*s.get("calls", []), used]

    def _kind(self, s: State) -> dict[str, Any]:
        return self.about[s["case"]["task_type"]]

    def _read(self, s: State) -> State:
        """A fact that is not in the message was made up. The model gets one chance to put that right."""
        q = prompts.read_message(self._kind(s), s["case"]["request"])
        said, calls = self._ask(s, q)
        facts, made_up = self._facts(s, said.reply)
        if made_up:
            problem = f"These are not in the message as written: {', '.join(made_up)}. Copy exactly, or answer null."
            said, calls = self._ask({**s, "calls": calls}, q, [(said.reply, problem)])
            facts, _ = self._facts(s, said.reply)
        return {"facts": facts, "calls": calls}

    def _facts(self, s: State, reply: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
        text, facts, made_up = plain(s["case"]["request"]), {}, []
        for name in self._kind(s)["facts"]:
            value = str(reply.get(name) or "").strip().strip(".,\"'“”")
            if value and plain(value) not in text:
                made_up.append(value)
                value = ""
            facts[name] = (int(value) if value.isdigit() else value) or None
        return facts, made_up

    def _look(self, s: State) -> State:
        case = Case.model_validate(s["case"])
        return {"evidence": asdict(gather(case, s["facts"], self.tools, self.box, self.told))}

    def _version(self, s: State) -> State:
        """Finds the rules, then asks which date picks the version, but only if the dates disagree about it."""
        kind = self._kind(s)
        query = f"{s['case']['task_type'].replace('_', ' ')}: {kind['about']}"[:200]
        found = self.box.call(s["case"]["case_id"], "policy.search", {"query": query}).result["clauses"]
        dates = {"received_at (the day of the request)": s["case"]["received_at"][:10]}
        for r in s["evidence"]["records"]:
            for name in r["gaps"]:
                dates.setdefault(f"{name} ({r['table']})", str(r["values"][name])[:10])
        today = date.fromisoformat(s["case"]["received_at"][:10])
        choices = {name: _in_force(found, date.fromisoformat(day), today) for name, day in dates.items()}
        default = next(iter(dates))
        versions = _versions(found)
        if all(c == choices[default] for c in choices.values()):
            return {"basis": default, "clauses": choices[default], "versions": versions}
        newest = max((c for c in found if c["starts"]), key=lambda c: c["starts"])["document"]
        first = next(c["section"] for c in found if c["document"] == newest)
        about = [c for c in found if c["document"] == newest and c["section"] == first]
        q = prompts.pick_version(s["case"], kind, s["facts"], about, self._notes(s, documents=True), dates)
        said, calls = self._ask(s, q)
        chosen = str(said.reply.get("date"))
        basis = chosen if chosen in dates else default
        return {"basis": basis, "clauses": choices[basis], "versions": versions, "calls": calls}

    def _notes(self, s: State, documents: bool = False) -> list[dict[str, str]]:
        opened = {r["table"] for r in s["evidence"]["records"]} | set(s["evidence"]["empty"])
        return [asdict(n) for n in self.told.notes if (not n.table if documents else label(n.table) in opened and n.table)]

    def _seen(self, s: State) -> set[Decimal]:
        """Every figure in the case. Nothing else may appear in a sum or an action."""
        texts = [s["case"]["request"], *(c["text"] for c in s["clauses"])]
        texts += [str(v) for r in s["evidence"]["records"] for v in (*r["values"].values(), *r["gaps"].values())]
        return numbers(" | ".join(texts))

    def _sums(self, s: State) -> State:
        q = prompts.list_sums(s["case"], self._kind(s), s["facts"], s["evidence"], s["clauses"], self._notes(s))
        said, calls = self._ask(s, q)
        done, wrong = self._worked_out(s, said.reply)
        if wrong:
            problem = f"Some sums cannot be worked out: {'; '.join(wrong)}. Write the whole list again."
            said, calls = self._ask({**s, "calls": calls}, q, [(said.reply, problem)])
            done, _ = self._worked_out(s, said.reply)  # what still cannot be worked out is left out
        return {"sums": done, "calls": calls}

    def _worked_out(self, s: State, reply: dict[str, Any]) -> tuple[list[dict[str, str]], list[str]]:
        seen, done, wrong = self._seen(s), [], []
        for one in reply.get("sums", []):
            what, formula = str(one.get("what")), str(one.get("formula"))
            try:
                result = work_out(formula, seen)
            except BadSum as e:
                wrong.append(f"“{formula}”: {e}")
                continue
            seen.add(result)  # a later sum may build on an earlier one
            done.append({"what": what, "formula": formula, "result": shown(result)})
        return done, wrong

    def _actions(self, s: State) -> list[Any]:
        return [t for t in self.tools if t.writes and t.fits(s["case"]["task_type"])]

    def _decide(self, s: State) -> State:
        q = prompts.decide(
            s["case"], self._kind(s), s["facts"], s["evidence"], s["clauses"], self._notes(s), s["sums"], self._actions(s)
        )
        said, calls = self._ask(s, q, s["history"])
        return {"reply": said.reply, "calls": calls}

    def _check(self, s: State) -> State:
        seen = self._seen(s) | {Decimal(x["result"]) for x in s["sums"]}
        found = check.problems(s["reply"], s["clauses"], self._actions(s), s["facts"], s["evidence"], seen)
        action = s["reply"].get("action") or {}
        if not found:
            try:  # the gate's own opinion, without changing anything
                self.box.call(s["case"]["case_id"], action["tool"], action["args"], dry_run=True)
            except Refused as e:
                found = [f"{action['tool']} was refused ({e.code}). {e.detail}"]
        if not found:
            return {"problem": ""}
        problem = "That cannot be used. " + " ".join(found) + " Correct it and give the full answer again."
        history = [*s["history"], (s["reply"], problem)]
        if len(history) >= TRIES:
            return {"problem": problem, "history": history, "outcome": {"status": "handed_over", "why": " ".join(found)}}
        return {"problem": problem, "history": history}

    def _after_check(self, s: State) -> str:
        if s.get("outcome"):
            return "stop"
        return "decide" if s["problem"] else "act"

    def _act(self, s: State) -> State:
        action, settled = s["reply"]["action"], check.deciding(s["reply"])
        tool = next(t for t in self.tools if t.name == action["tool"])
        out = {
            "decision": check.decision(tool, action, s["facts"]),
            "tool": action["tool"],
            "args": action["args"],
            "clause": settled["clause"] if settled else "",
            "quote": s["reply"]["quote"],
        }
        said = self.box.call(s["case"]["case_id"], action["tool"], action["args"])
        if said.status == "waiting":
            review = interrupt({"proposal": said.proposal, **out})  # saved here; the graph stops until a person answers
            if not review.get("approve"):
                return {"outcome": {**out, "status": "declined", "note": str(review.get("note", ""))}}
            said = self.box.call(s["case"]["case_id"], action["tool"], action["args"])  # the gate finds it already done
        return {"outcome": {**out, "status": said.status, "result": said.result}}


def _versions(clauses: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Every document search brought up, with its dates, so that what was set aside can be shown too."""
    return list({c["document"]: {k: c[k] for k in ("document", "starts", "ends")} for c in clauses}.values())


def _in_force(clauses: list[dict[str, Any]], day: date, today: date) -> list[dict[str, Any]]:
    """Of a rule book with several versions, the one in force on the day, or its first version for an earlier day.
    A document with only one version is simply in force today or not."""
    families: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for c in clauses:
        families[c["family"]].append(c)
    out = []
    for group in families.values():
        versions = len({c["document"] for c in group}) > 1
        at = (day if versions else today).isoformat()
        now = [c for c in group if (c["starts"] or "") <= at <= (c["ends"] or "9999")]
        if versions and not now:
            oldest = min(group, key=lambda c: c["starts"] or "")["document"]
            now = [c for c in group if c["document"] == oldest]
        out += now
    return out
