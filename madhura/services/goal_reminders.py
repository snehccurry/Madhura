"""GoalReminderService — reminds about planned goals when their time comes.

A goal with a time (``tasks.at``) is due at that time, or the setting ``goal_reminder_lead`` minutes
earlier. A 30 s :class:`QTimer` looks at the goals of today and tomorrow (a goal early tomorrow can be
due before the day changes). The rules are those of the habit reminders
(:mod:`madhura.services.habit_reminders`):

* **Holding** — during a focus session reminders wait until it ends, is paused or a break starts,
  also those the panel showed when it began. Those come back without another chime.
  A goal **with a person** is shown right away: someone is waiting, like an urgent habit. Quiet mode
  (and busy / away when ``nudge_when_away`` is off) holds every reminder and takes the panel down.
* **Never touches a running session** — the panel doesn't take the focus, and *Start* is only offered
  (and only works) while no session is running.
* **Lateness cap** — a goal first noticed more than two hours after its time isn't reminded.
* **Planned or changed after its time** — not reminded: the user is looking at it right now. Planned
  less than the lead time ahead → reminded at the time itself.
* **Already on it** — a session on the goal that runs, or ran, at reminder time is the answer.
* **Later** — "10 min later" and closing the panel both wait :data:`LATER_MINUTES`, at most
  :data:`MAX_LATER` times for one planned time. After that only Start and Done are left, and closing
  ends it. Kept in kv ``'goal_reminder_later'`` as ``{goal id: {until, count, plan}}``.
* **Strict mode** — no "later" and no closing; the chime repeats like for habits, there is no
  lateness cap, and "Tomorrow" moves the goal on purpose.

The setting ``goal_reminders`` turns all of it off.
"""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Iterable
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QObject, QTimer, Signal

from madhura.core import chain
from madhura.core.habits import LATENESS_CAP_MINUTES, lateness_label
from madhura.core.models import PlannedTask, from_iso, to_date_str, to_iso
from madhura.core.timefmt import fmt_time
from madhura.services.attention import holds_nudges
from madhura.services.habit_reminders import CHECK_INTERVAL_MS, STARTUP_DELAY_MS, STRICT_REPEAT_SECONDS

if TYPE_CHECKING:
    from madhura.context import AppContext
    from madhura.ui.overlays.goal_reminder_popup import GoalItem, GoalReminderPopup

__all__ = ["GoalReminderService", "LATER_KEY", "LATER_MINUTES", "MAX_LATER"]

log = logging.getLogger(__name__)

LATER_KEY = "goal_reminder_later"
#: "10 min later".
LATER_MINUTES = 10
#: How often one planned time can be put off.
MAX_LATER = 3


def _plan(goal: PlannedTask) -> str:
    """The planned moment of *goal* as one word: a new day or time is a new plan."""
    return f"{to_date_str(goal.plan_date)} {goal.at}"


class GoalReminderService(QObject):
    """Reminds about planned goals (``ctx.goal_reminders``)."""

    #: Emitted whenever the held/shown goals change (tests, diagnostics).
    reminders_changed = Signal()

    def __init__(self, ctx: AppContext, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        #: Goals waiting for a better moment / listed in the panel, in due order.
        self._held: list[int] = []
        self._shown: list[int] = []
        #: Held goals the panel showed (and chimed for) before a session took it down.
        self._heard: set[int] = set()
        #: goal id → True when it isn't reminded (noticed too late, or planned after its time).
        self._skip: dict[int, bool] = {}
        #: Goals planned inside the lead time: reminded at the time itself.
        self._exact: set[int] = set()
        self._plans: dict[int, str] = {}
        #: The day :attr:`_plans` was read for; on another day everything is read afresh.
        self._plans_day: date | None = None
        self._later: dict[int, dict[str, Any]] = self._load_later()
        self._closing_quietly = False
        self._last_chime: float | None = None
        self.popup: GoalReminderPopup | None = None

        self._timer = QTimer(self)
        self._timer.setInterval(CHECK_INTERVAL_MS)
        self._timer.timeout.connect(self.check)
        self._timer.start()
        self._soon = QTimer(self)
        self._soon.setSingleShot(True)
        self._soon.timeout.connect(self.check)
        self._soon.start(STARTUP_DELAY_MS)

        ctx.engine.state_changed.connect(self._on_engine_state)
        ctx.events.day_changed.connect(self.check)
        ctx.events.data_changed.connect(self._on_data_changed)
        ctx.attention.changed.connect(lambda _state: self._refresh())

    # ================================================================== public API

    @property
    def enabled(self) -> bool:
        """The setting "Remind me about planned goals"."""
        return bool(self._ctx.settings.get("goal_reminders"))

    @property
    def strict(self) -> bool:
        """True in strict mode: no putting off, no closing, repeating chime."""
        return self._ctx.settings.get("nudge_mode") == "strict"

    def held_ids(self) -> list[int]:
        """Goals that are due but wait for a better moment."""
        return list(self._held)

    def shown_ids(self) -> list[int]:
        """Goals listed in the panel."""
        return list(self._shown)

    def later_count(self, goal_id: int) -> int:
        """How often the goal's current time was put off."""
        entry = self._later.get(int(goal_id))
        return int(entry["count"]) if entry else 0

    def stop(self) -> None:
        """Stop the timers (shutdown)."""
        self._timer.stop()
        self._soon.stop()

    def reset(self) -> None:
        """Forget everything and close the panel (data reset)."""
        self._held.clear()
        self._shown.clear()
        self._heard.clear()
        self._skip.clear()
        self._exact.clear()
        self._plans.clear()
        self._plans_day = None
        self._later.clear()
        self._save_later()
        self._close_popup_quietly()
        self.reminders_changed.emit()

    def check(self) -> list[int]:
        """Look at every planned goal now; returns the ids that newly became due."""
        if self._ctx.repo.closed:
            return []
        try:
            return self._check()
        except sqlite3.Error:
            log.exception("Goal reminder check failed")
            return []

    def start(self, goal_id: int) -> int | None:
        """Start a session on the goal. Does nothing while a session is running."""
        ctx = self._ctx
        goal = ctx.repo.get_task(int(goal_id))
        if goal is None or goal.done or ctx.engine.is_active:
            return None
        self._drop(goal.id)
        return ctx.engine.start(goal.title, goal.minutes, goal.project, planned_task_id=goal.id)

    def finish(self, goal_id: int) -> None:
        """Tick the goal off."""
        ctx = self._ctx
        self._drop(int(goal_id))
        ctx.repo.set_task_done(int(goal_id), True, at=ctx.clock.now().replace(microsecond=0))
        ctx.events.data_changed.emit("tasks")

    def later(self, goal_id: int, minutes: int = LATER_MINUTES) -> bool:
        """Remind again in *minutes* (persisted). Refused in strict mode and after
        :data:`MAX_LATER` times; the goal then isn't reminded again at this time."""
        if self.strict:
            log.info("Strict mode: putting a goal reminder off refused")
            return False
        ctx = self._ctx
        goal = ctx.repo.get_task(int(goal_id))
        self._drop(int(goal_id))
        if goal is None:
            return False
        count = self.later_count(goal.id) + 1
        until = ctx.clock.now().replace(microsecond=0) + timedelta(minutes=int(minutes))
        self._later[goal.id] = {"until": until, "count": count, "plan": _plan(goal)}
        self._save_later()
        self.reminders_changed.emit()
        return count <= MAX_LATER

    def to_tomorrow(self, goal_id: int) -> None:
        """Move the goal to tomorrow (the strict mode answer to "not now"). A goal reminded on the
        evening before goes to the day after its own."""
        ctx = self._ctx
        self._drop(int(goal_id))
        goal = ctx.repo.get_task(int(goal_id))
        if goal is None:
            return
        ctx.repo.place_task(goal.id, max(goal.plan_date, ctx.today()) + timedelta(days=1))
        ctx.events.data_changed.emit("tasks")

    # ================================================================== evaluation

    def _planned(self) -> dict[int, PlannedTask]:
        """Unfinished goals with a time, today's and tomorrow's ({} when reminders are off)."""
        if not self.enabled:
            return {}
        today = self._ctx.today()
        goals = self._ctx.repo.tasks_between(today, today + timedelta(days=1))
        return {g.id: g for g in goals if g.at and not g.done}

    def _due_at(self, goal: PlannedTask) -> datetime:
        due = chain.due_at(goal, self._ctx.day_start_hour())
        assert due is not None  # _planned() only keeps goals with a time
        return due

    def _remind_at(self, goal: PlannedTask) -> datetime:
        lead = 0 if goal.id in self._exact else int(self._ctx.settings.get("goal_reminder_lead"))
        return self._due_at(goal) - timedelta(minutes=lead)

    def _track_plans(self, goals: dict[int, PlannedTask], now: datetime) -> None:
        """Notice goals planned, moved or re-timed while Madhura runs."""
        today = self._ctx.today()
        fresh = {gid: _plan(g) for gid, g in goals.items()}
        same_day = self._plans_day == today
        if same_day:
            for gid, plan in fresh.items():
                if self._plans.get(gid) == plan:
                    continue
                self._drop(gid)
                self._skip.pop(gid, None)
                self._exact.discard(gid)
                if now >= self._due_at(goals[gid]):
                    self._skip[gid] = True
                elif now >= self._remind_at(goals[gid]):
                    self._exact.add(gid)
        self._skip = {gid: v for gid, v in self._skip.items() if gid in goals}
        self._exact &= set(goals)
        if self.enabled:
            self._plans, self._plans_day = fresh, today
            stale = [gid for gid, entry in self._later.items() if fresh.get(gid) != entry["plan"]]
            for gid in stale:
                del self._later[gid]
            if stale:
                self._save_later()
        else:
            self._plans_day = None  # read afresh when they are turned on again

    def _worked_on(self, goals: Iterable[PlannedTask], now: datetime) -> set[int]:
        """Goals with a session that is running, or ended after the reminder was due."""
        by_id = {g.id: g for g in goals}
        if not by_id:
            return set()
        engine = self._ctx.engine
        found = {engine.planned_task_id} if engine.is_active and engine.planned_task_id is not None else set()
        start, end = self._ctx.day_bounds(self._ctx.today())
        for s in self._ctx.repo.sessions_between(start, end):  # the finished ones that count
            goal = by_id.get(s.planned_task_id) if s.planned_task_id is not None else None
            if goal is not None and (s.ended_at or now) >= self._remind_at(goal):
                found.add(goal.id)
        return found

    def _check(self) -> list[int]:
        now = self._ctx.clock.now()
        strict = self.strict
        goals = self._planned()
        self._track_plans(goals, now)
        due = sorted((g for g in goals.values() if now >= self._remind_at(g)), key=self._due_at)
        busy_with = self._worked_on(due, now)
        ready: list[int] = []
        for goal in due:
            if goal.id in busy_with:
                continue
            if goal.id not in self._skip:
                self._skip[goal.id] = now - self._due_at(goal) > timedelta(minutes=LATENESS_CAP_MINUTES)
            if strict or not (self._skip[goal.id] or self._waits(goal.id, now)):
                ready.append(goal.id)
        for listed in (self._held, self._shown):
            listed[:] = [gid for gid in listed if gid in ready]
        self._heard.intersection_update(self._held)
        new = [gid for gid in ready if gid not in self._held and gid not in self._shown]
        self._held += new
        self._deliver(goals, now)
        self._repeat_chime()
        if new:
            self.reminders_changed.emit()
        return new

    def _waits(self, goal_id: int, now: datetime) -> bool:
        """Put off for now, or for good."""
        entry = self._later.get(goal_id)
        return entry is not None and (now < entry["until"] or int(entry["count"]) > MAX_LATER)

    def _drop(self, goal_id: int) -> None:
        for listed in (self._held, self._shown):
            if goal_id in listed:
                listed.remove(goal_id)

    # ================================================================== delivery

    def _holding_all(self) -> bool:
        ctx = self._ctx
        try:
            return holds_nudges(ctx.attention.state(), bool(ctx.settings.get("nudge_when_away")))
        except Exception:  # noqa: BLE001 - attention probing must never break reminders
            log.debug("attention.state() failed", exc_info=True)
            return False

    def _deliver(self, goals: dict[int, PlannedTask], now: datetime) -> None:
        if self._holding_all():
            if self._shown:
                # Quiet / presenting / away: take the panel down without putting anything off.
                self._held = self._shown + self._held
                self._shown = []
                self.reminders_changed.emit()
            self._close_popup_quietly()
            return
        focus = str(self._ctx.engine.state) == "focus"
        if focus and any(goals[gid].person is None for gid in self._shown):
            # A block began while the panel was open: these wait like the ones that come due in it.
            waiting = [gid for gid in self._shown if goals[gid].person is None]
            self._held = waiting + self._held
            self._heard.update(waiting)
            self._shown = [gid for gid in self._shown if goals[gid].person is not None]
            self.reminders_changed.emit()
        ready = [gid for gid in self._held if gid in goals and (not focus or goals[gid].person)]
        news = any(gid not in self._heard for gid in ready)
        if ready:
            self._held = [gid for gid in self._held if gid not in ready]
            self._shown += ready
            self._heard.difference_update(ready)
            self.reminders_changed.emit()
        self._sync_popup(goals, now, play=news)

    def _refresh(self) -> None:
        """Deliver what was held, or bring the panel up to date."""
        if self._ctx.repo.closed or not (self._held or self._shown):
            return
        self.check()

    def _item(self, goal: PlannedTask, now: datetime) -> GoalItem:
        from madhura.ui.overlays.goal_reminder_popup import GoalItem

        due = self._due_at(goal)
        minutes = int((now - due).total_seconds() // 60)  # negative before its time
        return GoalItem(
            goal=goal,
            when=fmt_time(due, self._ctx.use_24h()),
            label=f"In {-minutes} min" if minutes < 0 else lateness_label(minutes),
            minutes_late=max(0, minutes),
            can_start=not self._ctx.engine.is_active,
            can_wait=self.later_count(goal.id) < MAX_LATER,
        )

    def _sync_popup(self, goals: dict[int, PlannedTask], now: datetime, *, play: bool) -> None:
        shown = sorted((goals[gid] for gid in self._shown if gid in goals), key=self._due_at)
        popup = self.popup
        if not shown:
            if popup is not None and not popup.is_confirming():
                self._close_popup_quietly()
            return
        if popup is None:
            popup = self._make_popup()
        popup.set_items([self._item(g, now) for g in shown])
        if not popup.is_open() or popup.is_closing():
            # Re-presenting interrupts a quiet exit animation, whose ``closed`` then never comes.
            self._closing_quietly = False
            popup.present()
        if play:
            self._chime()

    def _chime(self) -> None:
        self._last_chime = self._ctx.clock.time()
        try:
            self._ctx.sound.play("habit")
        except Exception:  # noqa: BLE001 - sound must never break reminders
            log.debug("Reminder sound failed", exc_info=True)

    def _repeat_chime(self) -> None:
        """Strict mode: chime again while the panel waits for an answer."""
        popup = self.popup
        if not self.strict or not self._shown or popup is None or not popup.is_open() or popup.is_confirming():
            return
        if self._last_chime is None or self._ctx.clock.time() - self._last_chime >= STRICT_REPEAT_SECONDS:
            self._chime()

    def _make_popup(self) -> GoalReminderPopup:
        from madhura.ui.overlays.goal_reminder_popup import GoalReminderPopup

        popup = GoalReminderPopup(self._ctx)
        popup.actioned.connect(self._on_popup_action)
        popup.open_requested.connect(self._on_open_requested)
        popup.closed.connect(self._on_popup_closed)
        self.popup = popup
        return popup

    def _close_popup_quietly(self) -> None:
        popup = self.popup
        if popup is None or not popup.is_open():
            return
        self._closing_quietly = True
        try:
            popup.dismiss()
        finally:
            if not popup.is_open():
                self._closing_quietly = False

    # ================================================================== panel actions

    def _on_popup_action(self, goal_id: int, action: str) -> None:
        ctx = self._ctx
        if ctx.repo.closed:
            return
        goal_id = int(goal_id)
        goal = ctx.repo.get_task(goal_id)
        alone = self._shown == [goal_id]
        if action == "start":
            self.start(goal_id)
        elif action == "done":
            self.finish(goal_id)
        elif action == "tomorrow":
            self.to_tomorrow(goal_id)
        else:
            self.later(goal_id)
        popup = self.popup
        if popup is not None and action == "done" and alone and goal is not None:
            title = goal.title if len(goal.title) <= 60 else goal.title[:59].rstrip() + "…"
            popup.show_confirmation(f"{title}: done")
            return
        self._sync_popup(self._planned(), ctx.clock.now(), play=False)

    def _on_open_requested(self) -> None:
        window = self._ctx.window
        if window is not None:
            window.show_main("plan", activate=True)

    def _on_popup_closed(self) -> None:
        if self._closing_quietly:
            self._closing_quietly = False
            return
        ctx = self._ctx
        if not self._shown or ctx.repo.closed or ctx.flags.get("quitting") or ctx.flags.get("shut_down"):
            self._shown.clear()
            return
        if self.strict:
            self._shown.clear()  # closing is not an answer: the next check shows them again
            self._soon.start(0)
            return
        for goal_id in list(self._shown):
            self.later(goal_id)

    # ================================================================== signal handlers

    def _on_engine_state(self, _state: str) -> None:
        self._refresh()

    def _on_data_changed(self, kind: str) -> None:
        if kind in ("tasks", "sessions", "settings", "all"):
            self._soon.start(0)

    # ================================================================== persistence

    def _load_later(self) -> dict[int, dict[str, Any]]:
        try:
            raw = self._ctx.repo.kv_get(LATER_KEY, {})
        except sqlite3.Error:
            return {}
        out: dict[int, dict[str, Any]] = {}
        for key, value in raw.items() if isinstance(raw, dict) else ():
            try:
                until = from_iso(value["until"])
                if until is not None:
                    out[int(key)] = {"until": until, "count": int(value["count"]), "plan": str(value["plan"])}
            except (KeyError, TypeError, ValueError):
                continue
        return out

    def _save_later(self) -> None:
        payload = {str(gid): {**entry, "until": to_iso(entry["until"])} for gid, entry in self._later.items()}
        try:
            if not self._ctx.repo.closed:
                self._ctx.repo.kv_set(LATER_KEY, payload or None)
        except sqlite3.Error:
            log.exception("Could not save the goal reminders that were put off")
