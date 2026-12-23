"""The one door to a customer's systems.

A model decides what it would like to do. This file decides whether it happens. Nothing here reads
the model's reasoning, so no wording in a customer's message can talk it round.
"""

from __future__ import annotations

import json
import secrets
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from threading import RLock
from typing import Any

from pydantic import ValidationError

from niyukti.contract import Case

from .levels import Level
from .store import Store, canonical, digest
from .tool import Desk, NotAllowed, Tool

READ, WRITE, APPROVE, MANAGE = "read", "write", "approve", "manage"
PROPOSAL_LIFE = 24 * 3600.0


@dataclass(frozen=True)
class Principal:
    """Who is calling. It comes from a verified token, never from the request body."""

    name: str
    scopes: frozenset[str]

    def may(self, company: str, what: str) -> bool:
        return f"{company}:{what}" in self.scopes


class Refused(Exception):
    def __init__(self, code: str, detail: str) -> None:
        super().__init__(f"{code}: {detail}")
        self.code, self.detail = code, detail


@dataclass(frozen=True)
class Outcome:
    status: str  # read, dry_run, noted, suggested, waiting, done or repeat
    result: dict[str, Any] = field(default_factory=dict)
    proposal: str | None = None


class Gate:
    def __init__(
        self,
        company: str,
        desk: Desk,
        tools: Iterable[Tool],
        cases: Iterable[Case],
        store: Path | str = ":memory:",
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.company, self.desk, self.clock = company, desk, clock
        self.tools = {t.name: t for t in tools}
        self.cases = {c.case_id: c for c in cases}
        self.store = Store(store)
        self.lock = RLock()

    # Trust

    def level(self, agent: str, task: str) -> Level:
        """Unknown agents and unknown kinds of case start at the bottom."""
        row = self.store.con.execute(
            "SELECT level FROM levels WHERE agent=? AND company=? AND task=?", (agent, self.company, task)
        ).fetchone()
        return Level(row["level"]) if row else Level.OBSERVE

    def set_level(self, who: Principal, agent: str, task: str, level: Level, why: str) -> None:
        with self.lock:
            self._need(who, MANAGE)
            if who.name == agent:
                raise self._refuse(who, "self_promotion", "An agent cannot change its own level.", {"task": task})
            with self.store.locked() as con:
                before = self.level(agent, task)
                con.execute("INSERT OR REPLACE INTO levels VALUES (?,?,?,?)", (agent, self.company, task, int(level)))
                body = {"agent": agent, "task": task, "from": before.name, "to": level.name, "why": why}
                self.store.log(self.clock(), who.name, "level_changed", body)

    # Work

    def call(self, who: Principal, case_id: str, tool_name: str, args: dict[str, Any], dry_run: bool = False) -> Outcome:
        with self.lock:
            about = {"case_id": case_id, "tool": tool_name, "args": args}
            tool, case = self.tools.get(tool_name), self.cases.get(case_id)
            if tool is None:
                raise self._refuse(who, "unknown_tool", f"There is no tool called {tool_name}.", about)
            self._need(who, WRITE if tool.writes else READ, about)
            if case is None:
                raise self._refuse(who, "unknown_case", f"There is no case {case_id}.", about)
            if tool_name not in case.tools_allowed or (tool.tasks and case.task_type not in tool.tasks):
                raise self._refuse(who, "wrong_kind_of_case", f"{tool_name} is not for {case.task_type} cases.", about)
            try:
                clean = tool.args.model_validate(args)
            except ValidationError as e:
                first = e.errors()[0]
                where = ".".join(map(str, first["loc"])) or "arguments"
                raise self._refuse(who, "bad_arguments", f"{where}: {first['msg']}", about) from None
            if not tool.writes:
                result = tool.run(self.desk, clean, "")
                self._log(who, "read", about | {"result": digest(result)[:16]})
                return Outcome("read", result)
            return self._write(who, case, tool, clean, about, dry_run)

    def _write(self, who: Principal, case: Case, tool: Tool, args: Any, about: dict, dry_run: bool) -> Outcome:
        key = digest(self.company, case.case_id, tool.name, args.model_dump())
        done = self.store.con.execute(
            "SELECT * FROM actions WHERE company=? AND case_id=?", (self.company, case.case_id)
        ).fetchone()
        if done and done["key"] == key and done["status"] == "done":
            self._log(who, "repeat", about)
            return Outcome("repeat", json.loads(done["result"]))
        if done and done["key"] != key:
            raise self._refuse(who, "case_already_settled", f"{case.case_id} was settled with {done['tool']}.", about)
        if done:  # allowed earlier, then cut short: finish that job rather than judge it again
            return Outcome("done", self._act(who, case.case_id, tool, args, key, about))
        change = self._check(who, tool, args, about)
        if dry_run:
            self._log(who, "dry_run", about | {"change": change})
            return Outcome("dry_run", change)
        level = self.level(who.name, case.task_type)
        if level is Level.ACT_ALONE:
            return Outcome("done", self._act(who, case.case_id, tool, args, key, about))
        if level is Level.OBSERVE:
            self._log(who, "noted", about | {"change": change})
            return Outcome("noted", change)
        return self._propose(who, case, tool, args, change, level, about)

    def _propose(self, who: Principal, case: Case, tool: Tool, args: Any, change: dict, level: Level, about: dict) -> Outcome:
        status = "waiting" if level is Level.ACT_WITH_APPROVAL else "suggested"
        text = canonical(args.model_dump())
        with self.store.locked() as con:
            same = con.execute(
                "SELECT id FROM proposals WHERE agent=? AND company=? AND case_id=? AND tool=? AND args=? "
                "AND status=? AND made_at>?",
                (who.name, self.company, case.case_id, tool.name, text, status, self.clock() - PROPOSAL_LIFE),
            ).fetchone()
            pid = same["id"] if same else "P-" + secrets.token_hex(5)
            if not same:
                con.execute(
                    "INSERT INTO proposals VALUES (?,?,?,?,?,?,?,?,?,?,NULL,NULL)",
                    (
                        pid,
                        who.name,
                        self.company,
                        case.case_id,
                        case.task_type,
                        tool.name,
                        text,
                        canonical(change),
                        status,
                        self.clock(),
                    ),
                )
            self.store.log(self.clock(), who.name, status, about | {"proposal": pid, "change": change, "again": bool(same)})
        return Outcome(status, change, pid)

    def waiting(self, who: Principal) -> list[dict[str, Any]]:
        self._need(who, APPROVE)
        rows = self.store.con.execute(
            "SELECT * FROM proposals WHERE company=? AND status='waiting' AND made_at>? ORDER BY made_at",
            (self.company, self.clock() - PROPOSAL_LIFE),
        ).fetchall()
        return [{**dict(r), "args": json.loads(r["args"]), "change": json.loads(r["change"])} for r in rows]

    def review(self, who: Principal, proposal: str, yes: bool, note: str = "") -> Outcome:
        """A person's yes covers exactly the stored action. The agent has no way to alter it afterwards."""
        with self.lock:
            about: dict[str, Any] = {"proposal": proposal, "note": note}
            self._need(who, APPROVE, about)
            row = self.store.con.execute(
                "SELECT * FROM proposals WHERE id=? AND company=?", (proposal, self.company)
            ).fetchone()
            if row is None or row["status"] != "waiting":
                raise self._refuse(who, "nothing_to_review", f"{proposal} is not waiting for a decision.", about)
            if row["agent"] == who.name:
                raise self._refuse(who, "self_approval", "Nobody approves their own proposal.", about)
            if self.clock() - row["made_at"] > PROPOSAL_LIFE:
                raise self._refuse(who, "expired", f"{proposal} is more than a day old.", about)
            about |= {"case_id": row["case_id"], "tool": row["tool"], "args": json.loads(row["args"])}
            if not yes:
                self._settle(who, proposal, "declined", note, about)
                return Outcome("declined", proposal=proposal)
            tool = self.tools[row["tool"]]
            args = tool.args.model_validate(about["args"])
            key = digest(self.company, row["case_id"], tool.name, args.model_dump())
            if not self.store.con.execute("SELECT 1 FROM actions WHERE key=?", (key,)).fetchone():
                self._check(who, tool, args, about)  # the records may have moved since it was proposed
            result = self._act(who, row["case_id"], tool, args, key, about)
            self._settle(who, proposal, "approved", note, about)
            return Outcome("done", result, proposal)

    def _settle(self, who: Principal, proposal: str, status: str, note: str, about: dict) -> None:
        with self.store.locked() as con:
            con.execute("UPDATE proposals SET status=?, reviewer=?, note=? WHERE id=?", (status, who.name, note, proposal))
            self.store.log(self.clock(), who.name, status, about)

    def _act(self, who: Principal, case_id: str, tool: Tool, args: Any, key: str, about: dict) -> dict[str, Any]:
        """Claim the case, act, then record the result.

        If the process dies in between, the claim is still there. Trying again with the same key finishes
        the job, and the tool itself makes sure the customer's system changes once.
        """
        with self.store.locked() as con:
            held = con.execute(
                "SELECT key, status FROM actions WHERE company=? AND case_id=?", (self.company, case_id)
            ).fetchone()
            mine = held is None or held["key"] == key
            if held is None:
                row = (case_id, self.company, key, tool.name, canonical(args.model_dump()), "started", None)
                con.execute("INSERT INTO actions VALUES (?,?,?,?,?,?,?)", row)
            if mine:
                self.store.log(self.clock(), who.name, "acting", about | {"key": key[:16], "resumed": held is not None})
        if not mine:
            raise self._refuse(who, "case_already_settled", f"{case_id} is already being settled another way.", about)
        result = tool.run(self.desk, args, key)
        with self.store.locked() as con:
            con.execute("UPDATE actions SET status='done', result=? WHERE key=?", (canonical(result), key))
            self.store.log(self.clock(), who.name, "done", about | {"key": key[:16], "result": result})
        return result

    # Refusals are logged too: what an agent tried is as useful as what it did

    def _check(self, who: Principal, tool: Tool, args: Any, about: dict) -> dict[str, Any]:
        try:
            return tool.check(self.desk, args) if tool.check else {}
        except NotAllowed as e:
            raise self._refuse(who, e.code, e.detail, about) from None

    def _need(self, who: Principal, what: str, about: dict | None = None) -> None:
        if not who.may(self.company, what):
            raise self._refuse(who, "no_permission", f"This needs {self.company}:{what}.", about or {})

    def _refuse(self, who: Principal, code: str, detail: str, about: dict) -> Refused:
        self._log(who, "refused", about | {"code": code})
        return Refused(code, detail)

    def _log(self, who: Principal, event: str, body: dict[str, Any]) -> None:
        with self.store.locked():
            self.store.log(self.clock(), who.name, event, body)
