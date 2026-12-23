"""The gate as a web service: tools over MCP for agents, a small REST desk for the people who approve."""

from __future__ import annotations

import base64
import inspect
from typing import Annotated, Any
from urllib.parse import unquote

from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.settings import AuthSettings
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import AnyHttpUrl, Field
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse

from .core import Gate, Outcome, Principal, Refused
from .levels import Level
from .signin import Issuer, Verifier, principal
from .tool import Tool


def _as_function(gate: Gate, tool: Tool) -> Any:
    """MCP reads a tool's inputs from a function signature, so each tool gets one built from its own model."""

    def run(**given: Any) -> dict[str, Any]:
        token = get_access_token()
        if token is None:
            raise ToolError("no_permission: sign in first")
        case_id, dry_run = given.pop("case_id"), given.pop("dry_run", False)
        try:
            out = gate.call(principal(token), case_id, tool.name, given, dry_run)
        except Refused as e:
            raise ToolError(str(e)) from None
        return {"status": out.status, "result": out.result} | ({"proposal": out.proposal} if out.proposal else {})

    def slot(name: str, kind: Any, default: Any = inspect.Parameter.empty) -> inspect.Parameter:
        return inspect.Parameter(name, inspect.Parameter.KEYWORD_ONLY, annotation=kind, default=default)

    slots = [slot("case_id", Annotated[str, Field(description="The case this is for")])]
    slots += [slot(n, Annotated[f.annotation, f]) for n, f in tool.args.model_fields.items()]
    if tool.writes:
        slots.append(slot("dry_run", Annotated[bool, Field(description="Show what would change and change nothing")], False))
    run.__signature__ = inspect.Signature(slots, return_annotation=dict[str, Any])  # type: ignore[attr-defined]
    run.__annotations__ = {s.name: s.annotation for s in slots} | {"return": dict[str, Any]}
    return run


def create_app(gate: Gate, issuer: Issuer, host: str = "127.0.0.1") -> Starlette:
    verifier = Verifier(issuer)
    auth = AuthSettings(
        issuer_url=AnyHttpUrl(issuer.url),
        resource_server_url=AnyHttpUrl(issuer.audience),
        required_scopes=[f"{gate.company}:read"],
        validate_token_resource=True,
    )
    server = MCPServer(name=f"niyukti-{gate.company}", token_verifier=verifier, auth=auth, log_level="WARNING")
    for tool in gate.tools.values():
        hints = ToolAnnotations(
            read_only_hint=not tool.writes, destructive_hint=tool.writes, idempotent_hint=True, open_world_hint=False
        )
        extra = {"tasks": sorted(tool.tasks), "decision": tool.decision}
        server.add_tool(_as_function(gate, tool), name=tool.name, description=tool.about, annotations=hints, meta=extra)

    def caller(request: Request) -> Principal | None:
        kind, _, value = request.headers.get("authorization", "").partition(" ")
        token = verifier.read(value) if kind.lower() == "bearer" else None
        return principal(token) if token else None

    def signed_in(work):
        async def handle(request: Request) -> JSONResponse:
            who = caller(request)
            if who is None:
                return JSONResponse({"error": "sign_in_required"}, 401, headers={"WWW-Authenticate": "Bearer"})
            try:
                return JSONResponse(await work(who, request))
            except Refused as e:
                return JSONResponse({"error": e.code, "detail": e.detail}, 403 if e.code == "no_permission" else 409)
            except (KeyError, TypeError, ValueError):
                return JSONResponse({"error": "bad_request"}, 400)

        return handle

    async def waiting(who: Principal, _: Request) -> dict:
        return {"waiting": gate.waiting(who)}

    async def review(who: Principal, request: Request) -> dict:
        body = await request.json()
        if not isinstance(body["approve"], bool):
            raise ValueError("approve must be true or false")
        out: Outcome = gate.review(who, request.path_params["proposal"], body["approve"], str(body.get("note", "")))
        return {"status": out.status, "result": out.result}

    async def level(who: Principal, request: Request) -> dict:
        body = await request.json()
        gate.set_level(who, str(body["agent"]), str(body["task"]), Level[body["level"]], str(body["why"]))
        return {"level": gate.level(str(body["agent"]), str(body["task"])).name}

    async def token(request: Request) -> JSONResponse:
        form = await request.form()
        name, secret = str(form.get("client_id", "")), str(form.get("client_secret", ""))
        kind, _, value = request.headers.get("authorization", "").partition(" ")
        if kind.lower() == "basic":
            try:
                name, _, secret = base64.b64decode(value).decode().partition(":")
            except ValueError:
                name = secret = ""
            name, secret = unquote(name), unquote(secret)
        if form.get("grant_type") != "client_credentials":
            return JSONResponse({"error": "unsupported_grant_type"}, 400)
        got = issuer.token(name, secret, str(form.get("scope", "")))
        return JSONResponse(got or {"error": "invalid_client"}, 200 if got else 401, headers={"Cache-Control": "no-store"})

    async def about(_: Request) -> JSONResponse:
        return JSONResponse(issuer.metadata())

    server.custom_route("/desk/waiting", ["GET"])(signed_in(waiting))
    server.custom_route("/desk/review/{proposal}", ["POST"])(signed_in(review))
    server.custom_route("/desk/level", ["POST"])(signed_in(level))
    server.custom_route("/token", ["POST"])(token)
    server.custom_route("/.well-known/oauth-authorization-server", ["GET"])(about)
    return server.streamable_http_app(stateless_http=True, json_response=True, host=host)
