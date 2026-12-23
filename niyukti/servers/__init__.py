"""The two companies that have web services, served the way their own IT would."""

from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse

from niyukti.companies.konkan import soap
from niyukti.companies.thar import api

RATE, BURST = 5.0, 20  # Thar allows short bursts, then five requests a second


class Bucket:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self.clock, self.tokens, self.last = clock, float(BURST), clock()

    def take(self) -> float:
        """Zero if the request may go ahead, otherwise seconds to wait."""
        now = self.clock()
        self.tokens = min(BURST, self.tokens + (now - self.last) * RATE)
        self.last = now
        if self.tokens >= 1:
            self.tokens -= 1
            return 0.0
        return (1 - self.tokens) / RATE


def create_app(data: Path, split: str, clock: Callable[[], float] = time.monotonic) -> FastAPI:
    app = FastAPI(title="Niyukti company systems", docs_url=None, redoc_url=None)
    buckets: dict[str, Bucket] = {}
    # Thar has no dev split, so its dev server shows the rollout stream instead.
    thar_split = split if (data / "thar" / split).exists() else "rollout"

    @app.post("/konkan/ShipmentService")
    async def shipment(request: Request) -> Response:
        body = (await request.body()).decode("utf-8", "replace")
        status, xml = soap.handle(data / "konkan" / split / "systems", body)
        return Response(xml, status_code=status, media_type="text/xml")

    @app.get("/thar/v1/{resource}")
    async def thar(resource: str, request: Request) -> JSONResponse:
        who = request.client.host if request.client else "local"
        wait = buckets.setdefault(who, Bucket(clock)).take()
        if wait:
            return JSONResponse({"error": "rate_limited"}, 429, headers={"Retry-After": f"{wait:.2f}"})
        status, body = api.get(data / "thar" / thar_split / "systems", resource, dict(request.query_params))
        return JSONResponse(body, status)

    return app
