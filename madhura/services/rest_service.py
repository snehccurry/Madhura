"""RestService — logs rest and enforces strict mode's rest budget (``ctx.rest``).

Every engine break whose label counts as rest (:data:`madhura.core.rest.REST_LABELS`: the
post-session *Break* and the strict nudge's *Rest*) is written to kv ``rest_log`` under its logical
date when it starts, and its real length is filled in when it ends (skipping a rest early only
uses what was taken). The log is kept for :data:`~madhura.core.rest.KEEP_DAYS` days.

The limits (daily budget, longest single rest, rests in a row) are always computed, but only strict
mode enforces them: :meth:`can_rest` / :meth:`choices` feed the strict nudge, and
:meth:`start_rest` refuses a rest that doesn't fit while strict mode is on.
"""

from __future__ import annotations

import logging
import sqlite3
from datetime import timedelta
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QObject, Signal

from madhura.core import rest as rcore
from madhura.core.models import to_date_str, to_iso

if TYPE_CHECKING:
    from madhura.context import AppContext

__all__ = ["RestService", "REST_LOG_KEY", "REST_STREAK_KEY"]

log = logging.getLogger(__name__)

REST_LOG_KEY = "rest_log"
REST_STREAK_KEY = "rest_streak"


class RestService(QObject):
    """Rest log and budget; see the module docstring. ``changed`` fires after every write."""

    changed = Signal()

    def __init__(self, ctx: AppContext, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        #: (logical date string, index in that day's list) of the running rest.
        self._running: tuple[str, int] | None = None
        self._run_start: float | None = None
        engine = ctx.engine
        engine.break_started.connect(self._on_break_started)
        engine.break_finished.connect(lambda _natural: self._close_running())
        engine.state_changed.connect(self._on_state)
        engine.session_started.connect(lambda _sid: self._reset_streak())
        self._adopt()

    # ================================================================== queries
    @property
    def strict(self) -> bool:
        """True when strict mode enforces the limits."""
        return self._ctx.settings.get("nudge_mode") == "strict"

    def budget_seconds(self) -> int:
        """Daily rest budget in seconds."""
        return int(self._ctx.settings.get("rest_budget_minutes")) * 60

    def max_minutes(self) -> int:
        """Longest single rest in minutes."""
        return int(self._ctx.settings.get("rest_max_minutes"))

    def entries(self, day: Any = None) -> list[dict[str, Any]]:
        """The logged rests of logical date *day* (default today)."""
        key = to_date_str(day if day is not None else self._ctx.today())
        entries = self._load().get(key, [])
        return [dict(e) for e in entries if isinstance(e, dict)]

    def used_seconds(self, day: Any = None) -> float:
        """Rest taken on logical date *day* (default today), counting a running rest so far."""
        key = to_date_str(day if day is not None else self._ctx.today())
        running = None
        if self._running is not None and self._running[0] == key and self._run_start is not None:
            running = max(0.0, self._ctx.clock.time() - self._run_start)
        return rcore.used_seconds(self.entries(day), running)

    def left_seconds(self) -> float:
        """Rest budget left today (≥ 0)."""
        return max(0.0, self.budget_seconds() - self.used_seconds())

    def rests_in_a_row(self) -> int:
        """Rests logged since the last focus block (today)."""
        try:
            raw = self._ctx.repo.kv_get(REST_STREAK_KEY)
        except sqlite3.Error:
            return 0
        if not isinstance(raw, dict) or raw.get("date") != to_date_str(self._ctx.today()):
            return 0
        count = raw.get("count")
        return int(count) if isinstance(count, int) and not isinstance(count, bool) else 0

    def block_reason(self) -> str | None:
        """Why strict mode won't allow a rest now (None when it will)."""
        return rcore.rest_block_reason(self.left_seconds(), self.rests_in_a_row(), int(self._ctx.settings.get("rest_budget_minutes")))

    def can_rest(self) -> bool:
        """True when a rest may be logged now (always True outside strict mode)."""
        return not self.strict or (self.block_reason() is None and bool(self.choices()))

    def choices(self) -> list[int]:
        """Rest lengths (minutes) the strict nudge offers now."""
        if self.block_reason() is not None:
            return []
        return rcore.rest_choices(self.left_seconds(), self.max_minutes())

    # ================================================================== commands
    def start_rest(self, minutes: int) -> bool:
        """Start a rest of *minutes* (an engine break labelled "Rest"). In strict mode it must
        fit the limits. Returns True when the rest started."""
        minutes = int(minutes)
        if minutes <= 0:
            return False
        if self.strict:
            if self.block_reason() is not None or minutes > max(self.choices(), default=0):
                log.info("Strict mode: rest of %s min refused", minutes)
                return False
        engine = self._ctx.engine
        if str(engine.state) not in ("idle", "break"):
            return False
        return bool(engine.start_break(minutes, rcore.REST_LABEL))

    # ================================================================== logging
    def _on_break_started(self, total_seconds: int) -> None:
        engine = self._ctx.engine
        label = engine.break_label or ""
        self._close_running()
        if label not in rcore.REST_LABELS:
            return
        now = self._ctx.clock
        day = to_date_str(self._ctx.today())
        data = self._load()
        entries = data.setdefault(day, [])
        entries.append({"at": to_iso(now.now().replace(microsecond=0)), "label": label, "planned": int(total_seconds), "taken": None})
        self._running = (day, len(entries) - 1)
        self._run_start = now.time()
        self._bump_streak()
        self._save(data)

    def _on_state(self, state: str) -> None:
        if str(state) != "break" and self._running is not None:
            self._close_running()

    def _close_running(self) -> None:
        running = self._running
        if running is None:
            return
        self._running = None
        start = self._run_start
        self._run_start = None
        day, index = running
        data = self._load()
        entries = data.get(day)
        if not isinstance(entries, list) or not 0 <= index < len(entries) or not isinstance(entries[index], dict):
            return
        entry = entries[index]
        planned = entry.get("planned") if isinstance(entry.get("planned"), int) else 0
        taken = max(0.0, self._ctx.clock.time() - start) if start is not None else float(planned)
        entry["taken"] = int(round(min(taken, float(planned)) if planned else taken))
        self._save(data)

    def _adopt(self) -> None:
        """At startup: close rests left running by a previous run, and pick up a resumed one."""
        data = self._load()
        engine = self._ctx.engine
        resumed = str(engine.state) == "break" and (engine.break_label or "") in rcore.REST_LABELS
        dirty = False
        last: tuple[str, int] | None = None
        for day, entries in data.items():
            for i, entry in enumerate(entries):
                if isinstance(entry, dict) and entry.get("taken") is None:
                    last = (day, i)
        for day, entries in data.items():
            for i, entry in enumerate(entries):
                if not isinstance(entry, dict) or entry.get("taken") is not None:
                    continue
                if resumed and (day, i) == last:
                    continue
                planned = entry.get("planned")
                entry["taken"] = int(planned) if isinstance(planned, int) and not isinstance(planned, bool) else 0
                dirty = True
        if resumed and last is not None:
            self._running = last
            elapsed = max(0.0, float(engine.break_total_seconds) - float(engine.break_remaining_seconds))
            self._run_start = self._ctx.clock.time() - elapsed
        if dirty:
            self._save(data)

    def _bump_streak(self) -> None:
        try:
            self._ctx.repo.kv_set(REST_STREAK_KEY, {"date": to_date_str(self._ctx.today()), "count": self.rests_in_a_row() + 1})
        except sqlite3.Error:
            log.debug("rest streak kv failed", exc_info=True)

    def _reset_streak(self) -> None:
        try:
            self._ctx.repo.kv_set(REST_STREAK_KEY, None)
        except sqlite3.Error:
            log.debug("rest streak kv failed", exc_info=True)
        self.changed.emit()

    def _load(self) -> dict[str, list[Any]]:
        try:
            raw = self._ctx.repo.kv_get(REST_LOG_KEY, {}) or {}
        except sqlite3.Error:
            return {}
        if not isinstance(raw, dict):
            return {}
        return {str(k): list(v) for k, v in raw.items() if isinstance(v, list)}

    def _save(self, data: dict[str, list[Any]]) -> None:
        oldest = to_date_str(self._ctx.today() - timedelta(days=rcore.KEEP_DAYS))
        kept = {k: v for k, v in data.items() if k >= oldest and v}
        try:
            self._ctx.repo.kv_set(REST_LOG_KEY, kept or None)
        except sqlite3.Error:
            log.exception("Could not save the rest log")
            return
        self.changed.emit()
