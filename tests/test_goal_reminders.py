"""GoalReminderService + GoalReminderPopup: a planned goal's time has come."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

import pytest
from PySide6.QtCore import Qt
from test_o_support import advance, octx, set_attention  # noqa: F401

from madhura.context import AppContext
from madhura.core.clock import FakeClock
from madhura.services.goal_reminders import LATER_KEY, LATER_MINUTES, MAX_LATER, GoalReminderService
from madhura.ui.overlays.goal_reminder_popup import GoalReminderPopup
from madhura.ui.widgets.popup import PopupStack

TODAY = date(2026, 10, 14)  # FakeClock default: Wednesday 10:00
TOMORROW = TODAY + timedelta(days=1)


@pytest.fixture
def svc(octx: AppContext) -> GoalReminderService:  # noqa: F811
    """The service on the fake clock; the tests call ``check()`` themselves."""
    octx.settings.update(checkin_enabled=False, nudge_mode="off")
    service = octx.goal_reminders
    assert isinstance(service, GoalReminderService)
    service._soon.stop()  # noqa: SLF001
    assert service.check() == []  # what is planned from now on is planned while Madhura runs
    return service


def _plan(ctx: AppContext, title: str, at: str | None, d: date = TODAY, *, seen: bool = True, **fields: Any) -> int:
    """Plan a goal; *seen*: Madhura is running and notices at once (``data_changed``)."""
    gid = ctx.repo.add_task(title, fields.pop("minutes", 30), plan_date=d, at=at, **fields)
    if seen:
        ctx.goal_reminders.check()  # type: ignore[union-attr]
    return gid


def _at(ctx: AppContext, hour: int, minute: int = 0, d: date = TODAY) -> list[int]:
    clock = ctx.clock
    assert isinstance(clock, FakeClock) and ctx.goal_reminders is not None
    clock.set(datetime(d.year, d.month, d.day, hour, minute))
    return ctx.goal_reminders.check()


def _open(svc: GoalReminderService) -> GoalReminderPopup:
    popup = svc.popup
    assert isinstance(popup, GoalReminderPopup) and popup.is_open()
    return popup


# =========================================================================== when


def test_reminds_when_the_time_comes(svc: GoalReminderService, octx: AppContext, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    played: list[str] = []
    monkeypatch.setattr(octx.sound, "play", lambda event: played.append(event) or True)
    gid = _plan(octx, "Call about the roof", "15:00", person="Riya", fear="It rains in again", project="Home")
    _plan(octx, "No time", None)
    assert _at(octx, 14, 59) == [] and svc.popup is None
    assert _at(octx, 15) == [gid]
    popup = _open(svc)
    assert PopupStack.instance().contains(popup) and popup.kind == "goal" and popup.caption_text() == "Planned goal"
    assert popup.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
    (row,) = popup.rows()
    assert row.title_label.text() == "Call about the roof"
    assert row.detail_label.text() == "with Riya · 15:00 · 30m · " and row.status_label.text() == "Due now"
    assert row.fear_note.text() == "It rains in again"
    assert [b.text() for b in (row.start_button, row.later_button, row.done_button)] == ["Start", "10 min later", "Done"]
    assert all(b.focusPolicy() == Qt.FocusPolicy.NoFocus for b in (row.start_button, row.later_button, row.done_button))
    assert _at(octx, 15, 20) == [] and played == ["habit"]
    assert popup.rows()[0].status_label.text() == "20 min late"


@pytest.mark.parametrize("lead", [5, 10, 15])
def test_reminds_early_when_asked(svc: GoalReminderService, octx: AppContext, lead: int) -> None:  # noqa: F811
    octx.settings.update(goal_reminder_lead=lead)
    gid = _plan(octx, "Call", "15:00")
    before = datetime(2026, 10, 14, 15) - timedelta(minutes=lead)
    assert _at(octx, before.hour, before.minute - 1) == []
    assert _at(octx, before.hour, before.minute) == [gid]
    assert _open(svc).rows()[0].status_label.text() == f"In {lead} min"
    _at(octx, 15)
    assert _open(svc).rows()[0].status_label.text() == "Due now"


def test_the_setting_turns_it_off(svc: GoalReminderService, octx: AppContext) -> None:  # noqa: F811
    gid = _plan(octx, "Call", "10:05")
    assert _at(octx, 10, 5) == [gid]
    popup = _open(svc)
    octx.settings.update(goal_reminders=False)
    svc.check()
    assert not popup.is_open() or popup.is_closing()
    assert svc.shown_ids() == [] and svc.later_count(gid) == 0
    octx.settings.update(goal_reminders=True)
    assert svc.check() == [gid]


def test_planned_or_changed_after_its_time_is_not_reminded(svc: GoalReminderService, octx: AppContext) -> None:  # noqa: F811
    _plan(octx, "Already over", "09:30")
    assert svc.shown_ids() == svc.held_ids() == []
    gid = _plan(octx, "Later", "18:00")
    octx.repo.update_task(gid, at="09:45")
    assert svc.check() == []
    octx.repo.update_task(gid, at="10:30")
    assert svc.check() == [] and _at(octx, 10, 30) == [gid]


def test_planned_inside_the_lead_time_waits_for_the_time_itself(svc: GoalReminderService, octx: AppContext) -> None:  # noqa: F811
    octx.settings.update(goal_reminder_lead=15)
    gid = _plan(octx, "Soon", "10:10")
    assert svc.check() == [] and _at(octx, 10, 9) == [] and _at(octx, 10, 10) == [gid]


def test_started_late_the_lateness_cap_applies(octx: AppContext) -> None:  # noqa: F811
    svc = octx.goal_reminders
    assert svc is not None
    svc._soon.stop()  # noqa: SLF001
    _plan(octx, "This morning", "07:30", seen=False)
    recent = _plan(octx, "Just now", "09:15", seen=False)
    assert svc.check() == [recent]  # the first look since Madhura started
    assert _open(svc).rows()[0].status_label.text() == "45 min late"


def test_the_night_belongs_to_the_day_before(svc: GoalReminderService, octx: AppContext) -> None:  # noqa: F811
    octx.settings.update(day_start_hour=4, goal_reminder_lead=10)
    late = _plan(octx, "After midnight", "01:00")
    early = _plan(octx, "First thing", "04:05", TOMORROW)
    assert _at(octx, 23, 30) == []
    assert _at(octx, 0, 50, TOMORROW) == [late]
    svc.finish(late)
    assert _at(octx, 3, 55, TOMORROW) == [early]  # ten minutes early, still "yesterday"
    octx.day_watcher.check()  # type: ignore[union-attr]
    assert _at(octx, 4, 6, TOMORROW) == [] and svc.shown_ids() == [early]


def test_after_a_night_asleep_todays_goals_still_remind(svc: GoalReminderService, octx: AppContext) -> None:  # noqa: F811
    gid = _plan(octx, "Standup", "09:50", TODAY + timedelta(days=2))
    assert _at(octx, 10, 0, TODAY + timedelta(days=2)) == [gid]


# =========================================================================== quiet, away, focus


def test_quiet_mode_holds_and_delivers(svc: GoalReminderService, octx: AppContext, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    gid = _plan(octx, "Call", "10:05", person="Riya")
    set_attention(monkeypatch, octx, "quiet")
    _at(octx, 10, 5)
    assert svc.held_ids() == [gid] and svc.popup is None
    set_attention(monkeypatch, octx, "available")
    assert svc.shown_ids() == [gid]
    popup = _open(svc)
    set_attention(monkeypatch, octx, "quiet")  # taken down again, without putting it off
    assert svc.held_ids() == [gid] and svc.later_count(gid) == 0 and (popup.is_closing() or not popup.is_open())


def test_away_follows_the_setting(svc: GoalReminderService, octx: AppContext, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    gid = _plan(octx, "Call", "10:05")
    octx.settings.update(nudge_when_away=False)
    set_attention(monkeypatch, octx, "away")
    _at(octx, 10, 5)
    assert svc.held_ids() == [gid]
    octx.settings.update(nudge_when_away=True)
    svc.check()
    assert svc.shown_ids() == [gid]


def test_a_session_holds_reminders_but_not_when_someone_waits(svc: GoalReminderService, octx: AppContext) -> None:  # noqa: F811
    own = _plan(octx, "Water the plants", "10:10")
    call = _plan(octx, "Call", "10:15", person="Riya")
    sid = octx.engine.start("Write", 60)
    advance(octx, 11 * 60)
    svc.check()
    assert svc.held_ids() == [own] and svc.popup is None
    advance(octx, 5 * 60)
    svc.check()
    assert svc.shown_ids() == [call] and svc.held_ids() == [own]
    (row,) = _open(svc).rows()
    assert row.start_button.isHidden() and not row.done_button.isHidden() and not row.later_button.isHidden()
    # nothing about the running session has changed, and Start can't change it either
    engine = octx.engine
    assert svc.start(call) is None
    assert (engine.session_id, str(engine.state), engine.task) == (sid, "focus", "Write")
    assert engine.focused_seconds == pytest.approx(16 * 60, abs=2)
    engine.finish()
    assert svc.shown_ids() == [call, own] and svc.held_ids() == []
    assert not any(r.start_button.isHidden() for r in _open(svc).rows())
    assert _open(svc).caption_text() == "2 goals due"


def test_a_block_takes_the_panel_down_until_it_ends(svc: GoalReminderService, octx: AppContext) -> None:  # noqa: F811
    """Three goals are due and the user starts one: the others wait, unless somebody waits for them."""
    first, plants, call = _plan(octx, "Write", "10:10"), _plan(octx, "Water the plants", "10:10"), _plan(octx, "Call", "10:10", person="Riya")
    _at(octx, 10, 10)
    popup = _open(svc)
    assert svc.shown_ids() == [first, plants, call]
    popup.rows()[0].start_button.click()
    assert octx.engine.planned_task_id == first
    assert svc.shown_ids() == [call] and svc.held_ids() == [plants]
    popup.rows()[0].done_button.click()
    svc.check()
    assert svc.shown_ids() == [] and svc.held_ids() == [plants]
    octx.engine.pause()  # a pause is a moment to look at them
    assert svc.shown_ids() == [plants] and _open(svc).total() == 1
    octx.engine.resume()
    assert svc.shown_ids() == [] and svc.held_ids() == [plants]
    assert not popup.is_open() or popup.is_closing()
    assert svc.later_count(plants) == 0  # it waits: nothing was put off
    advance(octx, 5 * 60)
    octx.engine.finish()
    assert svc.shown_ids() == [plants] and str(octx.engine.state) == "idle"


def test_a_goal_chimes_once_however_often_the_block_is_paused(
    svc: GoalReminderService, octx: AppContext, monkeypatch: pytest.MonkeyPatch  # noqa: F811
) -> None:
    played: list[str] = []
    monkeypatch.setattr(octx.sound, "play", lambda event: played.append(event) or True)
    chimes = lambda: played.count("habit")  # noqa: E731
    _write, plants = _plan(octx, "Write", "10:10"), _plan(octx, "Water the plants", "10:10")
    _at(octx, 10, 10)
    _open(svc).rows()[0].start_button.click()
    for _ in range(3):
        octx.engine.pause()
        assert svc.shown_ids() == [plants] and _open(svc).total() == 1 and chimes() == 1
        octx.engine.resume()
        assert svc.shown_ids() == []
    late = _plan(octx, "Lunch", "10:12")
    _at(octx, 10, 12)
    assert svc.held_ids() == [plants, late] and chimes() == 1
    octx.engine.pause()
    assert svc.shown_ids() == [plants, late] and chimes() == 2  # Lunch is new
    octx.engine.resume()
    octx.repo.update_task(plants, at="10:14")  # planned anew: that is another reminder
    svc.check()
    _at(octx, 10, 14)
    octx.engine.pause()
    assert svc.shown_ids() == [late, plants] and chimes() == 3


def test_working_on_the_goal_is_the_answer(svc: GoalReminderService, octx: AppContext) -> None:  # noqa: F811
    gid = _plan(octx, "Write", "10:10", person="Riya")
    octx.engine.start("Write", 25, planned_task_id=gid)
    advance(octx, 15 * 60)
    assert svc.check() == [] and svc.popup is None
    octx.engine.finish()
    assert svc.check() == []  # it ran at its time: nothing to remind about


# =========================================================================== actions


def test_start_done_and_later(svc: GoalReminderService, octx: AppContext) -> None:  # noqa: F811
    a, b, c = (_plan(octx, t, "10:05", fear="Oh no" if t == "A" else None) for t in "ABC")
    d = _plan(octx, "D", "10:05")
    _at(octx, 10, 5)
    popup = _open(svc)
    assert popup.total() == 4 and len(popup.rows()) == 3 and popup.more_label.text() == "+1 more ·"
    popup.rows()[1].later_button.click()
    assert svc.shown_ids() == [a, c, d] and svc.later_count(b) == 1
    popup.rows()[1].done_button.click()
    assert octx.repo.get_task(c).done and svc.shown_ids() == [a, d]  # type: ignore[union-attr]
    popup.rows()[0].start_button.click()
    engine = octx.engine
    assert (engine.planned_task_id, engine.fear, str(engine.state)) == (a, "Oh no", "focus")
    assert svc.shown_ids() == [] and svc.held_ids() == [d]
    advance(octx, LATER_MINUTES * 60)
    engine.finish()
    svc.check()
    assert svc.shown_ids() == [d, b]


def test_done_alone_says_so(svc: GoalReminderService, octx: AppContext) -> None:  # noqa: F811
    gid = _plan(octx, "Fix <br> and <b> in the header", "10:05")
    _at(octx, 10, 5)
    popup = _open(svc)
    popup.rows()[0].done_button.click()
    assert octx.repo.get_task(gid).done and popup.is_confirming()  # type: ignore[union-attr]
    label = popup.confirm_box.text
    assert label.text() == "Fix <br> and <b> in the header: done" and label.textFormat() == Qt.TextFormat.PlainText


def test_closing_puts_it_off_and_that_ends(svc: GoalReminderService, octx: AppContext) -> None:  # noqa: F811
    gid = _plan(octx, "Call", "10:00")
    octx.repo.update_task(gid, at="10:05")
    svc.check()
    now = datetime(2026, 10, 14, 10, 5)
    for n in range(1, MAX_LATER + 1):
        _at(octx, now.hour, now.minute)
        popup = _open(svc)
        assert not popup.rows()[0].later_button.isHidden()
        popup.dismiss(animate=False)
        assert svc.later_count(gid) == n and svc.shown_ids() == []
        early = now + timedelta(minutes=LATER_MINUTES - 1)
        assert _at(octx, early.hour, early.minute) == []
        now += timedelta(minutes=LATER_MINUTES)
    assert _at(octx, now.hour, now.minute) == [gid]
    popup = _open(svc)
    assert popup.rows()[0].later_button.isHidden() and popup.close_button.toolTip() == "Close"  # no more promises
    popup.dismiss(animate=False)
    assert _at(octx, now.hour + 1) == []
    octx.repo.update_task(gid, at="14:00")  # a new time is a new plan
    svc.check()
    assert _at(octx, 14) == [gid] and svc.later_count(gid) == 0


def test_putting_off_survives_a_restart(svc: GoalReminderService, octx: AppContext) -> None:  # noqa: F811
    gid = _plan(octx, "Call", "10:05")
    _at(octx, 10, 5)
    assert svc.later(gid)
    assert set(octx.repo.kv_get(LATER_KEY)) == {str(gid)}
    svc.stop()
    again = GoalReminderService(octx)
    again.stop()
    try:
        assert again.later_count(gid) == 1 and again.check() == []
        octx.clock.advance(LATER_MINUTES * 60)  # type: ignore[attr-defined]
        assert again.check() == [gid]
        again.reset()
        assert octx.repo.kv_get(LATER_KEY) is None and again.shown_ids() == []
    finally:
        if again.popup is not None:
            again.popup.dismiss(animate=False)
        again.deleteLater()


def test_ticked_deleted_or_moved_goals_leave_the_panel(svc: GoalReminderService, octx: AppContext) -> None:  # noqa: F811
    a, b, c, d = (_plan(octx, t, "10:05") for t in "ABCD")
    _at(octx, 10, 5)
    octx.repo.set_task_done(a, True)
    octx.repo.delete_task(b)
    octx.repo.place_task(c, TOMORROW)
    svc.check()
    assert svc.shown_ids() == [d]


def test_open_plan(svc: GoalReminderService, octx: AppContext) -> None:  # noqa: F811
    for i in range(5):
        _plan(octx, f"G{i}", "10:05")
    _at(octx, 10, 5)
    popup = _open(svc)
    assert popup.open_link.text() == "Open plan"
    popup.open_link.click()
    assert octx.window.current_page() == "plan"  # type: ignore[union-attr]


# =========================================================================== strict mode


def test_strict_mode_sticks_but_tomorrow_is_possible(svc: GoalReminderService, octx: AppContext, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    octx.settings.update(nudge_mode="strict")
    monkeypatch.setattr(type(octx.nudges), "check", lambda *_a, **_k: None)
    played: list[str] = []
    monkeypatch.setattr(octx.sound, "play", lambda event: played.append(event) or True)
    gid = _plan(octx, "Call", "10:05")
    _at(octx, 10, 5)
    popup = _open(svc)
    row = popup.rows()[0]
    assert row.later_button.text() == "Tomorrow" and popup.close_button.isHidden()
    assert not svc.later(gid) and svc.shown_ids() == [gid]
    popup.dismiss(animate=False)
    svc.check()
    assert svc.shown_ids() == [gid]  # closing is not an answer
    _at(octx, 10, 11)
    assert played.count("habit") >= 2
    _open(svc).rows()[0].later_button.click()
    assert octx.repo.get_task(gid).plan_date == TOMORROW and svc.shown_ids() == []  # type: ignore[union-attr]


def test_strict_tomorrow_works_for_a_goal_of_tomorrow(svc: GoalReminderService, octx: AppContext, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """00:05 with a day that starts at midnight is reminded on the evening before."""
    octx.settings.update(nudge_mode="strict", day_start_hour=0, goal_reminder_lead=15)
    monkeypatch.setattr(type(octx.nudges), "check", lambda *_a, **_k: None)
    gid = _plan(octx, "Night", "00:05", TOMORROW)
    assert _at(octx, 23, 51) == [gid]
    popup = _open(svc)
    popup.rows()[0].later_button.click()
    assert octx.repo.get_task(gid).plan_date == TOMORROW + timedelta(days=1)  # type: ignore[union-attr]
    svc.check()
    assert svc.shown_ids() == [] and (not popup.is_open() or popup.is_closing())
    octx.repo.delete_task(gid)
    svc.to_tomorrow(gid)  # gone meanwhile: nothing to move
    assert octx.repo.get_task(gid) is None


def test_long_names_fit_the_panel(svc: GoalReminderService, octx: AppContext) -> None:  # noqa: F811
    _plan(octx, "Prepare the very long quarterly report " * 4, "10:05", person="Maximiliana Konstantinopoulou-Featherstonehaugh", fear="word " * 30)
    _plan(octx, "W" * 200, "10:05", person="Q" * 80)
    _at(octx, 10, 5)
    popup = _open(svc)
    assert popup.card_size().width() == popup.card_width()
