"""How the agent reaches a customer's tools: through the gate, in this process or over MCP. Never around it."""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from niyukti.gate import Gate, Principal, Refused


@dataclass(frozen=True)
class ToolInfo:
    name: str
    about: str
    schema: dict[str, Any]
    writes: bool
    tasks: frozenset[str] = frozenset()
    decision: str = ""

    def fits(self, task: str) -> bool:
        return not self.tasks or task in self.tasks

    def concepts(self) -> dict[str, str | None]:
        """What each required argument is, in discovery's words. None where the tool does not say."""
        fields = self.schema.get("properties", {})
        return {name: fields[name].get("x-means") for name in self.schema.get("required", [])}


@dataclass(frozen=True)
class Reply:
    status: str
    result: dict[str, Any] = field(default_factory=dict)
    proposal: str | None = None


class Toolbox(Protocol):
    def tools(self) -> list[ToolInfo]: ...

    def call(self, case_id: str, tool: str, args: dict[str, Any], dry_run: bool = False) -> Reply:
        """Raises Refused, with a code the agent can act on."""
        ...


class Direct:
    """The gate in the same process. Used for scoring, where 150 cases should not wait for a network."""

    def __init__(self, gate: Gate, who: Principal) -> None:
        self.gate, self.who = gate, who

    def tools(self) -> list[ToolInfo]:
        return [
            ToolInfo(t.name, t.about, t.args.model_json_schema(), t.writes, t.tasks, t.decision)
            for t in self.gate.tools.values()
        ]

    def call(self, case_id: str, tool: str, args: dict[str, Any], dry_run: bool = False) -> Reply:
        out = self.gate.call(self.who, case_id, tool, args, dry_run)
        return Reply(out.status, out.result, out.proposal)


class OverMcp:
    """The same tools over HTTP, signed in as this agent. The MCP client renews the token when it runs out."""

    def __init__(self, url: str, client: str, secret: str, company: str) -> None:
        self.url, self.client, self.secret = url.rstrip("/"), client, secret
        self.scopes = [f"{company}:read", f"{company}:write"]

    def _ask(self, work: Callable[[Any], Awaitable[Any]]) -> Any:
        import anyio
        from mcp import Client
        from mcp.client.oauth import ClientCredentialsAuth

        async def session() -> Any:
            auth = ClientCredentialsAuth(
                f"{self.url}/mcp", issuer=self.url, client_id=self.client, client_secret=self.secret, scopes=self.scopes
            )
            async with Client(f"{self.url}/mcp", auth=auth) as mcp:
                return await work(mcp)

        return anyio.run(session)

    def tools(self) -> list[ToolInfo]:
        ours, out = {"case_id", "dry_run"}, []  # added by the gate and filled in here, so the model never sees them
        for t in self._ask(lambda mcp: mcp.list_tools()).tools:
            schema, extra = dict(t.input_schema), t.meta or {}
            schema["properties"] = {k: v for k, v in schema["properties"].items() if k not in ours}
            schema["required"] = [k for k in schema.get("required", []) if k not in ours]
            writes = not (t.annotations and t.annotations.read_only_hint)
            out.append(
                ToolInfo(
                    t.name, t.description or "", schema, writes, frozenset(extra.get("tasks", [])), extra.get("decision", "")
                )
            )
        return out

    def call(self, case_id: str, tool: str, args: dict[str, Any], dry_run: bool = False) -> Reply:
        given = {"case_id": case_id, **args} | ({"dry_run": True} if dry_run else {})
        got = self._ask(lambda mcp: mcp.call_tool(tool, given))
        if got.is_error:
            text = " ".join(getattr(c, "text", "") for c in got.content)
            m = re.search(r"\b([a-z]+(?:_[a-z]+)+): (.*)", text, re.S)
            raise Refused(m[1] if m else "tool_error", m[2] if m else text)
        body = got.structured_content or {}
        return Reply(body["status"], body.get("result", {}), body.get("proposal"))
