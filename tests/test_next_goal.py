"""Goals outside the Plan page: time and person in Up next, and the next goal offered by name."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from test_p1_support import key, page_of, pump, show
from test_shell_support import advance, shell  # noqa: F401

from madhura.context import AppContext
from madhura.services.next_goal import next_goal
from madhura.ui.overlays import session_complete as sc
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


def test_next_goal_follows_the_one_just_completed(shell: AppContext) -> None:  # noqa: F811
    a, b, c = (_add(shell, t) for t in "ABC")
    assert next_goal(shell).id == a  # type: ignore[union-attr]
    _finished(shell, b)
    assert next_goal(shell).id == c  # type: ignore[union-attr]  # on down the chain, not back to A
    nudges = shell.nudges
    assert nudges is not None and nudges.first_task().id == c  # type: ignore[union-attr]
    _finished(shell, c, start=datetime(2026, 10, 14, 9, 30))
    assert next_goal(shell).id == a  # type: ignore[union-attr]  # the end of the chain: what was left out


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
