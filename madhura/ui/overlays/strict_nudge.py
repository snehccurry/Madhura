"""StrictNudgeOverlay — strict mode's planning nudge.

It covers the screen you're on with a dimmed backdrop and a centered card, stays above every other
window, and has no snooze, no close button and no Escape. It goes away only when you do something:

* **plan a block** right there (task + length → *Lock in*), or one-click *Start* the first Up next
  task / *Continue* the last one;
* **log a rest** (5–30 min, trimmed by strict mode's rest budget, see :mod:`madhura.core.rest`);
* **log a meeting** (a 30- or 60-minute Meeting block);
* **end the day**, which unlocks only once today's focus goal is met.

The ``"paused"`` variant (a session paused for too long) offers *Resume* and *Finish*.

The owning :class:`~madhura.services.nudge_service.NudgeService` presents it only after 2 s
without typing, so keystrokes never land in it, and takes it down when the reason is gone (a
block or break started, attention busy/away, outside work hours).
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QCloseEvent, QColor, QCursor, QGuiApplication, QKeyEvent, QPainter, QPaintEvent
from PySide6.QtWidgets import QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from madhura.core.timefmt import fmt_duration, fmt_preset, greeting
from madhura.ui import theme
from madhura.ui.overlays._panel_kit import quote
from madhura.ui.widgets._common import fill_rounded
from madhura.ui.widgets.buttons import Button
from madhura.ui.widgets.chips import ChipGroup
from madhura.ui.widgets.fear_note import FearNote
from madhura.ui.widgets.inputs import TextField
from madhura.ui.widgets.labels import Caption, Heading, Label, Micro
from madhura.ui.widgets.popup import reassert_topmost
from madhura.ui.widgets.settings_row import Divider

if TYPE_CHECKING:
    from madhura.context import AppContext

__all__ = ["StrictNudgeOverlay", "VARIANTS", "CARD_WIDTH", "KEEP_ON_TOP_MS", "strict_copy"]

log = logging.getLogger(__name__)

VARIANTS = ("next", "morning", "paused")
CARD_WIDTH = 520
CARD_PADDING = 28
CARD_RADIUS = 16
KEEP_ON_TOP_MS = 3000
_BACKDROP_ALPHA = 165
_MEETING_MINUTES = (30, 60)


def strict_copy(variant: str, *, task: str = "", hour_dt: Any = None) -> tuple[str, str]:
    """(title, body) of the strict nudge."""
    if variant == "paused":
        return f"Still paused on {quote(task)}", "Strict mode: pick it back up, or finish it and plan what's next."
    if variant == "morning" and task.strip():
        hello = greeting(hour_dt) if hour_dt is not None else "Good morning"
        return f"{hello} — your first block: {task.strip()}", "Start it, or plan something else. This stays until you choose."
    return "What are you doing next?", "Plan your next block, or log that you're resting. This stays until you choose."


class _Card(QWidget):
    """The rounded card in the middle of the backdrop."""

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802
        pal = theme.palette()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        fill_rounded(p, QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), CARD_RADIUS, pal.surface, pal.border)
        p.end()


class StrictNudgeOverlay(QWidget):
    """Full-screen, always-on-top strict nudge (see the module docstring).

    ``service`` is the owning NudgeService (None for previews: buttons then only close it).
    ``closed`` fires once, however it went away. ``acted()`` says what the user chose.
    """

    closed = Signal()

    def __init__(self, ctx: AppContext | None = None, service: Any = None, variant: str = "next") -> None:
        super().__init__(
            None,
            Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow, True)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
        self.setAccessibleName("Strict planning nudge")
        self.setWindowTitle("Madhura — what's next?")
        self._ctx = ctx
        self._service = service
        self.variant = variant if variant in VARIANTS else "next"
        self._acted: str | None = None
        self._closing = False
        self._closed_emitted = False

        engine = ctx.engine if ctx is not None else None
        task = ""
        if self.variant == "paused" and engine is not None:
            task = engine.task
        elif self.variant == "morning" and service is not None:
            first = service.first_task()
            task = first.title if first is not None else ""
        now = ctx.clock.now() if ctx is not None else None
        title, body = strict_copy(self.variant, task=task, hour_dt=now)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 24, 24, 24)
        outer.addStretch(1)
        row = QHBoxLayout()
        row.addStretch(1)
        self.card = _Card(self)
        self.card.setFixedWidth(CARD_WIDTH)
        self.card.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Maximum)
        row.addWidget(self.card)
        row.addStretch(1)
        outer.addLayout(row)
        outer.addStretch(1)

        v = QVBoxLayout(self.card)
        v.setContentsMargins(CARD_PADDING, CARD_PADDING, CARD_PADDING, CARD_PADDING)
        v.setSpacing(0)
        self.badge = Micro("Strict mode", self.card, tone="accent")
        v.addWidget(self.badge)
        v.addSpacing(8)
        self.title = Heading(title, "h1", self.card)
        self.title.setWordWrap(True)
        v.addWidget(self.title)
        v.addSpacing(6)
        self.body = Caption(body, self.card)
        self.body.setWordWrap(True)
        v.addWidget(self.body)
        self.fear_note = FearNote(service.fear() if service is not None else None, self.card, size_px=15)
        if self.fear_note.text():
            v.addSpacing(16)
        v.addWidget(self.fear_note)
        self.setAccessibleDescription(", ".join(t for t in (title, self.fear_note.accessibleName()) if t))
        v.addSpacing(20)

        # Widgets every variant knows about (hidden where they don't apply), so tests and callers
        # can always reach them.
        self.quick_button = Button("", "primary", icon="play", size="lg", parent=self.card)
        self.task_field = TextField("What will you work on?", "target", 44, self.card)
        self.duration = ChipGroup([], exclusive=True, parent=self.card, size="sm", wrap=False)
        self.lock_button = Button("Lock in", "primary", icon="play", size="md", parent=self.card)
        self.rest_chips = ChipGroup([], exclusive=True, parent=self.card, size="sm", wrap=False)
        self.rest_button = Button("Log rest", "secondary", icon="coffee", size="md", parent=self.card)
        self.rest_caption = Caption("", self.card)
        self.meeting_buttons: list[Button] = []
        self.end_button = Button("End my day", "ghost", icon="sunset", size="md", parent=self.card)
        self.end_caption = Caption("", self.card)
        self.resume_button = Button("Resume", "primary", icon="play", size="lg", parent=self.card)
        self.finish_button = Button("Finish", "secondary", icon="stop", size="lg", parent=self.card)

        if self.variant == "paused":
            self._build_paused(v)
        else:
            self._build_next(v)

        self._keep_on_top = QTimer(self)
        self._keep_on_top.setInterval(KEEP_ON_TOP_MS)
        self._keep_on_top.timeout.connect(self._stay_on_top)

    # ------------------------------------------------------------------ build
    def _build_paused(self, v: QVBoxLayout) -> None:
        for w in (self.quick_button, self.task_field, self.duration, self.lock_button, self.rest_chips,
                  self.rest_button, self.rest_caption, self.end_button, self.end_caption):
            w.hide()
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addWidget(self.resume_button, 1)
        buttons.addWidget(self.finish_button)
        v.addLayout(buttons)
        self.resume_button.clicked.connect(self._on_resume)
        self.finish_button.clicked.connect(self._on_finish)

    def _build_next(self, v: QVBoxLayout) -> None:
        self.resume_button.hide()
        self.finish_button.hide()
        ctx = self._ctx
        service = self._service

        verb, title, suffix = "Plan now", None, ""
        if service is not None:
            verb, title, suffix, _cb = service.primary_parts()
        if verb in ("Start", "Continue") and title:
            label = f"{verb} {quote(title)}" + (f" · {suffix}" if suffix else "")
            self.quick_button.setText(label)
            self.quick_button.setToolTip(label)
            self.quick_button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            self.quick_button.clicked.connect(self._on_quick)
            v.addWidget(self.quick_button)
            v.addSpacing(20)
            v.addWidget(Label("Or plan something else", "label", self.card))
        else:
            self.quick_button.hide()
            v.addWidget(Label("Plan a block", "label", self.card))
        v.addSpacing(8)
        v.addWidget(self.task_field)
        self.task_field.line_edit.returnPressed.connect(self._on_lock_in)
        v.addSpacing(10)
        presets = [5, 15, 25, 45, 60, 90]
        default = 60
        if ctx is not None:
            presets = list(ctx.settings.get("duration_presets"))
            default = int(ctx.settings.get("default_minutes"))
        if default not in presets:
            presets = sorted(set(presets) | {default})
        self.duration.set_options([(m, fmt_preset(m)) for m in presets])
        self.duration.set_value(default)
        plan_row = QHBoxLayout()
        plan_row.setSpacing(8)
        plan_row.addWidget(self.duration, 1)
        plan_row.addWidget(self.lock_button)
        v.addLayout(plan_row)
        self.lock_button.clicked.connect(self._on_lock_in)

        v.addSpacing(20)
        v.addWidget(Divider(self.card))
        v.addSpacing(16)
        v.addWidget(Label("Not working? Log it", "label", self.card))
        v.addSpacing(8)
        rest_row = QHBoxLayout()
        rest_row.setSpacing(8)
        rest_row.addWidget(self.rest_chips, 1)
        rest_row.addWidget(self.rest_button)
        v.addLayout(rest_row)
        v.addSpacing(6)
        self.rest_caption.setWordWrap(True)
        v.addWidget(self.rest_caption)
        self.rest_button.clicked.connect(self._on_rest)
        v.addSpacing(12)

        other = QHBoxLayout()
        other.setSpacing(8)
        for minutes in _MEETING_MINUTES:
            btn = Button(f"Meeting · {fmt_preset(minutes)}", "secondary", icon="calendar" if not self.meeting_buttons else None, size="sm", parent=self.card)
            btn.setToolTip(f"Log a {fmt_preset(minutes)} meeting")
            btn.clicked.connect(lambda _=False, m=minutes: self._on_meeting(m))
            other.addWidget(btn)
            self.meeting_buttons.append(btn)
        other.addStretch(1)
        other.addWidget(self.end_button)
        v.addLayout(other)
        v.addSpacing(6)
        self.end_caption.setWordWrap(True)
        v.addWidget(self.end_caption)
        self.end_button.clicked.connect(self._on_end_day)
        self.refresh()

    # ------------------------------------------------------------------ state
    def refresh(self) -> None:
        """Re-read the rest budget and the goal (they change while the overlay is up)."""
        if self.variant == "paused":
            return
        rest = self._ctx.rest if self._ctx is not None else None
        if rest is None:
            choices: list[int] = [5, 10, 15]
            reason = None
            left = None
        else:
            choices = rest.choices()
            reason = rest.block_reason()
            left = rest.left_seconds()
        current = self.rest_chips.value()
        self.rest_chips.set_options([(m, fmt_preset(m)) for m in choices])
        if choices:
            self.rest_chips.set_value(current if current in choices else choices[0])
        self.rest_chips.setVisible(bool(choices))
        self.rest_button.setEnabled(bool(choices))
        if reason is not None:
            self.rest_caption.setText(reason)
            theme.set_prop(self.rest_caption, "tone", "warning")
        else:
            text = "Rest is logged, so it counts against your day."
            if left is not None and rest is not None:
                text = f"Rest left today: {fmt_duration(left)} · up to {rest.max_minutes()} min at a time."
            self.rest_caption.setText(text)
            theme.set_prop(self.rest_caption, "tone", "muted")

        service = self._service
        met, to_go = (True, 0.0) if service is None else service.goal_progress()
        self.end_button.setEnabled(met)
        if met:
            self.end_caption.setText("You've reached today's goal. You can call it a day.")
        else:
            self.end_caption.setText(f"Ending the day unlocks at your daily goal: {fmt_duration(to_go)} to go.")

    def acted(self) -> str | None:
        """What the user chose: "quick", "lock_in", "rest", "meeting", "end_day", "resume", "finish"."""
        return self._acted

    def is_open(self) -> bool:
        """True from :meth:`present` until it closes."""
        return self.isVisible() and not self._closing

    # ------------------------------------------------------------------ presenting
    def present(self, activate: bool = True) -> None:
        """Cover the target screen and show. *activate* gives it keyboard focus (the service only
        asks for that after a pause in typing)."""
        screen = self._target_screen()
        if screen is not None:
            self.setGeometry(screen.geometry())
        self.show()
        self.raise_()
        reassert_topmost(self)
        if activate:
            self.activateWindow()
            if self.variant != "paused":
                self.task_field.line_edit.setFocus(Qt.FocusReason.OtherFocusReason)
        self._keep_on_top.start()

    def _target_screen(self) -> Any:
        from madhura.ui.widgets.popup import PopupStack

        stack = PopupStack.instance_if_exists()
        if stack is not None:
            try:
                screen = stack.target_screen()
                if screen is not None:
                    return screen
            except RuntimeError:
                pass
        return QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()

    def _stay_on_top(self) -> None:
        if not self.isVisible():
            return
        self.raise_()
        reassert_topmost(self)

    def dismiss(self) -> None:
        """Take it down (the service decides when)."""
        if self._closing:
            return
        self._closing = True
        self._keep_on_top.stop()
        self.hide()
        if not self._closed_emitted:
            self._closed_emitted = True
            self.closed.emit()

    # ------------------------------------------------------------------ no way around it
    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            event.accept()  # strict: Escape does nothing
            return
        super().keyPressEvent(event)

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        if not self._closing:
            event.ignore()  # Alt+F4 and friends: choose something instead
            return
        super().closeEvent(event)

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(0, 0, 0, _BACKDROP_ALPHA))
        p.end()

    # ------------------------------------------------------------------ actions
    def _act(self, name: str) -> bool:
        if self._acted is not None:
            return False
        self._acted = name
        return True

    def _done(self) -> None:
        self.dismiss()

    def _on_quick(self) -> None:
        if not self._act("quick"):
            return
        self._done()
        if self._service is not None:
            _label, callback = self._service.primary_action()
            callback()

    def lock_in(self, task: str | None = None, minutes: int | None = None) -> bool:
        """Start a block of *task* for *minutes* (defaults: the field and the selected chip)."""
        text = (task if task is not None else self.task_field.text()).strip()
        if not text:
            self.task_field.set_error("Name what you'll work on.")
            return False
        length = int(minutes if minutes is not None else (self.duration.value() or 60))
        if not self._act("lock_in"):
            return False
        if self._service is None:
            self._done()
            return True
        if not self._service.strict_lock_in(text, length):
            self._acted = None
            self.task_field.set_error("Couldn't start that block. Try again.")
            return False
        self._done()
        return True

    def _on_lock_in(self) -> None:
        self.lock_in()

    def log_rest(self, minutes: int | None = None) -> bool:
        """Log a rest of *minutes* (default: the selected chip)."""
        length = minutes if minutes is not None else self.rest_chips.value()
        if length is None:
            return False
        if self._service is None:
            self._act("rest")
            self._done()
            return True
        if not self._service.strict_rest(int(length)):
            self.refresh()
            return False
        self._act("rest")
        self._done()
        return True

    def _on_rest(self) -> None:
        self.log_rest()

    def _on_meeting(self, minutes: int) -> None:
        if not self._act("meeting"):
            return
        self._done()
        if self._service is not None:
            self._service.start_meeting(int(minutes))

    def end_day(self) -> bool:
        """End the day (only once today's goal is met)."""
        if self._service is not None and not self._service.goal_progress()[0]:
            self.refresh()
            return False
        if not self._act("end_day"):
            return False
        self._done()
        if self._service is not None:
            self._service.done_for_today()
        return True

    def _on_end_day(self) -> None:
        self.end_day()

    def _on_resume(self) -> None:
        if not self._act("resume"):
            return
        self._done()
        if self._service is not None:
            self._service.resume_session()

    def _on_finish(self) -> None:
        if not self._act("finish"):
            return
        self._done()
        if self._ctx is not None:
            self._ctx.engine.finish()
