"""PlanPage — goals day by day, as one chain (max width 760).

Layout::

    Plan                              [Today] [Everyone ▾] [Go to date] [+ New goal]
    Your days, linked one after another.
         Loose links from earlier days                       Pull all into today
     ◌   Send the invoice  from Mon 12 Oct                       Pull into today
     ╎   Earlier days
    (14) Today                                           2h 15m planned · goal 3h
     │   Wednesday, 14 October                                       ▬▬▬▬▬▭▭
     ●── Prepare slides             done: the node and the link to it are filled
     +
     ◉── Call Riya                                                 Next [▶ Start]
     │     15:00  30m  Riya  ● Home
     ◌   Add a goal
    (15) Tomorrow …
     ○   Friday  16 October         a quiet day stays slim
     ╎   Show more days

The page is one tab stop (:class:`ChainView`): ↑/↓ go from goal to goal and day to day, Page Up/Down
from day to day, Home to today. On a goal: Space done, S start, Enter edit, A add a goal below,
Alt+↑/↓ move, Delete delete, Menu/Shift+F10 actions. On a day: Enter or A adds a goal.

**Order.** Goals with a time are always in time order (from the hour the day starts); goals without
one stay where they are put. A goal with a time that is dropped somewhere else takes the nearest
place that keeps the times in order. See :mod:`madhura.core.chain`.

Goals are the ``tasks`` rows Up next shows for today. The page writes them through the repository and
emits ``data_changed('tasks')``; rows are updated in place, so the keyboard stays where it was.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QKeyEvent, QPainter, QPaintEvent, QPixmap
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from madhura.core import chain
from madhura.core.goal_text import QuickGoal
from madhura.core.models import PlannedTask
from madhura.core.timefmt import MONTHS_LONG, WEEKDAYS_LONG, fmt_date_long, fmt_date_short
from madhura.services.next_goal import next_goal
from madhura.ui import fonts
from madhura.ui.pages._habit_kit import fmt_hhmm
from madhura.ui.pages._plan_kit import (
    CARD_X,
    LINK,
    AddLine,
    AddRow,
    ChainRow,
    DayModel,
    DayRow,
    DropMark,
    EndRow,
    GoalModel,
    GoalRow,
    paint_person,
)
from madhura.ui.pages.goal_editor import GoalEditorSheet, day_name
from madhura.ui.shortcuts_sheet import display_keys
from madhura.ui.widgets.buttons import Button, LinkButton
from madhura.ui.widgets.card import Card
from madhura.ui.widgets.labels import Label
from madhura.ui.widgets.menu import Menu
from madhura.ui.widgets.month_picker import MonthPicker
from madhura.ui.widgets.page import PageHeader, PageScroll
from madhura.ui.widgets.popover import Popover

try:
    from shiboken6 import isValid as _is_valid
except ImportError:  # pragma: no cover

    def _is_valid(_obj: object) -> bool:
        return True


if TYPE_CHECKING:
    from madhura.context import AppContext

__all__ = ["PlanPage", "ChainView", "DEFAULT_MINUTES", "DAYS_STEP"]

log = logging.getLogger(__name__)

SUBTITLE = "Your days, linked one after another."
#: Length of a goal when none is given (same as a new task in Up next).
DEFAULT_MINUTES = 25
#: Days shown at first, and added by "Show more days" / "Earlier days".
DAYS_STEP = 7
#: Left-over goals shown before "Show all".
LOOSE_SHOWN = 3
#: Names in the "Everyone" menu (the ones used last).
_PEOPLE_SHOWN = 12
#: A date further away than this is jumped to instead of loading every day up to it.
_NEAR_DAYS = 45
_REFRESH_MS = 60_000
_EDGE = 48  # px from the top/bottom of the page where a drag starts to scroll
_UNDO_MS = 6000

_Key = tuple[str, Any]

_MOVES = (Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_PageUp, Qt.Key.Key_PageDown, Qt.Key.Key_Home, Qt.Key.Key_End)
_ACTIONS: dict[int, str] = {
    Qt.Key.Key_Space: "toggle",
    Qt.Key.Key_S: "start",
    Qt.Key.Key_Return: "open",
    Qt.Key.Key_Enter: "open",
    Qt.Key.Key_E: "open",
    Qt.Key.Key_F2: "open",
    Qt.Key.Key_A: "add",
    Qt.Key.Key_Insert: "add",
    Qt.Key.Key_Delete: "delete",
    Qt.Key.Key_Backspace: "delete",
}


def _quote(text: str, limit: int = 32) -> str:
    text = (text or "").strip()
    return "‘" + (text if len(text) <= limit else text[: limit - 1].rstrip() + "…") + "’"


# =========================================================================== the chain


class ChainView(QWidget):
    """The rows of the chain, the keyboard on them, and dragging.

    One tab stop. The page hands it rows (:meth:`sync`) and acts on its signals.
    """

    key_action = Signal(str, object)  # action, stop
    drop_requested = Signal(int, object, int)  # goal id, day, index
    selection_changed = Signal()

    def __init__(self, page: PlanPage) -> None:
        super().__init__(page.column)
        self._page = page
        self.rows: list[ChainRow] = []
        self._current: _Key | None = None
        self._keyboard = False
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("Chain of days and goals")
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(0)
        self.mark = DropMark(self)
        self._ghost: QLabel | None = None
        self._drag_id: int | None = None
        self._drag_offset = QPointF()
        self._drag_pos = QPointF()  # global
        self._target: tuple[date, int] | None = None
        self._scroller = QTimer(self)
        self._scroller.setInterval(16)
        self._scroller.timeout.connect(self._auto_scroll)

    # ------------------------------------------------------------------ rows
    def sync(self, rows: list[ChainRow]) -> None:
        """Show *rows* in order (widgets that stay are kept, the others are deleted)."""
        if self.rows != rows:
            keep = set(map(id, rows))
            for row in self.rows:
                if id(row) not in keep:
                    self._layout.removeWidget(row)
                    row.hide()
                    row.deleteLater()
            while self._layout.count():
                self._layout.takeAt(0)
            for row in rows:
                self._layout.addWidget(row)
                row.show()
            self.rows = list(rows)
        if self._current is not None and self._current not in self.stops():
            self._current = None
        self._sync_selection()

    def stops(self) -> list[_Key]:
        """Everything the keyboard can be on, top to bottom."""
        return [row.stop for row in self.rows if row.stop is not None]

    def row_at(self, stop: _Key | None) -> ChainRow | None:
        """The row of *stop*."""
        for row in self.rows:
            if row.stop is not None and row.stop == stop:
                return row
        return None

    # ------------------------------------------------------------------ selection
    def current(self) -> _Key | None:
        """("goal", id) or ("day", "2026-10-14") the keyboard is on."""
        return self._current

    def select(self, stop: _Key | None, *, keyboard: bool | None = None, reveal: bool = True) -> None:
        """Put the keyboard on *stop*."""
        self._current = stop
        if keyboard is not None:
            self._keyboard = keyboard
        self._sync_selection()
        row = self.row_at(stop)
        if row is not None and reveal:
            self._page.reveal(row)
        self.selection_changed.emit()

    def _sync_selection(self) -> None:
        focused = self.hasFocus()
        words = ""
        for row in self.rows:
            on = focused and row.stop is not None and row.stop == self._current
            row.set_selected(on, on and self._keyboard)
            if on:
                words = row.describe() if isinstance(row, (GoalRow, DayRow)) else ""
        # focus stays on the chain: describing the current row makes assistive tech read each move
        self.setAccessibleDescription(words)

    def _step(self, delta: int, *, days: bool = False) -> None:
        stops = self.stops()
        if not stops:
            return
        if self._current not in stops:
            self.select(self._page.start_stop() or stops[0], keyboard=True)
            return
        i = stops.index(self._current)
        i += delta
        while days and 0 <= i < len(stops) and stops[i][0] != "day":
            i += delta
        if 0 <= i < len(stops):
            self.select(stops[i], keyboard=True)

    def focusInEvent(self, event: Any) -> None:  # noqa: N802
        self._keyboard = event.reason() != Qt.FocusReason.MouseFocusReason
        if self._current is None:
            self._current = self._page.start_stop()
        super().focusInEvent(event)
        self._sync_selection()

    def focusOutEvent(self, event: Any) -> None:  # noqa: N802
        super().focusOutEvent(event)
        self._sync_selection()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        key = event.key()
        mods = event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
        plain = mods == Qt.KeyboardModifier.NoModifier
        if self._drag_id is not None:
            if key == Qt.Key.Key_Escape:
                self.cancel_drag()
            event.accept()
            return
        if plain and key in _MOVES:
            event.accept()
            self._navigate(key)
            return
        action = ""
        if plain:
            action = _ACTIONS.get(key, "")
        elif mods == Qt.KeyboardModifier.AltModifier:
            action = {Qt.Key.Key_Up: "up", Qt.Key.Key_Down: "down"}.get(key, "")
        if key == Qt.Key.Key_Menu or (key == Qt.Key.Key_F10 and mods == Qt.KeyboardModifier.ShiftModifier):
            action = "menu"
        if not action:
            super().keyPressEvent(event)
            return
        event.accept()
        if self._current is None:
            self.select(self._page.start_stop(), keyboard=True)
            return
        if not self._keyboard:
            self._keyboard = True
            self._sync_selection()
        if event.isAutoRepeat() and action not in ("up", "down"):
            return  # a held key acts once
        self.key_action.emit(action, self._current)

    def _navigate(self, key: int) -> None:
        if key in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            self._step(-1 if key == Qt.Key.Key_Up else 1)
        elif key in (Qt.Key.Key_PageUp, Qt.Key.Key_PageDown):
            self._step(-1 if key == Qt.Key.Key_PageUp else 1, days=True)
        elif key == Qt.Key.Key_Home:
            self._page.go_to(self._page.today())
        elif self.stops():
            self.select(self.stops()[-1], keyboard=True)

    # ------------------------------------------------------------------ dragging
    def is_dragging(self) -> bool:
        """True while a goal is being dragged."""
        return self._drag_id is not None

    def drop_target(self) -> tuple[date, int] | None:
        """Day and index the dragged goal would get now."""
        return self._target

    def begin_drag(self, goal_id: int, grip: QPointF) -> None:
        """Lift the card of *goal_id*; *grip* is where it was taken (row coordinates)."""
        row = self.row_at(("goal", goal_id))
        if not isinstance(row, GoalRow) or not self._page.can_drag(goal_id):
            return
        card = row.card_rect().toAlignedRect()
        picture = row.grab(card)
        faded = QPixmap(picture.size())
        faded.setDevicePixelRatio(picture.devicePixelRatio())
        faded.fill(Qt.GlobalColor.transparent)
        p = QPainter(faded)
        p.setOpacity(0.92)
        p.drawPixmap(0, 0, picture)
        p.end()
        ghost = QLabel(self)
        ghost.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        ghost.setPixmap(faded)
        ghost.adjustSize()
        self._ghost, self._drag_id = ghost, goal_id
        self._drag_offset = QPointF(grip.x() - card.x(), grip.y() - card.y())
        row.set_dimmed(True)
        self.setFocus(Qt.FocusReason.MouseFocusReason)  # so Escape gets here
        ghost.show()
        ghost.raise_()

    def drag_to(self, global_pos: QPointF) -> None:
        """Follow the pointer."""
        if self._drag_id is None or self._ghost is None:
            return
        self._drag_pos = QPointF(global_pos)
        pos = QPointF(self.mapFromGlobal(global_pos))
        self._ghost.move((pos - self._drag_offset).toPoint())
        self._set_target(self._target_at(pos.y() - self._drag_offset.y() + 22))
        self._ghost.raise_()
        if not self._scroller.isActive():
            self._scroller.start()

    def finish_drag(self) -> None:
        """Drop the goal where the mark is."""
        goal_id, target = self._drag_id, self._target
        self.cancel_drag()
        if goal_id is not None and target is not None:
            self.drop_requested.emit(goal_id, target[0], target[1])

    def cancel_drag(self) -> None:
        """Put everything back."""
        self._scroller.stop()
        self._set_target(None)
        if self._ghost is not None:
            self._ghost.hide()
            self._ghost.deleteLater()
            self._ghost = None
        row = self.row_at(("goal", self._drag_id)) if self._drag_id is not None else None
        if isinstance(row, GoalRow):
            row.set_dimmed(False)
        self._drag_id = None

    def hideEvent(self, event: Any) -> None:  # noqa: N802
        self.cancel_drag()
        super().hideEvent(event)

    def _auto_scroll(self) -> None:
        bar, view = self._page.verticalScrollBar(), self._page.viewport()
        y = view.mapFromGlobal(self._drag_pos).y()
        step = 0
        if y < _EDGE:
            step = -max(2, round((_EDGE - y) / 4))
        elif y > view.height() - _EDGE:
            step = max(2, round((y - view.height() + _EDGE) / 4))
        if step:
            before = bar.value()
            bar.setValue(before + min(24, max(-24, step)))
            if bar.value() != before:
                self.drag_to(self._drag_pos)

    def _target_at(self, y: float) -> tuple[date, int] | None:
        """The place a goal held at height *y* would be linked into."""
        today = self._page.today()
        best: tuple[float, date, int] | None = None
        day: date | None = None
        index = 0
        for row in self.rows:
            if isinstance(row, DayRow):
                day, index = row.model.day, 0
                if not row.model.can_add or day < today:
                    day = None
                    continue
                spot = row.y() + (row.node_y() if row.model.slim else row.height())
            elif isinstance(row, GoalRow) and not row.model.loose and day is not None:
                if row.goal_id == self._drag_id:
                    continue
                index += 1
                spot = row.y() + row.height()
            else:
                continue
            gap = abs(spot - y)
            if best is None or gap < best[0]:
                best = (gap, day, index)
        if best is None or self._drag_id is None:
            return None
        return best[1], self._page.slot_for(self._drag_id, best[1], best[2])

    def _set_target(self, target: tuple[date, int] | None) -> None:
        self._target = target
        day = None
        spot: float | None = None
        index = 0
        for row in self.rows:
            if isinstance(row, DayRow):
                day, index = row.model.day, 0
                here = target is not None and target == (day, 0)
                row.set_drop(bool(here and row.model.slim))
                if here and not row.model.slim:
                    spot = row.y() + row.height() + LINK / 2 - 4
            elif isinstance(row, GoalRow) and not row.model.loose and target is not None:
                if row.goal_id == self._drag_id:
                    continue
                index += 1
                if target == (day, index):
                    spot = row.y() + row.height() + LINK / 2
        if spot is None:
            self.mark.hide()
        else:
            self.mark.show_at(spot)


# =========================================================================== small pieces


class _PersonMark(QWidget):
    """A person's initial in a circle."""

    def __init__(self, size: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.name = ""
        self.setFixedSize(size, size)

    def set_name(self, name: str) -> None:
        """Show *name*."""
        self.name = name
        self.update()

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802
        p = QPainter(self)
        paint_person(p, QRectF(self.rect()).adjusted(1, 1, -1, -1), self.name)
        p.end()


class _PersonBar(Card):
    """What is coming up with one person, while the page shows only their goals."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(padding=(16, 12, 14, 12), parent=parent)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(12)
        self.mark = _PersonMark(36, self)
        row.addWidget(self.mark)
        texts = QVBoxLayout()
        texts.setContentsMargins(0, 0, 0, 0)
        texts.setSpacing(1)
        self.title = Label("", "label", self)
        self.title.setFont(fonts.font(15, 600))
        self.caption = Label("", "caption", self)
        texts.addWidget(self.title)
        texts.addWidget(self.caption)
        row.addLayout(texts, 1)
        self.clear = Button("Show everyone", "ghost", size="sm", parent=self)
        row.addWidget(self.clear)
        self.body.addLayout(row)

    def set_person(self, name: str, caption: str) -> None:
        """Show *name* and what is coming up."""
        self.mark.set_name(name)
        self.title.setText(f"With {name}")
        self.caption.setText(caption)


class _LooseHead(ChainRow):
    """Heading of the goals left over from earlier days: they hang loose beside the chain."""

    pull_all = Signal()
    show_all = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(28)
        self.set_rail("none", "none")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(CARD_X, 0, 2, 0)
        lay.setSpacing(12)
        self.title = Label("Loose links from earlier days", "caption", self)
        self.title.setFont(fonts.font(12, 600))
        lay.addWidget(self.title)
        lay.addStretch(1)
        self.more = LinkButton("", self, tone="muted", size_px=12)
        self.more.clicked.connect(self.show_all)
        lay.addWidget(self.more)
        self.pull = LinkButton("Pull all into today", self, tone="accent", size_px=12)
        self.pull.clicked.connect(self.pull_all)
        lay.addWidget(self.pull)

    def set_counts(self, total: int, shown: int) -> None:
        """*shown* of *total* are listed."""
        self.more.setText(f"Show all {total}")
        self.more.setVisible(shown < total)
        self.pull.setVisible(total > 1)


class _Gap(ChainRow):
    """Air between the loose links and the chain."""

    def __init__(self, height: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(height)


# =========================================================================== page


class PlanPage(PageScroll):
    """Goals day by day. The shell calls ``on_shown()`` and ``new_goal()`` (Ctrl+N)."""

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(760, parent)
        self._ctx = ctx
        self._seen_today = ctx.today()
        self._first = self._seen_today
        self._last = self._first + timedelta(days=DAYS_STEP - 1)
        self._person: str | None = None
        self._person_past = False
        self._all_loose = False
        self._line_at: tuple[date, int | None] | None = None
        #: The goal the line stands above (None = the end): it stays there when others come and go.
        self._line_before: int | None = None
        self._dirty = True
        self._goals: dict[int, PlannedTask] = {}
        self._days: dict[date, list[PlannedTask]] = {}
        self._loose: list[PlannedTask] = []
        #: The goal of today marked "Next".
        self._next: PlannedTask | None = None
        self._pool: dict[_Key, ChainRow] = {}
        self._menu: Menu | None = None
        self._popover: Popover | None = None

        self.today_button = Button("Today", "ghost", icon="undo", size="md", parent=self.column)
        self.today_button.setToolTip("Back to today")
        self.today_button.clicked.connect(lambda: self.go_to(self.today()))
        self.today_button.hide()
        self.person_button = Button("Everyone", "ghost", icon="person", size="md", parent=self.column)
        self.person_button.setToolTip("Show goals with one person")
        self.person_button.clicked.connect(self.open_people_menu)
        self.date_button = Button("Go to date", "ghost", icon="calendar", size="md", parent=self.column)
        self.date_button.clicked.connect(self.open_calendar)
        self.new_button = Button("New goal", "primary", icon="plus", parent=self.column)
        self.new_button.setToolTip(f"New goal · {display_keys('Ctrl+N')}")
        self.new_button.clicked.connect(lambda: self.new_goal())
        self.header = PageHeader("Plan", [self.today_button, self.person_button, self.date_button, self.new_button], self.column, subtitle=SUBTITLE)
        self.add(self.header)
        self.content_layout.addSpacing(8)
        self.person_bar = _PersonBar(self.column)
        self.person_bar.clear.clicked.connect(lambda: self.set_person(None))
        self.person_bar.hide()
        self.add(self.person_bar)

        self.chain = ChainView(self)
        self.chain.key_action.connect(self._on_key_action)
        self.chain.drop_requested.connect(self._on_drop)
        self.add(self.chain)
        self.line = AddLine(self.chain, default_minutes=DEFAULT_MINUTES)
        self.line.hide()
        self.line.submitted.connect(self._on_line_submitted)
        self.line.details_requested.connect(self._on_line_details)
        self.line.closed.connect(self.close_line)

        self._tick = QTimer(self)
        self._tick.setInterval(_REFRESH_MS)
        self._tick.timeout.connect(lambda: None if self.chain.is_dragging() else self.refresh())
        self.verticalScrollBar().valueChanged.connect(lambda _v: self._sync_today_button())
        ctx.events.data_changed.connect(self._on_data_changed)
        ctx.events.day_changed.connect(self._on_day_changed)
        ctx.engine.state_changed.connect(lambda _s: self._mark_dirty())
        self.refresh()

    # ================================================================== lifecycle
    def today(self) -> date:
        """The logical day."""
        return self._ctx.today()

    def _mark_dirty(self) -> None:
        self._dirty = True
        if self.isVisible():
            self.refresh()

    def _on_data_changed(self, kind: str) -> None:
        if kind in ("tasks", "all", "settings"):
            self._mark_dirty()

    def _on_day_changed(self) -> None:
        self._mark_dirty()

    def on_shown(self) -> None:
        """Refresh: what is late or next depends on the time of day."""
        self.refresh()
        self._sync_today_button()

    def showEvent(self, event: Any) -> None:  # noqa: N802
        super().showEvent(event)
        self._tick.start()

    def hideEvent(self, event: Any) -> None:  # noqa: N802
        self._tick.stop()
        super().hideEvent(event)

    # ================================================================== what is shown
    def person(self) -> str | None:
        """The person the page is filtered by."""
        return self._person

    def days_shown(self) -> list[date]:
        """Days of the chain, top to bottom."""
        return [row.model.day for row in self.chain.rows if isinstance(row, DayRow)]

    def goals_of(self, d: date) -> list[PlannedTask]:
        """Goals shown for *d*, in chain order."""
        return list(self._days.get(d, []))

    def loose_goals(self) -> list[PlannedTask]:
        """Unfinished goals from days before the chain."""
        return list(self._loose)

    def goal_row(self, goal_id: int) -> GoalRow | None:
        """The row of *goal_id* (None when not shown)."""
        row = self._pool.get(("goal", int(goal_id)))
        return row if isinstance(row, GoalRow) else None

    def day_row(self, d: date) -> DayRow | None:
        """The row of day *d* (None when not shown)."""
        row = self._pool.get(("day", d))
        return row if isinstance(row, DayRow) else None

    def start_stop(self) -> _Key | None:
        """Where the keyboard starts: the next goal of today, else today, else the top."""
        if self._next is not None:
            return ("goal", self._next.id)
        stops = self.chain.stops()
        here = ("day", self.today().isoformat())
        return here if here in stops else (stops[0] if stops else None)

    def _load(self) -> None:
        repo, today = self._ctx.repo, self.today()
        if today != self._seen_today:  # a new day: the chain moves on with it
            if self._first == self._seen_today:
                self._first = today
                self._last = max(self._last, today + timedelta(days=DAYS_STEP - 1))
            if self._line_at is not None and self._line_at[0] < today:
                self._line_at = (today, None)  # what is being typed comes along
            self._seen_today = today
        self._days = {}
        if self._person is not None:
            start = None if self._person_past else today
            goals = repo.tasks_with(self._person, start)
            loose = [] if self._person_past else [g for g in repo.tasks_with(self._person) if not g.done and g.plan_date < today]
            for g in goals:
                self._days.setdefault(g.plan_date, []).append(g)
        else:
            for offset in range((self._last - self._first).days + 1):
                self._days[self._first + timedelta(days=offset)] = []
            for g in repo.tasks_between(self._first, self._last):
                self._days[g.plan_date].append(g)
            loose = repo.unfinished_before(min(self._first, today)) if self._first <= today else []
        if self._line_at is not None and self._line_at[1] is not None:
            d, index = self._line_at
            self._line_at = (d, chain.place_above([g.id for g in self.goals_of(d)], self._line_before, index))
        self._next = self._next_today()
        self._loose = loose
        self._goals = {g.id: g for goals in self._days.values() for g in goals} | {g.id: g for g in loose}

    def _next_today(self) -> PlannedTask | None:
        """The goal every other place offers too (:func:`next_goal`). While a session runs the one
        after it, and with the person filter the first one with that person."""
        goals, engine = self.goals_of(self.today()), self._ctx.engine
        if goals and self._person is None and not engine.is_active:
            return next_goal(self._ctx)
        return chain.next_goal(goals, engine.planned_task_id if engine.is_active else None)

    def refresh(self) -> None:
        """Read the goals again and update the rows in place."""
        ctx = self._ctx
        if ctx.repo.closed:
            return
        self._dirty = False
        self._load()
        keep_scroll = self.verticalScrollBar().value()
        rows = self._build_rows()
        self.chain.cancel_drag()
        used = {id(row) for row in rows}
        self._pool = {key: row for key, row in self._pool.items() if id(row) in used}
        self.line.setVisible(id(self.line) in used)
        self.chain.sync(rows)
        self.verticalScrollBar().setValue(keep_scroll)
        self._refresh_header()

    def _row(self, key: _Key, make: Callable[[], ChainRow]) -> Any:
        row = self._pool.get(key)
        if row is None:
            row = self._pool[key] = make()
        return row

    def _build_rows(self) -> list[ChainRow]:
        """Every row, top to bottom: loose links, the way back, the days, the way on."""
        today, person = self.today(), self._person
        rows: list[ChainRow] = self._loose_rows()
        whole_story = person is not None and self._person_past
        if not whole_story:
            rows.append(self._row(("end", "top"), lambda: self._make_end("Earlier days", "chevron_up", True)))
        days = set(self._days)
        if person is not None:
            days.add(today)
        if self._line_at is not None and self._line_at[0] not in days:
            self._line_at = None
        for d in sorted(days):
            rows += self._day_rows(d, self._days.get(d, []))
        more = self._row(("end", "bottom"), lambda: self._make_end("Show more days", "chevron_down", False))
        more.button.setVisible(person is None)
        rows.append(more)
        self._link(rows)
        return rows

    def _loose_rows(self) -> list[ChainRow]:
        if not self._loose:
            self._all_loose = False
            return []
        head = self._row(("loose", 0), self._make_loose_head)
        shown = self._loose if self._all_loose else self._loose[:LOOSE_SHOWN]
        head.set_counts(len(self._loose), len(shown))
        rows: list[ChainRow] = [head]
        for i, g in enumerate(shown):
            row = self._goal_widget(GoalModel(g, loose=fmt_date_short(g.plan_date), can_insert=False, when=self._when(g)))
            row.set_rail("none" if i == 0 else "loose", "loose")
            rows.append(row)
        gap = self._row(("gap", 0), lambda: _Gap(10, self.chain))
        gap.set_rail("none", "none")
        return [*rows, gap]

    def _day_rows(self, d: date, goals: list[PlannedTask]) -> list[ChainRow]:
        """The row of day *d*, its goals and its open end (or the line being typed)."""
        today, person, engine = self.today(), self._person, self._ctx.engine
        open_day = d >= today  # nothing is added to days that are over
        typing = self._line_at is not None and self._line_at[0] == d
        slim = not goals and d != today and not typing
        title, caption = self._day_words(d, slim)
        model = DayModel(
            d,
            title,
            caption,
            total=len(goals),
            done=sum(1 for g in goals if g.done),
            planned_minutes=chain.planned_minutes(goals),
            goal_minutes=int(self._ctx.settings.get("daily_goal_minutes")) if person is None else 0,
            is_today=d == today,
            is_past=not open_day,
            slim=slim,
            can_add=open_day,
        )
        day_row = self._row(("day", d), lambda: self._make_day(model))
        day_row.apply(model)
        # overlaps count with the whole day, also while only one person's goals are shown
        whole = goals if person is None or not goals else self._ctx.repo.tasks_for_date(d)
        clash = chain.clashes(whole, self._ctx.day_start_hour()) if open_day else {}
        running = engine.planned_task_id if engine.is_active else None
        rows: list[ChainRow] = [day_row]
        for g in goals:
            other = clash.get(g.id)
            state = "done" if g.done else "now" if g.id == running else "next" if self._next is not None and g.id == self._next.id else "open"
            rows.append(
                self._goal_widget(
                    GoalModel(
                        g,
                        state,
                        when=self._when(g),
                        late=self._is_late(g),
                        clash=other.title if other is not None else "",
                        can_insert=person is None and open_day,
                        can_start=not engine.is_active,
                    )
                )
            )
        if typing and self._line_at is not None:
            index = self._line_at[1]
            rows.insert(len(rows) if index is None else min(len(rows), index + 1), self.line)
        elif open_day and not slim:
            add = self._row(("add", d), lambda: self._make_add(d))
            add.set_text(*self._add_words(d, goals))
            rows.append(add)
        return rows

    @staticmethod
    def _link(rows: list[ChainRow]) -> None:
        """Give every link its look: filled when it leads to a finished goal, or on from a day whose
        last goal is finished."""
        linked = [r for r in rows if not isinstance(r, (_LooseHead, _Gap)) and not (isinstance(r, GoalRow) and r.model.loose)]

        def finished(row: ChainRow) -> bool:
            return isinstance(row, GoalRow) and row.model.goal.done

        looks = ["none"]
        for upper, lower in zip(linked, linked[1:]):
            looks.append("done" if finished(lower) or (isinstance(lower, DayRow) and finished(upper)) else "open")
        looks.append("none")
        for row, above, below in zip(linked, looks, looks[1:]):
            if not isinstance(row, EndRow):
                row.set_rail(above, below)

    def _add_words(self, d: date, goals: list[PlannedTask]) -> tuple[str, str]:
        if self._person is not None:
            return f"Add a goal with {self._person}", ""
        if d == self.today() and not self._goals:
            return "Start your chain", "Add the first thing you want to get done today. Every goal after it links on below."
        return ("Add a goal" if goals or d != self.today() else "Add the first goal of the day"), ""

    def _day_words(self, d: date, slim: bool) -> tuple[str, str]:
        today = self.today()
        near = {0: "Today", 1: "Tomorrow", -1: "Yesterday"}.get((d - today).days)
        year = f" {d.year}" if d.year != today.year else ""
        if near is None or slim:
            return near or WEEKDAYS_LONG[d.weekday()], f"{d.day} {MONTHS_LONG[d.month - 1]}{year}"
        return near, fmt_date_long(d) + year

    def _when(self, g: PlannedTask) -> str:
        return fmt_hhmm(g.at, self._ctx.use_24h()) if g.at else ""

    def _is_late(self, g: PlannedTask) -> bool:
        due = chain.due_at(g, self._ctx.day_start_hour())
        return bool(not g.done and g.plan_date == self.today() and due is not None and self._ctx.clock.now() >= due + timedelta(minutes=1))

    # ------------------------------------------------------------------ making rows
    def _make_loose_head(self) -> _LooseHead:
        head = _LooseHead(self.chain)
        head.pull_all.connect(self.pull_all)
        head.show_all.connect(self._show_all_loose)
        return head

    def _make_end(self, text: str, icon: str, top: bool) -> EndRow:
        row = EndRow(text, icon, top=top, parent=self.chain)
        row.clicked.connect(self.show_earlier if top else self.show_more)
        return row

    def _make_day(self, model: DayModel) -> DayRow:
        row = DayRow(model, self.chain)
        row.add_requested.connect(lambda d: self.open_line(d))
        return row

    def _make_add(self, d: date) -> AddRow:
        row = AddRow(d, self.chain)
        row.clicked.connect(lambda day: self.open_line(day))
        return row

    def _goal_widget(self, model: GoalModel) -> GoalRow:
        key = ("goal", model.goal.id)
        row = self._pool.get(key)
        if isinstance(row, GoalRow):
            row.apply(model)
            return row
        row = GoalRow(model, self.chain)
        row.toggle_requested.connect(self.toggle_done)
        row.insert_requested.connect(self.insert_before)
        row.start_requested.connect(self.start_goal)
        row.menu_requested.connect(self.open_menu)
        row.edit_requested.connect(self.edit_goal)
        row.pull_requested.connect(self.pull_into_today)
        row.pressed.connect(self._on_pressed)
        row.drag_started.connect(self.chain.begin_drag)
        row.drag_moved.connect(self.chain.drag_to)
        row.drag_finished.connect(self.chain.finish_drag)
        row.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        row.customContextMenuRequested.connect(lambda pos, gid=model.goal.id: self.open_menu(gid, pos))
        self._pool[key] = row
        return row

    # ------------------------------------------------------------------ header
    def _refresh_header(self) -> None:
        name = self._person
        self.person_button.setVisible(name is not None or bool(self._ctx.repo.people()))
        self.person_button.setText(f"With {name}" if name else "Everyone")
        self.person_bar.setVisible(name is not None)
        if name is not None:
            self.person_bar.set_person(name, self._coming_up(name))
        self._sync_today_button()

    def _coming_up(self, name: str) -> str:
        """"3 goals coming up. Next: Thu 15 Oct, 15:00"."""
        goals = [g for g in self._ctx.repo.tasks_with(name, self.today()) if not g.done]
        if not goals:
            return "Nothing coming up"
        first = goals[0]
        when = day_name(first.plan_date, self.today())
        if first.at:
            when += f" at {self._when(first)}"
        count = "1 goal coming up" if len(goals) == 1 else f"{len(goals)} goals coming up"
        return f"{count}. Next: {when}"

    def _sync_today_button(self) -> None:
        row = self.day_row(self.today())
        shown = False
        if row is None:
            shown = True
        elif self.isVisible():
            y = row.mapTo(self.viewport(), QPoint(0, 0)).y()
            shown = y + row.height() < 0 or y > self.viewport().height()
        self.today_button.setVisible(shown)

    # ================================================================== moving around
    def reveal(self, row: QWidget) -> None:
        """Scroll until *row* is in view (after layouts have settled)."""

        def go() -> None:
            if _is_valid(row) and row.isVisible():
                self.ensureWidgetVisible(row, 0, 40)

        if self.isVisible():
            self.chain.layout().activate()
            self.column.layout().activate()
        go()
        QTimer.singleShot(0, self, go)

    def show_more(self) -> None:
        """Link more days to the end."""
        self._last += timedelta(days=DAYS_STEP)
        self.refresh()

    def show_earlier(self) -> None:
        """Show the days before the first one."""
        if self._person is not None:
            self._person_past = True
            self.refresh()
            return
        bar = self.verticalScrollBar()
        from_end = bar.maximum() - bar.value()
        self._first -= timedelta(days=DAYS_STEP)
        self.refresh()
        QTimer.singleShot(0, self, lambda: bar.setValue(bar.maximum() - from_end))

    def go_to(self, d: date) -> None:
        """Show day *d* and put the keyboard on it. Days that are far away get a chain of their own."""
        today = self.today()
        if self._person is not None:
            self.set_person(None)
        if d == today and not self._first <= today <= self._last:
            self._first, self._last = today, today + timedelta(days=DAYS_STEP - 1)
        elif d < self._first:
            if (self._first - d).days <= _NEAR_DAYS:
                self._first = d
            else:
                self._first, self._last = d, d + timedelta(days=DAYS_STEP - 1)
        elif d > self._last:
            if (d - self._last).days <= _NEAR_DAYS:
                self._last = d + timedelta(days=2)
            else:
                self._first, self._last = d, d + timedelta(days=DAYS_STEP - 1)
        self.refresh()
        self.chain.setFocus(Qt.FocusReason.OtherFocusReason)
        self.chain.select(("day", d.isoformat()), keyboard=True, reveal=False)
        QTimer.singleShot(0, self, lambda: self._scroll_to_day(d))

    def _scroll_to_day(self, d: date) -> None:
        row = self.day_row(d)
        if row is None:
            return
        if d == self._first and d == self.today() and not self._loose:
            self.scroll_to_top()
            return
        y = row.mapTo(self.widget(), QPoint(0, 0)).y()
        self.verticalScrollBar().setValue(max(0, y - 24))

    def _marks(self, first: date, last: date) -> set[date]:
        return {g.plan_date for g in self._ctx.repo.tasks_between(first, last)}

    def _pick_date(
        self,
        anchor: QWidget,
        chosen: Callable[[date], None],
        *,
        value: date | None = None,
        minimum: date | None = None,
        anchor_rect: QRect | None = None,
    ) -> Popover:
        picker = MonthPicker(self.today(), value, minimum=minimum, marks=self._marks)
        pop = Popover(anchor, picker, align="right", anchor_rect=anchor_rect)

        def picked(d: date) -> None:
            pop.dismiss()
            chosen(d)

        picker.picked.connect(picked)
        pop.closed.connect(lambda: setattr(self, "_popover", None))
        pop.closed.connect(pop.deleteLater)
        self._popover = pop
        pop.open()
        picker.grid.setFocus(Qt.FocusReason.OtherFocusReason)
        return pop

    def open_calendar(self) -> Popover:
        """Pick a date to go to."""
        return self._pick_date(self.date_button, self.go_to)

    def popover(self) -> Popover | None:
        """The open calendar (tests)."""
        return self._popover

    # ------------------------------------------------------------------ people
    def set_person(self, name: str | None) -> None:
        """Show only goals with *name* (None = everyone)."""
        name = (name or "").strip() or None
        if name == self._person:
            return
        self._person, self._person_past = name, False
        self._line_at = None
        self.refresh()
        self.scroll_to_top()

    def open_people_menu(self) -> Menu:
        """The names in use, the most recent first."""
        menu = Menu(self, delete_on_hide=True)
        menu.add_action("Everyone", lambda: self.set_person(None), checkable=True, checked=self._person is None)
        menu.add_separator()
        for name in self._ctx.repo.people()[:_PEOPLE_SHOWN]:
            current = self._person is not None and name.casefold() == self._person.casefold()
            menu.add_action(name.replace("&", "&&"), lambda n=name: self.set_person(n), checkable=True, checked=current)
        self._menu = menu
        menu.popup_below(self.person_button, align="right")
        return menu

    # ================================================================== adding
    def open_line(self, d: date, index: int | None = None) -> None:
        """Type a goal into the chain of *d* at *index* (None = the end)."""
        if d < self.today():
            return
        self._put_line(d, index)
        if self._person is not None and d not in self._days:
            self._days[d] = []
        self.line.prepare(self._ctx.repo.people(), lambda at: fmt_hhmm(at, self._ctx.use_24h()), self._person)
        self.refresh()
        self.line.focus()
        self.reveal(self.line)

    def _put_line(self, d: date, index: int | None) -> None:
        self._line_at = (d, index)
        self._line_before = next((g.id for g in self.goals_of(d)[index:]), None) if index is not None else None

    def insert_before(self, goal_id: int) -> None:
        """Type a goal into the link above *goal_id*."""
        goal = self._goals.get(int(goal_id))
        if goal is None:
            return
        ids = [g.id for g in self.goals_of(goal.plan_date)]
        if goal.id in ids:
            self.open_line(goal.plan_date, ids.index(goal.id))

    def close_line(self) -> None:
        """Stop typing; the keyboard goes back to the chain."""
        had_focus = self.line.isAncestorOf(QApplication.focusWidget()) if QApplication.focusWidget() is not None else False
        place, self._line_at = self._line_at, None
        self.line.clear()
        if had_focus:
            self.chain.setFocus(Qt.FocusReason.OtherFocusReason)
        self.refresh()
        if had_focus and place is not None and self.chain.current() is None:
            self.chain.select(("day", place[0].isoformat()), keyboard=True)

    def line_place(self) -> tuple[date, int | None] | None:
        """Where a goal is being typed (None = nowhere)."""
        return self._line_at

    def add_goal(self, d: date, typed: QuickGoal, index: int | None = None) -> int | None:
        """Add a goal to *d* at *index* (None = the end). Returns its id (None without a name)."""
        if not typed.title.strip():
            return None
        repo = self._ctx.repo
        with repo.transaction():
            goal_id = repo.add_task(
                typed.title,
                typed.minutes or DEFAULT_MINUTES,
                typed.project,
                plan_date=d,
                person=typed.person,
                at=typed.at,
            )
            repo.place_task(goal_id, d, index)
        self._changed()
        return goal_id

    def _on_line_submitted(self, typed: QuickGoal) -> None:
        if self._line_at is None:
            return
        d, index = self._line_at
        goal_id = self.add_goal(d, typed, index)
        if goal_id is None:
            return
        self.line.clear()
        if index is not None:  # keep typing right below the goal just added
            ids = [g.id for g in self.goals_of(d)]
            self._put_line(d, ids.index(goal_id) + 1 if goal_id in ids else None)
        self.line.prepare(self._ctx.repo.people(), lambda at: fmt_hhmm(at, self._ctx.use_24h()), self._person)
        self.refresh()
        self.chain.select(("goal", goal_id), reveal=False)
        self.line.focus()
        self.reveal(self.line)

    def _on_line_details(self, typed: QuickGoal) -> None:
        if self._line_at is None:
            return
        d, index = self._line_at
        self.close_line()
        self.new_goal(d, index=index, typed=typed)

    def new_goal(self, d: date | None = None, *, index: int | None = None, typed: QuickGoal | None = None) -> GoalEditorSheet | None:
        """Open the form for a new goal (Ctrl+N on this page) on *d*, the selected day or today."""
        window = self._ctx.window
        if window is None:
            return None
        if d is None:
            d = max(self.today(), self._selected_day() or self.today())
        if typed is None and self._person is not None:
            typed = QuickGoal("", person=self._person)
        sheet = GoalEditorSheet(self._ctx, day=d, index=index, typed=typed, default_minutes=DEFAULT_MINUTES)
        sheet.saved.connect(self._on_saved)
        window.show_sheet(sheet)
        return sheet

    def _selected_day(self) -> date | None:
        current = self.chain.current()
        if current is None or not self.chain.hasFocus():
            return None
        if current[0] == "day":
            return date.fromisoformat(current[1])
        goal = self._goals.get(current[1])
        return goal.plan_date if goal is not None else None

    def edit_goal(self, goal_id: int) -> GoalEditorSheet | None:
        """Open the form for *goal_id*."""
        window, goal = self._ctx.window, self._ctx.repo.get_task(int(goal_id))
        if window is None or goal is None:
            return None
        sheet = GoalEditorSheet(self._ctx, goal)
        sheet.saved.connect(self._on_saved)
        window.show_sheet(sheet)
        return sheet

    def _on_saved(self, goal_id: int) -> None:
        goal = self._ctx.repo.get_task(int(goal_id))
        if goal is None:
            return
        if self._person is None and not self._first <= goal.plan_date <= self._last:
            d = goal.plan_date
            if 0 < (d - self._last).days <= _NEAR_DAYS:
                self._last = d
            else:
                self._toast(f"Saved for {day_name(d, self.today())}", "Show", lambda: self.go_to(d))
        self.refresh()
        if ("goal", goal.id) in self.chain.stops():
            self.chain.select(("goal", goal.id))

    # ================================================================== goal actions
    def _changed(self) -> None:
        self._ctx.events.data_changed.emit("tasks")
        if self._dirty or not self.isVisible():
            self.refresh()

    def _toast(self, text: str, action: str | None = None, on_action: Callable[[], None] | None = None) -> None:
        window = self._ctx.window
        if window is not None:
            window.show_toast(text, "info", action, on_action, _UNDO_MS if action else 3500)

    def _on_pressed(self, goal_id: int) -> None:
        self.chain.setFocus(Qt.FocusReason.MouseFocusReason)
        self.chain.select(("goal", goal_id), keyboard=False, reveal=False)

    def _on_key_action(self, action: str, stop: _Key) -> None:
        kind, value = stop
        if kind == "day":
            if action in ("open", "add"):
                self.open_line(date.fromisoformat(value))
            return
        goal_id = int(value)
        if action == "toggle":
            self.toggle_done(goal_id)
        elif action == "start":
            self.start_goal(goal_id)
        elif action == "open":
            self.edit_goal(goal_id)
        elif action == "add":
            self.add_below(goal_id)
        elif action == "delete":
            self.delete_goal(goal_id)
        elif action == "menu":
            self.open_menu(goal_id)
        elif action in ("up", "down"):
            self.move_goal(goal_id, -1 if action == "up" else 1)

    def add_below(self, goal_id: int) -> None:
        """Type a goal into the link below *goal_id*."""
        goal = self._goals.get(int(goal_id))
        if goal is None:
            return
        ids = [g.id for g in self.goals_of(goal.plan_date)]
        if self._person is not None or goal.id not in ids:
            self.open_line(max(goal.plan_date, self.today()))
        else:
            self.open_line(goal.plan_date, ids.index(goal.id) + 1)

    def toggle_done(self, goal_id: int) -> None:
        """Finished ↔ not finished."""
        goal = self._ctx.repo.get_task(int(goal_id))
        if goal is None:
            return
        self._ctx.repo.set_task_done(goal.id, not goal.done)
        self._changed()

    def start_goal(self, goal_id: int) -> int | None:
        """Start a focus session on *goal_id* and show it. Never touches a session that is running."""
        goal, engine = self._ctx.repo.get_task(int(goal_id)), self._ctx.engine
        if goal is None or goal.done:
            return None
        if engine.is_active:
            self._toast("Finish the session you're in first")
            return None
        sid = engine.start(goal.title, goal.minutes, goal.project, planned_task_id=goal.id)
        if sid is not None:
            self._ctx.events.navigate.emit("focus")
        return sid

    def _place(self, goal: PlannedTask) -> Callable[[], None]:
        """What puts *goal* back where it is now."""
        ids = [g.id for g in self._ctx.repo.tasks_for_date(goal.plan_date)]
        index = ids.index(goal.id) if goal.id in ids else None

        def back() -> None:
            if self._ctx.repo.closed:
                return
            self._ctx.repo.place_task(goal.id, goal.plan_date, index)
            self._changed()
            self.chain.select(("goal", goal.id) if ("goal", goal.id) in self.chain.stops() else None)

        return back

    def move_to(self, goal_id: int, d: date, index: int | None = None, *, say: bool = True) -> bool:
        """Link *goal_id* into day *d* (undoable from its toast)."""
        goal = self._ctx.repo.get_task(int(goal_id))
        if goal is None:
            return False
        back = self._place(goal)
        self._ctx.repo.place_task(goal.id, d, index)
        self._changed()
        if ("goal", goal.id) in self.chain.stops():
            self.chain.select(("goal", goal.id))
        if say and d != goal.plan_date:
            near = {0: "today", 1: "tomorrow"}.get((d - self.today()).days) or fmt_date_short(d)
            self._toast(f"Moved {_quote(goal.title)} to {near}", "Undo", back)
        return True

    def pull_into_today(self, goal_id: int) -> bool:
        """Link a goal from an earlier day into today's chain."""
        return self.move_to(goal_id, self.today())

    def pull_all(self) -> None:
        """Link every loose goal into today's chain (one Undo for all)."""
        goals, today = list(self._loose), self.today()
        if not goals:
            return
        back = [self._place(g) for g in goals]
        with self._ctx.repo.transaction():
            for g in goals:
                self._ctx.repo.place_task(g.id, today)
        self._changed()

        def undo() -> None:
            for fn in back:  # top to bottom, so each finds the ones above it already in place
                fn()

        self._toast(f"Moved {len(goals)} goals to today", "Undo", undo)

    def slot_for(self, goal_id: int, d: date, index: int) -> int:
        """The index *goal_id* really gets when it is dropped at *index* of *d*."""
        goal = self._goals.get(int(goal_id))
        others = [g for g in self._days.get(d, []) if g.id != goal_id]
        return chain.slot(others, goal.at if goal is not None else None, index, self._ctx.day_start_hour())

    def can_drag(self, goal_id: int) -> bool:
        """False while only one person's goals are shown (their places among the others are hidden)."""
        return self._person is None and int(goal_id) in self._goals

    def _on_drop(self, goal_id: int, d: date, index: int) -> None:
        goal = self._goals.get(int(goal_id))
        if goal is None:
            return
        ids = [g.id for g in self.goals_of(d)]
        if goal.plan_date == d and goal_id in ids and ids.index(goal_id) == index:
            return
        self.move_to(goal_id, d, index)

    def move_goal(self, goal_id: int, delta: int) -> bool:
        """Move a goal to the next place up (-1) or down (+1) the chain: within its day, else to the
        end of the day before / the start of the day after (never into a day that is over).

        A goal with a time skips the places that would put the times out of order.
        """
        goal = self._goals.get(int(goal_id))
        if goal is None or self._person is not None:
            if goal is not None:
                self._toast("Show everyone to change the order")
            return False
        today, d = self.today(), goal.plan_date
        if d < today:  # a loose goal, or one of a day that is over
            return self.move_to(goal.id, today, 0) if delta > 0 else False
        ids = [g.id for g in self.goals_of(d)]
        here = ids.index(goal.id)
        there = here + delta
        if 0 <= there < len(ids) and self.slot_for(goal.id, d, there) == there:
            return self.move_to(goal.id, d, there, say=False)
        target = d + timedelta(days=delta)
        if target < today:
            return False
        if target > self._last:
            self._last = target
        # only a jump over the rest of the day needs a word (and an Undo)
        jumped = 0 <= there < len(ids)
        return self.move_to(goal.id, target, None if delta < 0 else 0, say=jumped)

    def move_to_next_day(self, goal_id: int) -> bool:
        """Today's (and older) goals go to tomorrow, later ones to the day after theirs."""
        goal = self._ctx.repo.get_task(int(goal_id))
        if goal is None:
            return False
        return self.move_to(goal.id, max(goal.plan_date, self.today()) + timedelta(days=1))

    def pick_day_for(self, goal_id: int) -> Popover | None:
        """Pick the date to move *goal_id* to."""
        row, goal = self.goal_row(goal_id), self._goals.get(int(goal_id))
        if row is None or goal is None:
            return None
        # by the ⋯ button, but held by the row: the button hides when the chain loses the focus
        spot = row.more_button.geometry() if row.more_button is not None else None
        return self._pick_date(row, lambda d: self._move_and_show(goal.id, d), value=goal.plan_date, minimum=self.today(), anchor_rect=spot)

    def _move_and_show(self, goal_id: int, d: date) -> None:
        goal = self._ctx.repo.get_task(int(goal_id))
        if goal is None or goal.plan_date == d:
            return  # the day it is on already: it keeps its place
        if self._person is None and self._last < d <= self._last + timedelta(days=_NEAR_DAYS):
            self._last = d
        self.move_to(goal_id, d)

    def duplicate_goal(self, goal_id: int) -> int | None:
        """Add an unfinished copy right below *goal_id*."""
        goal, repo = self._ctx.repo.get_task(int(goal_id)), self._ctx.repo
        if goal is None:
            return None
        d = max(goal.plan_date, self.today())
        ids = [g.id for g in repo.tasks_for_date(d)]
        with repo.transaction():
            copy = repo.add_task(goal.title, goal.minutes, goal.project, d, fear=goal.fear, person=goal.person, at=goal.at)
            repo.place_task(copy, d, ids.index(goal.id) + 1 if goal.id in ids else None)
        self._changed()
        self.chain.select(("goal", copy) if ("goal", copy) in self.chain.stops() else None)
        return copy

    def delete_goal(self, goal_id: int) -> None:
        """Delete *goal_id*; the toast's Undo puts it back where it was."""
        repo = self._ctx.repo
        goal = repo.get_task(int(goal_id))
        if goal is None:
            return
        stops = self.chain.stops()
        here = ("goal", goal.id)
        after: _Key | None = None
        if self.chain.current() == here and here in stops:
            i = stops.index(here)
            near = stops[i + 1] if i + 1 < len(stops) and stops[i + 1][0] == "goal" else stops[i - 1] if i else None
            after = near
        ids = [g.id for g in repo.tasks_for_date(goal.plan_date)]
        index = ids.index(goal.id)
        repo.delete_task(goal.id)
        self._changed()
        if after is not None:
            self.chain.select(after)

        def undo() -> None:
            if repo.closed:
                return
            with repo.transaction():
                back = repo.restore_task(goal)
                repo.place_task(back, goal.plan_date, index)
            self._changed()
            self.chain.select(("goal", back) if ("goal", back) in self.chain.stops() else None)

        self._toast(f"Deleted {_quote(goal.title)}", "Undo", undo)

    # ------------------------------------------------------------------ menu
    def open_menu(self, goal_id: int, pos: QPoint | None = None) -> Menu | None:
        """The ⋯ menu of a goal."""
        row, goal = self.goal_row(goal_id), self._goals.get(int(goal_id))
        if row is None or goal is None:
            return None
        gid, today = goal.id, self.today()
        menu = Menu(self, delete_on_hide=True)
        if not goal.done and not self._ctx.engine.is_active:
            menu.add_action("Start focus", lambda: self.start_goal(gid), icon="play", shortcut_text="S")
        menu.add_action("Edit", lambda: self.edit_goal(gid), icon="edit", shortcut_text="Enter")
        menu.add_action("Not done" if goal.done else "Done", lambda: self.toggle_done(gid), icon="undo" if goal.done else "check", shortcut_text="Space")
        menu.add_separator()
        if goal.plan_date < today and not goal.done:
            menu.add_action("Move to today", lambda: self.pull_into_today(gid), icon="chain")
        menu.add_action("Move to tomorrow" if goal.plan_date <= today else "Move to the next day", lambda: self.move_to_next_day(gid), icon="arrow_right")
        menu.add_action("Move to a date…", lambda: self.pick_day_for(gid), icon="calendar")
        menu.add_action("Duplicate", lambda: self.duplicate_goal(gid), icon="plus")
        if goal.person and self._person is None:
            name = goal.person.replace("&", "&&")
            menu.add_action(f"Everything with {name}", lambda n=goal.person: self.set_person(n), icon="person")
        menu.add_separator()
        menu.add_action("Delete", lambda: self.delete_goal(gid), icon="trash", shortcut_text="Del", danger=True)
        row.set_actions_pinned(True)
        menu.aboutToHide.connect(lambda r=row: _is_valid(r) and r.set_actions_pinned(False))
        self._menu = menu
        if pos is not None:
            menu.popup(row.mapToGlobal(pos))
        else:
            menu.popup_below(row.more_button or row, align="right")
        return menu

    def last_menu(self) -> Menu | None:
        """The menu opened last (tests)."""
        return self._menu

    def _show_all_loose(self) -> None:
        self._all_loose = True
        self.refresh()
