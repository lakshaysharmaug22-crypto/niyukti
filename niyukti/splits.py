"""Which cases exist, how many, and what each group may be used for."""

from __future__ import annotations

import hashlib
import random
from collections.abc import Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class Split:
    name: str
    per_task: dict[str, int]  # company -> cases per task type
    purpose: str


SPLITS = {
    "train": Split("train", {"devdar": 500, "konkan": 500}, "Training material for Abhyas"),
    "dev": Split("dev", {"devdar": 20, "konkan": 20}, "Prompt work and threshold tuning"),
    "rollout": Split(
        "rollout",
        {"devdar": 200, "konkan": 200, "thar": 200},
        "The stream an agent works through from Observe to Act alone",
    ),
    "exam": Split(
        "exam",
        {"devdar": 50, "konkan": 50, "thar": 100},
        "Locked. Scored only to report a result",
    ),
}

# Thar is the company nobody trains or tunes on.
UNSEEN_COMPANY = "thar"


def size(split: str, company: str) -> int:
    """Cases per task type. Asking for training data from the unseen company is an error."""
    if company == UNSEEN_COMPANY and split in ("train", "dev"):
        raise ValueError(f"{company} is the unseen company: it has no {split} split")
    return SPLITS[split].per_task[company]


def rng(*key: object) -> random.Random:
    """A generator that depends only on its key, so every machine builds the same data."""
    digest = hashlib.sha256("/".join(map(str, ("niyukti-1", *key))).encode()).digest()
    return random.Random(int.from_bytes(digest[:8], "big"))


def owned(split: str, code: str) -> bool:
    """Each split owns a quarter of every number range, so no invoice or serial is in two splits."""
    return hashlib.sha256(code.encode()).digest()[0] % len(SPLITS) == list(SPLITS).index(split)


def allocate(total: int, weights: Mapping[str, float]) -> dict[str, int]:
    """Split a total across scenarios by weight, giving every scenario at least one."""
    scale = sum(weights.values())
    exact = {k: total * w / scale for k, w in weights.items()}
    out = {k: max(1, int(v)) for k, v in exact.items()}
    order = sorted(exact, key=lambda k: (-(exact[k] - int(exact[k])), k))
    i = 0
    while sum(out.values()) < total:
        out[order[i % len(order)]] += 1
        i += 1
    while sum(out.values()) > total:
        out[max(out, key=lambda k: (out[k], k))] -= 1
    return out
