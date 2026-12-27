"""Goals outside the Plan page: time and person in Up next, and the next goal offered by name."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from test_connector import Caller
from test_p1_support import key, page_of, pump, show, win_of
from test_shell_support import advance, shell  # noqa: F401

from madhura.context import AppContext
from madhura.core.goal_text import QuickGoal
from madhura.services.next_goal import SUMMARY_KEY, next_goal
from madhura.ui.overlays import session_complete as sc
from madhura.ui.pages.plan_page import PlanPage
from madhura.ui.widgets.month_picker import MonthPicker

TODAY = date(2026, 10, 14)  # FakeClock default: Wednesday 10:00
ALT = Qt.KeyboardModifier.AltModifier


def _add(ctx: AppContext, title: str, **fields: Any) -> int:
    return ctx.repo.add_task(title, fields.pop("minutes", 25), plan_date=fields.pop("d", TODAY), **fields)


def _finished(ctx: AppContext, task_id: int | None, outcome: str = "completed", start: datetime = datetime(2026, 10, 14, 9)) -> int:
    sid = ctx.repo.create_session("Work", None, task_id, start, 1500)
    ctx.repo.update_session(sid, focused_seconds=1500, outcome=outcome, ended_at=start + timedelta(minutes=25))
    return sid


# =========================================================================== Up next


def test_the_row_under_the_pointer_swaps_time_and_person_for_its_buttons(shell: AppContext) -> None:  # noqa: F811
    """It leaves the pointer on the row: the next test opens its window there (see conftest)."""
    _add(shell, "Plain")
    call = _add(shell, "Call", person="Riya", at="15:00")
    show(shell)
    shell.events.data_changed.emit("tasks")
    pump()
    row = page_of(shell).idle_view.up_next.row_for(call)
    assert row is not None and row.plan_label.isVisible() and not row.start_button.isVisible()
    QTest.mouseMove(row, row.rect().center())
    pump()
    assert row.start_button.isVisible() and not row.plan_label.isVisible()


def test_up_next_shows_time_and_person_quietly(shell: AppContext) -> None:  # noqa: F811
    plain = _add(shell, "Plain")
    call = _add(shell, "Call", person="Riya", at="15:00")
    alone = _add(shell, "Walk", at="16:00")
    long = _add(shell, "Long " * 30, person="Maximiliana Konstantinopoulou", at="17:00")
    show(shell)
    shell.events.data_changed.emit("tasks")
    pump()
    card = page_of(shell).idle_view.up_next
    rows = {t: card.row_for(t) for t in (plain, call, alone, long)}
    assert {r.height() for r in rows.values()} == {40}
    assert [rows[t].plan_label.text() for t in (plain, call, alone)] == ["", "15:00 · Riya", "16:00"]
    assert rows[long].plan_label.text().startswith("17:00 · Max") and rows[long].plan_label.text().endswith("…")
    assert rows[call].plan_label.isVisible() and not rows[plain].plan_label.isVisible()
    assert "with Riya" in rows[call].toolTip()
    # ▶ and ⋯ take its place while the row is used
    rows[call].set_selected(True)
    assert not rows[call].plan_label.isVisible() and rows[call].start_button.isVisible()
    rows[call].set_selected(False)
    assert rows[call].plan_label.isVisible()
    assert card.list.selection_summary(1) == "Call, at 15:00, with Riya, 25 min, 2 of 4"
    shell.settings.update(time_format="12h")
    pump()
    assert "3:00" in card.row_for(call).plan_label.text()


def test_up_next_keeps_times_in_order(shell: AppContext) -> None:  # noqa: F811
    nine, ten, free = _add(shell, "Nine", at="09:00"), _add(shell, "Ten", at="10:00"), _add(shell, "Free")
    done = _add(shell, "Done")
    shell.repo.set_task_done(done, True)
    late = _add(shell, "Last")
    show(shell)
    shell.events.data_changed.emit("tasks")
    pump()
    card = page_of(shell).idle_view.up_next
    assert not card.move_task(nine, 1)  # not after ten
    assert card.move_task(free, -1)
    assert [t.id for t in shell.repo.tasks_for_date(TODAY)] == [nine, free, ten, done, late]
    assert card.move_task(nine, 1)
    assert [t.id for t in shell.repo.tasks_for_date(TODAY)] == [free, nine, ten, done, late]
    assert card.move_task(late, -1)  # steps over "Ten", which keeps its place before "Done"
    assert [t.id for t in shell.repo.tasks_for_date(TODAY)] == [free, nine, late, ten, done]
    card.list.setFocus()
    card.list.select_id(free)
    key(card.list, Qt.Key.Key_Down, ALT)
    assert [t.id for t in shell.repo.tasks_for_date(TODAY)][:2] == [nine, free]


# =========================================================================== what is next


def test_next_goal_goes_on_down_the_chain(shell: AppContext) -> None:  # noqa: F811
    a, b, c = (_add(shell, t) for t in "ABC")
    assert next_goal(shell).id == a  # type: ignore[union-attr]
    _finished(shell, b)
    shell.repo.set_task_done(b, True)
    assert next_goal(shell).id == c  # type: ignore[union-attr]  # not back to A
    nudges = shell.nudges
    assert nudges is not None and nudges.first_task().id == c  # type: ignore[union-attr]
    _finished(shell, c, start=datetime(2026, 10, 14, 9, 30))
    shell.repo.set_task_done(c, True)
    assert next_goal(shell).id == a  # type: ignore[union-attr]  # only what was left out is left


def test_a_completed_goal_that_is_not_done_is_next_again(shell: AppContext) -> None:  # noqa: F811
    a, b, c = (_add(shell, t) for t in "ABC")
    sid = _finished(shell, b)
    assert next_goal(shell).id == b  # type: ignore[union-attr]
    assert next_goal(shell, shell.repo.get_session(sid)).id == c  # type: ignore[union-attr]  # never in its summary
    shell.repo.delete_task(c)
    assert next_goal(shell, shell.repo.get_session(sid)).id == a  # type: ignore[union-attr]
    # until the summary is answered it counts as done: "Mark done" is ticked there
    shell.repo.kv_set(SUMMARY_KEY, sid)
    assert SUMMARY_KEY == sc.PENDING_KEY and next_goal(shell).id == a  # type: ignore[union-attr]
    shell.repo.kv_set(SUMMARY_KEY, None)
    # taking up a skipped goal again makes it an ordinary one, also when that block isn't enough either
    _finished(shell, a, "ended_early", start=datetime(2026, 10, 14, 9, 30))
    assert next_goal(shell).id == a  # type: ignore[union-attr]


def test_after_ending_early_the_goal_itself_is_still_next(shell: AppContext) -> None:  # noqa: F811
    a, _b = _add(shell, "A"), _add(shell, "B")
    _finished(shell, a, "ended_early")
    assert next_goal(shell).id == a  # type: ignore[union-attr]


def test_yesterdays_session_says_nothing_about_today(shell: AppContext) -> None:  # noqa: F811
    a, b = _add(shell, "A"), _add(shell, "B")
    _finished(shell, a, start=datetime(2026, 10, 13, 9))
    assert next_goal(shell).id == a and b  # type: ignore[union-attr]


@pytest.fixture
def active(shell: AppContext, monkeypatch: pytest.MonkeyPatch) -> AppContext:  # noqa: F811
    """The main window shown and active: a finished session opens the sheet."""
    show(shell)
    monkeypatch.setattr(shell.window, "is_main_active", lambda: True)
    return shell


def _offered(ctx: AppContext) -> str:
    """The goal that the plan card, Plan and the nudges offer: the same one everywhere."""
    pump()
    plan = win_of(ctx).pages["plan"]
    assert isinstance(plan, PlanPage) and ctx.nudges is not None
    plan.on_shown()
    states = {g.title: plan.goal_row(g.id).model.state for g in plan.goals_of(TODAY)}  # type: ignore[union-attr]
    marked = [title for title, state in states.items() if state == "next"]
    goal, card = ctx.nudges.first_task(), page_of(ctx).idle_view.plan_card
    title = goal.title if goal is not None else ""
    assert card.task_field.text() == title and marked == ([title] if title else [])
    assert card.planned_task_id() == (goal.id if goal is not None else None)
    assert plan.start_stop() == (("goal", goal.id) if goal is not None else ("day", TODAY.isoformat()))
    return title


def _work_on(ctx: AppContext, task_id: int) -> sc.SessionCompleteSheet:
    """Start *task_id* in Up next with Enter and let the block run out. Returns its summary."""
    up = page_of(ctx).idle_view.up_next
    up.list.setFocus()
    up.list.select_id(task_id)
    key(up.list, Qt.Key.Key_Return)
    assert ctx.engine.planned_task_id == task_id
    advance(ctx, ctx.engine.planned_seconds + 1)
    pump()
    sheet = ctx.window.sheet_host.current()  # type: ignore[union-attr]
    assert isinstance(sheet, sc.SessionCompleteSheet)
    return sheet


@pytest.fixture
def day(active: AppContext) -> AppContext:
    """The active window with the Plan page made, and no check-ins or nudges in the way."""
    active.settings.update(checkin_enabled=False, nudge_mode="off")
    win_of(active).show_page("plan")
    win_of(active).show_page("focus")
    return active


def _plan(ctx: AppContext, titles: str) -> list[int]:
    ids = [_add(ctx, t) for t in titles.split()]
    ctx.events.data_changed.emit("tasks")
    return ids


@pytest.mark.parametrize("with_break", [False, True])
def test_a_goal_that_needs_a_second_block_is_offered_again(day: AppContext, with_break: bool) -> None:
    (thesis,) = _plan(day, "Thesis")
    sheet = _work_on(day, thesis)
    assert not sheet.next_row.isVisibleTo(sheet)  # not the goal just finished
    sheet.mark_done.click()  # type: ignore[union-attr]
    if with_break:
        sheet.main_button.click()
        pump()
        assert str(day.engine.state) == "break" and page_of(day).active_view.next_field.text() == "Thesis"
        advance(day, 5 * 60 + 1)
    else:
        sheet.done_button.click()
    assert _offered(day) == "Thesis"
    card = page_of(day).idle_view.plan_card
    key(card.task_field.line_edit, Qt.Key.Key_Return)
    assert day.engine.planned_task_id == thesis


def test_a_goal_left_unticked_stays_ahead_of_the_ones_below(day: AppContext) -> None:
    a, _b = _plan(day, "A B")
    sheet = _work_on(day, a)
    assert sheet.next_row.title_label.full_text() == "B"
    sheet.mark_done.click()  # type: ignore[union-attr]
    sheet.done_button.click()
    assert _offered(day) == "A"
    _work_on(day, a).done_button.click()  # this time it is done
    assert _offered(day) == "B"


def test_the_break_follows_the_answer(day: AppContext) -> None:
    """The break starts by itself, before the summary is answered."""
    day.settings.update(auto_start_break=True)
    a, _b = _plan(day, "A B")
    sheet, field = _work_on(day, a), page_of(day).active_view.next_field
    assert str(day.engine.state) == "break" and field.text() == "B"
    sheet.mark_done.click()  # type: ignore[union-attr]
    sheet.done_button.click()
    pump()
    assert field.text() == "A"
    advance(day, 5 * 60 + 1)
    assert _offered(day) == "A"


def test_the_summary_can_close_after_the_break_began(day: AppContext, qtbot: Any) -> None:
    """With motion on the sheet is still fading out when its break starts."""
    a, _b = _plan(day, "A B")
    sheet = _work_on(day, a)
    day.settings.update(reduce_motion=False)
    sheet.mark_done.click()  # type: ignore[union-attr]
    sheet.main_button.click()
    assert str(day.engine.state) == "break"
    qtbot.waitUntil(lambda: page_of(day).active_view.next_field.text() == "A", timeout=3000)


def test_skipped_goals_are_passed_over_everywhere(day: AppContext) -> None:
    a, b, c, d = _plan(day, "A B C D")
    sheet = _work_on(day, b)
    assert sheet.next_row.title_label.full_text() == "C"
    sheet.main_button.click()
    pump()
    assert page_of(day).active_view.next_field.text() == "C"
    advance(day, 5 * 60 + 1)
    assert _offered(day) == "C"
    # what the user puts on top is next, and A stays skipped after it
    up = page_of(day).idle_view.up_next
    up.list.setFocus()
    up.list.select_id(d)
    for order in ([a, d, c], [d, a, c]):
        key(up.list, Qt.Key.Key_Up, ALT)
        assert [g.id for g in up.unfinished()] == order and _offered(day) == "D"
    _work_on(day, d).done_button.click()
    assert _offered(day) == "C"
    _work_on(day, c).done_button.click()
    assert _offered(day) == "A"  # only what was skipped is left


def test_going_back_to_a_skipped_goal_leads_on_to_the_one_below(day: AppContext) -> None:
    write, _invoice = _plan(day, "Write Invoice")
    call, _gym = _add(day, "Call", at="10:10"), _add(day, "Gym", at="18:00")
    day.events.data_changed.emit("tasks")
    assert day.goal_reminders is not None
    day.goal_reminders.start(call)  # "Start" on the reminder
    advance(day, day.engine.planned_seconds + 1)
    pump()
    sheet = day.window.sheet_host.current()  # type: ignore[union-attr]
    assert sheet.next_row.goal.title == "Gym"
    sheet.done_button.click()
    assert _offered(day) == "Gym"
    page_of(day).idle_view.up_next.start_task(write)
    win_of(day).pages["plan"].refresh()  # type: ignore[attr-defined]
    assert day.nudges.first_task().title == "Invoice"  # type: ignore[union-attr]
    advance(day, day.engine.planned_seconds + 1)
    pump()
    sheet = day.window.sheet_host.current()  # type: ignore[union-attr]
    assert sheet.next_row.goal.title == "Invoice"
    sheet.main_button.click()
    pump()
    assert page_of(day).active_view.next_field.text() == "Invoice"
    advance(day, 5 * 60 + 1)
    assert _offered(day) == "Invoice"


def test_after_a_goal_further_down_the_chain_can_be_taken_from_the_top(day: AppContext) -> None:
    a, b, _c, d, _e, _f = _plan(day, "A B C D E F")
    for goal, then in ((d, "E"), (a, "B"), (b, "C")):
        _work_on(day, goal).done_button.click()
        assert _offered(day) == then


def test_a_new_goal_on_top_is_next(day: AppContext) -> None:
    _a, b, _c = _plan(day, "A B C")
    _work_on(day, b).done_button.click()
    plan = win_of(day).pages["plan"]
    plan.add_goal(TODAY, QuickGoal("Urgent"), 0)  # type: ignore[attr-defined]
    assert _offered(day) == "Urgent"
    day.repo.set_task_done(next_goal(day).id, True)  # type: ignore[union-attr]
    day.events.data_changed.emit("tasks")
    assert _offered(day) == "C"


def test_moving_a_skipped_goal_by_hand_makes_it_count_again(day: AppContext) -> None:
    a, b, _c = _plan(day, "A B C")
    _work_on(day, b).done_button.click()
    assert _offered(day) == "C"
    plan, toasts = win_of(day).pages["plan"], win_of(day).toasts
    plan.move_to_next_day(a)  # type: ignore[attr-defined]
    toasts.trigger_action()  # a mistake: everything is as it was
    assert _offered(day) == "C"
    up = page_of(day).idle_view.up_next
    for change in (up.move_to_tomorrow, up.delete_task):
        change(a)
        toasts.trigger_action()
        assert [g.id for g in day.repo.tasks_for_date(TODAY)][0] == a and _offered(day) == "C"
    plan.move_goal(a, 1)  # type: ignore[attr-defined]
    assert _offered(day) == "A"


def test_what_is_put_on_top_during_a_block_is_next(day: AppContext) -> None:
    """Nobody skipped it: it wasn't there when the block began."""
    a, b, c, d = _plan(day, "A B C D")
    plan, up = win_of(day).pages["plan"], page_of(day).idle_view.up_next
    assert isinstance(plan, PlanPage)

    def marked() -> list[str]:
        plan.refresh()
        return [g.title for g in plan.goals_of(TODAY) if plan.goal_row(g.id).model.state == "next"]  # type: ignore[union-attr]

    up.start_task(b)
    assert marked() == ["C"]
    plan.move_goal(d, -3)
    assert [g.id for g in plan.goals_of(TODAY)] == [d, a, b, c] and marked() == ["D"]
    plan.move_to_next_day(a)
    win_of(day).toasts.trigger_action()  # A is still a skipped one
    advance(day, day.engine.planned_seconds + 1)
    pump()
    sheet = day.window.sheet_host.current()  # type: ignore[union-attr]
    assert sheet.next_row.goal.id == d
    sheet.done_button.click()
    assert _offered(day) == "D"
    up.start_task(c)
    plan.add_goal(TODAY, QuickGoal("Urgent"), 0)
    assert marked() == ["Urgent"]
    advance(day, 120)
    day.engine.finish()
    pump()
    day.window.sheet_host.current().done_button.click()  # type: ignore[union-attr]
    assert _offered(day) == "Urgent"


def test_an_ai_app_can_put_a_goal_first(day: AppContext) -> None:
    a, b, c = _plan(day, "A B C")
    _work_on(day, b).done_button.click()
    day.settings.update(connector_enabled=True)
    ai = Caller(day)
    assert _offered(day) == "C"
    ai("order_goals", ids=[a, c])
    assert _offered(day) == "A"


def test_after_an_ai_app_orders_goals_they_follow_from_the_one_that_moved(day: AppContext) -> None:
    a, b, c, d = _plan(day, "A B C D")
    _work_on(day, b).done_button.click()
    assert _offered(day) == "C"
    day.settings.update(connector_enabled=True)
    ai = Caller(day)
    ai("order_goals", ids=[a, b, d, c])
    assert _offered(day) == "D"  # and not A, which stays above them
    ai("order_goals", ids=[c, a, b, d])
    assert _offered(day) == "C"
    _work_on(day, c).done_button.click()
    assert _offered(day) == "A"  # that is the order it was given


@pytest.mark.parametrize("then", ["done", "Start next", "a break"])
def test_a_block_ended_early_with_its_goal_done_goes_on_down_the_chain(day: AppContext, then: str) -> None:
    _a, b, c = _plan(day, "A B C")
    page_of(day).idle_view.up_next.start_task(b)
    plan = win_of(day).pages["plan"]
    assert isinstance(plan, PlanPage)
    plan.refresh()
    assert plan.goal_row(c).model.state == "next"  # type: ignore[union-attr]
    advance(day, 20 * 60)
    day.engine.finish()
    pump()
    sheet = day.window.sheet_host.current()  # type: ignore[union-attr]
    assert isinstance(sheet, sc.SessionCompleteSheet) and sheet.next_row.goal.title == "A"  # type: ignore[union-attr]
    for offered in ("C", "A", "C"):
        sheet.mark_done.click()  # type: ignore[union-attr]
        assert sheet.next_row.title_label.full_text() == offered
    if then == "Start next":
        sheet.next_row.start_button.click()
        assert day.engine.planned_task_id == c
        return
    if then == "a break":
        sheet.main_button.click()
        pump()
        assert page_of(day).active_view.next_field.text() == "C"
        advance(day, 5 * 60 + 1)
    else:
        sheet.done_button.click()
    assert _offered(day) == "C"
    _work_on(day, c).done_button.click()
    assert _offered(day) == "A"  # only what was skipped is left


def test_a_block_ended_early_skips_nothing(day: AppContext) -> None:
    a, b, _c = _plan(day, "A B C")
    page_of(day).idle_view.up_next.start_task(b)
    advance(day, 120)
    day.engine.finish()
    pump()
    sheet = day.window.sheet_host.current()  # type: ignore[union-attr]
    assert sheet.next_row.goal.id == a
    sheet.done_button.click()
    assert _offered(day) == "A"


def test_while_a_block_runs_plan_marks_what_comes_after_it(day: AppContext) -> None:
    _a, b, c = _plan(day, "A B C")
    riya = _add(day, "Riya", person="Riya")
    page_of(day).idle_view.up_next.start_task(b)
    plan = win_of(day).pages["plan"]
    assert isinstance(plan, PlanPage)
    plan.refresh()
    assert plan.goal_row(c).model.state == "next"  # type: ignore[union-attr]
    plan.set_person("Riya")
    assert plan.goal_row(riya).model.state == "next"  # type: ignore[union-attr]


def test_the_sheet_offers_the_next_goal_by_name(active: AppContext) -> None:
    a, b = _add(active, "Write"), _add(active, "Call the bank", at="15:00", person="Riya", minutes=30, fear="They close it")
    sid = _finished(active, a)
    sc.present_session_complete(active, sid, "completed", False)
    sheet = active.window.sheet_host.current()  # type: ignore[union-attr]
    row = sheet.next_row
    assert row.isVisibleTo(sheet) and row.title_label.full_text() == "Call the bank" and row.detail_label.text() == "15:00 · 30m"
    assert sheet.main_button.text() == "Take a 5-min break" and row.start_button.isVisibleTo(sheet)
    row.start_button.click()
    pump()
    engine = active.engine
    assert (engine.planned_task_id, engine.fear, str(engine.state)) == (b, "They close it", "focus")
    assert active.repo.get_task(a).done  # type: ignore[union-attr]  # "Mark done" was ticked


def test_without_breaks_the_main_button_starts_the_next_goal(active: AppContext) -> None:
    active.settings.update(breaks_enabled=False)
    a, b = _add(active, "Write"), _add(active, "Read")
    sid = _finished(active, a)
    sc.present_session_complete(active, sid, "completed", False)
    sheet = active.window.sheet_host.current()  # type: ignore[union-attr]
    assert sheet.main_button.text() == "Start next" and not sheet.next_row.start_button.isVisibleTo(sheet)
    sheet.main_button.click()
    pump()
    assert active.engine.planned_task_id == b


def test_nothing_next_nothing_offered(active: AppContext) -> None:
    a = _add(active, "Only this")
    sc.present_session_complete(active, _finished(active, a), "completed", False)
    sheet = active.window.sheet_host.current()  # type: ignore[union-attr]
    assert not sheet.next_row.isVisibleTo(sheet) and sheet.main_button.text() == "Take a 5-min break"
    sheet.close_sheet()


@pytest.mark.parametrize("breaks", [True, False])
def test_the_panel_offers_it_too(shell: AppContext, monkeypatch: pytest.MonkeyPatch, breaks: bool) -> None:  # noqa: F811
    monkeypatch.setattr(shell.window, "is_main_active", lambda: False)
    shell.settings.update(breaks_enabled=breaks)
    a, b = _add(shell, "Write"), _add(shell, "Read the very long report about everything " * 4)
    sc.present_session_complete(shell, _finished(shell, a), "completed", False)
    panel = sc._PANELS.get(shell)  # noqa: SLF001
    assert panel is not None and panel.next_row.isVisibleTo(panel)
    assert panel.card_size().width() == panel.card_width()
    button = panel.next_row.start_button if breaks else panel.main_button
    assert panel.main_button.text() == ("Take a 5-min break" if breaks else "Start next")
    button.click()
    pump()
    assert shell.engine.planned_task_id == b


def test_the_break_offers_the_next_goal(shell: AppContext) -> None:  # noqa: F811
    shell.settings.update(checkin_enabled=False, nudge_mode="off")
    a, _b = _add(shell, "Write"), _add(shell, "Read")
    show(shell)
    shell.engine.start("Write", 25, planned_task_id=a)
    advance(shell, 25 * 60 + 1)
    shell.engine.start_break(5)
    pump()
    assert page_of(shell).active_view.next_field.text() == "Read"  # though "Write" isn't ticked off yet


# =========================================================================== the calendar


def test_month_picker_with_the_keyboard(qtbot: Any) -> None:
    picker = MonthPicker(TODAY, date(2026, 10, 30), minimum=TODAY, marks=lambda first, last: {TODAY})
    qtbot.addWidget(picker)
    picker.show()
    got: list[date] = []
    picker.picked.connect(got.append)
    grid = picker.grid
    key(grid, Qt.Key.Key_Right)
    key(grid, Qt.Key.Key_Right)
    assert picker.cursor_date() == date(2026, 11, 1) and picker.month() == date(2026, 11, 1)  # turned the page
    key(grid, Qt.Key.Key_PageDown)
    assert picker.cursor_date() == date(2026, 12, 1)
    key(grid, Qt.Key.Key_Home)
    key(grid, Qt.Key.Key_Up)
    key(grid, Qt.Key.Key_Return)
    assert got == [TODAY]  # last week isn't allowed: the cursor stays on the first day that is
    assert set(picker.marked()) == {TODAY}
    assert not picker.grab().isNull()
