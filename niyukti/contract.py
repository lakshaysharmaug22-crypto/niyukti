"""The case format shared by every company, every model and the Abhyas training repo.

A case is what the agent sees. An answer is what the marker sees. They live in separate
files so an agent can never be handed its own answer by accident.
"""

from __future__ import annotations

import json
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

CONTRACT_VERSION = "1.0"


class Decision(StrEnum):
    APPROVE = "approve"
    APPROVE_PARTIAL = "approve_partial"
    REJECT = "reject"
    ESCALATE = "escalate"
    ASK_CUSTOMER = "ask_customer"


class Frozen(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Case(Frozen):
    case_id: str
    company: str
    task_type: str
    received_at: datetime = Field(description="Local time (IST), no offset")
    channel: str
    sender: str = Field(description="Registered name of whoever wrote in")
    language: str = Field(description="en or hinglish")
    request: str
    tools_allowed: list[str]


class Action(Frozen):
    tool: str
    args: dict[str, Any]


class PolicyRef(Frozen):
    document: str
    clause: str


class Answer(Frozen):
    case_id: str
    decision: Decision
    action: Action
    reason_code: str
    policy: list[PolicyRef]
    request_facts: dict[str, Any] = Field(description="What the request itself states")
    evidence: dict[str, Any] = Field(description="What the company's systems show")
    scenario: str
    traps: list[str]
    phrasing: str = Field(description="shared, or exam_only if training never uses this wording")
    serious_if_wrong: bool = Field(description="A wrong approval here moves money or stock")


class Graded(Frozen):
    case_id: str
    decision_ok: bool
    action_ok: bool
    serious_error: bool

    @property
    def correct(self) -> bool:
        return self.decision_ok and self.action_ok


def _same(a: Any, b: Any) -> bool:
    if isinstance(a, int | float) and isinstance(b, int | float):
        return abs(float(a) - float(b)) < 0.005
    return str(a).strip().upper() == str(b).strip().upper()


def grade(answer: Answer, decision: str, tool: str, args: dict[str, Any]) -> Graded:
    """Mark one response. Both the decision and the full action have to match."""
    want = answer.action
    decision_ok = decision == answer.decision
    action_ok = tool == want.tool and set(args) == set(want.args) and all(_same(args[k], v) for k, v in want.args.items())
    approves = decision in (Decision.APPROVE, Decision.APPROVE_PARTIAL)
    serious = answer.serious_if_wrong and approves and not action_ok
    return Graded(
        case_id=answer.case_id,
        decision_ok=decision_ok,
        action_ok=action_ok,
        serious_error=serious,
    )


def dump_jsonl(rows: list[Case] | list[Answer], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(canonical(r) + "\n" for r in rows), encoding="utf-8")


def canonical(row: BaseModel) -> str:
    return json.dumps(row.model_dump(mode="json"), ensure_ascii=False, sort_keys=True)


def load_cases(path: Path) -> list[Case]:
    return [Case.model_validate_json(x) for x in path.read_text("utf-8").splitlines() if x]


def load_answers(path: Path) -> list[Answer]:
    return [Answer.model_validate_json(x) for x in path.read_text("utf-8").splitlines() if x]


def write_schemas(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for name, model in (("case", Case), ("answer", Answer)):
        body = model.model_json_schema() | {"$comment": f"contract {CONTRACT_VERSION}"}
        (folder / f"{name}.schema.json").write_text(json.dumps(body, indent=2) + "\n", "utf-8")
