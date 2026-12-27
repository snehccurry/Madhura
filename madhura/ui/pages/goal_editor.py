"""GoalEditorSheet — create or edit a goal of the Plan page.

440 px sheet: what (required), the day (calendar popover), "At a specific time" → TimeField, length,
who it is with (names already in use complete), project, and "What if I don't?". That last field only
ever holds what the user types: it is never filled in, suggested or reworded.
"""

from __future__ import annotations

import logging
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QCompleter, QHBoxLayout, QWidget

from madhura.core import chain
from madhura.core.goal_text import QuickGoal
from madhura.core.models import FEAR_MAX, PlannedTask
from madhura.core.timefmt import fmt_date_short
from madhura.ui import theme
from madhura.ui.pages._plan_kit import TITLE_MAX
from madhura.ui.pages.focus._idle_helpers import UNSAVED_WORDS_KEY, save_words
from madhura.ui.pages.habit_editor import _FormRow
from madhura.ui.shortcuts_sheet import display_keys
from madhura.ui.widgets.buttons import Button
from madhura.ui.widgets.fear_note import FEAR_PLACEHOLDER
from madhura.ui.widgets.inputs import Stepper, TextField, TimeField
from madhura.ui.widgets.month_picker import MonthPicker
from madhura.ui.widgets.popover import Popover
from madhura.ui.widgets.settings_row import Divider
from madhura.ui.widgets.sheet import SheetContent
from madhura.ui.widgets.toggle import Toggle

if TYPE_CHECKING:
    from madhura.context import AppContext

__all__ = ["GoalEditorSheet", "PERSON_MAX", "day_name"]

log = logging.getLogger(__name__)

PERSON_MAX = 60
PROJECT_MAX = 60


def day_name(d: date, today: date) -> str:
    """"Today, Wed 14 Oct" / "Tomorrow, Thu 15 Oct" / "Fri 16 Oct" (with the year when it isn't this one)."""
    text = fmt_date_short(d) + (f" {d.year}" if d.year != today.year else "")
    near = {0: "Today", 1: "Tomorrow", -1: "Yesterday"}.get((d - today).days)
    return f"{near}, {text}" if near else text


class GoalEditorSheet(SheetContent):
    """New / edit goal sheet.

    ``GoalEditorSheet(ctx, goal=…)`` edits a goal; without one it makes a new goal on *day* at
    *index* of that day's chain (None = the end), pre-filled from *typed* (a line typed on the
    page). Emits ``saved(goal_id)`` after writing.

    The goal can change while the form is open (an AI app, a session), so saving only writes what was
    changed in the form.
    """

    saved = Signal(int)
    sheet_width = 440

    def __init__(
        self,
        ctx: AppContext,
        goal: PlannedTask | None = None,
        *,
        day: date | None = None,
        index: int | None = None,
        typed: QuickGoal | None = None,
        default_minutes: int = 25,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._goal = goal
        self._index = index
        self._first_day = goal.plan_date if goal is not None else (day or ctx.today())
        self._day = self._first_day
        #: The goal the new one goes above (None = the end): the index alone means another place once
        #: a goal above is added or deleted.
        self._before: int | None = None
        if index is not None:
            self._before = next((t.id for t in ctx.repo.tasks_for_date(self._first_day)[index:]), None)
        self._popover: Popover | None = None
        self.set_title("Edit goal" if goal is not None else "New goal")
        self.body.setSpacing(0)

        self.title_field = TextField("What do you want to get done?", parent=self)
        self.title_field.set_max_length(TITLE_MAX)
        self.title_field.line_edit.setAccessibleName("Goal")
        self.title_field.returnPressed.connect(self.save)
        self.body.addWidget(self.title_field)
        self.body.addSpacing(18)

        # --- when
        self.day_row = _FormRow("Day", "", self)
        self.day_button = Button("", "secondary", icon="calendar", size="md", parent=self)
        self.day_button.clicked.connect(self.open_calendar)
        self.day_row.add_control(self.day_button)
        self.body.addWidget(self.day_row)
        self.body.addSpacing(8)
        self.time_row = _FormRow("At a specific time", "", self)
        self.time_field = TimeField(self._next_quarter(), self, use_24h=ctx.use_24h(), height=36)
        self.time_field.setAccessibleName("Time")
        self.time_toggle = Toggle(False, self, accessible_name="At a specific time")
        self.time_toggle.toggled.connect(self._sync_time)
        self.time_row.add_control(self.time_field)
        self.time_row.add_control(self.time_toggle)
        self.body.addWidget(self.time_row)
        self.body.addSpacing(8)
        self.length_row = _FormRow("Length", "", self)
        self.minutes = Stepper(5, 240, 5, default_minutes, " min", parent=self)
        self.minutes.setFixedWidth(150)
        self.minutes.setAccessibleName("Length in minutes")
        self.minutes.valueChanged.connect(self._on_minutes_stepped)
        self._odd_minutes = 0
        self.length_row.add_control(self.minutes)
        self.body.addWidget(self.length_row)
        self.body.addSpacing(16)
        self.body.addWidget(Divider(self))
        self.body.addSpacing(16)

        # --- who and what for
        pair = QHBoxLayout()
        pair.setContentsMargins(0, 0, 0, 0)
        pair.setSpacing(10)
        self.person_field = TextField("With (optional)", icon="person", parent=self)
        self.person_field.set_max_length(PERSON_MAX)
        self.person_field.line_edit.setAccessibleName("With")
        self.person_field.setToolTip("A person this goal is with or for")
        self._complete(self.person_field, self._names("people"))
        pair.addWidget(self.person_field, 1)
        self.project_field = TextField("Project (optional)", parent=self)
        self.project_field.set_max_length(PROJECT_MAX)
        self.project_field.line_edit.setAccessibleName("Project")
        self._complete(self.project_field, self._names("projects"))
        self.project_field.textChanged.connect(self._sync_project_dot)
        pair.addWidget(self.project_field, 1)
        self.body.addLayout(pair)
        self.body.addSpacing(10)
        self.fear_field = TextField(FEAR_PLACEHOLDER, icon="flame", parent=self)
        self.fear_field.set_max_length(FEAR_MAX)
        self.fear_field.line_edit.setAccessibleName("What if I don't?")
        self.fear_field.setToolTip("Your words show up with the reminder and while you focus on it")
        self.body.addWidget(self.fear_field)
        for field in (self.person_field, self.project_field, self.fear_field):
            field.returnPressed.connect(lambda f=field: self._on_return(f))

        # --- footer
        self.cancel_button = Button("Cancel", "ghost", parent=self)
        self.cancel_button.clicked.connect(self.close_sheet)
        self.save_button = Button("Save" if goal is not None else "Add goal", "primary", parent=self)
        self.save_button.setToolTip(f"Save · {display_keys('Ctrl+Enter')}")
        self.save_button.clicked.connect(self.save)
        self.add_footer_button(self.cancel_button)
        self.add_footer_button(self.save_button, primary=True)
        self._load(typed)
        #: What the form said when it opened.
        self._opened = self.values()
        ctx.events.day_changed.connect(self._on_day_changed)

    # ------------------------------------------------------------------ set-up
    def _names(self, what: str) -> list[str]:
        try:
            return list(getattr(self._ctx.repo, what)())
        except Exception:  # noqa: BLE001 - suggestions are optional
            log.debug("Could not load %s", what, exc_info=True)
            return []

    def _complete(self, field: TextField, names: list[str]) -> None:
        if not names:
            return
        completer = QCompleter(names, field)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        field.set_completer(completer)

    def _next_quarter(self) -> str:
        """The next full quarter of an hour: a sensible start when a time is switched on."""
        now = self._ctx.clock.now()
        later = now + timedelta(minutes=15 - now.minute % 15)
        return f"{later.hour:02d}:{later.minute:02d}"

    def _load(self, typed: QuickGoal | None) -> None:
        g = self._goal
        if g is not None:
            typed = QuickGoal(g.title, g.at, g.minutes, g.person, g.project)
            self.fear_field.set_text(g.fear or "")
        if typed is not None:
            self.title_field.set_text(typed.title)
            if typed.minutes:
                self.set_minutes(typed.minutes)
            if typed.at:
                self.time_field.set_time_str(typed.at)
            self.time_toggle.setChecked(bool(typed.at))
            self.person_field.set_text(typed.person or "")
            self.project_field.set_text(typed.project or "")
        self.set_day(self._day)
        self._sync_time()
        self._sync_project_dot()

    def set_minutes(self, minutes: int) -> None:
        """Set the length. One that isn't a full five minutes, or is very long, is kept as it is."""
        minutes = max(1, int(minutes))
        self._odd_minutes = minutes if minutes % 5 else 0
        # the stepper counts from its minimum: that decides which lengths it can show
        self.minutes.set_range(minutes % 5 or 5, max(240, minutes + 5 if self._odd_minutes else minutes))
        self.minutes.set_value(minutes)

    def _on_minutes_stepped(self, value: float) -> None:
        """The first step from an odd length goes to the full five minutes: 12 → 15 or 10."""
        if self._odd_minutes:
            minutes = int(value)
            self.set_minutes(minutes // 5 * 5 if minutes > self._odd_minutes else max(5, -(-minutes // 5) * 5))

    # ------------------------------------------------------------------ day
    def day(self) -> date:
        """The chosen day."""
        return self._day

    def set_day(self, d: date) -> None:
        """Choose *d* (a new goal never goes on a day that is over)."""
        if self._goal is None:
            d = max(d, self._ctx.today())
        self._day = d
        self.day_button.setText(day_name(d, self._ctx.today()))
        self.day_button.setAccessibleName(f"Day: {day_name(d, self._ctx.today())}")

    def _on_day_changed(self) -> None:
        """What was "Today" is yesterday now."""
        self.set_day(self._day)

    def open_calendar(self) -> Popover | None:
        """Show the calendar under the day button."""
        if self._popover is not None and self._popover.is_open():
            self._popover.dismiss()
            return None
        today = self._ctx.today()
        picker = MonthPicker(today, self._day, minimum=min(today, self._first_day))
        pop = Popover(self.day_button, picker, align="right")

        def picked(d: date) -> None:
            self.set_day(d)
            pop.dismiss()

        picker.picked.connect(picked)
        pop.closed.connect(lambda: setattr(self, "_popover", None))
        pop.closed.connect(pop.deleteLater)
        self._popover = pop
        pop.open()
        picker.grid.setFocus(Qt.FocusReason.OtherFocusReason)
        return pop

    # ------------------------------------------------------------------ form
    def _on_return(self, field: TextField) -> None:
        """Enter saves, except on a name picked from the open completion list: that fills the field."""
        completer = field.line_edit.completer()
        popup = completer.popup() if completer is not None else None
        if popup is not None and popup.isVisible():
            index = popup.currentIndex()
            popup.hide()
            if index.isValid():
                field.set_text(str(index.data()))
                return
        self.save()

    def _sync_time(self, *_args: Any) -> None:
        on = self.time_toggle.isChecked()
        self.time_field.setVisible(on)
        remind = on and bool(self._ctx.settings.get("goal_reminders"))
        self.time_row.set_description("Madhura reminds you when it's time" if remind else "")
        host = self.host()
        if host is not None:
            host.relayout()

    def _sync_project_dot(self, *_args: Any) -> None:
        name = self.project_field.text().strip()
        self.project_field.set_leading_color(theme.project_color(name) if name else theme.palette().border_strong)

    def values(self) -> dict[str, Any]:
        """The form as task columns (without the day)."""
        return {
            "title": " ".join(self.title_field.text().split()),
            "minutes": self.minutes.int_value(),
            "at": self.time_field.time_str() if self.time_toggle.isChecked() else None,
            "person": self.person_field.text().strip() or None,
            "project": self.project_field.text().strip() or None,
            "fear": self.fear_field.text().strip() or None,
        }

    def validate(self) -> bool:
        """Show what is missing; True when the form can be saved."""
        if self.title_field.text().strip():
            self.title_field.set_error(None)
            return True
        self.title_field.set_error("Give the goal a name")
        self.title_field.line_edit.setFocus(Qt.FocusReason.OtherFocusReason)
        host = self.host()
        if host is not None:
            host.relayout()
        return False

    def save(self) -> int | None:
        """Write the goal, link it into its day and close. Returns its id."""
        if not self.validate():
            return None
        self.set_day(self._day)  # the day can have ended a moment ago
        repo, data = self._ctx.repo, self.values()
        with repo.transaction():
            goal_id = self._add(data) if self._goal is None else self._change(self._goal, data)
        self._ctx.events.data_changed.emit("tasks")
        self.saved.emit(goal_id)
        self.close_sheet()
        return goal_id

    def _add(self, data: dict[str, Any]) -> int:
        repo = self._ctx.repo
        index = None
        if self._index is not None and self._day == self._first_day:
            index = chain.place_above([t.id for t in repo.tasks_for_date(self._day)], self._before, self._index)
        goal_id = repo.add_task(plan_date=self._day, **data)
        repo.place_task(goal_id, self._day, index)
        return goal_id

    def _change(self, goal: PlannedTask, data: dict[str, Any]) -> int:
        """Write what was changed in the form; everything else may be newer than the form."""
        repo, engine = self._ctx.repo, self._ctx.engine
        stored = repo.get_task(goal.id)
        if stored is None:  # deleted meanwhile, but the user wants it
            repo.restore_task(goal)
            stored = goal
        changes = {key: value for key, value in data.items() if value != self._opened[key]}
        d = self._day if self._day != self._first_day else stored.plan_date
        order = [t.id for t in repo.tasks_for_date(d)]
        repo.update_task(goal.id, **changes)
        # its place only changes when the day does, or when a new time needs another one
        repo.place_task(goal.id, d, order.index(goal.id) if goal.id in order else None)
        if "fear" in changes and engine.is_active and engine.planned_task_id == goal.id:
            engine.set_fear(changes["fear"])  # the running session shows the same words
        return goal.id

    def keep_words(self) -> None:
        """Madhura quits with the form open. What was typed under "What if I don't?" is saved to the goal;
        for a new goal, its name and words wait for the plan card."""
        repo, data = self._ctx.repo, self.values()
        if not data["fear"] or data["fear"] == self._opened["fear"]:
            return
        if self._goal is not None and save_words(self._ctx, self._goal.id, data["fear"]):
            return
        kept = {"title": data["title"], "words": data["fear"], "minutes": data["minutes"], "project": data["project"]}
        waiting = repo.kv_get(UNSAVED_WORDS_KEY) or []
        if kept not in waiting:  # logging off can be cancelled, and then Madhura quits later
            repo.kv_set(UNSAVED_WORDS_KEY, [*waiting, kept])

    # ------------------------------------------------------------------ sheet hooks
    def initial_focus_widget(self) -> QWidget | None:
        return self.title_field.line_edit

    def on_shown(self) -> None:
        """Cursor at the end of a name that is already there."""
        QTimer.singleShot(0, self, self._place_cursor)

    def _place_cursor(self) -> None:
        edit = self.title_field.line_edit
        if edit.hasFocus() and edit.text() and not edit.hasSelectedText():
            edit.end(False)
