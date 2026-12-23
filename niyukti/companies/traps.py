"""Loads the list of things worth asking each customer about."""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict


class Trap(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    where: str
    problem: str
    ask: str
    answer: str
    affects_cases: bool


def traps(company: str) -> list[Trap]:
    path = Path(__file__).parent / company / "traps.yaml"
    return [Trap(**row) for row in yaml.safe_load(path.read_text("utf-8"))]
