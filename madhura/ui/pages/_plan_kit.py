"""The painted pieces of the Plan page's chain.

The chain is one line down the left side (:data:`RAIL_X`) with a node on it for every day and every
goal. Each row of the page is a :class:`ChainRow` that paints its own stretch of that line, above
and below its node, so rows stacked without gaps read as one unbroken chain:

* :class:`DayRow` — a day: a ring with the date in it that fills as the day's goals are finished,
  or a small dot for a quiet day;
* :class:`GoalRow` — a goal: a node to tick and a card, with the "+" of the link above it;
* :class:`AddRow` — the open end of a day: "Add a goal";
* :class:`AddLine` — the same place while something is typed there;
* :class:`EndRow` — where the chain goes on out of sight ("Show more days").

Rows never take the keyboard: the chain (``plan_page.ChainView``) does, and marks one row as
selected. Everything is painted from ``theme.palette()``, so a theme switch needs no rebuild.
"""

from __future__ import annotations

import math
from collections.abc import Collection
from dataclasses import dataclass
from datetime import date
from typing import Any

from PySide6.QtCore import QEvent, QObject, QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QKeyEvent, QLinearGradient, QMouseEvent, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from madhura.core.goal_text import QuickGoal, parse_goal
from madhura.core.models import PlannedTask
from madhura.core.timefmt import fmt_duration
from madhura.ui import fonts, icons, theme
from madhura.ui.widgets._common import HoverFader, elide, fill_rounded
from madhura.ui.widgets.buttons import Button, IconButton, LinkButton
from madhura.ui.widgets.fear_note import FEAR_LABEL
from madhura.ui.widgets.inputs import TextField
from madhura.ui.widgets.labels import Badge, Caption

__all__ = [
    "RAIL_X",
    "CARD_X",
    "LINK",
    "TITLE_MAX",
    "AddLine",
    "AddRow",
    "ChainRow",
    "DayModel",
    "DayRow",
    "DropMark",
    "EndRow",
    "GoalModel",
    "GoalRow",
    "initial",
    "paint_person",
]

#: Centre of the chain, from the left edge of the page column.
RAIL_X = 26
#: Left edge of the cards.
CARD_X = 60
#: Height of the link above a goal (where its "+" sits).
LINK = 20
#: Longest goal name.
TITLE_MAX = 200

_RAIL = 2.5
_DAY_R = 21.0
_NODE_R = 9.0
_CARD_RADIUS = 11.0
_PAD_X = 14
_TOP_GAP = 24
#: Height of a goal hanging loose beside the chain (one line).
_LOOSE_H = 40

NONE, OPEN, DONE, LOOSE, FADE = "none", "open", "done", "loose", "fade"


def initial(name: str) -> str:
    """First letter of a person's name, for the badge."""
    name = (name or "").strip()
    return name[:1].upper()


def paint_person(p: QPainter, rect: QRectF, name: str, *, muted: bool = False) -> None:
    """A round badge with the initial of *name*, in the colour that goes with the name."""
    color = QColor(theme.palette().text_subtle) if muted else QColor(theme.project_color(name))
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(theme.with_alpha(color, 0.22))
    p.drawEllipse(rect)
    p.setPen(color)
    p.setFont(fonts.font(max(9, round(rect.height() * 0.56)), 600))
    p.drawText(rect, int(Qt.AlignmentFlag.AlignCenter), initial(name))
    p.restore()


# =========================================================================== base row


class ChainRow(QWidget):
    """A row of the chain. ``above`` / ``below`` say how the line looks on each side of the node:
    "none", "open" (still to come), "done" (behind you), "loose" (dashed) or "fade"."""

    #: ("goal", id) / ("day", "2026-10-14") for rows the keyboard can be on, else None.
    stop: tuple[str, Any] | None = None

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.above = OPEN
        self.below = OPEN
        self._selected = False
        self._keyboard = False
        self._hover = HoverFader(self, 120)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMinimumWidth(280)

    def set_rail(self, above: str, below: str) -> None:
        """Set how the line looks above and below the node."""
        if (above, below) != (self.above, self.below):
            self.above, self.below = above, below
            self.update()

    def node_y(self) -> float:
        """Height of the node's centre."""
        return self.height() / 2.0

    def node_radius(self) -> float:
        """Space the line leaves around the node's centre."""
        return _NODE_R

    def is_selected(self) -> bool:
        """True while the keyboard is on this row."""
        return self._selected

    def set_selected(self, selected: bool, keyboard: bool = False) -> None:
        """Mark the row as the chain's current one (*keyboard* outlines it)."""
        if (selected, keyboard) != (self._selected, self._keyboard):
            self._selected, self._keyboard = selected, keyboard
            self.on_selected()
            self.update()

    def on_selected(self) -> None:
        """Hook: the selection changed."""

    def enterEvent(self, event: Any) -> None:  # noqa: N802
        self._hover.set_target(1.0)
        super().enterEvent(event)

    def leaveEvent(self, event: Any) -> None:  # noqa: N802
        self._hover.set_target(0.0)
        super().leaveEvent(event)

    def paint_rail(self, p: QPainter) -> None:
        """The stretch of the chain on both sides of the node."""
        y, r = self.node_y(), self.node_radius()
        self._segment(p, self.above, 0.0, y - r, up=True)
        self._segment(p, self.below, y + r, float(self.height()), up=False)

    def _segment(self, p: QPainter, look: str, y1: float, y2: float, *, up: bool) -> None:
        if look == NONE or y2 <= y1:
            return
        pal = theme.palette()
        pen = QPen(QColor(pal.accent if look == DONE else pal.border_strong), _RAIL)
        pen.setCapStyle(Qt.PenCapStyle.FlatCap)
        if look == LOOSE:
            pen.setWidthF(2.0)
            pen.setDashPattern([2.0, 2.5])
        elif look == FADE:
            grad = QLinearGradient(0, y1, 0, y2)
            solid, clear = QColor(pal.border_strong), theme.with_alpha(pal.border_strong, 0.0)
            grad.setColorAt(0.0, clear if up else solid)
            grad.setColorAt(1.0, solid if up else clear)
            pen.setBrush(grad)
        p.setPen(pen)
        p.drawLine(QPointF(RAIL_X, y1), QPointF(RAIL_X, y2))


# =========================================================================== day


@dataclass(frozen=True)
class DayModel:
    """What a :class:`DayRow` shows."""

    day: date
    title: str
    caption: str
    #: Goals of the day and how many are finished.
    total: int = 0
    done: int = 0
    planned_minutes: int = 0
    #: Daily goal in minutes (0 = none).
    goal_minutes: int = 0
    is_today: bool = False
    is_past: bool = False
    #: A quiet day: one slim line.
    slim: bool = False
    #: False for days that are over: nothing can be added there.
    can_add: bool = True


class DayRow(ChainRow):
    """A day of the chain. Emits ``add_requested(date)`` from its "Add" (quiet days)."""

    add_requested = Signal(object)

    def __init__(self, model: DayModel, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.model = model
        self._drop = False
        self.stop = ("day", model.day.isoformat())
        self.apply(model)

    def apply(self, model: DayModel) -> None:
        """Show *model*."""
        self.model = model
        self.setFixedHeight(34 if model.slim else _TOP_GAP + 50)
        self.setCursor(Qt.CursorShape.PointingHandCursor if model.slim and model.can_add else Qt.CursorShape.ArrowCursor)
        self.setAccessibleName(self.describe())
        self.update()

    def describe(self) -> str:
        """The day in words, for assistive tech."""
        m = self.model
        name = f"{m.title}, {m.caption}" if m.caption else m.title
        if not m.total:
            return f"{name}: nothing planned"
        return f"{name}: {m.done} of {m.total} done, {self.summary()}"

    def summary(self) -> str:
        """"2h 15m planned · goal 3h" (the goal only when there is one)."""
        m = self.model
        planned = f"{fmt_duration(m.planned_minutes * 60)} planned"
        if m.goal_minutes <= 0 or m.is_past:
            return planned
        return f"{planned} · goal {fmt_duration(m.goal_minutes * 60)}"

    def node_y(self) -> float:
        return 17.0 if self.model.slim else _TOP_GAP + _DAY_R + 1

    def node_radius(self) -> float:
        return 5.0 if self.model.slim else _DAY_R

    def set_drop(self, on: bool) -> None:
        """Light up as the place a dragged goal would land (quiet days)."""
        if on != self._drop:
            self._drop = on
            self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.model.slim and self.model.can_add and self.rect().contains(event.position().toPoint()):
            self.add_requested.emit(self.model.day)
        event.accept()

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        event.accept()

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        self.paint_rail(p)
        if self.model.slim:
            self._paint_slim(p)
        else:
            self._paint_full(p)
        p.end()

    def _paint_slim(self, p: QPainter) -> None:
        pal, m, y = theme.palette(), self.model, self.node_y()
        lit = self._drop or (self._selected and self._keyboard)
        if lit:
            r = QRectF(CARD_X - 10, 2, self.width() - CARD_X + 10, self.height() - 4)
            fill_rounded(p, r, 8, pal.accent_soft if self._drop else None, pal.accent_border if self._drop else theme.with_alpha(pal.accent, 0.55))
        p.setPen(QPen(QColor(pal.accent if lit else pal.border_strong), 2.0))
        p.setBrush(QColor(pal.bg))
        p.drawEllipse(QPointF(RAIL_X, y), 4.5, 4.5)
        p.setFont(fonts.font(13, 500))
        fm = QFontMetrics(p.font())
        x = float(CARD_X)
        p.setPen(QColor(pal.text_muted))
        p.drawText(QRectF(x, 0, 300, self.height()), int(Qt.AlignmentFlag.AlignVCenter), m.title)
        x += fm.horizontalAdvance(m.title) + 8
        p.setFont(fonts.font(13, 400))
        p.setPen(QColor(pal.text_subtle))
        p.drawText(QRectF(x, 0, 300, self.height()), int(Qt.AlignmentFlag.AlignVCenter), m.caption)
        shown = 1.0 if self._selected and self._keyboard else self._hover.value
        if m.can_add and shown > 0.02 and not self._drop:
            x += QFontMetrics(p.font()).horizontalAdvance(m.caption) + 14
            p.setOpacity(shown)
            p.drawPixmap(QPointF(x, y - 7), icons.pixmap("plus", 14, pal.accent, self.devicePixelRatioF()))
            p.setPen(QColor(pal.accent))
            p.setFont(fonts.font(12, 500))
            p.drawText(QRectF(x + 18, 0, 200, self.height()), int(Qt.AlignmentFlag.AlignVCenter), "Add a goal")

    def _paint_full(self, p: QPainter) -> None:
        pal, m, y = theme.palette(), self.model, self.node_y()
        ring = QRectF(RAIL_X - _DAY_R + 1.5, y - _DAY_R + 1.5, 2 * _DAY_R - 3, 2 * _DAY_R - 3)
        share = m.done / m.total if m.total else 0.0
        whole = m.total > 0 and m.done == m.total
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(pal.accent) if whole else QColor(pal.accent_soft) if m.is_today else QColor(pal.surface))
        p.drawEllipse(ring)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(pal.accent) if whole else QColor(pal.track), 3.0))
        p.drawEllipse(ring)
        if 0 < share < 1:
            pen = QPen(QColor(pal.accent), 3.0)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.drawArc(ring, 90 * 16, -round(share * 360 * 16))
        if self._selected and self._keyboard:
            p.setPen(QPen(QColor(pal.accent), 2.0))
            p.drawEllipse(ring.adjusted(-4, -4, 4, 4))
        p.setFont(fonts.font(15, 600, tabular=True))
        p.setPen(QColor(pal.accent_text) if whole else QColor(pal.accent if m.is_today else pal.text_muted if m.is_past else pal.text))
        p.drawText(ring, int(Qt.AlignmentFlag.AlignCenter), str(m.day.day))
        # name and date
        p.setFont(fonts.role_font("h2"))
        p.setPen(QColor(pal.text_muted if m.is_past else pal.text))
        p.drawText(QRectF(CARD_X, y - 21, 320, 22), int(Qt.AlignmentFlag.AlignVCenter), m.title)
        p.setFont(fonts.role_font("caption"))
        p.setPen(QColor(pal.text_muted))
        p.drawText(QRectF(CARD_X, y + 1, 320, 18), int(Qt.AlignmentFlag.AlignVCenter), m.caption)
        if not m.total:
            return
        # planned time against the day's goal
        right = float(self.width())
        text = self.summary()
        p.setPen(QColor(pal.text_muted))
        tw = QFontMetrics(p.font()).horizontalAdvance(text) + 2
        show_bar = m.goal_minutes > 0 and not m.is_past
        p.drawText(QRectF(right - tw, y - 19 if show_bar else y - 9, tw, 18), int(Qt.AlignmentFlag.AlignVCenter), text)
        if show_bar:
            bar = QRectF(right - 132, y + 7, 132, 4)
            fill_rounded(p, bar, 2, pal.track)
            part = min(1.0, m.planned_minutes / m.goal_minutes)
            if part > 0:
                fill_rounded(p, QRectF(bar.x(), bar.y(), max(4.0, bar.width() * part), 4), 2, pal.accent)


# =========================================================================== goal


@dataclass(frozen=True)
class GoalModel:
    """What a :class:`GoalRow` shows."""

    goal: PlannedTask
    #: "open" | "next" | "now" (its session is running) | "done"
    state: str = "open"
    #: Its time, ready to show ("" = no time).
    when: str = ""
    #: The time has passed and the goal is still open.
    late: bool = False
    #: Name of the earlier goal it overlaps ("" = none).
    clash: str = ""
    #: Left over from an earlier day: not part of the chain (yet). Holds "Mon 12 Oct".
    loose: str = ""
    #: False hides the "+" on the link above (days that are over, the person filter).
    can_insert: bool = True
    can_start: bool = True


class GoalRow(ChainRow):
    """A goal: the link above it (with "+"), its node and its card.

    Signals carry the goal's id. A press on the card that moves becomes a drag: ``drag_started``,
    then ``drag_moved`` (global position) until ``drag_finished``; the chain does the rest.
    """

    toggle_requested = Signal(int)
    insert_requested = Signal(int)
    start_requested = Signal(int)
    menu_requested = Signal(int)
    edit_requested = Signal(int)
    pull_requested = Signal(int)
    pressed = Signal(int)
    drag_started = Signal(int, object)
    drag_moved = Signal(object)
    drag_finished = Signal()

    def __init__(self, model: GoalModel, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.model = model
        self.goal_id = model.goal.id
        self.stop = ("goal", self.goal_id)
        self._check = HoverFader(self, 200, 1.0 if model.goal.done else 0.0)
        self._press: QPointF | None = None
        self._dragging = False
        self._over = ""  # what the pointer is on: "", "link", "node", "card"
        self._dimmed = False
        self._pinned = False
        self.start_button: Button | None = None
        self.play_button: IconButton | None = None
        self.more_button: IconButton | None = None
        self.pull_button: Button | None = None
        self.setMouseTracking(True)
        self.apply(model, animate=False)

    # ------------------------------------------------------------------ model
    def apply(self, model: GoalModel, animate: bool = True) -> None:
        """Show *model* (same goal id)."""
        self.model = model
        g = model.goal
        self.stop = ("goal", g.id)
        self._check.set_target(1.0 if g.done else 0.0, animate=animate and self.isVisible())
        self.setFixedHeight(_LOOSE_H if model.loose else LINK + 60 + (20 if g.fear else 0))
        self.setAccessibleName(g.title)
        self.setAccessibleDescription(self.describe())
        tip = [g.title]
        if g.project:
            tip.append(g.project)
        if g.fear:
            tip.append(f"{FEAR_LABEL}: {g.fear}")
        if model.late:
            tip.append(f"{model.when} has passed")
        self.setToolTip("\n".join(tip))
        self._sync_buttons()
        self.update()

    def describe(self) -> str:
        """The goal in words, for assistive tech."""
        m, g = self.model, self.model.goal
        parts = [g.title, {"done": "done", "next": "next", "now": "in focus now"}.get(m.state, "")]
        parts += [f"at {m.when}" if m.when else "", fmt_duration(g.minutes * 60)]
        parts += [f"with {g.person}" if g.person else "", g.project or ""]
        parts += [f"overlaps {m.clash}" if m.clash else "", f"left from {m.loose}" if m.loose else ""]
        return ", ".join(x for x in parts if x)

    # ------------------------------------------------------------------ geometry
    def _top(self) -> int:
        """Height of the link above the card (a loose goal has none)."""
        return 0 if self.model.loose else LINK

    def node_y(self) -> float:
        return _LOOSE_H / 2.0 if self.model.loose else LINK + 22.0

    def card_rect(self) -> QRectF:
        """The card (row coordinates)."""
        if self.model.loose:
            return QRectF(CARD_X - 10, 2, self.width() - CARD_X + 10, self.height() - 4)
        return QRectF(CARD_X, LINK, self.width() - CARD_X, self.height() - LINK)

    def _place_buttons(self) -> None:
        card = self.card_rect()
        x = int(card.right()) - (4 if self.model.loose else 10)
        line = card.height() if self.model.loose else 44
        for b in (self.more_button, self.play_button, self.start_button, self.pull_button):
            if b is not None and not b.isHidden():
                b.adjustSize()
                x -= b.width()
                b.move(x, int(card.top() + (line - b.height()) / 2))
                x -= 4

    def _buttons_left(self) -> float:
        xs = [b.x() for b in (self.more_button, self.play_button, self.start_button, self.pull_button) if b is not None and not b.isHidden()]
        return float(min(xs)) - 8 if xs else self.card_rect().right() - _PAD_X

    def resizeEvent(self, event: Any) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._place_buttons()

    # ------------------------------------------------------------------ buttons (made when needed)
    def set_actions_pinned(self, pinned: bool) -> None:
        """Keep the buttons visible (while the goal's menu is open)."""
        self._pinned = pinned
        self._sync_buttons()

    def _sync_buttons(self) -> None:
        m = self.model
        active = bool(self._over) or self._pinned or (self._selected and self._keyboard)
        startable = m.can_start and m.state in ("open", "next") and not m.loose
        self._show("start_button", startable and m.state == "next", self._make_start)
        self._show("play_button", startable and m.state == "open" and active, self._make_play)
        self._show("pull_button", bool(m.loose), self._make_pull)
        self._show("more_button", active, self._make_more)
        self._place_buttons()

    def _show(self, name: str, on: bool, make: Any) -> None:
        button = getattr(self, name)
        if on and button is None:
            button = make()
            setattr(self, name, button)
        if button is not None and button.isHidden() == on:
            button.setVisible(on)

    def _make_start(self) -> Button:
        b = Button("Start", "primary", icon="play", size="sm", parent=self)
        b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        b.setToolTip("Start focus · S")
        b.clicked.connect(lambda: self.start_requested.emit(self.goal_id))
        return b

    def _make_play(self) -> IconButton:
        b = IconButton("play", "Start focus · S", 28, self, glyph=16)
        b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        b.clicked.connect(lambda: self.start_requested.emit(self.goal_id))
        return b

    def _make_more(self) -> IconButton:
        b = IconButton("more", "More", 28, self, glyph=16)
        b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        b.clicked.connect(lambda: self.menu_requested.emit(self.goal_id))
        return b

    def _make_pull(self) -> Button:
        b = Button("Pull into today", "ghost", icon="chain", size="sm", parent=self)
        b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        b.clicked.connect(lambda: self.pull_requested.emit(self.goal_id))
        return b

    def on_selected(self) -> None:
        self._sync_buttons()

    # ------------------------------------------------------------------ mouse
    def _part_at(self, pos: QPointF) -> str:
        y = pos.y()
        if y < self._top():
            return "link" if self.model.can_insert and pos.x() < CARD_X + 150 else ""
        if pos.x() < CARD_X - 6:
            return "node" if abs(y - self.node_y()) <= 16 else ""
        return "card"

    def enterEvent(self, event: Any) -> None:  # noqa: N802
        super().enterEvent(event)
        self._set_over(self._part_at(event.position()))

    def leaveEvent(self, event: Any) -> None:  # noqa: N802
        self._set_over("")
        super().leaveEvent(event)

    def _set_over(self, part: str) -> None:
        if part == self._over:
            return
        self._over = part
        self.setCursor(Qt.CursorShape.PointingHandCursor if part in ("link", "node") else Qt.CursorShape.ArrowCursor)
        self._sync_buttons()
        self.update()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._press is not None and event.buttons() & Qt.MouseButton.LeftButton:
            moved = (event.position() - self._press).manhattanLength()
            if moved >= 8 and self._part_at(self._press) == "card":
                start, self._press = self._press, None
                self._dragging = True
                self.drag_started.emit(self.goal_id, start)
        if self._dragging:
            self.drag_moved.emit(event.globalPosition())
        elif not event.buttons():
            self._set_over(self._part_at(event.position()))
        event.accept()

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._press = event.position()
            if self._part_at(self._press) == "card":
                self.pressed.emit(self.goal_id)
        event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        press, self._press = self._press, None
        if self._dragging:
            self._dragging = False
            self.drag_finished.emit()
        elif event.button() == Qt.MouseButton.LeftButton and press is not None:
            part = self._part_at(event.position())
            if part == self._part_at(press):
                if part == "node":
                    self.toggle_requested.emit(self.goal_id)
                elif part == "link":
                    self.insert_requested.emit(self.goal_id)
        event.accept()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._part_at(event.position()) == "card":
            self.edit_requested.emit(self.goal_id)
        event.accept()

    def set_dimmed(self, dimmed: bool) -> None:
        """Fade the row while the goal is being dragged."""
        if dimmed != self._dimmed:
            self._dimmed = dimmed
            self.update()

    # ------------------------------------------------------------------ painting
    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        self.paint_rail(p)
        if self._dimmed:
            p.setOpacity(0.35)
        if self.model.loose:
            self._paint_loose(p)
        else:
            self._paint_card(p)
        self._paint_node(p)
        if self.model.can_insert and not self._dimmed:
            self._paint_plus(p)
        p.end()

    def _paint_plus(self, p: QPainter) -> None:
        pal, on = theme.palette(), self._over == "link"
        y = LINK / 2.0
        near = self._hover.value
        # a bead on the link; it grows into a button under the pointer
        size = 8.0 if on else 5.0 + 1.5 * near
        glyph = 12 if on else 8
        done = self.above == DONE
        p.setPen(QPen(QColor(pal.accent if on or done else pal.border_strong), 1.5))
        p.setBrush(QColor(pal.accent if on else pal.bg))
        p.drawEllipse(QPointF(RAIL_X, y), size, size)
        color = QColor(pal.accent_text) if on else theme.mix(pal.text_subtle, pal.text, near)
        p.drawPixmap(QPointF(RAIL_X - glyph / 2, y - glyph / 2), icons.pixmap("plus", glyph, color, self.devicePixelRatioF()))
        if on:
            p.setPen(QColor(pal.accent))
            p.setFont(fonts.font(12, 500))
            p.drawText(QRectF(CARD_X, 0, 200, LINK - 2), int(Qt.AlignmentFlag.AlignVCenter), "Insert a goal here")

    def _paint_node(self, p: QPainter) -> None:
        pal, m, c = theme.palette(), self.model, QPointF(RAIL_X, self.node_y())
        t = self._check.value
        lead = m.state in ("next", "now")
        if lead and t < 1:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(theme.with_alpha(pal.accent, 0.20))
            p.drawEllipse(c, _NODE_R + 5, _NODE_R + 5)
        hot = self._over == "node"
        edge = QColor(pal.accent) if lead or hot else QColor(pal.text_subtle if m.loose else pal.border_strong)
        pen = QPen(theme.mix(edge, pal.accent, t), 2.0)
        if m.loose:
            pen.setDashPattern([2.0, 1.6])
        p.setPen(pen)
        p.setBrush(theme.mix(pal.bg, pal.accent, t))
        p.drawEllipse(c, _NODE_R - 1, _NODE_R - 1)
        if m.state == "now":
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(pal.accent))
            p.drawEllipse(c, 4.0, 4.0)
        elif t > 0.05 or hot:
            p.save()
            p.setOpacity(p.opacity() * (max(t, 0.6 if hot else 0.0)))
            p.drawPixmap(c - QPointF(6, 6), icons.pixmap("check", 12, pal.accent_text if t > 0.5 else pal.accent, self.devicePixelRatioF()))
            p.restore()

    def _paint_card(self, p: QPainter) -> None:
        pal, m, g = theme.palette(), self.model, self.model.goal
        card = self.card_rect()
        done = m.state == "done"
        lead = m.state in ("next", "now")
        # the short link from the node to its card
        p.setPen(QPen(QColor(pal.accent) if lead or done else QColor(pal.border_strong), 2.0))
        p.drawLine(QPointF(RAIL_X + _NODE_R + (5 if lead else 1), self.node_y()), QPointF(CARD_X, self.node_y()))
        hover = self._hover.value if self._over == "card" else 0.0
        border = QColor(pal.accent_border) if lead else theme.mix(pal.border, pal.border_strong, hover)
        fill = theme.with_alpha(pal.surface, 0.45) if done else QColor(pal.surface)
        fill_rounded(p, card, _CARD_RADIUS, fill, border)
        if lead:
            fill_rounded(p, card, _CARD_RADIUS, theme.with_alpha(pal.accent, 0.06))
        if self._selected and self._keyboard:
            fill_rounded(p, card, _CARD_RADIUS, None, pal.accent, 2.0)
        x, right = card.x() + _PAD_X, self._buttons_left()
        # line 1: the goal, and what it is right now
        label = {"next": "Next", "now": "Now"}.get(m.state, "")
        if label:
            f = fonts.font(11, 600)
            w = QFontMetrics(f).horizontalAdvance(label) + 14
            pill = QRectF(right - w, card.y() + 13, w, 18)
            fill_rounded(p, pill, 9, pal.accent if m.state == "now" else pal.accent_soft)
            p.setFont(f)
            p.setPen(QColor(pal.accent_text if m.state == "now" else pal.accent))
            p.drawText(pill, int(Qt.AlignmentFlag.AlignCenter), label)
            right -= w + 8
        f = fonts.font(14, 500 if done else 600)
        p.setFont(f)
        p.setPen(QColor(pal.text_muted if done else pal.text))
        p.drawText(QRectF(x, card.y() + 10, right - x, 22), int(Qt.AlignmentFlag.AlignVCenter), elide(g.title, QFontMetrics(f), int(right - x)))
        # line 2: when, how long, with whom, for what
        self._paint_meta(p, x, card.y() + 34, card.right() - _PAD_X)
        # line 3: the user's own words
        if g.fear:
            y = card.y() + 56
            p.drawPixmap(QPointF(x, y + 2), icons.pixmap("flame", 13, pal.text_subtle if done else pal.warning, self.devicePixelRatioF()))
            head = fonts.font(12, 600)
            p.setFont(head)
            p.setPen(QColor(pal.text_subtle if done else pal.warning))
            lead_text = f"{FEAR_LABEL}:"
            w = QFontMetrics(head).horizontalAdvance(lead_text) + 5
            p.drawText(QRectF(x + 18, y, w, 17), int(Qt.AlignmentFlag.AlignVCenter), lead_text)
            f = fonts.font(12, 400)
            p.setFont(f)
            p.setPen(QColor(pal.text_subtle if done else pal.text_muted))
            space = card.right() - _PAD_X - (x + 18 + w)
            p.drawText(QRectF(x + 18 + w, y, space, 17), int(Qt.AlignmentFlag.AlignVCenter), elide(g.fear, QFontMetrics(f), int(space)))

    def _paint_loose(self, p: QPainter) -> None:
        """One quiet line: the goal, whom it is with and the day it is left from."""
        pal, m, g = theme.palette(), self.model, self.model.goal
        card = self.card_rect()
        lit = self._selected and self._keyboard
        if lit or self._over:
            fill = theme.with_alpha(pal.hover, 0.6) if self._over else None
            fill_rounded(p, card, 8, fill, theme.with_alpha(pal.accent, 0.55) if lit else None)
        x, right, h = float(CARD_X), self._buttons_left(), float(self.height())
        small = fonts.font(12, 400, tabular=True)
        note = f"from {m.loose}"
        note_w = QFontMetrics(small).horizontalAdvance(note) + 14
        person_w = 26 if g.person else 0
        f = fonts.font(13, 500)
        fm = QFontMetrics(f)
        title = elide(g.title, fm, int(right - x - note_w - person_w))
        p.setFont(f)
        p.setPen(QColor(pal.text))
        p.drawText(QRectF(x, 0, right - x, h), int(Qt.AlignmentFlag.AlignVCenter), title)
        x += fm.horizontalAdvance(title) + 10
        if g.person:
            paint_person(p, QRectF(x, h / 2 - 8.5, 17, 17), g.person)
            x += person_w
        p.setFont(small)
        p.setPen(QColor(pal.text_subtle))
        p.drawText(QRectF(x, 0, note_w, h), int(Qt.AlignmentFlag.AlignVCenter), note)

    def _paint_meta(self, p: QPainter, x: float, y: float, right: float) -> None:
        pal, m, g = theme.palette(), self.model, self.model.goal
        done = m.state == "done"
        quiet = QColor(pal.text_subtle if done else pal.text_muted)
        plain, strong = fonts.font(12, 400, tabular=True), fonts.font(12, 600, tabular=True)
        gap = 14

        def text(value: str, font: QFont, color: QColor, at: float, limit: float | None = None) -> float:
            fm = QFontMetrics(font)
            room = right - at if limit is None else min(limit, right - at)
            if room < 16:
                return at
            shown = elide(value, fm, int(room))
            p.setFont(font)
            p.setPen(color)
            w = fm.horizontalAdvance(shown)
            p.drawText(QRectF(at, y, w + 2, 18), int(Qt.AlignmentFlag.AlignVCenter), shown)
            return at + w

        def icon(name: str, color: QColor | str, at: float) -> float:
            p.drawPixmap(QPointF(at, y + 2), icons.pixmap(name, 13, color, self.devicePixelRatioF()))
            return at + 17

        if m.when:
            color = quiet if done else QColor(pal.warning if m.late else pal.text)
            x = text(m.when, strong, color, icon("clock", color if m.late and not done else quiet, x)) + gap
        x = text(fmt_duration(g.minutes * 60), plain, quiet, x) + gap
        if m.clash and right - x > 60:
            x = text(f"Overlaps {m.clash}", plain, QColor(pal.warning), icon("alert", pal.warning, x), 240) + gap
        if g.person and right - x > 40:
            paint_person(p, QRectF(x, y + 0.5, 17, 17), g.person, muted=done)
            x = text(g.person, plain, quiet, x + 22, 170) + gap
        if g.project and right - x > 40:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(theme.with_alpha(theme.project_color(g.project), 0.6 if done else 1.0))
            p.drawEllipse(QPointF(x + 4, y + 9), 3.5, 3.5)
            text(g.project, plain, quiet, x + 13, 200)


# =========================================================================== the end of a day


class AddRow(ChainRow):
    """The open end of a day: a dashed node and "Add a goal". While the whole chain is empty it is
    the invitation to start it (``set_text`` with a *body*)."""

    clicked = Signal(object)

    def __init__(self, day: date, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.day = day
        self.text = "Add a goal"
        self.body = ""
        self.setFixedHeight(LINK + 26)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(self.text)

    def set_text(self, text: str, body: str = "") -> None:
        """Change the invitation; with a *body* it becomes a card of its own."""
        if (text, body) != (self.text, self.body):
            self.text, self.body = text, body
            self.setFixedHeight(LINK + (72 if body else 26))
            self.setAccessibleName(text)
            self.setAccessibleDescription(body)
            self.update()

    def node_y(self) -> float:
        return LINK + (26.0 if self.body else 11.0)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit(self.day)
        event.accept()

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802
        pal, t = theme.palette(), self._hover.value
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        self.paint_rail(p)
        c = QPointF(RAIL_X, self.node_y())
        color = theme.mix(pal.text_subtle, pal.accent, t)
        pen = QPen(color, 1.6)
        pen.setDashPattern([2.2, 2.0])
        p.setPen(pen)
        p.setBrush(QColor(pal.bg))
        p.drawEllipse(c, _NODE_R - 1, _NODE_R - 1)
        p.drawPixmap(c - QPointF(5, 5), icons.pixmap("plus", 10, color, self.devicePixelRatioF()))
        if self.body:
            self._paint_card(p, t)
        else:
            p.setFont(fonts.font(13, 500))
            p.setPen(theme.mix(pal.text_muted, pal.accent, t))
            p.drawText(QRectF(CARD_X, c.y() - 11, self.width() - CARD_X, 22), int(Qt.AlignmentFlag.AlignVCenter), self.text)
        p.end()

    def _paint_card(self, p: QPainter, t: float) -> None:
        pal = theme.palette()
        card = QRectF(CARD_X, LINK, self.width() - CARD_X, self.height() - LINK)
        pen = QPen(theme.mix(pal.border_strong, pal.accent, t), 1.2)
        pen.setDashPattern([4.0, 3.5])
        p.setPen(pen)
        p.setBrush(theme.with_alpha(pal.surface, 0.5 + 0.5 * t))
        p.drawRoundedRect(card.adjusted(0.6, 0.6, -0.6, -0.6), _CARD_RADIUS, _CARD_RADIUS)
        p.drawLine(QPointF(RAIL_X + _NODE_R + 1, self.node_y()), QPointF(CARD_X, self.node_y()))
        room = card.width() - 2 * _PAD_X
        p.setFont(fonts.font(14, 600))
        p.setPen(QColor(pal.text))
        p.drawText(QRectF(card.x() + _PAD_X, card.y() + 14, room, 22), int(Qt.AlignmentFlag.AlignVCenter), self.text)
        small = fonts.font(12, 400)
        p.setFont(small)
        p.setPen(QColor(pal.text_muted))
        body = elide(self.body, QFontMetrics(small), int(room))
        p.drawText(QRectF(card.x() + _PAD_X, card.y() + 38, room, 18), int(Qt.AlignmentFlag.AlignVCenter), body)


class EndRow(ChainRow):
    """Where the chain goes on out of sight: the line fades and a link shows more of it."""

    clicked = Signal()

    def __init__(self, text: str, icon: str, *, top: bool, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(40)
        self._top = top
        self.button = LinkButton(text, self, tone="muted", icon=icon, size_px=12)
        self.button.clicked.connect(self.clicked)
        self.set_rail(FADE if top else OPEN, OPEN if top else FADE)

    def node_radius(self) -> float:
        return 0.0

    def resizeEvent(self, event: Any) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.button.adjustSize()
        self.button.move(CARD_X - 4, (self.height() - self.button.height()) // 2)

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        look = self.above if self._top else self.below
        self._segment(p, look, 0.0, float(self.height()), up=self._top)
        p.end()


# =========================================================================== typing a goal


class AddLine(ChainRow):
    """A goal being typed into the chain, with what was understood shown before it is saved.

    ``submitted(QuickGoal)`` on Enter, ``details_requested(QuickGoal)`` for the full sheet,
    ``closed`` on Escape (or Enter on an empty line).
    """

    submitted = Signal(object)
    details_requested = Signal(object)
    closed = Signal()
    resized = Signal()

    HINT = "You can add a time (15:00), a length (30m) or a person (with Sam)."

    def __init__(self, parent: QWidget | None = None, *, default_minutes: int = 25) -> None:
        super().__init__(parent)
        self._people: Collection[str] = ()
        self._person: str | None = None
        self._ignored: set[str] = set()
        self._default_minutes = default_minutes
        self._format_time: Any = str
        lay = QVBoxLayout(self)
        lay.setContentsMargins(CARD_X, LINK, 0, 6)
        lay.setSpacing(8)
        self.field = TextField("Add a goal, such as “Call Sam 15:00 30m”", height=42, parent=self)
        self.field.set_max_length(TITLE_MAX)
        self.field.line_edit.setAccessibleName("New goal")
        self.details_button = Button("Details", "ghost", size="sm", parent=self.field)
        self.details_button.setToolTip("Open the full form")
        self.details_button.clicked.connect(lambda: self.details_requested.emit(self.goal()))
        self.field.set_trailing_widget(self.details_button)
        self.field.textEdited.connect(self._on_edited)
        self.field.textChanged.connect(lambda _t: self._refresh())
        self.field.line_edit.installEventFilter(self)
        lay.addWidget(self.field)
        self.preview = QWidget(self)
        self.preview.setFixedHeight(20)
        row = QHBoxLayout(self.preview)
        row.setContentsMargins(4, 0, 0, 0)
        row.setSpacing(6)
        self.hint = Caption(self.HINT, self.preview)
        row.addWidget(self.hint)
        self.badges: dict[str, Badge] = {}
        for part, icon in (("at", "clock"), ("minutes", None), ("person", "person"), ("project", "folder")):
            badge = Badge("", "accent", self.preview, icon=icon, clickable=True)
            badge.clicked.connect(lambda name=part: self.ignore(name))
            badge.hide()
            row.addWidget(badge)
            self.badges[part] = badge
        row.addStretch(1)
        self.enter_hint = Caption("Enter adds it", self.preview, tone="subtle")
        row.addWidget(self.enter_hint)
        lay.addWidget(self.preview)
        self.setFixedHeight(LINK + 42 + 8 + 20 + 6)
        self._refresh()

    def node_y(self) -> float:
        return LINK + 21.0

    # ------------------------------------------------------------------ state
    def prepare(self, people: Collection[str], format_time: Any, person: str | None = None) -> None:
        """Set who is known (names to recognise), how to show a time, and the person every goal
        typed here is with unless another one is named (the page's filter)."""
        self._people, self._format_time, self._person = people, format_time, person
        self._refresh()

    def goal(self) -> QuickGoal:
        """What the line means right now."""
        g = parse_goal(self.field.text(), self._people, self._ignored)
        if g.person is None and self._person and "person" not in self._ignored:
            g = QuickGoal(g.title, g.at, g.minutes, self._person, g.project)
        return g

    def ignore(self, part: str) -> None:
        """Not what was meant: leave the words of *part* in the name."""
        self._ignored.add(part)
        self._refresh()
        self.field.line_edit.setFocus(Qt.FocusReason.OtherFocusReason)

    def clear(self) -> None:
        """Empty the line for the next goal."""
        self._ignored.clear()
        self.field.clear()
        self._refresh()

    def focus(self) -> None:
        """Put the cursor in the line."""
        self.field.line_edit.setFocus(Qt.FocusReason.OtherFocusReason)

    def _on_edited(self, text: str) -> None:
        if not text.strip():
            self._ignored.clear()

    def _refresh(self) -> None:
        g = self.goal()
        typed = bool(self.field.text().strip())
        texts = {
            "at": self._format_time(g.at) if g.at else "",
            "minutes": fmt_duration((g.minutes or self._default_minutes) * 60),
            "person": f"with {g.person}" if g.person else "",
            "project": g.project or "",
        }
        for part, badge in self.badges.items():
            understood = getattr(g, part) is not None
            shown = typed and bool(texts[part])
            badge.setVisible(shown)
            if shown:
                badge.set_text(f"{texts[part]}  ×" if understood else texts[part])
                badge.set_tone("accent" if understood else "neutral")
                badge.set_clickable(understood)
                badge.setToolTip("Not this? Click to keep the words in the name" if understood else "The usual length")
        self.hint.setVisible(not typed or not g.title)
        self.hint.setText(self.HINT if not typed else "Give the goal a name.")
        self.enter_hint.setVisible(typed and bool(g.title))

    # ------------------------------------------------------------------ keys + painting
    def eventFilter(self, obj: QObject, event: QEvent) -> bool:  # noqa: N802
        if obj is self.field.line_edit and event.type() == QEvent.Type.KeyPress and isinstance(event, QKeyEvent):
            if event.key() == Qt.Key.Key_Escape:
                self.closed.emit()
                return True
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                g = self.goal()
                if not self.field.text().strip():
                    self.closed.emit()
                elif g.title:
                    self.submitted.emit(g)
                return True
        return super().eventFilter(obj, event)

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802
        pal = theme.palette()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        self.paint_rail(p)
        c = QPointF(RAIL_X, self.node_y())
        p.setPen(QPen(QColor(pal.accent), 2.0))
        p.drawLine(QPointF(RAIL_X + _NODE_R + 1, c.y()), QPointF(CARD_X, c.y()))
        p.setBrush(QColor(pal.accent_soft))
        p.drawEllipse(c, _NODE_R - 1, _NODE_R - 1)
        p.drawPixmap(c - QPointF(5, 5), icons.pixmap("plus", 10, pal.accent, self.devicePixelRatioF()))
        p.end()


# =========================================================================== dragging


class DropMark(QWidget):
    """Shows where a dragged goal will be linked in: a node on the line and a bar beside it."""

    HEIGHT = 18

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setFixedHeight(self.HEIGHT)
        self.hide()

    def show_at(self, y: float) -> None:
        """Move to height *y* (centre) of the chain and show."""
        parent = self.parentWidget()
        self.setGeometry(QRect(0, math.floor(y - self.HEIGHT / 2), parent.width() if parent else self.width(), self.HEIGHT))
        self.show()
        self.raise_()

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(200, self.HEIGHT)

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802
        pal, y = theme.palette(), self.HEIGHT / 2.0
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pen = QPen(QColor(pal.accent), 3.0)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawLine(QPointF(CARD_X + 2, y), QPointF(self.width() - 3, y))
        p.setPen(QPen(QColor(pal.accent), 2.5))
        p.setBrush(QColor(pal.bg))
        p.drawEllipse(QPointF(RAIL_X, y), 6.0, 6.0)
        p.end()
