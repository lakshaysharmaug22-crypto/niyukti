"""How far an agent is trusted, separately for every kind of case."""

from __future__ import annotations

from enum import IntEnum


class Level(IntEnum):
    OBSERVE = 0  # writes are noted and go nowhere
    SUGGEST = 1  # staff see what it would do and do it themselves
    ACT_WITH_APPROVAL = 2  # the gate acts once a person says yes
    ACT_ALONE = 3  # the gate acts straight away
