"""Rest budget for strict mode. Pure logic, no Qt.

Rest is logged time away from work that the user chose: the strict nudge's *Log rest* and the
ordinary *Break* after a session both count. Strict mode keeps rest honest with three limits:

* a **daily budget** (``rest_budget_minutes``): rest already taken today is subtracted;
* a **longest single rest** (``rest_max_minutes``);
* at most :data:`MAX_RESTS_IN_A_ROW` rests without a focus block in between.

The log lives in kv ``rest_log`` as ``{"YYYY-MM-DD": [{"at", "label", "planned", "taken"}]}``
(``taken`` is None while the rest is running), keyed by logical date.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

__all__ = [
    "REST_LABEL",
    "REST_LABELS",
    "REST_CHOICES",
    "MAX_RESTS_IN_A_ROW",
    "MIN_REST_SECONDS",
    "KEEP_DAYS",
    "used_seconds",
    "rest_choices",
    "rest_block_reason",
]

#: Label of a rest logged from the strict nudge.
REST_LABEL = "Rest"
#: Break labels that count as rest ("Lunch", "Meeting" and "Admin" don't).
REST_LABELS = ("Break", REST_LABEL)
#: Rest lengths the strict nudge offers (minutes), before the limits trim them.
REST_CHOICES = (5, 10, 15, 20, 30)
#: Rests allowed back to back before a focus block is required.
MAX_RESTS_IN_A_ROW = 2
#: Less budget than this left counts as none.
MIN_REST_SECONDS = 60
#: Days of rest log kept in kv.
KEEP_DAYS = 14


def used_seconds(entries: Iterable[Mapping[str, Any]], running_elapsed: float | None = None) -> float:
    """Rest seconds used by a day's *entries*. An entry still running (``taken`` None) counts
    *running_elapsed* when given, otherwise its planned length."""
    total = 0.0
    for entry in entries:
        taken = entry.get("taken")
        if isinstance(taken, (int, float)) and not isinstance(taken, bool):
            total += max(0.0, float(taken))
            continue
        if running_elapsed is not None:
            total += max(0.0, float(running_elapsed))
        else:
            planned = entry.get("planned")
            if isinstance(planned, (int, float)) and not isinstance(planned, bool):
                total += max(0.0, float(planned))
    return total


def rest_choices(left_seconds: float, max_minutes: int, choices: Iterable[int] = REST_CHOICES) -> list[int]:
    """Rest lengths (minutes) that fit both the budget left and the single-rest maximum.

    When the budget left is smaller than the shortest choice but at least a minute, the remaining
    whole minutes are offered on their own (so the last bit of budget can still be used).
    """
    cap_minutes = min(float(max_minutes), max(0.0, float(left_seconds)) / 60.0)
    if cap_minutes * 60.0 < MIN_REST_SECONDS:
        return []
    fitting = [int(m) for m in choices if int(m) <= cap_minutes]
    if fitting:
        return fitting
    return [int(cap_minutes)]


def rest_block_reason(left_seconds: float, rests_in_a_row: int, budget_minutes: int) -> str | None:
    """Why rest can't be logged right now (None when it can)."""
    if int(budget_minutes) <= 0:
        return "Rest is turned off in strict mode. Plan a block."
    if float(left_seconds) < MIN_REST_SECONDS:
        return "You've used today's rest budget. Plan a block."
    if int(rests_in_a_row) >= MAX_RESTS_IN_A_ROW:
        return "You've rested twice in a row. Do one block first."
    return None
