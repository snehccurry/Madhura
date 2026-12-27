"""Which goal to offer next: one answer for the plan card, the Plan page, "Session complete", the
break view and nudges.

It is **the first unfinished goal of today**, except that

* goals that were **skipped** are passed over: they stood above a goal while a block on it ran and was
  completed, or ended early with that goal ticked off. Moving a skipped goal, giving it another time
  or working on it makes it count again (``Repository.skipped_goals``), and working on it also brings
  back the skipped goals below it. A goal added or moved to the top was never skipped. When only
  skipped goals are left, the first of them is next;
* the goal **just finished** is left out in its summary, and everywhere else until that summary is
  answered: "Mark done" is ticked there, so it most likely is. Left unticked, it needs another block
  and is offered again;
* while a session runs, its goal is left out and those above it count as skipped: what comes after?

The order itself is :func:`madhura.core.chain.next_goal`.
"""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Iterable
from typing import TYPE_CHECKING

from madhura.core import chain
from madhura.core.models import Outcome, PlannedTask, Session

if TYPE_CHECKING:
    from madhura.context import AppContext

__all__ = ["SUMMARY_KEY", "next_goal"]

log = logging.getLogger(__name__)

#: kv: the session whose summary waits for an answer (``overlays.session_complete.PENDING_KEY``).
SUMMARY_KEY = "pending_complete"


def next_goal(
    ctx: AppContext, session: Session | None = None, among: Iterable[PlannedTask] | None = None, ticked: bool | None = None
) -> PlannedTask | None:
    """The goal to do next (see the module docstring), or None. *session* is the one whose summary
    asks and *ticked* its "Mark done"; with *among* (the goals with one person) only those are looked at."""
    repo, engine = ctx.repo, ctx.engine
    try:
        goals = repo.tasks_for_date(ctx.today())
        skipped = repo.skipped_goals(ticked)
        if session is not None:
            busy = session.planned_task_id
        elif engine.is_active:
            busy = engine.planned_task_id
        else:
            busy = _just_completed(ctx)
    except sqlite3.Error:
        log.exception("Could not read today's goals")
        return None
    if among is not None:
        ids = {g.id for g in among}
        goals = [g for g in goals if g.id in ids]
    return chain.next_goal(goals, skipped, busy)


def _just_completed(ctx: AppContext) -> int | None:
    """The goal of the completed block whose summary hasn't been answered yet."""
    waiting = ctx.repo.kv_get(SUMMARY_KEY)
    session = ctx.repo.get_session(waiting) if type(waiting) is int else None
    return session.planned_task_id if session is not None and session.outcome == Outcome.COMPLETED else None
