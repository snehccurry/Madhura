"""ConnectorService: does what a connected AI app (Claude, Codex) asks, inside the running app.

Calls arrive on the GUI thread through the single-instance pipe (``guard.call_handler``), so the
rules are the ones the pages follow: same repository, same engine, and ``data_changed`` refreshes
every open view. Nothing is answered until the user switched the connector on in Settings.
"""

from __future__ import annotations

import json
import logging
import re
import sqlite3
from collections.abc import Callable, Iterable, Mapping
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any

from madhura.connector.catalog import TOOL_NAMES, WEEKDAY_NAMES
from madhura.core import analytics
from madhura.core import habits as hcore
from madhura.core.days import ALL_DAYS, date_range, is_work_day
from madhura.core.models import FEAR_MAX, Habit, PlannedTask, clean_fear, clean_time, from_date_str, to_date_str

if TYPE_CHECKING:
    from madhura.context import AppContext

__all__ = ["ConnectorService", "client_label", "SWITCHED_OFF"]

log = logging.getLogger(__name__)

SWITCHED_OFF = "The connection is switched off. The user can switch it on in Madhura: Settings → Connections."
_BUSY = "Madhura couldn't save that right now. Try again in a moment."

_TITLE_MAX, _NAME_MAX, _SHORT_MAX, _TEXT_MAX = 200, 80, 60, 300
_MINUTES_MIN, _MINUTES_MAX = 5, 480
_BREAK_MAX = 240
#: How far away a planned day may be.
_FAR_DAYS = 366 * 2
_RUNNING = ("focus", "paused")


class _Refused(Exception):
    """A call that can't be done; the message goes to the AI app."""


def client_label(name: str) -> str:
    """How the app that asked is named on screen: "Claude", "Codex" or its own name."""
    lower = name.lower()
    if "claude" in lower:
        return "Claude"
    if "codex" in lower or "openai" in lower or "chatgpt" in lower:
        return "Codex"
    clean = re.sub(r"[^\w .-]", "", name).strip()[:30]
    return clean or "Your AI app"


# =========================================================================== arguments


def _text(args: Mapping[str, Any], key: str, limit: int, *, required: bool = False) -> str | None:
    value = args.get(key)
    if value is None:
        if required:
            raise _Refused(f"{key} is missing.")
        return None
    if not isinstance(value, str):
        raise _Refused(f"{key} must be text.")
    text = " ".join(value.split())
    if required and not text:
        raise _Refused(f"{key} can't be empty.")
    if len(text) > limit:
        raise _Refused(f"{key} is too long (at most {limit} characters).")
    return text


def _whole(args: Mapping[str, Any], key: str, low: int, high: int, *, required: bool = False) -> int | None:
    value = args.get(key)
    if value is None:
        if required:
            raise _Refused(f"{key} is missing.")
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != int(value):
        raise _Refused(f"{key} must be a whole number.")
    if not low <= int(value) <= high:
        raise _Refused(f"{key} must be between {low} and {high}.")
    return int(value)


def _flag(args: Mapping[str, Any], key: str) -> bool | None:
    value = args.get(key)
    if value is not None and not isinstance(value, bool):
        raise _Refused(f"{key} must be true or false.")
    return value


def _at(args: Mapping[str, Any]) -> str | None:
    value = args.get("time")
    try:
        return clean_time(value)
    except ValueError:
        raise _Refused('time must be 24-hour "HH:MM", such as "09:30".') from None


def _minutes(seconds: float) -> int:
    return int(round(max(0.0, seconds) / 60))


def _filled(**values: Any) -> dict[str, Any]:
    """The values worth sending: without None, "" and empty lists."""
    return {k: v for k, v in values.items() if v is not None and v != "" and v != []}


# =========================================================================== service


class ConnectorService:
    """Runs the tools of :mod:`madhura.connector.catalog` against an :class:`AppContext`."""

    def __init__(self, ctx: AppContext) -> None:
        self._ctx = ctx
        self._tools: dict[str, Callable[[Mapping[str, Any]], Any]] = {
            name: getattr(self, f"_{name}") for name in TOOL_NAMES
        }
        self._client = ""

    # ------------------------------------------------------------------ entry point
    def handle(self, request: str) -> str:
        """Answer one call: JSON ``{"tool", "arguments", "client"}`` in, ``{"ok", "result" | "error"}`` out."""
        try:
            message = json.loads(request)
        except (ValueError, RecursionError):
            message = None
        if not isinstance(message, dict) or not isinstance(message.get("arguments", {}), dict):
            return self._reply(error="Madhura didn't understand that call.")
        name = message.get("tool")
        tool = self._tools.get(name) if isinstance(name, str) else None
        if tool is None:
            return self._reply(error="This version of Madhura doesn't know that. Ask the user to update Madhura.")
        if not self._ctx.settings.get("connector_enabled"):
            return self._reply(error=SWITCHED_OFF)
        self._client = client_label(str(message.get("client") or ""))
        try:
            return self._reply(result=tool(message.get("arguments") or {}))
        except _Refused as exc:
            return self._reply(error=str(exc))
        except sqlite3.Error:
            log.exception("Connector call %s failed", name)
            return self._reply(error=_BUSY)

    @staticmethod
    def _reply(result: Any = None, error: str | None = None) -> str:
        return json.dumps({"ok": error is None, "result": result} if error is None else {"ok": False, "error": error})

    def _changed(self, kind: str, what: str | None = None) -> None:
        """Refresh the open views, and tell the user who did what."""
        self._ctx.events.data_changed.emit(kind)
        if what:
            self._tell(what)

    def _tell(self, what: str, kind: str = "info") -> None:
        self._ctx.events.toast.emit(f"{self._client} {what}", kind)

    def _goals(self, tasks: Iterable[PlannedTask]) -> list[PlannedTask]:
        """*tasks* without the ones the user just deleted (their Undo is still open)."""
        return [t for t in tasks if t.id not in self._ctx.deleting_goals]

    # ------------------------------------------------------------------ lookups
    def _day(self, args: Mapping[str, Any]) -> date:
        today = self._ctx.today()
        value = args.get("date")
        if value is None or value == "":
            return today
        word = str(value).strip().lower()
        if word in ("today", "tomorrow", "yesterday"):
            return today + timedelta(days=("yesterday", "today", "tomorrow").index(word) - 1)
        try:
            d = from_date_str(word)
        except ValueError:
            d = None
        if d is None:
            raise _Refused('date must be "today", "tomorrow" or YYYY-MM-DD.')
        if abs((d - today).days) > _FAR_DAYS:
            raise _Refused("That date is too far away.")
        return d

    def _goal(self, args: Mapping[str, Any], key: str = "id") -> PlannedTask:
        goal_id = _whole(args, key, 1, 2**53, required=True)
        task = self._ctx.repo.get_task(goal_id or 0)
        if task is None or not self._goals([task]):
            raise _Refused(f"There is no goal {goal_id}. Call get_day for the current ids.")
        return task

    def _habit(self, args: Mapping[str, Any]) -> Habit:
        habit_id = _whole(args, "id", 1, 2**53, required=True)
        habit = self._ctx.repo.get_habit(habit_id or 0)
        if habit is None:
            raise _Refused(f"There is no habit {habit_id}. Call get_day for the current ids.")
        return habit

    # ------------------------------------------------------------------ shapes
    def _goal_out(self, t: PlannedTask, *, with_date: bool = False) -> dict[str, Any]:
        return {
            "id": t.id,
            "title": t.title,
            **_filled(
                date=to_date_str(t.plan_date) if with_date else None,
                time=t.at,
                person=t.person,
                project=t.project,
                what_if_i_dont=t.fear,
            ),
            "minutes": t.minutes,
            "done": t.done,
        }

    def _habit_out(self, h: Habit, d: date, logs: Mapping[int, Any], auto_done: bool) -> dict[str, Any]:
        log_ = logs.get(h.id)
        status = str(getattr(log_.status, "value", log_.status)) if log_ is not None else ("done" if auto_done else "not_done")
        return {
            "id": h.id,
            "name": h.name,
            "status": status,
            **_filled(time=h.time, cue=h.cue, what_if_i_dont=h.fear),
            "days": hcore.days_label(h.days),
            "reminds": bool(h.reminder and h.time),
        }

    def _session_out(self) -> dict[str, Any]:
        engine = self._ctx.engine
        state = str(engine.state)
        out: dict[str, Any] = {"state": {"focus": "focusing", "idle": "nothing running"}.get(state, state)}
        if state in _RUNNING:
            out |= {
                "title": engine.task,
                "minutes": _minutes(engine.planned_seconds),
                "focused_minutes": _minutes(engine.focused_seconds),
                "minutes_left": _minutes(engine.remaining_seconds),
                **_filled(project=engine.project, goal_id=engine.planned_task_id, what_if_i_dont=engine.fear),
            }
        return out

    # ================================================================== reading
    def _get_day(self, args: Mapping[str, Any]) -> dict[str, Any]:
        ctx = self._ctx
        repo, settings = ctx.repo, ctx.settings
        d, today, now = self._day(args), ctx.today(), ctx.clock.now()
        dsh = ctx.day_start_hour()
        start, end = ctx.day_bounds(d)
        sessions = repo.sessions_between(start, end)
        focused = analytics.total_seconds(sessions)
        if d == today and str(ctx.engine.state) in _RUNNING:
            focused += int(ctx.engine.focused_seconds)
        goals = self._goals(repo.tasks_for_date(d))
        habits = [h for h in repo.habits() if hcore.is_scheduled(h, d)]
        habits.sort(key=lambda h: hcore.sort_key(h, day_start_hour=dsh))
        logs = {lg.habit_id: lg for lg in repo.habit_logs_for_date(d)}
        habits_out = [
            self._habit_out(h, d, logs, hcore.auto_satisfied(h, hcore.focused_minutes(analytics.counted(sessions), h.project)))
            for h in habits
        ]
        nudge_fear = clean_fear(settings.get("nudge_fear"))
        out: dict[str, Any] = {
            "date": to_date_str(d),
            "weekday": d.strftime("%A"),
            "is_today": d == today,
            "now": now.strftime("%Y-%m-%d %H:%M"),
            "days_start_at": f"{dsh:02d}:00",
            "work_day": is_work_day(d, int(settings.get("work_days"))),
            "work_hours": f"{settings.get('work_start')}-{settings.get('work_end')}",
            "daily_focus_goal_minutes": int(settings.get("daily_goal_minutes")),
            "focused_minutes": _minutes(focused),
            "goals": [self._goal_out(t) for t in goals],
            "habits": habits_out,
        }
        planned = sum(t.minutes for t in goals if not t.done)
        if planned:
            out["planned_minutes_left"] = planned
        if d == today:
            out["session"] = self._session_out()
            earlier = self._goals(repo.unfinished_before(today))
            if earlier:
                out["unfinished_from_earlier"] = [self._goal_out(t, with_date=True) for t in earlier[-30:]]
            thoughts = repo.open_captures()
            if thoughts:
                out["saved_thoughts"] = [{"id": c.id, "text": c.text} for c in thoughts[-50:]]
        if sessions:
            out["finished_sessions"] = [
                {"title": s.task, "started": s.started_at.strftime("%H:%M"), "focused_minutes": _minutes(s.focused_seconds)}
                for s in analytics.counted(sessions)
            ]
        note = repo.get_day_note(d)
        if note:
            out["note"] = note
        missing = [f"goal {t.id}: {t.title}" for t in goals if not t.done and not t.fear]
        missing += [f"habit {h.id}: {h.name}" for h in habits if not h.fear]
        if missing:
            out["no_what_if_i_dont_yet"] = missing
        if nudge_fear:
            out["what_if_i_dont_for_everything_else"] = nudge_fear
        return out

    def _get_progress(self, args: Mapping[str, Any]) -> dict[str, Any]:
        ctx = self._ctx
        repo = ctx.repo
        days = _whole(args, "days", 1, 90) or 7
        today, dsh = ctx.today(), ctx.day_start_hour()
        first = today - timedelta(days=days - 1)
        start, end = ctx.day_bounds(first)[0], ctx.day_bounds(today)[1]
        sessions = repo.sessions_between(start, end)
        checkins = repo.checkins_between(start, end)
        goal = int(ctx.settings.get("daily_goal_minutes"))
        logs = repo.habit_logs_between(first, today)
        habits_out = []
        for h in repo.habits():
            own = [lg for lg in logs if lg.habit_id == h.id]
            done, scheduled = analytics.habit_completion_counts([h], own, first, today, today=today, day_start_hour=dsh)
            habits_out.append({"id": h.id, "name": h.name, "done": done, "of": scheduled})
        daily = analytics.daily_totals(sessions, first, today, dsh)
        met = analytics.goal_dates(sessions, goal, dsh)
        finished = [t for t in repo.tasks_between(first, today)]
        out: dict[str, Any] = {
            "from": to_date_str(first),
            "to": to_date_str(today),
            "daily_focus_goal_minutes": goal,
            "days_goal_met": len([d for d in date_range(first, today) if d in met]),
            "focus_minutes_by_day": {f"{to_date_str(d)} {d.strftime('%a')}": _minutes(s) for d, s in daily},
            "goals_done": sum(t.done for t in finished),
            "goals_planned": len(finished),
            "habits": habits_out,
        }
        projects = [{"project": p or "No project", "minutes": _minutes(s)} for p, s in analytics.top_projects(sessions)]
        if projects:
            out["projects"] = projects
        reasons = analytics.drift_reasons(checkins)
        if reasons:
            out["what_pulled_the_user_away"] = {reason: n for reason, n in reasons}
        score = analytics.focus_score(checkins)
        if score is not None:
            out["checkins_answered_focused_percent"] = round(100 * score) if score <= 1 else round(score)
        return out

    # ================================================================== goals
    def _goal_fields(self, args: Mapping[str, Any]) -> dict[str, Any]:
        fields: dict[str, Any] = {}
        if "title" in args:
            fields["title"] = _text(args, "title", _TITLE_MAX, required=True)
        minutes = _whole(args, "minutes", _MINUTES_MIN, _MINUTES_MAX)
        if minutes is not None:
            fields["minutes"] = minutes
        if args.get("time") is not None:
            fields["at"] = _at(args)
        for key, limit in (("person", _NAME_MAX), ("project", _SHORT_MAX)):
            if args.get(key) is not None:
                fields[key] = _text(args, key, limit)
        return fields

    def _add_goals(self, args: Mapping[str, Any]) -> dict[str, Any]:
        d = self._day(args)
        goals = args.get("goals")
        if not isinstance(goals, list) or not goals or not all(isinstance(g, dict) for g in goals):
            raise _Refused("goals must be a list with at least one goal.")
        if len(goals) > 30:
            raise _Refused("Add at most 30 goals at a time.")
        if d < self._ctx.today():
            raise _Refused("That day is over. Goals go on today or a later day.")
        repo = self._ctx.repo
        rows = []
        for g in goals:
            _text(g, "title", _TITLE_MAX, required=True)
            rows.append(self._goal_fields(g))
        with repo.transaction():
            ids = [
                repo.add_task(
                    f["title"], f.get("minutes", 25), f.get("project"), plan_date=d, person=f.get("person"), at=f.get("at")
                )
                for f in rows
            ]
        n = len(ids)
        self._changed("tasks", f"added {'a goal' if n == 1 else f'{n} goals'}{self._when(d)}")
        return {"date": to_date_str(d), "added": [self._goal_out(t) for t in repo.tasks_for_date(d) if t.id in set(ids)]}

    def _when(self, d: date) -> str:
        days = (d - self._ctx.today()).days
        if days == 0:
            return ""
        return " for tomorrow" if days == 1 else f" for {d.strftime('%a')} {d.day} {d.strftime('%b')}"

    def _change_goal(self, args: Mapping[str, Any]) -> dict[str, Any]:
        task = self._goal(args)
        fields = self._goal_fields(args)
        done = _flag(args, "done")
        repo = self._ctx.repo
        moved = args.get("date") is not None and self._day(args) != task.plan_date
        if not fields and done is None and not moved:
            raise _Refused("Nothing to change: send at least one field.")
        if moved and self._day(args) < self._ctx.today() and not (task.done if done is None else done):
            raise _Refused("That day is over. Goals go on today or a later day.")
        with repo.transaction():
            if fields:
                repo.update_task(task.id, **fields)
            if moved:
                repo.move_tasks_to_date([task.id], self._day(args))
            if done is not None and done != task.done:
                repo.set_task_done(task.id, done)
        self._changed("tasks", f"changed “{task.title[:40]}”")
        new = repo.get_task(task.id)
        return self._goal_out(new if new is not None else task, with_date=True)

    def _order_goals(self, args: Mapping[str, Any]) -> dict[str, Any]:
        d = self._day(args)
        ids = args.get("ids")
        if not isinstance(ids, list) or not ids or any(isinstance(i, bool) or not isinstance(i, int) for i in ids):
            raise _Refused("ids must be a list of goal ids.")
        repo = self._ctx.repo
        current = [t.id for t in repo.tasks_for_date(d)]
        unknown = [i for i in ids if i not in current]
        if unknown:
            raise _Refused(f"Not on {to_date_str(d)}: {', '.join(map(str, unknown[:10]))}. Call get_day for the current ids.")
        wanted = list(dict.fromkeys(ids))
        repo.reorder_tasks(wanted + [i for i in current if i not in set(wanted)])
        self._changed("tasks", "put your goals in order")
        return {"date": to_date_str(d), "goals": [self._goal_out(t) for t in self._goals(repo.tasks_for_date(d))]}

    def _delete_goal(self, args: Mapping[str, Any]) -> dict[str, Any]:
        task = self._goal(args)
        if str(self._ctx.engine.state) in _RUNNING and self._ctx.engine.planned_task_id == task.id:
            raise _Refused("The user is focusing on this goal right now, so it can't be deleted.")
        self._ctx.repo.delete_task(task.id)
        self._changed("tasks", f"deleted “{task.title[:40]}”")
        return {"deleted": self._goal_out(task, with_date=True)}

    # ================================================================== habits
    def _save_habit(self, args: Mapping[str, Any]) -> dict[str, Any]:
        repo = self._ctx.repo
        habit = self._habit(args) if args.get("id") is not None else None
        fields: dict[str, Any] = {}
        if "name" in args or habit is None:
            fields["name"] = _text(args, "name", _NAME_MAX, required=True)
        for key, limit in (("emoji", 16), ("cue", _NAME_MAX)):
            if args.get(key) is not None:
                fields[key] = _text(args, key, limit)
        if args.get("time") is not None:
            fields["time"] = _at(args)
        if args.get("days") is not None:
            fields["days"] = self._days_mask(args["days"])
        for key, column in (("remind", "reminder"), ("remind_during_focus", "urgent"), ("archived", "archived")):
            value = _flag(args, key)
            if value is not None:
                fields[column] = value
        at = fields.get("time", habit.time if habit is not None else None)
        if fields.get("reminder") and not at:
            raise _Refused("A reminder needs a time.")
        if "time" in fields and not at and habit is not None and habit.reminder:
            fields["reminder"] = False
        if habit is None:
            fields.pop("archived", None)
            # A habit with a time reminds unless asked not to, like in the app.
            fields.setdefault("reminder", bool(at))
            habit_id = repo.add_habit(fields.pop("name"), days=fields.pop("days", ALL_DAYS), **fields)
            self._changed("habits", f"added the habit “{args['name'][:40]}”")
        else:
            if not fields:
                raise _Refused("Nothing to change: send at least one field.")
            habit_id = habit.id
            repo.update_habit(habit_id, **fields)
            self._changed("habits", f"changed the habit “{habit.name[:40]}”")
        saved = repo.get_habit(habit_id)
        if saved is None:
            raise _Refused(_BUSY)
        today = self._ctx.today()
        out = self._habit_out(saved, today, {lg.habit_id: lg for lg in repo.habit_logs_for_date(today)}, False)
        out.pop("status")
        return out | ({"archived": True} if saved.archived else {})

    @staticmethod
    def _days_mask(value: Any) -> int:
        if not isinstance(value, list) or not value or any(v not in WEEKDAY_NAMES for v in value):
            raise _Refused(f"days must be a list of {', '.join(WEEKDAY_NAMES)}.")
        return sum(1 << WEEKDAY_NAMES.index(v) for v in set(value))

    def _mark_habit(self, args: Mapping[str, Any]) -> dict[str, Any]:
        habit, d = self._habit(args), self._day(args)
        status = args.get("status")
        if status not in ("done", "skipped", "not_done"):
            raise _Refused("status must be done, skipped or not_done.")
        if d > self._ctx.today():
            raise _Refused("That day hasn't come yet.")
        value = None if status == "not_done" else str(status)
        reminders = self._ctx.habit_reminders
        if reminders is not None and d == self._ctx.today():
            reminders.mark(habit.id, value, d)
        else:
            self._ctx.repo.set_habit_status(habit.id, d, value)
        words = {"done": "marked “{}” done", "skipped": "skipped “{}”", "not_done": "unmarked “{}”"}[str(status)]
        self._changed("habits", words.format(habit.name[:40]))
        return {"id": habit.id, "name": habit.name, "date": to_date_str(d), "status": status}

    # ================================================================== the user's own words
    def _set_what_if_i_dont(self, args: Mapping[str, Any]) -> dict[str, Any]:
        words = _text(args, "words", FEAR_MAX)
        if words is None:
            raise _Refused("words is missing.")
        if _flag(args, "said_by_the_user") is not True:
            if words:
                raise _Refused("Only the user writes these. Ask them what happens if they skip it, then save exactly what they say.")
            raise _Refused("Only the user removes these. Ask them first.")
        fear = clean_fear(words)
        ctx, target = self._ctx, args.get("for")
        before: str | None = None
        if target == "goal":
            task = self._goal(args)
            before = task.fear
            ctx.repo.update_task(task.id, fear=fear)
            if str(ctx.engine.state) in _RUNNING and ctx.engine.planned_task_id == task.id:
                ctx.engine.set_fear(fear)
            self._changed("tasks")
            name = task.title
        elif target == "habit":
            habit = self._habit(args)
            before = habit.fear
            ctx.repo.update_habit(habit.id, fear=fear)
            self._changed("habits")
            name = habit.name
        elif target == "session":
            before = ctx.engine.fear
            if not ctx.engine.set_fear(fear):
                raise _Refused("No session is running.")
            self._changed("sessions")
            name = ctx.engine.task or ""
        elif target == "nudges":
            before = clean_fear(ctx.settings.get("nudge_fear"))
            ctx.settings.update(nudge_fear=fear or "")
            name = "everything without its own"
        else:
            raise _Refused("for must be goal, habit, session or nudges.")
        # The words themselves: the user sees at once if they aren't theirs, or what went away.
        if fear:
            self._tell(f"saved your words: “{fear}”", "words")
        elif before:
            self._tell(f"removed your words: “{before}”", "words")
        return {"for": name, "what_if_i_dont": fear}

    # ================================================================== focus
    def _start_focus(self, args: Mapping[str, Any]) -> dict[str, Any]:
        engine = self._ctx.engine
        if str(engine.state) in _RUNNING:
            raise _Refused(f"A session is already running: “{engine.task}”. Ask the user before you change it.")
        task = self._goal(args, "goal_id") if args.get("goal_id") is not None else None
        title = _text(args, "title", _TITLE_MAX) or (task.title if task is not None else None)
        if not title:
            raise _Refused("Send goal_id or title.")
        minutes = _whole(args, "minutes", 1, _MINUTES_MAX) or (
            task.minutes if task is not None else int(self._ctx.settings.get("default_minutes"))
        )
        project = _text(args, "project", _SHORT_MAX) or (task.project if task is not None else None)
        if engine.start(title, minutes, project, planned_task_id=task.id if task is not None else None) is None:
            raise _Refused("The session didn't start.")
        self._changed("sessions", f"started “{title[:40]}”")
        return self._session_out()

    def _change_focus(self, args: Mapping[str, Any]) -> dict[str, Any]:
        engine, action = self._ctx.engine, args.get("action")
        state = str(engine.state)
        if action == "start_break":
            if state in _RUNNING:
                raise _Refused("A session is running. Finish it first, if the user wants to.")
            minutes = _whole(args, "minutes", 1, _BREAK_MAX) or int(self._ctx.settings.get("break_minutes"))
            rest = self._ctx.rest
            if str(self._ctx.settings.get("nudge_mode")) == "strict" and rest is not None:
                started = rest.start_rest(minutes)  # strict mode's rest budget counts here too
            else:
                started = engine.start_break(minutes)
            if not started:
                raise _Refused("The break didn't start. In strict mode, today's rest may be used up.")
            self._tell(f"started a {minutes}-minute break")
            return {"state": "break", "minutes": minutes}
        if state not in _RUNNING:
            raise _Refused("No session is running.")
        if action == "pause":
            if state == "focus":
                engine.pause()
                self._tell("paused your session")
        elif action == "resume":
            if state == "paused":
                engine.resume()
                self._tell("resumed your session")
        elif action == "add_minutes":
            minutes = _whole(args, "minutes", 1, _BREAK_MAX, required=True)
            if not engine.extend(minutes or 0):
                raise _Refused("A session can't be longer than 8 hours.")
            self._tell(f"added {minutes} min to your session")
        elif action == "finish":
            title, focused = engine.task, engine.focused_seconds
            outcome = engine.finish()
            self._changed("sessions", f"finished “{(title or '')[:40]}”")
            return {"finished": title, "focused_minutes": _minutes(focused), "saved": outcome != "abandoned"}
        else:
            raise _Refused("action must be pause, resume, add_minutes, finish or start_break.")
        return self._session_out()

    # ================================================================== thoughts
    def _save_thought(self, args: Mapping[str, Any]) -> dict[str, Any]:
        text = _text(args, "text", _TEXT_MAX, required=True)
        engine = self._ctx.engine
        capture_id = self._ctx.repo.add_capture(text or "", engine.session_id if str(engine.state) in _RUNNING else None)
        self._changed("captures", "saved a thought")
        return {"id": capture_id, "text": text}

    def _clear_thought(self, args: Mapping[str, Any]) -> dict[str, Any]:
        capture_id = _whole(args, "id", 1, 2**53, required=True)
        found = next((c for c in self._ctx.repo.open_captures() if c.id == capture_id), None)
        if found is None:
            raise _Refused(f"There is no open thought {capture_id}.")
        self._ctx.repo.set_capture_done(found.id, True)
        self._changed("captures", "cleared a thought")
        return {"cleared": found.text}
