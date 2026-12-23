"""The companies Niyukti gets posted to."""

from __future__ import annotations

from importlib import import_module
from types import ModuleType

NAMES = ("devdar", "konkan", "thar")


def load(name: str) -> ModuleType:
    """Each company exposes TASKS, TOOLS, build(split, folder) and solve(folder, case, facts)."""
    if name not in NAMES:
        raise ValueError(f"unknown company {name!r}, expected one of {', '.join(NAMES)}")
    return import_module(f"niyukti.companies.{name}")
