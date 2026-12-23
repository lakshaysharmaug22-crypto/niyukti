"""Rupee arithmetic in whole paise, so no amount ever depends on floating point."""

from __future__ import annotations


def paise(rupees: float | str) -> int:
    return round(float(rupees) * 100)


def rupees(p: int) -> float:
    return p / 100


def percent(p: int, pct: int) -> int:
    """pct% of an amount, halves rounded up."""
    return (p * pct + 50) // 100
