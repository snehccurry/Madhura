"""The Plan page: goals day by day as one chain (keyboard, mouse, undo, filter, day rollover)."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QKeyEvent, QMouseEvent, QTextDocument
from PySide6.QtGui import Qt as GuiQt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractButton, QApplication
from test_connector import Caller
from test_h_support import TODAY, key, pump, win_of
from test_p1_support import choose, menu_closed
from test_shell_support import advance, dispose_shell, make_shell

from madhura.context import AppContext
from madhura.core.clock import FakeClock
from madhura.core.goal_text import QuickGoal
from madhura.services.next_goal import next_goal
from madhura.ui.pages.goal_editor import GoalEditorSheet
from madhura.ui.pages.plan_page import DAYS_STEP, PlanPage
from madhura.ui.widgets.fear_note import FEAR_LABEL
from madhura.ui.widgets.month_picker import MonthPicker

ALT = Qt.KeyboardModifier.AltModifier
TOMORROW = TODAY + timedelta(days=1)
YESTERDAY = TODAY - timedelta(days=1)


@pytest.fixture
def ctx(qapp: QApplication, data_dir: Path, fake_clock: FakeClock) -> Iterator[AppContext]:
    """A running shell on the fake clock (Wed 14 Oct 2026, 10:00)."""
    shell = make_shell(qapp, data_dir, fake_clock)
    shell.settings.update(checkin_enabled=False, nudge_mode="off", daily_goal_minutes=120)
    yield shell
    dispose_shell(shell, qapp)


def _page(ctx: AppContext, width: int = 1120, height: int = 760) -> PlanPage:
    win = win_of(ctx)
    win.resize(width, height)
    win.show_main(activate=True)
    win.show_page("plan")
    pump(6)
    page = win.pages["plan"]
    assert isinstance(page, PlanPage)
    return page


def _add(ctx: AppContext, title: str, d: date = TODAY, **fields: Any) -> int:
    return ctx.repo.add_task(title, fields.pop("minutes", 25), fields.pop("project", None), plan_date=d, **fields)


def _titles(ctx: AppContext, d: date = TODAY) -> list[str]:
    return [t.title for t in ctx.repo.tasks_for_date(d)]


def _shown(page: PlanPage, d: date = TODAY) -> list[str]:
    return [g.title for g in page.goals_of(d)]


def _ai(ctx: AppContext) -> Caller:
    """The AI app at the other end of the connector."""
    ctx.settings.update(connector_enabled=True)
    return Caller(ctx)


def _toast_undo(ctx: AppContext) -> None:
    """Press "Undo" on the toast that is showing."""
    toasts = win_of(ctx).toasts
    assert toasts.action_text() == "Undo"
    toasts.trigger_action()
    pump(3)


# =========================================================================== the days


def test_starts_today_and_goes_on(ctx: AppContext) -> None:
    page = _page(ctx)
    days = page.days_shown()
    assert days[0] == TODAY and len(days) == DAYS_STEP and days == [TODAY + timedelta(days=i) for i in range(DAYS_STEP)]
    today, later = page.day_row(TODAY), page.day_row(TODAY + timedelta(days=2))
    assert today is not None and later is not None
    assert not today.model.slim and later.model.slim and later.height() < today.height()
    page.show_more()
    assert len(page.days_shown()) == 2 * DAYS_STEP
    page.show_earlier()
    assert page.days_shown()[0] == TODAY - timedelta(days=DAYS_STEP) and page.day_row(TODAY) is not None


def test_empty_chain_invites_to_start(ctx: AppContext) -> None:
    page = _page(ctx)
    (row,) = [r for r in page.chain.rows if type(r).__name__ == "AddRow"]
    assert row.text == "Start your chain" and row.body
    page.add_goal(TODAY, QuickGoal("First"))
    (row,) = [r for r in page.chain.rows if type(r).__name__ == "AddRow"]
    assert row.text == "Add a goal" and not row.body


def test_go_to_a_date_and_back(ctx: AppContext) -> None:
    page = _page(ctx)
    near, far = TODAY + timedelta(days=20), TODAY + timedelta(days=200)
    page.go_to(near)
    pump(3)
    assert page.day_row(near) is not None and page.day_row(TODAY) is not None
    assert page.chain.current() == ("day", near.isoformat()) and page.today_button.isVisible()
    page.go_to(far)
    pump(3)
    assert page.days_shown()[0] == far and page.day_row(TODAY) is None and page.today_button.isVisible()
    page.today_button.click()
    pump(3)
    assert page.days_shown()[0] == TODAY and not page.today_button.isVisible()
    page.go_to(TODAY - timedelta(days=30))
    assert page.days_shown()[0] == TODAY - timedelta(days=30)


def test_the_calendar_picks_a_day(ctx: AppContext) -> None:
    page = _page(ctx)
    _add(ctx, "Dentist", date(2026, 11, 3))
    pop = page.open_calendar()
    picker = pop.content()
    assert isinstance(picker, MonthPicker)
    picker.show_month(date(2026, 11, 1))
    assert set(picker.marked()) == {date(2026, 11, 3)}
    picker.pick(date(2026, 11, 3))
    pump(4)
    assert page.chain.current() == ("day", "2026-11-03") and _shown(page, date(2026, 11, 3)) == ["Dentist"]


def test_day_rollover_follows_the_day_start_hour(ctx: AppContext, fake_clock: FakeClock) -> None:
    ctx.settings.update(day_start_hour=5)
    page = _page(ctx)
    _add(ctx, "Write the letter")
    _add(ctx, "Late call", at="01:00")
    _add(ctx, "Tomorrow's thing", TOMORROW)
    ctx.events.data_changed.emit("tasks")
    page.open_line(TODAY)
    page.line.field.line_edit.setText("Half typed")
    fake_clock.set(datetime(2026, 10, 15, 4, 30))  # after midnight: still the same day
    ctx.day_watcher.check()  # type: ignore[union-attr]
    page.refresh()
    assert page.today() == TODAY and page.days_shown()[0] == TODAY
    late = next(g for g in page.goals_of(TODAY) if g.title == "Late call")
    assert page.goal_row(late.id).model.late  # type: ignore[union-attr]
    fake_clock.set(datetime(2026, 10, 15, 5, 1))
    ctx.day_watcher.check()  # type: ignore[union-attr]
    pump(3)
    assert page.today() == TOMORROW and page.days_shown()[0] == TOMORROW
    assert _shown(page, TOMORROW) == ["Tomorrow's thing"]
    assert [g.title for g in page.loose_goals()] == ["Write the letter", "Late call"]
    # what was being typed moved along with the day
    assert page.line_place() == (TOMORROW, None) and page.line.field.text() == "Half typed"


# =========================================================================== adding


def test_add_at_the_end_with_the_keyboard(ctx: AppContext) -> None:
    page = _page(ctx)
    page.go_to(TODAY)
    key(page.chain, Qt.Key.Key_Return)
    assert page.line_place() == (TODAY, None) and page.line.field.line_edit.hasFocus()
    QTest.keyClicks(page.line.field.line_edit, "Call Sam 15:00 30m")
    assert page.line.badges["at"].isVisible() and "15:00" in page.line.badges["at"].text()
    assert page.line.badges["minutes"].isVisible() and "30m" in page.line.badges["minutes"].text()
    key(page.line.field.line_edit, Qt.Key.Key_Return)
    (goal,) = ctx.repo.tasks_for_date(TODAY)
    assert (goal.title, goal.at, goal.minutes, goal.fear) == ("Call Sam", "15:00", 30, None)
    # the line stays for the next goal; Escape gives the keyboard back to the chain
    assert page.line.isVisible() and page.line.field.text() == ""
    key(page.line.field.line_edit, Qt.Key.Key_Escape)
    assert not page.line.isVisible() and page.chain.hasFocus() and page.chain.current() == ("goal", goal.id)


def test_what_was_understood_can_be_taken_back(ctx: AppContext) -> None:
    page = _page(ctx)
    page.open_line(TODAY)
    page.line.field.line_edit.setText("Watch 10:30 documentary")
    assert page.line.goal().at == "10:30"
    page.line.badges["at"].clicked.emit()
    goal = page.line.goal()
    assert goal.at is None and goal.title == "Watch 10:30 documentary"


def test_what_was_understood_can_be_taken_back_with_the_keyboard(ctx: AppContext) -> None:
    page = _page(ctx)
    page.open_line(TODAY)
    line = page.line
    QTest.keyClicks(line.field.line_edit, "Watch 10:30 documentary")
    for _ in range(3):
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Tab)
        if QApplication.focusWidget() is line.badges["at"]:
            break
    else:
        raise AssertionError("Tab never reaches the tag")
    assert line.badges["minutes"].focusPolicy() == Qt.FocusPolicy.NoFocus  # the usual length: nothing to take back
    assert not line.badges["at"].grab().isNull()
    QTest.keyClick(line.badges["at"], Qt.Key.Key_Space)
    goal = line.goal()
    assert (goal.at, goal.title) == (None, "Watch 10:30 documentary") and line.field.line_edit.hasFocus()
    QTest.keyClick(line.field.line_edit, Qt.Key.Key_Return)
    assert _titles(ctx) == ["Watch 10:30 documentary"]


def test_insert_in_the_middle(ctx: AppContext) -> None:
    a, b, c = (_add(ctx, t) for t in "ABC")
    page = _page(ctx)
    row = page.goal_row(b)
    assert row is not None
    row.insert_requested.emit(b)
    assert page.line_place() == (TODAY, 1)
    rows = page.chain.rows
    assert rows.index(page.line) == rows.index(page.goal_row(b)) - 1 == rows.index(page.goal_row(a)) + 1
    page.line.field.line_edit.setText("X")
    key(page.line.field.line_edit, Qt.Key.Key_Return)
    page.line.field.line_edit.setText("Y")  # typing goes on right below
    key(page.line.field.line_edit, Qt.Key.Key_Return)
    assert _titles(ctx) == ["A", "X", "Y", "B", "C"] == _shown(page)
    page.close_line()
    page.chain.select(("goal", c), keyboard=True)
    key(page.chain, Qt.Key.Key_A)
    assert page.line_place() == (TODAY, 5)


def _type_before(page: PlanPage, goal_id: int, text: str) -> None:
    """Press the "+" above a goal and type, without Enter."""
    row = page.goal_row(goal_id)
    assert row is not None
    page.reveal(row)
    QTest.mouseClick(row, Qt.MouseButton.LeftButton, pos=QPoint(30, 6))
    QTest.keyClicks(page.line.field.line_edit, text)


def test_the_line_stays_where_it_was_opened(ctx: AppContext) -> None:
    a, b, c = (_add(ctx, t) for t in "ABC")
    page, ai = _page(ctx), _ai(ctx)
    _type_before(page, c, "X")
    ai("delete_goal", id=a)
    assert page.line_place() == (TODAY, 1)
    ai("add_goals", goals=[{"title": "Early", "time": "05:00"}])
    ai("order_goals", ids=[c, b])
    key(page.line.field.line_edit, Qt.Key.Key_Return)
    above = _titles(ctx)
    assert above.index("X") == above.index("C") - 1
    QTest.keyClicks(page.line.field.line_edit, "Y")  # typing goes on right below, also after a change
    ai("delete_goal", id=c)
    key(page.line.field.line_edit, Qt.Key.Key_Return)
    after = _titles(ctx)
    assert after.index("Y") == after.index("X") + 1


def test_the_line_stays_put_when_a_delete_is_undone(ctx: AppContext) -> None:
    a, _b, c = (_add(ctx, t) for t in "ABC")
    page = _page(ctx)
    page.chain.setFocus()
    page.chain.select(("goal", a), keyboard=True)
    key(page.chain, Qt.Key.Key_Delete)
    _type_before(page, c, "X")
    _toast_undo(ctx)
    key(page.line.field.line_edit, Qt.Key.Key_Return)
    assert _titles(ctx) == ["A", "B", "X", "C"]


def test_details_keep_the_place_of_the_line(ctx: AppContext) -> None:
    a, _b, c = (_add(ctx, t) for t in "ABC")
    page, ai = _page(ctx), _ai(ctx)
    _type_before(page, c, "X")
    page.line.details_button.click()
    sheet = _editor(ctx)
    ai("delete_goal", id=a)
    sheet.save()
    assert _titles(ctx) == ["B", "X", "C"]


def test_a_goal_with_a_time_goes_where_its_time_says(ctx: AppContext) -> None:
    _add(ctx, "Early", at="09:00")
    _add(ctx, "Anywhere")
    _add(ctx, "Late", at="18:00")
    page = _page(ctx)
    page.add_goal(TODAY, QuickGoal("Noon", at="12:00"), 0)
    assert _titles(ctx) == ["Early", "Noon", "Anywhere", "Late"]
    page.add_goal(TODAY, QuickGoal("End"))
    assert _titles(ctx)[-1] == "End"


def test_nothing_is_added_to_days_that_are_over(ctx: AppContext) -> None:
    page = _page(ctx)
    page.show_earlier()
    page.open_line(YESTERDAY)
    assert page.line_place() is None and not page.line.isVisible()


# =========================================================================== the state of the chain


def test_progress_runs_down_the_chain(ctx: AppContext) -> None:
    a, b, c = (_add(ctx, t) for t in "ABC")
    page = _page(ctx)
    page.chain.setFocus()
    assert page.chain.current() == ("goal", a)
    key(page.chain, Qt.Key.Key_Space)
    rows = {gid: page.goal_row(gid) for gid in (a, b, c)}
    assert [rows[g].model.state for g in (a, b, c)] == ["done", "next", "open"]  # type: ignore[union-attr]
    assert rows[a].above == "done" and rows[a].below == "open" and rows[b].above == "open"  # type: ignore[union-attr]
    day = page.day_row(TODAY)
    assert day is not None and day.model.done == 1 and day.below == "done"
    key(page.chain, Qt.Key.Key_Space)
    assert not ctx.repo.get_task(a).done  # type: ignore[union-attr]
    for g in (a, b, c):
        page.toggle_done(g)
    assert day.model.done == day.model.total == 3 and page.day_row(TOMORROW).above == "open"  # type: ignore[union-attr]


def test_clash_total_and_goal(ctx: AppContext) -> None:
    a = _add(ctx, "Write", at="10:00", minutes=60)
    b = _add(ctx, "Call", at="10:30", minutes=30, person="Riya")
    c = _add(ctx, "Walk", at="11:00", minutes=30)
    page = _page(ctx)
    assert page.goal_row(b).model.clash == "Write"  # type: ignore[union-attr]
    assert not page.goal_row(a).model.clash and not page.goal_row(c).model.clash  # type: ignore[union-attr]
    assert "overlaps Write" in page.goal_row(b).describe()  # type: ignore[union-attr]
    day = page.day_row(TODAY)
    assert day is not None and day.summary() == "2h planned · goal 2h"
    page.set_person("Riya")
    assert page.goal_row(b).model.clash == "Write"  # type: ignore[union-attr]  # hidden goals still count


def test_a_time_that_has_passed_is_shown_as_late(ctx: AppContext, fake_clock: FakeClock) -> None:
    gid = _add(ctx, "Call", at="10:30")
    page = _page(ctx)
    row = page.goal_row(gid)
    assert row is not None and not row.model.late
    fake_clock.advance(45 * 60)
    page.on_shown()
    assert row.model.late


def test_next_is_the_same_everywhere(ctx: AppContext) -> None:
    """A was skipped and a block on B completed: C is next here too, like in the summary."""
    a, b, c = (_add(ctx, t) for t in "ABC")
    page = _page(ctx)
    page.chain.setFocus()
    page.chain.select(("goal", b), keyboard=True)
    key(page.chain, Qt.Key.Key_S)
    advance(ctx, 25 * 60 + 1)
    ctx.repo.set_task_done(b, True)
    ctx.events.data_changed.emit("tasks")
    win_of(ctx).show_page("plan")
    pump(3)
    states = [page.goal_row(g).model.state for g in (a, b, c)]  # type: ignore[union-attr]
    assert states == ["open", "done", "next"]
    assert page.start_stop() == ("goal", c) and next_goal(ctx).id == c  # type: ignore[union-attr]


def test_a_name_with_brackets_reads_as_it_was_typed(ctx: AppContext) -> None:
    gid = _add(ctx, "Fix <br> and <b> in the header", project="Web & app", fear="They leave <3")
    page = _page(ctx)
    row = page.goal_row(gid)
    assert row is not None
    doc = QTextDocument()
    tip = row.toolTip()
    assert GuiQt.mightBeRichText(tip)
    doc.setHtml(tip)
    lines = f"Fix <br> and <b> in the header\nWeb & app\n{FEAR_LABEL}: They leave <3"
    assert doc.toPlainText() == lines
    page.toggle_done(gid)  # a plain name stays plain
    plain = page.goal_row(_add(ctx, "Reply a < b & c")) or page.refresh() or page.goal_row(gid + 1)
    assert plain is not None and plain.toolTip() == "Reply a < b & c" and not GuiQt.mightBeRichText(plain.toolTip())


# =========================================================================== moving


def test_alt_arrows_move_across_days(ctx: AppContext) -> None:
    a, b = _add(ctx, "A"), _add(ctx, "B")
    _add(ctx, "C", TOMORROW)
    page = _page(ctx)
    page.chain.setFocus()
    page.chain.select(("goal", a), keyboard=True)
    key(page.chain, Qt.Key.Key_Down, ALT)
    assert _titles(ctx) == ["B", "A"] and page.chain.current() == ("goal", a)
    key(page.chain, Qt.Key.Key_Down, ALT)
    assert _titles(ctx) == ["B"] and _titles(ctx, TOMORROW) == ["A", "C"]
    key(page.chain, Qt.Key.Key_Up, ALT)
    assert _titles(ctx) == ["B", "A"]
    key(page.chain, Qt.Key.Key_Up, ALT)
    key(page.chain, Qt.Key.Key_Up, ALT)  # the first place of today is the top of the chain
    assert _titles(ctx) == ["A", "B"] and ctx.repo.get_task(b).plan_date == TODAY  # type: ignore[union-attr]


def test_a_time_blocks_the_way_inside_a_day(ctx: AppContext) -> None:
    a = _add(ctx, "Nine", at="09:00")
    _add(ctx, "Ten", at="10:00")
    page = _page(ctx)
    page.chain.setFocus()
    page.chain.select(("goal", a), keyboard=True)
    key(page.chain, Qt.Key.Key_Down, ALT)  # after "Ten" isn't possible: on to tomorrow
    assert _titles(ctx) == ["Ten"] and _titles(ctx, TOMORROW) == ["Nine"]
    _toast_undo(ctx)
    assert _titles(ctx) == ["Nine", "Ten"]


def test_move_past_the_last_day_shown(ctx: AppContext) -> None:
    last = TODAY + timedelta(days=DAYS_STEP - 1)
    gid = _add(ctx, "Far", last)
    page = _page(ctx)
    assert page.move_goal(gid, 1)
    assert page.days_shown()[-1] == last + timedelta(days=1) and _shown(page, last + timedelta(days=1)) == ["Far"]


def test_menu_moves_duplicates_and_undo(ctx: AppContext) -> None:
    a = _add(ctx, "A", person="Riya", at="15:00", fear="Riya waits for nothing")
    _add(ctx, "B")
    page = _page(ctx)
    assert page.move_to_next_day(a)
    assert _titles(ctx) == ["B"] and _titles(ctx, TOMORROW) == ["A"]
    _toast_undo(ctx)
    assert _titles(ctx) == ["A", "B"]
    copy = page.duplicate_goal(a)
    assert copy is not None
    twin, one = ctx.repo.get_task(copy), ctx.repo.get_task(a)
    assert twin is not None and one is not None
    assert (twin.title, twin.person, twin.at, twin.fear) == (one.title, one.person, one.at, one.fear)
    assert _titles(ctx) == ["A", "A", "B"]
    menu = page.open_menu(a)
    assert menu is not None
    labels = [act.text() for act in menu.actions() if act.text()]
    assert labels == ["Start focus", "Edit", "Done", "Move to tomorrow", "Move to a date…", "Duplicate", "Everything with Riya", "Delete"]
    menu.close()


def test_move_to_a_picked_date(ctx: AppContext) -> None:
    gid = _add(ctx, "A")
    page = _page(ctx)
    pop = page.pick_day_for(gid)
    assert pop is not None
    picker = pop.content()
    assert isinstance(picker, MonthPicker)
    assert not picker.is_allowed(YESTERDAY)
    picker.pick(TODAY + timedelta(days=12))
    pump(3)
    assert ctx.repo.get_task(gid).plan_date == TODAY + timedelta(days=12)  # type: ignore[union-attr]
    assert page.goal_row(gid) is not None  # the chain grew up to that day


def _calendar(page: PlanPage) -> MonthPicker:
    """The calendar on screen, with the keyboard in it."""
    pump(3)
    pop = page.popover()
    assert pop is not None and pop.is_open()
    picker = pop.content()
    assert isinstance(picker, MonthPicker) and picker.grid.hasFocus()
    return picker


def test_move_to_a_date_with_the_keyboard(ctx: AppContext) -> None:
    gid = _add(ctx, "A")
    page = _page(ctx)
    page.go_to(TODAY)
    key(page.chain, Qt.Key.Key_Down)
    assert page.chain.current() == ("goal", gid)
    key(page.chain, Qt.Key.Key_Menu)
    choose("Move to a date…")
    grid = _calendar(page).grid
    QTest.keyClick(grid, Qt.Key.Key_Right)
    QTest.keyClick(grid, Qt.Key.Key_Return)
    pump(3)
    assert _titles(ctx, TOMORROW) == ["A"] and page.popover() is None
    assert page.chain.hasFocus() and page.chain.current() == ("goal", gid)


def test_move_to_a_date_with_the_mouse(ctx: AppContext) -> None:
    gid = _add(ctx, "A")
    page = _page(ctx)
    row = page.goal_row(gid)
    assert row is not None
    QTest.mouseMove(row, row.card_rect().center().toPoint())
    QTest.mouseClick(row, Qt.MouseButton.LeftButton, pos=row.card_rect().center().toPoint())
    assert page.chain.hasFocus() and row.more_button is not None and row.more_button.isVisible()
    QTest.mouseClick(row.more_button, Qt.MouseButton.LeftButton)
    menu = page.last_menu()
    assert menu is not None
    QApplication.sendEvent(row, QEvent(QEvent.Type.Leave))  # the pointer goes down to the menu's entry
    action = next(a for a in menu.actions() if a.text() == "Move to a date…")
    QTest.mouseClick(menu, Qt.MouseButton.LeftButton, pos=menu.actionGeometry(action).center())
    menu_closed(win_of(ctx))
    picker = _calendar(page)
    QTest.mouseClick(picker.grid, Qt.MouseButton.LeftButton, pos=picker.grid.rect_of(TOMORROW).center().toPoint())
    pump(3)
    assert _titles(ctx, TOMORROW) == ["A"]


def test_picking_the_day_it_is_on_changes_nothing(ctx: AppContext) -> None:
    a = _add(ctx, "A")
    _add(ctx, "B")
    page = _page(ctx)
    page.chain.setFocus()
    page.chain.select(("goal", a), keyboard=True)
    key(page.chain, Qt.Key.Key_Menu)
    choose("Move to a date…")
    QTest.keyClick(_calendar(page).grid, Qt.Key.Key_Return)
    pump(3)
    assert _titles(ctx) == ["A", "B"] and page.popover() is None


def test_a_goal_deleted_in_up_next_is_gone_here_too(ctx: AppContext) -> None:
    _add(ctx, "A")
    b = _add(ctx, "B", at="10:10", fear="It breaks")
    _add(ctx, "C")
    win = win_of(ctx)
    page = _page(ctx)
    win.show_page("focus")
    pump(3)
    up = win.pages["focus"].idle_view.up_next  # type: ignore[attr-defined]
    up.list.setFocus()
    up.list.select_id(b)
    before = ctx.repo.get_task(b)
    key(up.list, Qt.Key.Key_Delete)
    win.show_page("plan")
    pump(3)
    assert _shown(page) == _titles(ctx) == ["A", "C"]
    assert ctx.goal_reminders is not None
    ctx.clock.advance(11 * 60)  # type: ignore[attr-defined]
    assert ctx.goal_reminders.check() == [] and ctx.goal_reminders.shown_ids() == []
    _toast_undo(ctx)
    assert _shown(page) == ["A", "B", "C"] and ctx.repo.get_task(b) == before


def test_deleting_the_goal_in_focus_ties_nothing_else_to_it(ctx: AppContext) -> None:
    _add(ctx, "A")
    report = _add(ctx, "Write report")
    page = _page(ctx)
    page.chain.setFocus()
    page.chain.select(("goal", report), keyboard=True)
    key(page.chain, Qt.Key.Key_S)
    win_of(ctx).show_page("plan")
    page.chain.setFocus()
    page.chain.select(("goal", report), keyboard=True)
    key(page.chain, Qt.Key.Key_Delete)
    milk = page.add_goal(TODAY, QuickGoal("Buy milk"))
    assert milk is not None and milk != report
    assert page.goal_row(milk).model.state != "now"  # type: ignore[union-attr]
    advance(ctx, 25 * 60 + 1)
    pump(3)
    sheet = win_of(ctx).sheet_host.current()
    assert sheet is not None and "Buy milk" not in " ".join(w.text() for w in sheet.findChildren(QAbstractButton))
    sheet.close_sheet()
    pump(3)
    assert not any(g.done for g in ctx.repo.tasks_for_date(TODAY))


def test_delete_and_undo_put_it_back_in_place(ctx: AppContext) -> None:
    a, b, c = _add(ctx, "A"), _add(ctx, "B", fear="It breaks", person="Leo"), _add(ctx, "C")
    page = _page(ctx)
    page.chain.setFocus()
    page.chain.select(("goal", b), keyboard=True)
    key(page.chain, Qt.Key.Key_Delete)
    assert _titles(ctx) == ["A", "C"] and page.chain.current() == ("goal", c)
    _toast_undo(ctx)
    assert _titles(ctx) == ["A", "B", "C"] and page.chain.current() == ("goal", b)
    back = ctx.repo.get_task(b)
    assert back is not None and (back.fear, back.person) == ("It breaks", "Leo")
    assert ctx.repo.get_task(a) is not None


# =========================================================================== dragging


def _mouse(widget: Any, kind: QEvent.Type, pos: QPointF, buttons: Qt.MouseButton) -> None:
    button = Qt.MouseButton.NoButton if kind == QEvent.Type.MouseMove else Qt.MouseButton.LeftButton
    event = QMouseEvent(kind, pos, widget.mapToGlobal(pos), button, buttons, Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(widget, event)


def _drag(page: PlanPage, goal_id: int, to_y: float) -> None:
    """Drag a card with the mouse until its title line is at *to_y* of the chain, and drop it."""
    row = page.goal_row(goal_id)
    assert row is not None
    grip = QPointF(row.card_rect().center().x(), row.card_rect().top() + 22)
    target = QPointF(grip.x(), to_y - row.y())
    left = Qt.MouseButton.LeftButton
    _mouse(row, QEvent.Type.MouseButtonPress, grip, left)
    _mouse(row, QEvent.Type.MouseMove, grip + QPointF(0, 12), left)
    assert page.chain.is_dragging()
    _mouse(row, QEvent.Type.MouseMove, target, left)
    _mouse(row, QEvent.Type.MouseButtonRelease, target, Qt.MouseButton.NoButton)
    pump(3)
    assert not page.chain.is_dragging()


def test_drag_within_a_day_and_to_another(ctx: AppContext) -> None:
    a, _b, c = (_add(ctx, t) for t in "ABC")
    page = _page(ctx)
    last = page.goal_row(c)
    assert last is not None
    _drag(page, a, last.y() + last.height() + 2)
    assert _titles(ctx) == ["B", "C", "A"]
    quiet = page.day_row(TODAY + timedelta(days=2))
    assert quiet is not None
    _drag(page, a, quiet.y() + quiet.node_y())
    assert _titles(ctx) == ["B", "C"] and _titles(ctx, TODAY + timedelta(days=2)) == ["A"]
    _toast_undo(ctx)
    assert _titles(ctx) == ["B", "C", "A"]


def test_drag_shows_the_place_a_time_allows(ctx: AppContext) -> None:
    nine = _add(ctx, "Nine", at="09:00")
    ten = _add(ctx, "Ten", at="10:00")
    _add(ctx, "Free")
    page = _page(ctx)
    row = page.goal_row(nine)
    assert row is not None
    page.chain.begin_drag(nine, QPointF(100, 40))
    free = page.chain.rows[-1]
    page.chain.drag_to(QPointF(page.chain.mapToGlobal(QPointF(100, free.y()))))
    target = page.chain.drop_target()
    assert target is not None and (target[0] != TODAY or target[1] == 0)
    row_ten = page.goal_row(ten)
    page.chain.drag_to(QPointF(page.chain.mapToGlobal(QPointF(100, row_ten.y() + row_ten.height() + 10))))  # type: ignore[union-attr]
    assert page.chain.drop_target() == (TODAY, 0)
    key(page.chain, Qt.Key.Key_Escape)
    assert not page.chain.is_dragging() and _titles(ctx) == ["Nine", "Ten", "Free"]


# =========================================================================== loose links


def test_loose_goals_can_be_pulled_into_today(ctx: AppContext) -> None:
    old = [_add(ctx, f"Old {i}", YESTERDAY) for i in range(5)]
    _add(ctx, "New")
    done = _add(ctx, "Was done", YESTERDAY)
    ctx.repo.set_task_done(done, True)
    page = _page(ctx)
    assert [g.id for g in page.loose_goals()] == old
    assert page.goal_row(old[0]) is not None and page.goal_row(old[4]) is None  # three, then "Show all 5"
    page._show_all_loose()  # noqa: SLF001
    assert page.goal_row(old[4]) is not None
    page.goal_row(old[1]).pull_requested.emit(old[1])  # type: ignore[union-attr]
    assert _titles(ctx) == ["New", "Old 1"] and len(page.loose_goals()) == 4
    page.pull_all()
    assert _titles(ctx) == ["New", "Old 1", "Old 0", "Old 2", "Old 3", "Old 4"] and not page.loose_goals()
    _toast_undo(ctx)
    assert _titles(ctx) == ["New", "Old 1"] and [g.title for g in page.loose_goals()] == ["Old 0", "Old 2", "Old 3", "Old 4"]
    # with the earlier days on screen the goals hang in their own day instead
    page.show_earlier()
    assert not page.loose_goals() and "Old 0" in _shown(page, YESTERDAY)


# =========================================================================== people


def test_filter_by_person(ctx: AppContext) -> None:
    _add(ctx, "Old call", YESTERDAY, person="Riya")
    _add(ctx, "Alone")
    _add(ctx, "Slides", TOMORROW, person="Riya", at="10:00")
    _add(ctx, "Far", TODAY + timedelta(days=90), person="riya")
    page = _page(ctx)
    assert page.person_button.isVisible() and page.person_button.text() == "Everyone"
    page.set_person("Riya")
    assert page.days_shown() == [TODAY, TOMORROW, TODAY + timedelta(days=90)]
    assert [g.title for g in page.loose_goals()] == ["Old call"]
    assert page.person_bar.isVisible() and page.person_bar.caption.text() == "2 goals coming up. Next: Tomorrow, Thu 15 Oct at 10:00"
    page.open_line(TODAY)
    page.line.field.line_edit.setText("Lunch 12:30")
    key(page.line.field.line_edit, Qt.Key.Key_Return)
    assert ctx.repo.tasks_for_date(TODAY)[-1].person == "Riya"
    page.close_line()
    page.show_earlier()
    assert page.days_shown()[0] == YESTERDAY
    page.person_bar.clear.click()
    assert page.person() is None and "Alone" in _shown(page)


def test_no_people_no_filter(ctx: AppContext) -> None:
    page = _page(ctx)
    assert not page.person_button.isVisible()
    page.add_goal(TODAY, QuickGoal("Lunch", person="Priya"))
    assert page.person_button.isVisible()


# =========================================================================== focus sessions


def test_start_focus_on_a_goal(ctx: AppContext) -> None:
    a = _add(ctx, "A", minutes=30, project="Home", fear="It rains in")
    b = _add(ctx, "B")
    page = _page(ctx)
    page.chain.setFocus()
    page.chain.select(("goal", a), keyboard=True)
    key(page.chain, Qt.Key.Key_S)
    engine = ctx.engine
    assert (engine.planned_task_id, engine.task, engine.project, engine.fear) == (a, "A", "Home", "It rains in")
    assert win_of(ctx).current_page() == "focus"
    win_of(ctx).show_page("plan")
    assert page.goal_row(a).model.state == "now" and page.goal_row(b).model.state == "next"  # type: ignore[union-attr]
    # a running session is never touched
    sid = engine.session_id
    assert page.start_goal(b) is None and engine.session_id == sid and str(engine.state) == "focus"


# =========================================================================== the form


def _editor(ctx: AppContext) -> GoalEditorSheet:
    pump(3)
    (sheet,) = win_of(ctx).findChildren(GoalEditorSheet)
    return sheet


def test_editor_saves_every_field(ctx: AppContext) -> None:
    _add(ctx, "Older", person="Riya", project="Home")
    gid = _add(ctx, "A")
    page = _page(ctx)
    page.chain.setFocus()
    page.chain.select(("goal", gid), keyboard=True)
    key(page.chain, Qt.Key.Key_Return)
    sheet = _editor(ctx)
    assert sheet.fear_field.text() == "" and "What if I don't?" in sheet.fear_field.line_edit.placeholderText()
    names = sheet.person_field.line_edit.completer().model()
    assert [names.index(i, 0).data() for i in range(names.rowCount())] == ["Riya"]
    sheet.title_field.set_text("Call the bank")
    sheet.set_day(TOMORROW)
    sheet.time_toggle.setChecked(True)
    sheet.time_field.set_time_str("15:30")
    sheet.set_minutes(45)
    sheet.person_field.set_text("Riya")
    sheet.project_field.set_text("Home")
    sheet.fear_field.set_text("They close the account")
    sheet.save()
    pump(4)
    goal = ctx.repo.get_task(gid)
    assert goal is not None
    assert (goal.title, goal.plan_date, goal.at, goal.minutes) == ("Call the bank", TOMORROW, "15:30", 45)
    assert (goal.person, goal.project, goal.fear) == ("Riya", "Home", "They close the account")
    assert page.chain.current() == ("goal", gid)


def _open_form(page: PlanPage, goal_id: int) -> GoalEditorSheet:
    """Open a goal's form with Enter on its card."""
    page.chain.setFocus()
    page.chain.select(("goal", goal_id), keyboard=True)
    key(page.chain, Qt.Key.Key_Return)
    return _editor(page._ctx)  # noqa: SLF001


def _save(ctx: AppContext) -> None:
    """Enter in the name saves the form."""
    key(_editor(ctx).title_field.line_edit, Qt.Key.Key_Return)
    pump(4)
    assert win_of(ctx).sheet_host.current() is None


def test_the_form_keeps_what_was_saved_meanwhile(ctx: AppContext) -> None:
    gid = _add(ctx, "Send teh invoice")
    page, ai = _page(ctx), _ai(ctx)
    sheet = _open_form(page, gid)
    ai("change_goal", id=gid, date="tomorrow", time="15:00", minutes=50, person="Riya", project="Work")
    words = "They'll find another freelancer"
    ai("set_what_if_i_dont", **{"for": "goal", "id": gid, "words": words, "said_by_the_user": True})
    sheet.title_field.set_text("Send the invoice")
    _save(ctx)
    goal = ctx.repo.get_task(gid)
    assert goal is not None
    assert (goal.title, goal.plan_date, goal.at, goal.minutes) == ("Send the invoice", TOMORROW, "15:00", 50)
    assert (goal.person, goal.project, goal.fear) == ("Riya", "Work", words)
    # what is changed in the form counts, and only that
    sheet = _open_form(page, gid)
    ai("change_goal", id=gid, minutes=30, person="Leo")
    sheet.set_day(TODAY)
    sheet.person_field.set_text("")
    sheet.fear_field.set_text("I pay the rent late")
    _save(ctx)
    goal = ctx.repo.get_task(gid)
    assert goal is not None
    assert (goal.plan_date, goal.person, goal.minutes, goal.fear) == (TODAY, None, 30, "I pay the rent late")


def test_a_goal_deleted_while_its_form_is_open_is_not_lost(ctx: AppContext) -> None:
    _add(ctx, "First")
    gid = _add(ctx, "Report", person="Riya", fear="The client leaves")
    page, ai = _page(ctx), _ai(ctx)
    sheet = _open_form(page, gid)
    ai("delete_goal", id=gid)
    ai("add_goals", goals=[{"title": "Something else"}])
    sheet.title_field.set_text("Quarterly report")
    _save(ctx)
    assert sorted(_titles(ctx)) == ["First", "Quarterly report", "Something else"]
    goal = next(g for g in page.goals_of(TODAY) if g.title == "Quarterly report")
    assert (goal.person, goal.fear) == ("Riya", "The client leaves") and page.chain.current() == ("goal", goal.id)


def test_new_words_reach_the_running_session(ctx: AppContext) -> None:
    gid, other = _add(ctx, "Report", fear="Old words"), _add(ctx, "Walk")
    page = _page(ctx)
    ctx.engine.start("Report", 60, planned_task_id=gid)
    view = win_of(ctx).pages["focus"].active_view  # type: ignore[attr-defined]
    for words in ("The client leaves", None):
        win_of(ctx).show_page("plan")
        _open_form(page, gid).fear_field.set_text(words or "")
        _save(ctx)
        assert ctx.repo.get_task(gid).fear == ctx.engine.fear == words  # type: ignore[union-attr]
        win_of(ctx).show_page("focus")
        pump(3)
        assert (words or "") in view.fear_label.text() and view.fear_label.isVisible() is bool(words)
    win_of(ctx).show_page("plan")
    _open_form(page, other).fear_field.set_text("My back hurts")
    _save(ctx)
    assert ctx.engine.fear is None and ctx.repo.get_session(ctx.engine.session_id).fear is None  # type: ignore[union-attr, arg-type]


@pytest.mark.parametrize("minutes", [1, 2, 12, 23, 25, 33, 238, 240, 480])
def test_the_form_keeps_an_odd_length(ctx: AppContext, minutes: int) -> None:
    gid = _add(ctx, "Call Sam", minutes=minutes)
    page = _page(ctx)
    sheet = _open_form(page, gid)
    assert sheet.minutes.text() == f"{minutes} min"
    _save(ctx)
    assert ctx.repo.get_task(gid).minutes == minutes  # type: ignore[union-attr]


def test_details_keep_an_odd_length(ctx: AppContext) -> None:
    page = _page(ctx)
    page.open_line(TODAY)
    QTest.keyClicks(page.line.field.line_edit, "Call Sam 15:00 12m")
    page.line.details_button.click()
    sheet = _editor(ctx)
    assert sheet.minutes.int_value() == 12
    _save(ctx)
    assert [(g.title, g.minutes) for g in ctx.repo.tasks_for_date(TODAY)] == [("Call Sam", 12)]


@pytest.mark.parametrize(
    ("minutes", "steps", "expected"),
    [(12, "+", 15), (12, "-", 10), (12, "+-", 10), (23, "++", 30), (2, "-", 2), (2, "+-", 5), (238, "+", 240), (482, "-", 480), (25, "+", 30)],
)
def test_stepping_from_an_odd_length_gets_to_full_ones(ctx: AppContext, minutes: int, steps: str, expected: int) -> None:
    gid = _add(ctx, "Call Sam", minutes=minutes)
    sheet = _open_form(_page(ctx), gid)
    for step in steps:
        key(sheet.minutes, Qt.Key.Key_Up if step == "+" else Qt.Key.Key_Down)
    _save(ctx)
    assert ctx.repo.get_task(gid).minutes == expected  # type: ignore[union-attr]


def test_a_new_time_moves_only_that_goal(ctx: AppContext) -> None:
    _add(ctx, "U1")
    ten = _add(ctx, "T10", at="10:00")
    _add(ctx, "U2")
    _add(ctx, "T12", at="12:00")
    page = _page(ctx)
    _open_form(page, ten).time_field.set_time_str("13:00")
    _save(ctx)
    assert _titles(ctx) == ["U1", "U2", "T12", "T10"]
    sheet = _open_form(page, ten)  # nothing moves when the time doesn't ask for it
    sheet.title_field.set_text("T10 again")
    _save(ctx)
    assert _titles(ctx) == ["U1", "U2", "T12", "T10 again"]


def test_the_form_follows_the_day(ctx: AppContext, fake_clock: FakeClock) -> None:
    fake_clock.set(datetime(2026, 10, 15, 3, 55))  # still the 14th
    page = _page(ctx)
    old = _add(ctx, "Old one")
    _add(ctx, "Already there", TOMORROW)
    ctx.events.data_changed.emit("tasks")
    sheet = page.new_goal()
    assert sheet is not None and sheet.day_button.text() == "Today, Wed 14 Oct"
    sheet.title_field.set_text("Pack for the trip")
    fake_clock.set(datetime(2026, 10, 15, 4, 5))
    ctx.day_watcher.check()
    assert sheet.day_button.text() == "Today, Thu 15 Oct"
    _save(ctx)
    assert _titles(ctx, TOMORROW) == ["Already there", "Pack for the trip"]
    # a goal that is there keeps its day: the words on the button change
    fake_clock.set(datetime(2026, 10, 16, 3, 55))
    gid = ctx.repo.tasks_for_date(TOMORROW)[0].id
    sheet = _open_form(page, gid)
    assert sheet.day_button.text() == "Today, Thu 15 Oct"
    fake_clock.set(datetime(2026, 10, 16, 4, 5))
    ctx.day_watcher.check()
    assert sheet.day_button.text() == "Yesterday, Thu 15 Oct"
    _save(ctx)
    assert ctx.repo.get_task(gid).plan_date == TOMORROW and ctx.repo.get_task(old) is not None  # type: ignore[union-attr]


def test_ctrl_n_makes_a_goal_on_the_selected_day(ctx: AppContext) -> None:
    page = _page(ctx)
    page.go_to(TOMORROW)
    sheet = page.new_goal()
    assert sheet is not None and sheet.day() == TOMORROW
    assert sheet.save() is None and sheet.title_field.has_error()  # a goal needs a name
    sheet.title_field.set_text("Pack")
    sheet.save()
    pump(3)
    assert _titles(ctx, TOMORROW) == ["Pack"]


def test_details_take_along_what_was_typed(ctx: AppContext) -> None:
    page = _page(ctx)
    page.open_line(TODAY)
    page.line.field.line_edit.setText("Call Sam 15:00 30m")
    page.line.details_button.click()
    sheet = _editor(ctx)
    assert sheet.title_field.text() == "Call Sam" and sheet.time_field.time_str() == "15:00" and not page.line.isVisible()
    sheet.close_sheet()


# =========================================================================== hard cases


def test_long_titles_stay_inside(ctx: AppContext) -> None:
    long = "Prepare " + "the very long quarterly report " * 6
    gid = _add(ctx, long[:200], person="Maximiliana Konstantinopoulou-Featherstonehaugh", project="An endless project name " * 3, at="23:45", fear="x " * 80)
    _add(ctx, "W" * 200, YESTERDAY, person="Q" * 60)
    page = _page(ctx, 880, 600)
    row = page.goal_row(gid)
    assert row is not None and row.width() <= page.viewport().width()
    assert page.horizontalScrollBar().maximum() == 0
    assert not page.grab().isNull()
    page.set_person("Maximiliana Konstantinopoulou-Featherstonehaugh")
    pump(3)
    assert page.horizontalScrollBar().maximum() == 0 and page.column.width() <= page.viewport().width()


def test_many_goals(ctx: AppContext) -> None:
    with ctx.repo.transaction():
        for i in range(200):
            _add(ctx, f"Goal {i}", TODAY + timedelta(days=i % 5), at=f"{(6 + i % 16):02d}:{(i * 7) % 60:02d}" if i % 3 else None)
    page = _page(ctx)
    rows = {gid: page.goal_row(gid) for gid in (1, 100, 200)}
    assert sum(len(page.goals_of(d)) for d in page.days_shown()) == 200
    page.toggle_done(100)
    assert {gid: page.goal_row(gid) for gid in rows} == rows  # updated in place, not rebuilt
    times = [g.at for g in page.goals_of(TODAY) if g.at]
    assert times == sorted(times)


def test_keyboard_reaches_everything(ctx: AppContext) -> None:
    a = _add(ctx, "A")
    b = _add(ctx, "B", TOMORROW)
    _add(ctx, "Old", YESTERDAY)
    page = _page(ctx)
    page.chain.setFocus()
    seen = [page.chain.current()]
    for _ in range(3):
        key(page.chain, Qt.Key.Key_Down)
        seen.append(page.chain.current())
    assert seen == [("goal", a), ("day", TOMORROW.isoformat()), ("goal", b), ("day", (TODAY + timedelta(days=2)).isoformat())]
    key(page.chain, Qt.Key.Key_PageUp)
    assert page.chain.current() == ("day", TOMORROW.isoformat())
    key(page.chain, Qt.Key.Key_Home)
    assert page.chain.current() == ("day", TODAY.isoformat())
    key(page.chain, Qt.Key.Key_Up)
    assert page.chain.current()[0] == "goal"  # type: ignore[index]  # the loose goal above
    assert "left from" in page.chain.accessibleDescription()
    key(page.chain, Qt.Key.Key_Down, ALT)  # pulls it into today
    assert _titles(ctx) == ["Old", "A"]
    key(page.chain, Qt.Key.Key_End)
    assert page.chain.current() == ("day", page.days_shown()[-1].isoformat())
    # keys the chain doesn't use go on to the window
    event = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Question, Qt.KeyboardModifier.NoModifier, "?")
    event.accept()
    page.chain.keyPressEvent(event)
    assert not event.isAccepted()


def test_the_page_survives_a_closed_repository(ctx: AppContext) -> None:
    page = _page(ctx)
    ctx.repo.close()
    page.refresh()
    page.on_shown()
