"""How often a rule promotes an agent of known quality, worked out exactly rather than simulated."""

from __future__ import annotations

from collections import defaultdict
from functools import lru_cache

from .levels import Level
from .trust import BARS, LOOKS, cautious

EASY_BAR, EASY_START = 0.90, 20


@lru_cache(maxsize=8)
def _passes(bar: float) -> frozenset[tuple[int, int]]:
    return frozenset((n, k) for n in LOOKS for k in range(n + 1) if cautious(k, n) >= bar)


def acts_alone(quality: float, cases: int = 200, easy: bool = False) -> float:
    """The chance that an agent right this share of the time ends up acting alone within so many cases.

    easy is the tempting rule: at every case from the twentieth, promote if the running average is 90% or more.
    """
    now: dict[tuple[int, int, int], float] = {(0, 0, 0): 1.0}  # level, marked, right
    top, arrived = int(Level.ACT_ALONE), 0.0
    for _ in range(cases):
        then: dict[tuple[int, int, int], float] = defaultdict(float)
        for (level, n, k), p in now.items():
            for gained, share in ((1, quality), (0, 1 - quality)):
                m, r, q = n + 1, k + gained, p * share
                if q < 1e-15:
                    continue
                if easy:
                    up, over = m >= EASY_START and r >= EASY_BAR * m, False
                else:
                    up, over = m in LOOKS and (m, r) in _passes(BARS[Level(level)]), m == LOOKS[-1]
                if up and level + 1 == top:
                    arrived += q
                elif up:
                    then[(level + 1, 0, 0)] += q
                else:
                    then[(level, 0, 0) if over else (level, m, r)] += q
        now = then
    return arrived
