"""AwayService — idle-based away detection during focus + the AwayPanel (spec §1.5).

Where the OS reports input idle time (Windows / macOS: ``attention.input_idle_seconds()`` is not
None), every engine tick while FOCUS samples it. Once idle reaches 300 s the start of the idle
stretch is remembered; when input resumes, an :class:`AwayPanel` offers to remove that time
("Away for 14 min" · [Keep as focus] [Remove 14 min] → ``engine.discard_focused``; 60 s without an
answer keeps it).

The open idle stretch is also the engine's *away probe* (:meth:`away_since`): a sleep/suspend gap
closes the focus segment at the start of the stretch, so the whole absence is left out. A session
that reaches its end while the user is away completes, and the panel is offered when they are back
(it corrects the saved session row). With ``auto_pause`` on it pauses where they left instead. A
user pause forgets an idle stretch in progress, unless it began before a night: then it is the only
chance to ask about yesterday. A panel that is still undecided when its session ends stays open and
corrects the saved row too (it is cancelled when the session is abandoned or a new one starts). A
stretch that goes on over a night is one offer; removing it takes each day's part off that day's row.
"""

from __future__ import annotations

import logging
import sqlite3
from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, QTimer, Signal

if TYPE_CHECKING:
    from madhura.context import AppContext
    from madhura.ui.overlays.away_panel import AwayPanel

__all__ = ["AwayService", "AWAY_IDLE_SECONDS"]

log = logging.getLogger(__name__)

#: Idle this long during FOCUS counts as being away.
AWAY_IDLE_SECONDS = 300.0
#: A session ended (or was paused after a night) while the user was away: how often to look for them
#: coming back.
RETURN_POLL_MS = 5_000


class AwayService(QObject):
    """Offers to remove idle time from a running session (``ctx.away``).

    Extensions: ``away_returned(seconds)`` when an away stretch ends and the panel is offered;
    :meth:`check` re-samples idle time now (tests call it after moving the FakeClock);
    :meth:`away_since` is installed as the engine's away probe; :meth:`remove_time` takes away
    time off a running or already saved session; :attr:`paused_while_away` is True while the
    session sits paused because the engine paused it for an idle stretch.
    """

    away_returned = Signal(int)

    def __init__(self, ctx: AppContext, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._idle_start: float | None = None
        #: Sleep inside the idle stretch in progress: already left out of the session.
        self._slept = 0.0
        #: Idle time before this epoch can't start a stretch (the computer was asleep).
        self._skipped_until = 0.0
        self._sid: int | None = None
        #: The days before in the idle stretch in progress. Time away is kept as parts: (row id, seconds).
        self._before: list[tuple[int, float]] = []
        self._panel: AwayPanel | None = None
        self._panel_parts: list[tuple[int, float]] = []
        self._away_pause_sid: int | None = None
        #: Time away to ask about once the user is back: the session has ended, or is paused after a night.
        self._ended_away: list[tuple[int, float]] = []
        self._return_timer = QTimer(self)
        self._return_timer.setInterval(RETURN_POLL_MS)
        self._return_timer.timeout.connect(self.check)
        engine = ctx.engine
        engine.tick.connect(self.check)
        engine.state_changed.connect(self._on_state)
        engine.session_started.connect(lambda _sid: self._on_session_started())
        engine.session_finished.connect(self._on_session_finished)
        engine.gap_skipped.connect(self._on_gap_skipped)
        ctx.attention.changed.connect(lambda _state: self._on_attention())
        set_probe = getattr(engine, "set_away_probe", None)
        if callable(set_probe):
            set_probe(self.away_since)

    # ------------------------------------------------------------------ queries
    @property
    def panel(self) -> AwayPanel | None:
        """The away panel while it is open (including its short "Removed" confirmation)."""
        panel = self._panel
        if panel is not None:
            try:
                if not panel.is_open() or panel.is_closing():
                    return None
            except RuntimeError:
                self._panel = None
                return None
        return panel

    @property
    def panel_session_id(self) -> int | None:
        """The session the open panel removes time from (it may have ended since): its first row there."""
        return self._panel_parts[0][0] if self.panel is not None and self._panel_parts else None

    @property
    def idle_start(self) -> float | None:
        """Epoch when the current idle stretch began (None unless away right now)."""
        return self._idle_start

    def is_away(self) -> bool:
        """True while an idle stretch ≥ 300 s is in progress during FOCUS."""
        return self._idle_start is not None

    def away_since(self) -> float | None:
        """The engine's away probe: start of the idle stretch in progress in the running session."""
        engine = self._ctx.engine
        if self._idle_start is None or str(engine.state) != "focus" or engine.session_id != self._sid:
            return None
        # The engine only asks right before it pauses for an away stretch (or completes, when the
        # stretch began after the planned end): either way the next state settles this flag.
        self._away_pause_sid = engine.session_id
        return self._idle_start

    @property
    def paused_while_away(self) -> bool:
        """True while the session is paused at the start of an idle stretch (it reached its end, or
        the machine slept, while the user was away)."""
        engine = self._ctx.engine
        return (
            self._away_pause_sid is not None
            and str(engine.state) == "paused"
            and engine.session_id == self._away_pause_sid
        )

    # ------------------------------------------------------------------ sampling
    def _on_attention(self) -> None:
        """Waking up can reach this before the engine's own timer: let the engine leave the sleep
        out first, or it would be offered as time away."""
        self._ctx.engine.poll()
        self.check()

    def check(self) -> None:
        """Sample input idle time; start or end an away stretch."""
        ctx = self._ctx
        engine = ctx.engine
        if self._ended_away:
            self._check_return()
        if str(engine.state) != "focus":
            return
        idle = ctx.attention.input_idle_seconds()
        if idle is None:
            return
        now = ctx.clock.time()
        idle = max(0.0, float(idle))
        if engine.session_id != self._sid:
            if self._idle_start is not None and engine.owns_row(self._sid):
                return  # a new day: the engine is still telling everyone, _on_gap_skipped() comes next
            self._sid = engine.session_id
            self._close_stretch()
        if idle >= AWAY_IDLE_SECONDS:
            if self._idle_start is None:
                self._idle_start = max(now - idle, self._skipped_until)
                self._slept = 0.0
            return
        if self._idle_start is None:
            return
        parts = self._take_stretch(now - idle)
        if sum(away for _row, away in parts) >= AWAY_IDLE_SECONDS:
            self._offer(self._within_focus(parts))

    def _ask_on_return(self) -> None:
        """End the stretch in progress now and keep the time away in it for :meth:`_check_return`."""
        parts = self._within_focus(self._take_stretch(self._ctx.clock.time()))
        if sum(away for _row, away in parts) >= 60:
            self._ended_away = [*self._ended_away, *parts]
            self._return_timer.start()

    def _check_return(self) -> None:
        """A session ended while the user was away: once they're back, offer to take that time off."""
        idle = self._ctx.attention.input_idle_seconds()
        if idle is not None and idle >= AWAY_IDLE_SECONDS:
            return
        parts = self._ended_away
        self._forget_ended()
        self._offer(parts)

    def _forget_ended(self) -> None:
        self._ended_away = []
        self._return_timer.stop()

    def _close_stretch(self) -> None:
        self._idle_start = None
        self._slept = 0.0
        self._before = []

    def _take_stretch(self, until: float) -> list[tuple[int, float]]:
        """End the stretch in progress at *until* and return the time away in it."""
        parts = self._before
        if self._idle_start is not None and self._sid is not None:
            parts = [*parts, (self._sid, max(0.0, until - self._idle_start - self._slept))]
        self._close_stretch()
        return parts

    def _within_focus(self, parts: list[tuple[int, float]]) -> list[tuple[int, float]]:
        """*parts*, with no more than what each row counts as focus."""
        engine = self._ctx.engine
        out = []
        for row_id, away in parts:
            if engine.is_active and row_id == engine.session_id:
                focused = engine.row_focused_seconds
            else:
                try:
                    row = self._ctx.repo.get_session(row_id)
                except sqlite3.Error:
                    log.exception("Could not read session %s", row_id)
                    continue
                focused = float(row.focused_seconds) if row is not None else 0.0
            if min(away, focused) > 0:
                out.append((row_id, min(away, focused)))
        return out

    def _on_gap_skipped(self, seconds: int) -> None:
        """The engine left a sleep out of the session. A stretch it fell into goes on: once the user
        is back, only the time away before and after the sleep is offered. When the session went on in
        a row of its own (a new day), the time before the sleep belongs to the old one."""
        now = self._skipped_until = self._ctx.clock.time()
        self._away_pause_sid = None
        if self._idle_start is None:
            return
        self._slept += float(seconds)
        now_sid = self._ctx.engine.session_id
        if now_sid is not None and now_sid != self._sid:
            self._before = self._take_stretch(now)
            self._idle_start, self._sid = now, now_sid

    def _offer(self, parts: list[tuple[int, float]]) -> None:
        """Ask about the time away in *parts* (nothing under a minute), all of a session in one panel."""
        from madhura.ui.overlays.away_panel import AwayPanel

        seconds = sum(away for _row, away in parts)
        if seconds < 60:
            return
        self.away_returned.emit(int(round(seconds)))
        panel = self.panel
        if panel is not None and panel.decision() is None:
            if self._panel_is_about(parts[0][0]):
                self._panel_parts = [*self._panel_parts, *parts]
                panel.set_seconds(panel.seconds() + seconds)
                return
            self._cancel_panel()
        panel = AwayPanel(self._ctx, seconds, remover=lambda _secs: self._remove_parts())
        panel.closed.connect(lambda p=panel: self._on_panel_closed(p))
        self._panel = panel
        self._panel_parts = parts
        panel.present()

    def _panel_is_about(self, session_id: int) -> bool:
        rows = self._ctx.engine.rows_of(session_id)
        return any(row in rows for row, _away in self._panel_parts)

    def _on_panel_closed(self, panel: AwayPanel) -> None:
        if self._panel is panel:
            self._panel = None
            self._panel_parts = []
        panel.deleteLater()

    # ------------------------------------------------------------------ removing time
    def _remove_parts(self) -> float:
        # A session deleted in Insights goes for good with its Undo note: now, before parts are joined.
        flush = getattr(self._ctx.window, "flush_toasts", None)
        if callable(flush):
            flush()
        return sum(self.remove_time(row, away) for row, away in self._panel_parts)

    def remove_time(self, session_id: int | None, seconds: float) -> float:
        """Take *seconds* of focus off session *session_id* (counted as paused). Returns the removed
        seconds. Any row of the running session goes through ``engine.discard_focused`` (and the
        check-in schedule restarts from the new focused time); a session that already ended has its
        saved row corrected (completed / ended early only)."""
        ctx = self._ctx
        engine = ctx.engine
        seconds = max(0.0, float(seconds))
        if session_id is None or engine.owns_row(session_id):
            removed = float(engine.discard_focused(seconds, session_id))
            checkins = ctx.checkins
            if removed > 0 and checkins is not None:
                checkins.reanchor()
            if removed > 0 and session_id not in (None, engine.session_id):
                self._recheck_habits()
                ctx.events.data_changed.emit("sessions")  # an earlier day's total has changed
            return removed
        try:
            row = ctx.repo.get_session(int(session_id))
            if row is None or not row.counted:
                return 0.0
            removed = min(float(row.focused_seconds), seconds)
            if removed <= 0:
                return 0.0
            ctx.repo.update_session(
                row.id,
                focused_seconds=row.focused_seconds - removed,
                paused_seconds=row.paused_seconds + removed,
            )
        except sqlite3.Error:
            log.exception("Could not remove away time from session %s", session_id)
            return 0.0
        engine.join_short_parts(row.id)
        self._recheck_habits()
        ctx.events.data_changed.emit("sessions")
        return removed

    def _recheck_habits(self) -> None:
        habits = self._ctx.habit_reminders
        if habits is not None:
            habits.time_removed()

    # ------------------------------------------------------------------ engine
    def _on_session_started(self) -> None:
        self._sid = self._ctx.engine.session_id
        self._close_stretch()
        self._away_pause_sid = None
        self._forget_ended()
        self._cancel_panel()

    def _on_state(self, state: str) -> None:
        state = str(state)
        if state == "paused" and self._before:
            self._skipped_until = self._ctx.clock.time()
            self._ask_on_return()
            self.check()  # at once when it was the user who paused
        elif state != "focus":
            self._close_stretch()
        elif self._idle_start is None:
            self._skipped_until = self._ctx.clock.time()  # a pause that just ended was not time away
        if state != "paused":
            self._away_pause_sid = None

    def _on_session_finished(self, session_id: int, outcome: str, _restored: bool) -> None:
        if str(outcome) == "abandoned":
            self._forget_ended()
            if self._panel_is_about(int(session_id)):
                self._cancel_panel()
            return
        if self._idle_start is None:
            return
        self._sid = int(session_id)  # the row it ended in: less than a minute today stayed with yesterday
        self._ask_on_return()

    def _cancel_panel(self) -> None:
        panel = self._panel
        if panel is not None and panel.decision() is None:
            try:
                panel.cancel()
            except RuntimeError:
                self._panel = None
                self._panel_parts = []
