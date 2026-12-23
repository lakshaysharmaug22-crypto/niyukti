"""What a tool is. Companies describe their own; the gate knows only this shape."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict


class Args(BaseModel):
    """Arguments are strict: an unknown or mistyped one is refused, never dropped."""

    model_config = ConfigDict(extra="forbid", strict=True)


class NotAllowed(Exception):
    """The customer's own records or limits rule this action out, whoever asked for it."""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(detail)
        self.code, self.detail = code, detail


class Desk(Protocol):
    """One company's systems, open for work."""

    def close(self) -> None: ...


@dataclass(frozen=True)
class Tool:
    name: str
    about: str
    args: type[Args]
    writes: bool
    run: Callable[[Any, Any, str], dict[str, Any]]
    """(desk, args, key) -> result. A write must give the same result, once, however often one key is used."""
    check: Callable[[Any, Any], dict[str, Any]] | None = None
    """(desk, args) -> what would change. Raises NotAllowed. Used for dry runs and again just before acting."""
    tasks: frozenset[str] = frozenset()
    """The kinds of case that may use it. Empty means any."""
    decision: str = ""
    """For a write: what using it amounts to, in the words of the case format."""
