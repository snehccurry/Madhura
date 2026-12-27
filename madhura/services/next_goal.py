"""Which goal to offer next: one answer for nudges, the break view and "Session complete"."""

from __future__ import annotations

import logging
import sqlite3
from typing import TYPE_CHECKING

from madhura.core import chain
from madhura.core.days import logical_date
from madhura.core.models import Outcome, PlannedTask, Session

if TYPE_CHECKING:
    from madhura.context import AppContext

__all__ = ["next_goal"]

log = logging.getLogger(__name__)


def next_goal(ctx: AppContext, session: Session | None = None) -> PlannedTask | None:
    """The goal that follows the one just finished in today's chain, else the first unfinished one.

    *session* is the session that has just ended; None looks at the last one. A last session only
    counts when it was completed today: after one that was ended early its goal is still the next.
    """
    today = ctx.today()
    try:
        goals = [t for t in ctx.repo.tasks_for_date(today) if t.id not in ctx.deleting_goals]
        if session is None:
            latest = ctx.repo.recent_sessions(1, include_abandoned=False)
            last = latest[0] if latest else None
            if (
                last is not None
                and str(last.outcome) == Outcome.COMPLETED.value
                and logical_date(last.started_at, ctx.day_start_hour()) == today
            ):
                session = last
    except sqlite3.Error:
        log.exception("Could not read today's goals")
        return None
    return chain.next_goal(goals, session.planned_task_id if session is not None else None)
