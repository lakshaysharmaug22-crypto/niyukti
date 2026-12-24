"""The console's own server: the same screens as the hosted demo, with a live agent behind them.

It runs on your own machine and has no sign-in of its own. Whoever can open it acts as the reviewer and the supervisor.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from anyio import CancelScope, Lock, to_thread
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from niyukti.agent.graph import Agent
from niyukti.agent.model import ModelError
from niyukti.agent.rollout import AGENT
from niyukti.agent.story import Steps, cover, tell
from niyukti.contract import Case
from niyukti.gate import Gate, Level, Principal, Refused
from niyukti.gate.trust import Trust


def create_app(gate: Gate, agent: Agent, trust: Trust, cases: list[Case], screens: Path | None = None) -> Starlette:
    reviewer = Principal("reviewer", frozenset({f"{gate.company}:read", f"{gate.company}:approve"}))
    supervisor = Principal("supervisor", frozenset({f"{gate.company}:manage"}))
    known, busy = {c.case_id: c for c in cases}, Lock()  # one case at a time: this is a demo desk

    async def events(steps: Steps) -> AsyncIterator[str]:
        async with busy:  # let go of as soon as the page is closed or another case is opened, even half way through
            try:
                while one := await to_thread.run_sync(next, steps, None):
                    yield f"data: {json.dumps(one, ensure_ascii=False)}\n\n"
            except (ModelError, Refused) as e:
                yield f"data: {json.dumps({'step': 'stopped', 'seconds': 0, 'data': {'why': str(e)}})}\n\n"
            finally:
                with CancelScope(shield=True):
                    await to_thread.run_sync(steps.close)
        yield "event: end\ndata: {}\n\n"

    def stream(steps: Steps) -> Response:
        return StreamingResponse(events(steps), media_type="text/event-stream", headers={"Cache-Control": "no-store"})

    async def listed(_: Request) -> Response:
        return JSONResponse([cover(c, gate.level(AGENT, c.task_type).name) for c in cases[:60]])

    async def work(request: Request) -> Response:
        case = known.get(request.path_params["case"])
        return stream(tell(agent, case)) if case else JSONResponse({"error": "unknown_case"}, 404)

    async def review(request: Request) -> Response:
        case, yes = request.path_params["case"], request.query_params.get("approve") == "yes"
        waiting = next((w for w in gate.waiting(reviewer) if w["case_id"] == case), None)
        if waiting is None:
            return JSONResponse({"error": "nothing_waiting"}, 409)
        try:
            gate.review(reviewer, waiting["id"], yes, request.query_params.get("note", ""))
        except Refused as e:
            return JSONResponse({"error": e.code, "detail": e.detail}, 409)
        return stream(tell(agent, None, case, {"approve": yes, "note": request.query_params.get("note", "")}))

    async def standing(_: Request) -> Response:
        return JSONResponse([trust.standing(AGENT, k).shown() for k in sorted({c.task_type for c in cases})])

    async def level(request: Request) -> Response:
        body = await request.json()
        try:
            gate.set_level(supervisor, AGENT, str(body["task"]), Level[str(body["level"])], str(body.get("why", "set by hand")))
        except (KeyError, Refused):
            return JSONResponse({"error": "bad_request"}, 400)
        return await standing(request)

    async def log(_: Request) -> Response:
        rows = gate.store.con.execute("SELECT * FROM log ORDER BY n DESC LIMIT 60").fetchall()
        return JSONResponse({"broken_at": gate.store.broken_at(), "entries": [raw(r) for r in reversed(rows)]})

    def ours(handle: Any) -> Any:
        """A page on another site can post here from the same browser, but it cannot add this header."""

        async def checked(request: Request) -> Response:
            return await handle(request) if "x-niyukti" in request.headers else JSONResponse({"error": "not_from_here"}, 403)

        return checked

    routes: list[Any] = [
        Route("/api/cases", listed),
        Route("/api/work/{case}", ours(work), methods=["POST"]),
        Route("/api/review/{case}", ours(review), methods=["POST"]),
        Route("/api/trust", standing),
        Route("/api/level", ours(level), methods=["POST"]),
        Route("/api/log", log),
    ]
    if screens and screens.exists():
        routes.append(Mount("/", StaticFiles(directory=screens, html=True)))
    # A name that someone else controls can be pointed at this machine, so only our own two are answered.
    return Starlette(routes=routes, middleware=[Middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])])


def raw(row: Any) -> dict[str, Any]:
    """An entry exactly as it was fingerprinted, so a browser can check the chain for itself."""
    r = dict(row)
    return {k: repr(r[k]) if k == "at" else r[k] for k in ("n", "at", "who", "event", "body", "prev", "hash")}
