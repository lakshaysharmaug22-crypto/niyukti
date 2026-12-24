"""What code verifies about a model's decision before anyone sees it.

None of this can tell whether a decision is right. It can tell when one is made up: words that are not in the
rule, a figure nobody can trace, an invoice the case never mentioned, an action the customer's own limits forbid.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from decimal import Decimal, InvalidOperation
from typing import Any

from .gather import plain
from .toolbox import ToolInfo

SHORTEST_QUOTE = 3  # words


def deciding(reply: dict[str, Any]) -> dict[str, Any] | None:
    return next((c for c in reply.get("checks", []) if c.get("decides")), None)


def _flat(text: str) -> str:
    return re.sub(r"[^\w%.]+", " ", text.casefold()).strip(" .")


def quote_problem(quote: str, clause: dict[str, Any]) -> str | None:
    q = _flat(quote)
    if len(q.split()) < SHORTEST_QUOTE:
        return "The quote is too short. Copy the sentence of the deciding clause that settles the case."
    if q not in _flat(clause["text"]):
        return f"The quote is not in clause {clause['clause']}. Copy its exact words: “{clause['text']}”"
    return None


def _number(value: Any) -> Decimal | None:
    try:
        return Decimal(str(value))
    except InvalidOperation:
        return None


def problems(
    reply: dict[str, Any],
    clauses: list[dict[str, Any]],
    tools: Iterable[ToolInfo],
    facts: dict[str, Any],
    evidence: dict[str, Any],
    seen: set[Decimal],
) -> list[str]:
    """Plain sentences, because the model has to read them."""
    out: list[str] = []
    settled = deciding(reply)
    if settled is None:
        return ["No check is marked as deciding. Mark the clause that settles the case."]
    clause = next((c for c in clauses if f"{c['document']} {c['clause']}" == settled["clause"]), None)
    if clause is None:
        return [f"There is no clause {settled['clause']} in force for this case."]
    if wrong := quote_problem(str(reply.get("quote", "")), clause):
        out.append(wrong)
    action = reply.get("action") or {}
    tool = next((t for t in tools if t.name == action.get("tool")), None)
    if tool is None:
        return [*out, "Choose one of the listed actions."]
    for name, value in (action.get("args") or {}).items():
        concept = tool.schema["properties"].get(name, {}).get("x-means")
        if isinstance(value, int | float) and not isinstance(value, bool):
            if _number(value) not in seen:
                out.append(f"The {name} {value} is not in the records or the sums.")
        elif concept and plain(value) not in _values(concept, facts, evidence):
            out.append(f"The {name} {value} is not in the message or the records.")
    asked, given = _number(facts.get("quantity")), _number(_granted(tool, action))
    if asked is not None and given is not None and given > asked:
        out.append(f"You are giving {given:f}, and only {asked:f} was asked for.")
    return out


def _values(concept: str, facts: dict[str, Any], evidence: dict[str, Any]) -> set[str]:
    return {plain(facts.get(concept))} | {plain(r["values"][concept]) for r in evidence["records"] if concept in r["values"]}


def _granted(tool: ToolInfo, action: dict[str, Any]) -> Any:
    """The quantity in an action, found by what the argument means and not by its name."""
    for name, field in tool.schema["properties"].items():
        if field.get("x-means") == "quantity":
            return (action.get("args") or {}).get(name)
    return None


def decision(tool: ToolInfo, action: dict[str, Any], facts: dict[str, Any]) -> str:
    """The model is not asked for what follows from the action: less than was asked for is a partial approval."""
    asked, given = _number(facts.get("quantity")), _number(_granted(tool, action))
    if tool.decision == "approve" and asked is not None and given is not None and given < asked:
        return "approve_partial"
    return tool.decision
