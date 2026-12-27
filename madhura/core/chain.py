"""The chain of goals: how the goals of a day follow one another (no Qt, no database).

A goal is a :class:`~madhura.core.models.PlannedTask`. One rule decides the order of a day:

* **goals with a time are always in time order**, counted from the start of the user's day (with a
  day that starts at 4, 01:00 comes after 23:00);
* **goals without a time stay where the user put them.**

So a goal with a time can only be placed between its earlier and its later neighbours: asked for any
other place, it takes the nearest one that keeps the times in order (:func:`slot`). A goal without a
time goes exactly where it is dropped. :func:`order` applies the same rule to rows that were stored
in some other order (added from Up next, moved from another day, or the day start changed).

A second rule decides what comes next (:func:`next_goal`): the first unfinished goal, passing over
goals that were *skipped*. A goal is skipped when a focus block runs on one below it
(:func:`open_above`) and gets that goal done, until it is moved or the user goes back to it or to one
above it (``Repository.skipped_goals``).
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Sequence
from datetime import date, datetime, time, timedelta

from madhura.core.models import PlannedTask

__all__ = [
    "DEFAULT_DAY_START",
    "clashes",
    "day_minute",
    "due_at",
    "next_goal",
    "open_above",
    "order",
    "place_above",
    "planned_minutes",
    "slot",
]

#: Used when nobody says when the day starts (the default of the ``day_start_hour`` setting).
DEFAULT_DAY_START = 4


def _clock_minutes(at: str | None) -> int | None:
    """Minutes after midnight of "HH:MM" (None without a usable time)."""
    try:
        hour, _sep, minute = str(at or "").partition(":")
        h, m = int(hour), int(minute)
    except ValueError:
        return None
    return h * 60 + m if 0 <= h <= 23 and 0 <= m <= 59 else None


def day_minute(at: str | None, day_start_hour: int = DEFAULT_DAY_START) -> int | None:
    """Minutes from the start of the user's day to *at* (None without a time)."""
    minutes = _clock_minutes(at)
    return None if minutes is None else (minutes - int(day_start_hour) * 60) % (24 * 60)


def due_at(goal: PlannedTask, day_start_hour: int = DEFAULT_DAY_START) -> datetime | None:
    """The clock time *goal* is planned for (None without a time). A time before the day start
    belongs to the night that ends the day, so it falls on the next calendar date."""
    minutes = _clock_minutes(goal.at)
    if minutes is None:
        return None
    d: date = goal.plan_date
    if minutes < int(day_start_hour) * 60:
        d = d + timedelta(days=1)
    return datetime.combine(d, time(minutes // 60, minutes % 60))


def slot(goals: Sequence[PlannedTask], at: str | None, index: int | None = None, day_start_hour: int = DEFAULT_DAY_START) -> int:
    """Where a goal planned for *at* goes in *goals* (a day in chain order, without that goal)
    when it is asked to go to *index* (None = the end)."""
    n = len(goals)
    wanted = n if index is None else max(0, min(n, int(index)))
    minute = day_minute(at, day_start_hour)
    if minute is None:
        return wanted
    low, high = 0, n
    for i, goal in enumerate(goals):
        other = day_minute(goal.at, day_start_hour)
        if other is None:
            continue
        if other <= minute:
            low = i + 1
        else:
            high = min(high, i)
    return max(low, min(high, wanted)) if low <= high else low


def order(goals: Iterable[PlannedTask], day_start_hour: int = DEFAULT_DAY_START) -> list[PlannedTask]:
    """One day's *goals* (by stored position) in chain order. Nothing moves when the times are
    already in order; a time that comes too late in the list goes right before the first later one."""
    chain: list[PlannedTask] = []
    for goal in goals:
        chain.insert(slot(chain, goal.at, None, day_start_hour), goal)
    return chain


def place_above(ids: Sequence[int], before_id: int | None, index: int) -> int:
    """Where a new goal goes that was asked for right above *before_id* (None = at the end) of a day
    that now holds *ids*. *index* was its place then: it counts when that goal has left the day."""
    if before_id is None:
        return len(ids)
    return ids.index(before_id) if before_id in ids else min(index, len(ids))


def clashes(goals: Iterable[PlannedTask], day_start_hour: int = DEFAULT_DAY_START) -> dict[int, PlannedTask]:
    """Unfinished goals of one day whose time overlaps an earlier one: ``{goal id: the earlier goal}``.
    A goal that starts the minute another one ends doesn't clash."""
    timed = [(m, g) for g in goals if not g.done and (m := day_minute(g.at, day_start_hour)) is not None]
    timed.sort(key=lambda pair: pair[0])
    found: dict[int, PlannedTask] = {}
    busy_until, holder = -1, None
    for start, goal in timed:
        if holder is not None and start < busy_until:
            found[goal.id] = holder
        end = start + max(1, int(goal.minutes))
        if holder is None or end > busy_until:
            busy_until, holder = end, goal
    return found


def planned_minutes(goals: Iterable[PlannedTask]) -> int:
    """Minutes planned for *goals*, finished ones included."""
    return sum(max(0, int(g.minutes)) for g in goals)


def open_above(goals: Sequence[PlannedTask], goal_id: int | None) -> set[int]:
    """The unfinished goals above *goal_id*: those the user skips by working on it."""
    ids = [g.id for g in goals]
    return {g.id for g in goals[: ids.index(goal_id)] if not g.done} if goal_id in ids else set()


def next_goal(goals: Sequence[PlannedTask], skipped: Collection[int] = (), busy_id: int | None = None) -> PlannedTask | None:
    """The goal to do next: the first unfinished one that is not in *skipped*, else the first
    unfinished one. *busy_id* is a goal that is being worked on, or was a moment ago: never that one."""
    left = [g for g in goals if not g.done and g.id != busy_id]
    return next((g for g in left if g.id not in skipped), left[0] if left else None)
