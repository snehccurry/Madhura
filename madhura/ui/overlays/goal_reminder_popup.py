"""GoalReminderPopup — the panel for a planned goal whose time has come.

The habit reminder panel (:class:`~madhura.ui.overlays.habit_reminder_popup.HabitReminderPopup`:
non-activating, up to three rows, "+N more", strict mode) with rows for goals: the goal, the person
it is with, its time and length, the user's own "If I don't" words, and Start · 10 min later · Done.

*Start* is only there while no session is running: a reminder never touches a running session. In
strict mode "10 min later" becomes "Tomorrow", which moves the goal on purpose. The panel only
reports clicks; :class:`~madhura.services.goal_reminders.GoalReminderService` acts on them.
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QWidget

from madhura.core.models import PlannedTask
from madhura.core.timefmt import fmt_duration
from madhura.ui import fonts, icons, theme
from madhura.ui.overlays._panel_kit import ClampText
from madhura.ui.overlays.habit_reminder_popup import HabitReminderPopup, _hbox, _vbox
from madhura.ui.pages._plan_kit import paint_person
from madhura.ui.widgets._common import elide
from madhura.ui.widgets.buttons import Button
from madhura.ui.widgets.fear_note import FearNote
from madhura.ui.widgets.labels import Label

__all__ = ["GoalItem", "GoalReminderPopup"]

_WARN_FROM_MINUTES = 15
#: Room for a person's name before it is shortened.
_NAME_W = 110


@dataclass(frozen=True)
class GoalItem:
    """One due goal as shown in the panel."""

    goal: PlannedTask
    #: The planned time in the user's clock format.
    when: str
    #: "Due now" / "In 10 min" / "20 min late".
    label: str = "Due now"
    minutes_late: int = 0
    #: No session is running, so this one can start.
    can_start: bool = True
    #: "10 min later" is still possible today.
    can_wait: bool = True

    @property
    def key(self) -> int:
        """The goal's id (reported by ``actioned``)."""
        return self.goal.id

    @property
    def tone(self) -> str:
        """"muted" while (nearly) on time, "warning" once noticeably late."""
        return "warning" if self.minutes_late >= _WARN_FROM_MINUTES else "muted"


class _Medallion(QWidget):
    """The person's initial, or a link of the chain for a goal of your own."""

    def __init__(self, size: int, person: str | None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(size, size)
        self.person = person

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802
        pal = theme.palette()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect())
        if self.person:
            paint_person(p, rect, self.person)
        else:
            p.setPen(QPen(QColor(pal.accent_border), 1.0))
            p.setBrush(QColor(pal.accent_soft))
            p.drawEllipse(rect.adjusted(0.5, 0.5, -0.5, -0.5))
            g = max(12, round(rect.width() * 0.5))
            pm = icons.pixmap("chain", g, pal.accent, self.devicePixelRatioF())
            p.drawPixmap((self.width() - g) // 2, (self.height() - g) // 2, pm)
        p.end()


class _GoalRow(QWidget):
    """One goal. ``compact`` rows (several goals) are tighter, like the habit rows."""

    actioned = Signal(int, str)

    def __init__(self, item: GoalItem, compact: bool, parent: QWidget | None = None, *, strict: bool = False) -> None:
        super().__init__(parent)
        self.item = item
        self.compact = compact
        self.strict = strict
        size = "sm" if compact else "md"
        glyph = 24 if compact else 36
        gap = 10 if compact else 12
        v = _vbox(self, 10 if compact else 14)
        top = _hbox(gap)
        self.medallion = _Medallion(glyph, item.goal.person, self)
        top.addWidget(self.medallion, 0, Qt.AlignmentFlag.AlignTop)
        texts = _vbox(spacing=2)
        self.title_label = ClampText(item.goal.title, 13 if compact else 15, 600, 1 if compact else 2, self, balance=False)
        texts.addWidget(self.title_label)
        line = _hbox(0)
        self.detail_label = Label("", "caption", self)
        self.detail_label.setTextFormat(Qt.TextFormat.PlainText)
        self.status_label = Label(item.label, "caption", self, tone=item.tone)
        line.addWidget(self.detail_label)
        line.addWidget(self.status_label)
        line.addStretch(1)
        texts.addLayout(line)
        top.addLayout(texts, 1)
        v.addLayout(top)

        self.fear_note = FearNote(item.goal.fear, self, compact=compact)
        note = _hbox(0)
        if compact:
            note.addSpacing(glyph + gap)  # align with the title
        note.addWidget(self.fear_note, 1)
        v.addLayout(note)

        buttons = _hbox(8)
        if compact:
            buttons.addSpacing(glyph + gap)
        self.start_button = Button("Start", "primary", icon="play", size=size, parent=self)
        self.later_button = Button("Tomorrow" if strict else "10 min later", "secondary", size=size, parent=self)
        self.done_button = Button("Done", "ghost" if item.can_start else "primary", icon="check", size=size, parent=self)
        self.start_button.setToolTip("Start a focus session on this goal")
        self.later_button.setToolTip("Move this goal to tomorrow" if strict else "Remind me again in 10 minutes")
        self.done_button.setToolTip("Tick this goal off")
        order = (self.start_button, self.later_button, self.done_button) if item.can_start else (self.done_button, self.later_button, self.start_button)
        for b in order:
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            buttons.addWidget(b)
        buttons.addStretch(1)
        v.addLayout(buttons)
        self.start_button.setVisible(item.can_start)
        self.later_button.setVisible(strict or item.can_wait)
        self.start_button.clicked.connect(lambda: self.actioned.emit(self.item.key, "start"))
        self.later_button.clicked.connect(lambda: self.actioned.emit(self.item.key, "tomorrow" if self.strict else "later"))
        self.done_button.clicked.connect(lambda: self.actioned.emit(self.item.key, "done"))
        self.set_item(item)

    def matches(self, item: GoalItem, compact: bool, strict: bool) -> bool:
        """True when :meth:`set_item` is enough to show *item* here."""
        mine = (self.item.key, self.item.goal.person, self.item.can_start, self.item.can_wait, self.compact, self.strict)
        return mine == (item.key, item.goal.person, item.can_start, item.can_wait, compact, strict)

    def set_item(self, item: GoalItem) -> None:
        """Refresh the texts (time passes, the goal may be edited)."""
        self.item = item
        goal = item.goal
        self.title_label.set_text(goal.title)
        parts = [item.when, fmt_duration(goal.minutes * 60)]
        if goal.person:
            parts.insert(0, f"with {elide(goal.person, QFontMetrics(fonts.font(12, 400)), _NAME_W)}")
        self.detail_label.setText(" · ".join(parts) + " · ")
        self.status_label.setText(item.label)
        self.status_label.set_tone(item.tone)
        if self.fear_note.text() != (goal.fear or ""):
            self.fear_note.set_text(goal.fear)
        said = [goal.title, f"with {goal.person}" if goal.person else "", item.when, item.label]
        if self.fear_note.text():
            said.append(self.fear_note.accessibleName())
        self.setAccessibleName(", ".join(s for s in said if s))


class GoalReminderPopup(HabitReminderPopup):
    """Reminder panel for planned goals. ``actioned(goal_id, action)`` with action "start",
    "later", "tomorrow" (strict mode) or "done"."""

    KIND = "goal"
    NAME = "Goal reminder"
    OPEN_TEXT = "Open plan"
    CLOSE_TIP = "Close · remind me in 10 min"
    CLOSE_NAME = "Close and remind me in 10 minutes"

    def caption_for(self, total: int) -> str:
        """"Planned goal" for one, "N goals due" for more."""
        return "Planned goal" if total <= 1 else f"{total} goals due"

    def make_row(self, item: GoalItem, compact: bool) -> _GoalRow:
        """A row for one goal."""
        return _GoalRow(item, compact, self.rows_box, strict=self.is_strict())

    def set_items(self, items: list[GoalItem], total: int | None = None) -> None:
        """Show *items*; the close button says what closing means for them."""
        super().set_items(items, total)
        waits = any(i.can_wait for i in items)
        self.close_button.setToolTip(self.CLOSE_TIP if waits else "Close")
        self.close_button.setAccessibleName(self.CLOSE_NAME if waits else "Close")
