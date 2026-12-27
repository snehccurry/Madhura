"""[O] Strict mode: the full-screen planning nudge, the rest budget, strict check-ins and strict
habit reminders."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import pytest
from PySide6.QtWidgets import QApplication
from test_o_support import (  # noqa: F401
    advance,
    dispose_octx,
    make_octx,
    octx,
    set_attention,
    set_idle,
)

from madhura.context import AppContext, FakeWindowController
from madhura.core import rest as rcore
from madhura.core.checkins import CheckInPlanner
from madhura.core.models import to_date_str
from madhura.services.nudge_service import DONE_KEY, SNOOZE_KEY, STRICT_GRACE_SECONDS
from madhura.services.rest_service import REST_LOG_KEY
from madhura.ui.overlays.nudge_popup import NudgePopup
from madhura.ui.overlays.strict_nudge import StrictNudgeOverlay, strict_copy


@pytest.fixture
def sctx(octx: AppContext, monkeypatch: pytest.MonkeyPatch) -> AppContext:  # noqa: F811
    """Services in strict mode with the user idle for 30 s (so the overlay may come up)."""
    octx.settings.update(nudge_mode="strict", checkin_enabled=False)
    set_idle(monkeypatch, octx, 30.0)
    return octx


def wait(ctx: AppContext, seconds: float) -> None:
    ctx.clock.advance(seconds)  # type: ignore[attr-defined]
    ctx.engine.poll()
    ctx.nudges.check()


def add_session(ctx: AppContext, minutes: int, ended: datetime) -> int:
    sid = ctx.repo.create_session("Earlier work", None, None, ended - timedelta(minutes=minutes), minutes * 60)
    ctx.repo.update_session(sid, focused_seconds=minutes * 60, outcome="completed", ended_at=ended)
    return sid


def overlay(ctx: AppContext) -> StrictNudgeOverlay:
    o = ctx.nudges.overlay
    assert isinstance(o, StrictNudgeOverlay)
    return o


# --------------------------------------------------------------------------- core


def test_rest_choices_fit_budget_and_max() -> None:
    assert rcore.rest_choices(45 * 60, 15) == [5, 10, 15]
    assert rcore.rest_choices(12 * 60, 15) == [5, 10]
    assert rcore.rest_choices(3 * 60, 15) == [3]
    assert rcore.rest_choices(30, 15) == []
    assert rcore.rest_choices(3600, 30) == [5, 10, 15, 20, 30]


def test_rest_used_seconds_counts_running_entries() -> None:
    entries = [{"planned": 600, "taken": 300}, {"planned": 900, "taken": None}]
    assert rcore.used_seconds(entries) == 300 + 900
    assert rcore.used_seconds(entries, running_elapsed=60) == 360


def test_rest_block_reasons() -> None:
    assert rcore.rest_block_reason(600, 0, 45) is None
    assert "budget" in rcore.rest_block_reason(10, 0, 45)
    assert "twice in a row" in rcore.rest_block_reason(600, 2, 45)
    assert "turned off" in rcore.rest_block_reason(0, 0, 0)


def test_strict_copy() -> None:
    assert strict_copy("next")[0] == "What are you doing next?"
    assert strict_copy("paused", task="Write")[0] == "Still paused on ‘Write’"
    assert strict_copy("morning", task="Outline", hour_dt=datetime(2026, 10, 15, 9, 0))[0].endswith("Outline")


def test_planner_strict_jitter_is_bounded_and_seeded() -> None:
    import random

    planner = CheckInPlanner(5, adaptive=False)
    planner.configure(5, False, jitter=0.4, rng=random.Random(7))
    planner.reset(0.0)
    gaps = []
    last = 0.0
    for _ in range(20):
        due = planner.next_due
        gaps.append(due - last)
        planner.fired(due)
        last = due
    assert all(0.6 * 300 - 1e-6 <= g <= 1.4 * 300 + 1e-6 for g in gaps)
    assert len({round(g) for g in gaps}) > 3  # actually varies


# --------------------------------------------------------------------------- the overlay


def test_strict_overlay_after_short_grace_without_snooze(sctx: AppContext) -> None:
    nudges = sctx.nudges
    assert nudges.strict
    wait(sctx, STRICT_GRACE_SECONDS - 1)
    assert nudges.overlay is None
    wait(sctx, 1)
    o = overlay(sctx)
    assert o.isVisible() and o.variant == "next"
    assert nudges.panel is None  # no gentle panel in strict mode
    assert o.title.text() == "What are you doing next?"
    # Covers the whole screen and has no way out but a choice.
    screen = o.screen()
    assert screen is not None and o.geometry() == screen.geometry()
    o.close()
    QApplication.processEvents()
    assert o.isVisible()
    # Snoozing and "done for today" are refused before the goal.
    assert nudges.snooze(30) is False
    assert sctx.repo.kv_get(SNOOZE_KEY) is None
    assert nudges.done_for_today() is False
    assert sctx.repo.kv_get(DONE_KEY) is None
    assert not o.end_button.isEnabled()
    assert "to go" in o.end_caption.text()


def test_strict_ignores_an_old_snooze(sctx: AppContext) -> None:
    sctx.repo.kv_set(SNOOZE_KEY, "2026-10-14T12:00:00")
    wait(sctx, STRICT_GRACE_SECONDS)
    assert sctx.nudges.overlay is not None


def test_lock_in_from_the_overlay_starts_a_block(sctx: AppContext) -> None:
    wait(sctx, STRICT_GRACE_SECONDS)
    o = overlay(sctx)
    assert not o.lock_in("   ")
    assert o.task_field.has_error()
    assert o.lock_in("Write the report", 25)
    assert str(sctx.engine.state) == "focus"
    assert sctx.engine.task == "Write the report"
    assert sctx.nudges.overlay is None and not o.isVisible()


def test_quick_start_offers_first_up_next_task(sctx: AppContext) -> None:
    sctx.repo.add_task("Outline the talk", 45, plan_date=sctx.today())
    wait(sctx, STRICT_GRACE_SECONDS)
    o = overlay(sctx)
    assert o.quick_button.isVisibleTo(o) and "Outline the talk" in o.quick_button.text()
    o.quick_button.click()
    assert str(sctx.engine.state) == "focus" and sctx.engine.task == "Outline the talk"


def test_log_rest_is_logged_and_budgeted(sctx: AppContext) -> None:
    sctx.settings.update(rest_budget_minutes=20, rest_max_minutes=15)
    wait(sctx, STRICT_GRACE_SECONDS)
    o = overlay(sctx)
    assert [v for v, _ in o.rest_chips.options()] == [5, 10, 15]
    assert "Rest left today: 20m" in o.rest_caption.text()
    assert not o.log_rest(30)  # longer than allowed
    assert o.log_rest(15)
    assert str(sctx.engine.state) == "break" and sctx.engine.break_label == "Rest"
    advance(sctx, 15 * 60, 30)
    assert str(sctx.engine.state) == "idle"
    log = sctx.repo.kv_get(REST_LOG_KEY)
    entry = log[to_date_str(sctx.today())][0]
    assert entry["label"] == "Rest" and entry["planned"] == 900 and entry["taken"] == 900
    # 5 min left: the overlay comes back right away (no long grace) and offers only that.
    wait(sctx, STRICT_GRACE_SECONDS)
    o2 = overlay(sctx)
    assert [v for v, _ in o2.rest_chips.options()] == [5]


def test_rest_twice_in_a_row_needs_a_block_first(sctx: AppContext) -> None:
    rest = sctx.rest
    assert rest.start_rest(5)
    sctx.engine.skip_break()
    assert rest.start_rest(5)
    sctx.engine.skip_break()
    assert rest.rests_in_a_row() == 2
    assert not rest.can_rest() and not rest.start_rest(5)
    wait(sctx, STRICT_GRACE_SECONDS)
    o = overlay(sctx)
    assert not o.rest_button.isEnabled()
    assert "twice in a row" in o.rest_caption.text()
    # Skipping early only uses what was taken.
    assert rest.used_seconds() == 0
    o.lock_in("Do the block", 25)
    assert rest.rests_in_a_row() == 0


def test_rest_limits_only_apply_in_strict(octx: AppContext) -> None:  # noqa: F811
    octx.settings.update(nudge_mode="gentle", rest_budget_minutes=0)
    assert octx.rest.can_rest()
    assert octx.rest.start_rest(10)
    assert octx.rest.entries()[0]["label"] == "Rest"


def test_end_day_unlocks_at_the_goal(sctx: AppContext) -> None:
    add_session(sctx, 120, sctx.clock.now() - timedelta(minutes=1))
    wait(sctx, STRICT_GRACE_SECONDS)
    o = overlay(sctx)
    assert o.end_button.isEnabled()
    assert o.end_day()
    assert sctx.nudges.is_done_for_today
    assert sctx.nudges.overlay is None


def test_meeting_is_logged(sctx: AppContext) -> None:
    wait(sctx, STRICT_GRACE_SECONDS)
    overlay(sctx).meeting_buttons[0].click()
    assert str(sctx.engine.state) == "break" and sctx.engine.break_label == "Meeting"


def test_overlay_waits_while_typing_and_while_working_in_madhura(sctx: AppContext, monkeypatch: pytest.MonkeyPatch) -> None:
    set_idle(monkeypatch, sctx, 0.5)
    wait(sctx, STRICT_GRACE_SECONDS)
    assert sctx.nudges.overlay is None
    sctx.window = FakeWindowController(page="focus", visible=True, active=True)
    set_idle(monkeypatch, sctx, 10.0)
    wait(sctx, 1)
    assert sctx.nudges.overlay is None
    set_idle(monkeypatch, sctx, 61.0)
    wait(sctx, 1)
    assert sctx.nudges.overlay is not None


def test_overlay_goes_away_when_away_and_outside_work_hours(sctx: AppContext, monkeypatch: pytest.MonkeyPatch) -> None:
    sctx.settings.update(nudge_when_away=False)  # the opt-out: busy / away hold it back
    wait(sctx, STRICT_GRACE_SECONDS)
    assert sctx.nudges.overlay is not None
    set_attention(monkeypatch, sctx, "away")
    assert sctx.nudges.overlay is None
    set_attention(monkeypatch, sctx, "available")
    wait(sctx, STRICT_GRACE_SECONDS)
    assert sctx.nudges.overlay is not None
    sctx.clock.set(datetime(2026, 10, 14, 19, 0))  # type: ignore[attr-defined]
    sctx.nudges.check()
    assert sctx.nudges.overlay is None


def test_switching_mode_takes_the_overlay_down(sctx: AppContext) -> None:
    wait(sctx, STRICT_GRACE_SECONDS)
    assert sctx.nudges.overlay is not None
    sctx.settings.update(nudge_mode="gentle")
    assert sctx.nudges.overlay is None


def test_paused_session_gets_a_strict_nudge_after_five_minutes(sctx: AppContext) -> None:
    sctx.engine.start("Write", 60)
    advance(sctx, 60)
    sctx.engine.pause()
    wait(sctx, 4 * 60)
    assert sctx.nudges.overlay is None
    wait(sctx, 60)
    o = overlay(sctx)
    assert o.variant == "paused" and o.resume_button.isVisibleTo(o)
    o.resume_button.click()
    assert str(sctx.engine.state) == "focus"


def test_gentle_mode_unchanged(octx: AppContext) -> None:  # noqa: F811
    wait(octx, 5 * 60)
    assert isinstance(octx.nudges.panel, NudgePopup)
    assert octx.nudges.overlay is None
    assert octx.nudges.snooze(15) is True


# --------------------------------------------------------------------------- strict check-ins


def _focus(ctx: AppContext, minutes: int = 60) -> None:
    ctx.settings.update(checkin_enabled=True, checkin_interval_minutes=15, checkin_timeout_seconds=60)
    ctx.engine.start("Deep work", minutes)


def test_strict_checkins_are_frequent_and_not_adaptive(sctx: AppContext) -> None:
    _focus(sctx)
    planner = sctx.checkins.planner
    assert planner.base_interval == 5 * 60
    assert not planner.adaptive


def test_strict_checkins_one_miss_pauses(sctx: AppContext) -> None:
    sctx.settings.update(auto_pause=True)  # the opt-in: Madhura may pause the session
    _focus(sctx)
    paused: list[bool] = []
    sctx.checkins.auto_paused.connect(lambda: paused.append(True))
    assert sctx.checkins.fire_now()
    advance(sctx, 61, 1)
    assert paused == [True]
    assert str(sctx.engine.state) == "paused"


def test_leaving_strict_restores_checkin_settings(sctx: AppContext) -> None:
    _focus(sctx)
    sctx.settings.update(nudge_mode="gentle")
    assert sctx.checkins.planner.base_interval == 15 * 60
    assert sctx.checkins.planner.adaptive


# --------------------------------------------------------------------------- strict habits


def _habit(ctx: AppContext, name: str = "Stretch", at: str = "10:00") -> int:
    return ctx.repo.add_habit(name, time=at, days=127, reminder=True)


def test_strict_habit_reminder_has_no_snooze_and_cannot_be_closed(sctx: AppContext) -> None:
    hid = _habit(sctx)
    sctx.habit_reminders.check()
    popup = sctx.habit_reminders.popup
    assert popup is not None and popup.is_open()
    row = popup.rows()[0]
    assert not row.snooze_button.isVisibleTo(row)
    assert not popup.close_button.isVisibleTo(popup)
    # A snooze (from anywhere) is refused in strict mode.
    sctx.habit_reminders.snooze(hid)
    assert sctx.habit_reminders.snooze_info(hid) is None
    row.done_button.click()
    assert sctx.repo.habit_logs_for_date(sctx.today())[0].status == "done"


def test_strict_habit_reminder_repeats_its_chime(sctx: AppContext, monkeypatch: pytest.MonkeyPatch) -> None:
    played: list[str] = []
    monkeypatch.setattr(sctx.sound, "play", lambda ev: played.append(ev) or True)
    _habit(sctx)
    sctx.habit_reminders.check()
    assert played.count("habit") == 1
    sctx.clock.advance(5 * 60)  # type: ignore[attr-defined]
    sctx.habit_reminders.check()
    assert played.count("habit") == 2


def test_strict_ignores_the_lateness_cap(sctx: AppContext) -> None:
    now = sctx.clock.now()
    sctx.clock.set(datetime(2026, 10, 14, 6, 0))  # type: ignore[attr-defined]
    _habit(sctx, at="07:00")  # 3 h late at 10:00
    sctx.clock.set(now)  # type: ignore[attr-defined]
    sctx.habit_reminders.check()
    popup = sctx.habit_reminders.popup
    assert popup is not None and popup.is_open()


def test_gentle_habit_reminder_keeps_snooze(octx: AppContext) -> None:  # noqa: F811
    _habit(octx)
    octx.habit_reminders.check()
    row: Any = octx.habit_reminders.popup.rows()[0]
    assert row.snooze_button.isVisibleTo(row)
