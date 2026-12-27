"""MonthPicker: a small month calendar to pick a day from (popover content).

One tab stop: ←/→/↑/↓ move by a day / a week, Page Up/Down by a month, Home = today, Enter or Space
picks. Days with something planned carry a dot under the number; days before ``minimum`` are dimmed
and can't be picked.
"""

from __future__ import annotations

from calendar import monthrange
from collections.abc import Callable, Collection
from datetime import date, timedelta
from typing import Any

from PySide6.QtCore import QPoint, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QKeyEvent, QMouseEvent, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from madhura.core.days import week_start
from madhura.core.timefmt import MONTHS_LONG, WEEKDAYS_SHORT, fmt_date_long
from madhura.ui import fonts, theme
from madhura.ui.widgets._common import is_keyboard_reason
from madhura.ui.widgets.buttons import IconButton, LinkButton
from madhura.ui.widgets.labels import Label

__all__ = ["MonthPicker"]

_CELL = 34
_HEAD = 24
_ROWS = 6


def _add_months(d: date, n: int) -> date:
    index = d.year * 12 + d.month - 1 + n
    year, month = divmod(index, 12)
    month += 1
    return date(year, month, min(d.day, monthrange(year, month)[1]))


class _Grid(QWidget):
    """The painted 7 × 6 day grid of one month."""

    def __init__(self, picker: MonthPicker) -> None:
        super().__init__(picker)
        self._picker = picker
        self._hover: date | None = None
        self._keyboard = False
        self.setFixedSize(7 * _CELL, _HEAD + _ROWS * _CELL)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName("Day")

    def sizeHint(self) -> QSize:  # noqa: N802
        return self.size()

    def rect_of(self, d: date) -> QRectF:
        """Cell rectangle of *d* (it must be on the page)."""
        i = (d - self._picker.first_shown()).days
        return QRectF((i % 7) * _CELL, _HEAD + (i // 7) * _CELL, _CELL, _CELL)

    def _date_at(self, pos: QPoint) -> date | None:
        col, row = pos.x() // _CELL, (pos.y() - _HEAD) // _CELL
        if pos.y() < _HEAD or not (0 <= col < 7 and 0 <= row < _ROWS):
            return None
        return self._picker.first_shown() + timedelta(days=row * 7 + col)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self._hover = self._date_at(event.position().toPoint())
        self.update()

    def leaveEvent(self, event: Any) -> None:  # noqa: N802
        self._hover = None
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        d = self._date_at(event.position().toPoint())
        if event.button() == Qt.MouseButton.LeftButton and d is not None:
            self._picker.pick(d)
        event.accept()

    def focusInEvent(self, event: Any) -> None:  # noqa: N802
        self._keyboard = is_keyboard_reason(event.reason()) or event.reason() == Qt.FocusReason.OtherFocusReason
        self.update()
        super().focusInEvent(event)

    def focusOutEvent(self, event: Any) -> None:  # noqa: N802
        self.update()
        super().focusOutEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        steps = {Qt.Key.Key_Left: -1, Qt.Key.Key_Right: 1, Qt.Key.Key_Up: -7, Qt.Key.Key_Down: 7}
        key, picker = event.key(), self._picker
        self._keyboard = True
        if key in steps:
            picker.set_cursor(picker.cursor_date() + timedelta(days=steps[Qt.Key(key)]))
        elif key in (Qt.Key.Key_PageUp, Qt.Key.Key_PageDown):
            picker.set_cursor(_add_months(picker.cursor_date(), 1 if key == Qt.Key.Key_PageDown else -1))
        elif key == Qt.Key.Key_Home:
            picker.set_cursor(picker.today())
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            picker.pick(picker.cursor_date())
        else:
            super().keyPressEvent(event)
            return
        event.accept()

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802
        pal = theme.palette()
        picker = self._picker
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setFont(fonts.font(11, 600))
        p.setPen(QColor(pal.text_subtle))
        for col, name in enumerate(WEEKDAYS_SHORT):
            p.drawText(QRectF(col * _CELL, 0, _CELL, _HEAD), int(Qt.AlignmentFlag.AlignCenter), name[:2])
        first = picker.first_shown()
        for i in range(7 * _ROWS):
            d = first + timedelta(days=i)
            cell = self.rect_of(d).adjusted(2, 2, -2, -2)
            allowed = picker.is_allowed(d)
            chosen = d == picker.value()
            if chosen:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(pal.accent))
                p.drawEllipse(cell)
            elif d == self._hover and allowed:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(pal.hover))
                p.drawEllipse(cell)
            if d == picker.cursor_date() and self.hasFocus() and self._keyboard:
                p.setPen(QPen(QColor(pal.text if chosen else pal.accent), 1.5))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(cell.adjusted(0.75, 0.75, -0.75, -0.75))
            color = QColor(pal.accent_text) if chosen else QColor(pal.accent if d == picker.today() else pal.text)
            if not chosen and (not allowed or d.month != picker.month().month):
                color = theme.with_alpha(pal.text_subtle, 0.75 if allowed else 0.4)
            p.setFont(fonts.font(13, 600 if d == picker.today() or chosen else 400, tabular=True))
            p.setPen(color)
            p.drawText(cell, int(Qt.AlignmentFlag.AlignCenter), str(d.day))
            if d in picker.marked():
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(pal.accent_text) if chosen else theme.with_alpha(pal.accent, 1.0 if allowed else 0.5))
                p.drawEllipse(QPointF(cell.center().x(), cell.bottom() - 4), 1.75, 1.75)
        p.end()


class MonthPicker(QWidget):
    """Month title with previous / next buttons, the day grid and a "Today" link.

    ``marks(first, last)`` returns the days to put a dot under. Emits ``picked(date)``.
    """

    picked = Signal(object)

    def __init__(
        self,
        today: date,
        value: date | None = None,
        parent: QWidget | None = None,
        *,
        minimum: date | None = None,
        marks: Callable[[date, date], Collection[date]] | None = None,
    ) -> None:
        super().__init__(parent)
        self._today = today
        self._value = value
        self._minimum = minimum
        self._marks_fn = marks
        self._marked: Collection[date] = ()
        self._cursor = value or today
        self._month = self._cursor.replace(day=1)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        head = QHBoxLayout()
        head.setContentsMargins(6, 0, 0, 0)
        head.setSpacing(2)
        self.title = Label("", "label", self)
        self.title.setFont(fonts.font(14, 600))
        head.addWidget(self.title, 1)
        self.today_link = LinkButton("Today", self, tone="accent", size_px=12)
        self.today_link.clicked.connect(lambda: self.pick(self._today))
        head.addWidget(self.today_link)
        head.addSpacing(6)
        self.previous = IconButton("chevron_left", "Previous month", 28, self)
        self.next = IconButton("chevron_right", "Next month", 28, self)
        self.previous.clicked.connect(lambda: self.show_month(_add_months(self._month, -1)))
        self.next.clicked.connect(lambda: self.show_month(_add_months(self._month, 1)))
        head.addWidget(self.previous)
        head.addWidget(self.next)
        lay.addLayout(head)
        self.grid = _Grid(self)
        lay.addWidget(self.grid)
        self.setFixedWidth(7 * _CELL)
        self.setFocusProxy(self.grid)
        self.show_month(self._month)

    # ------------------------------------------------------------------ state
    def today(self) -> date:
        """The day marked as today."""
        return self._today

    def value(self) -> date | None:
        """The chosen day (filled)."""
        return self._value

    def month(self) -> date:
        """First day of the month shown."""
        return self._month

    def cursor_date(self) -> date:
        """The day the keyboard is on."""
        return self._cursor

    def marked(self) -> Collection[date]:
        """Days with a dot."""
        return self._marked

    def first_shown(self) -> date:
        """The Monday in the top left cell."""
        return week_start(self._month)

    def is_allowed(self, d: date) -> bool:
        """False for days before the minimum."""
        return self._minimum is None or d >= self._minimum

    def show_month(self, d: date) -> None:
        """Show the month of *d*."""
        self._month = d.replace(day=1)
        self.title.setText(f"{MONTHS_LONG[d.month - 1]} {d.year}")
        if self._marks_fn is not None:
            first = self.first_shown()
            self._marked = self._marks_fn(first, first + timedelta(days=7 * _ROWS - 1))
        self.grid.update()

    def set_cursor(self, d: date) -> None:
        """Move the keyboard cursor to *d* (at most back to the minimum), turning the page when
        needed."""
        if self._minimum is not None:
            d = max(d, self._minimum)
        self._cursor = d
        if (d.year, d.month) != (self._month.year, self._month.month):
            self.show_month(d)
        self.grid.setAccessibleDescription(fmt_date_long(d))
        self.grid.update()

    def pick(self, d: date) -> None:
        """Choose *d* (ignored before the minimum)."""
        if not self.is_allowed(d):
            return
        self._value = self._cursor = d
        self.grid.update()
        self.picked.emit(d)
