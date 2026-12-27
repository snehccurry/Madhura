"""[O] Check-ins every 30 s, and nudging that never stops while you're away (issue #3)."""

from __future__ import annotations

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from test_o_support import (  # noqa: F401
    advance,
    dispose_octx,
    make_octx,
    octx,
    records,
    set_attention,
    set_idle,
)

from madhura.context import AppContext
from madhura.core.checkins import CheckInPlanner
from madhura.data.settings import Settings, checkin_interval_seconds, interval_label
from madhura.services.attention import holds_nudges
from madhura.ui.overlays.checkin_popup import confirmation_text
from madhura.ui.pages.focus.active_view import checkin_status_text
from madhura.ui.widgets.popup import PopupStack

BASE = 7 * 60


def start(ctx: AppContext, minutes: int = 60, task: str = "Write the report") -> int:
    sid = ctx.engine.start(task, minutes)
    assert sid is not None
    return sid


def run_to_prompt(ctx: AppContext, limit: float = 3600, step: float = 1.0) -> float:
    ck = ctx.checkins
    elapsed = 0.0
    while ck.prompt_mode is None:
        advance(ctx, step, step)
        elapsed += step
        assert elapsed <= limit, "no check-in fired"
    return ctx.engine.focused_seconds


def wait_paused(ctx: AppContext, seconds: float, step: float = 1.0) -> None:
    """Clock time passes while the session is paused (the 1 s paused poll, driven by hand)."""
    remaining = float(seconds)
    while remaining > 1e-9:
        d = min(step, remaining)
        ctx.clock.advance(d)  # type: ignore[attr-defined]
        ctx.engine.poll()
        ctx.checkins.evaluate_paused()
        remaining -= d


def miss_until_paused(ctx: AppContext) -> None:
    """Let check-ins time out until missed ones pause the session."""
    for _ in range(10):
        if str(ctx.engine.state) == "paused":
            return
        run_to_prompt(ctx)
        advance(ctx, ctx.checkins.seconds_left() + 1, 1)
    assert str(ctx.engine.state) == "paused"


# --------------------------------------------------------------------------- after a night


def test_the_answer_the_next_morning_is_recorded(octx: AppContext) -> None:  # noqa: F811
    ck, engine = octx.checkins, octx.engine
    octx.settings.update(auto_pause=True)
    evening = start(octx)
    miss_until_paused(octx)
    before = engine.focused_seconds
    octx.clock.advance(20 * 3600)  # type: ignore[attr-defined]
    engine.poll()
    wait_paused(octx, 2)
    answered: list[str] = []
    ck.answered.connect(answered.append)
    ck.popup.back_button.click()
    reasons = ck.popup.reasons
    QTest.mouseClick(reasons, Qt.MouseButton.LeftButton, pos=reasons.chip_rect("Phone").center())
    assert answered == ["drifted"] and str(engine.state) == "focus"
    assert engine.session_id != evening and engine.focused_seconds == pytest.approx(before)
    assert records(octx) == [("drifted", "Phone")] and records(octx, evening) == [("missed", None)] * 2
    assert ck.counts() == {"focused": 0, "drifted": 1, "missed": 2}  # one session: both days


# --------------------------------------------------------------------------- pure helpers


def test_defaults_keep_nudging_and_use_minutes() -> None:
    s = Settings()
    assert s.nudge_when_away is True
    assert s.checkin_interval_seconds == 0


def test_interval_seconds_and_labels() -> None:
    assert checkin_interval_seconds({"checkin_interval_seconds": 0, "checkin_interval_minutes": 7}) == 420
    assert checkin_interval_seconds({"checkin_interval_seconds": 30, "checkin_interval_minutes": 7}) == 30
    assert interval_label(30) == "30 sec"
    assert interval_label(60) == "1 min"
    assert interval_label(420) == "7 min"


def test_planner_goes_down_to_thirty_seconds() -> None:
    assert CheckInPlanner(0.5).base_interval == 30
    assert CheckInPlanner(0.1).base_interval == 30  # never shorter than 30 s


def test_holds_nudges() -> None:
    assert holds_nudges("quiet", True) and holds_nudges("quiet", False)
    for state in ("busy", "away"):
        assert not holds_nudges(state, True)
        assert holds_nudges(state, False)
    assert not holds_nudges("available", False)


def test_sub_minute_copy() -> None:
    assert confirmation_text("focused", "Write", 30, 1800) == "Nice — next check-in in ~30 sec"
    text = checkin_status_text(enabled=True, paused=False, counts={"focused": 2}, next_in=25, remaining=1800)
    assert text == "Check-ins: 2 focused · next in ~25 sec"


# --------------------------------------------------------------------------- every 30 seconds


def test_thirty_second_interval_asks_every_thirty_seconds(octx: AppContext) -> None:  # noqa: F811
    ck = octx.checkins
    octx.settings.update(checkin_interval_seconds=30, checkin_timeout_seconds=60)
    start(octx)
    assert ck.seconds_until_next() == pytest.approx(30)
    assert run_to_prompt(octx) == pytest.approx(30, abs=1)
    # the prompt never stays up longer than the interval, so it really is every 30 s
    assert ck.seconds_left() == pytest.approx(30, abs=0.01)
    ck.answer("focused")
    assert ck.seconds_until_next() == pytest.approx(30, abs=1)
    assert run_to_prompt(octx) == pytest.approx(60, abs=1)
    assert records(octx) == [("focused", None)]


def test_back_to_minutes_clears_the_seconds(octx: AppContext, qtbot) -> None:  # noqa: F811, ANN001
    from madhura.ui.pages.settings_page import SettingsPage

    page = SettingsPage(octx)
    qtbot.addWidget(page)
    page.set_checkin_interval(30)
    assert checkin_interval_seconds(octx.settings) == 30
    assert octx.checkins.planner.base_interval == 30
    page.set_checkin_interval(15 * 60)
    assert octx.settings.get("checkin_interval_seconds") == 0
    assert octx.settings.get("checkin_interval_minutes") == 15
    assert octx.checkins.planner.base_interval == 15 * 60
    assert page.controls["checkin_interval_minutes"].value() == 15 * 60


# --------------------------------------------------------------------------- away, idle, full screen


@pytest.mark.parametrize("state", ["away", "busy"])
def test_asks_even_when_away_idle_or_full_screen(octx: AppContext, monkeypatch: pytest.MonkeyPatch, state: str) -> None:  # noqa: F811
    ck = octx.checkins
    start(octx)
    set_idle(monkeypatch, octx, 10_000.0)
    set_attention(monkeypatch, octx, state)
    advance(octx, BASE)
    assert ck.prompt_mode == "popup" and not ck.is_deferred
    assert PopupStack.instance().is_visible_panel(ck.popup)
    advance(octx, 61, 1)
    assert records(octx) == [("missed", None)]  # nobody answered: missed, never focused


def test_quiet_mode_still_holds_check_ins(octx: AppContext, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    ck = octx.checkins
    start(octx)
    set_attention(monkeypatch, octx, "quiet")
    advance(octx, BASE + 30)
    assert ck.prompt_mode is None and ck.is_deferred


def test_paused_for_misses_keeps_asking_and_an_answer_resumes(octx: AppContext, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    octx.settings.update(auto_pause=True)  # the opt-in: Madhura may pause the session
    ck = octx.checkins
    octx.settings.update(checkin_interval_seconds=30)
    start(octx)
    set_idle(monkeypatch, octx, 10_000.0)
    set_attention(monkeypatch, octx, "away")
    miss_until_paused(octx)
    assert ck.paused_by_misses
    misses = len(records(octx))
    assert ck.prompt_mode is None
    wait_paused(octx, 27)  # (the miss that paused it timed out a second or two ago)
    assert ck.prompt_mode is None
    wait_paused(octx, 3)
    assert ck.prompt_mode == "popup"
    assert ck.popup.title.text().startswith("Back on Write the report")
    assert ck.popup.focused_button.text() == "Back on it"
    # still away: it closes without a record and comes back the next interval — it never stops
    for _ in range(3):
        wait_paused(octx, 31)
        assert ck.prompt_mode == "popup"
    assert len(records(octx)) == misses
    assert str(octx.engine.state) == "paused"
    ck.answer("focused")
    assert str(octx.engine.state) == "focus"
    assert records(octx)[-1] == ("focused", None)
    assert ck.seconds_until_next() == pytest.approx(30, abs=1)


def test_paused_check_in_focusing_back_also_resumes(octx: AppContext, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    octx.settings.update(auto_pause=True)  # the opt-in: Madhura may pause the session
    ck = octx.checkins
    octx.settings.update(checkin_interval_seconds=30)
    start(octx)
    set_idle(monkeypatch, octx, 10_000.0)
    miss_until_paused(octx)
    wait_paused(octx, 30)
    ck.popup.answer_back()
    ck.popup.choose_reason("Phone")
    assert str(octx.engine.state) == "focus"
    assert records(octx)[-1] == ("drifted", "Phone")


def test_a_pause_you_chose_is_left_alone(octx: AppContext) -> None:  # noqa: F811
    ck = octx.checkins
    octx.settings.update(checkin_interval_seconds=30)
    start(octx)
    advance(octx, 10)
    octx.engine.pause()
    wait_paused(octx, 300, 5)
    assert ck.prompt_mode is None


def test_opting_out_stops_the_paused_asking(octx: AppContext, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    octx.settings.update(auto_pause=True)  # the opt-in: Madhura may pause the session
    ck = octx.checkins
    octx.settings.update(checkin_interval_seconds=30)
    start(octx)
    miss_until_paused(octx)
    wait_paused(octx, 30)
    assert ck.prompt_mode == "popup"
    octx.settings.update(nudge_when_away=False)
    wait_paused(octx, 1)
    assert ck.prompt_mode is None
    wait_paused(octx, 120, 5)
    assert ck.prompt_mode is None


def test_miss_pause_goes_back_to_when_you_went_idle(octx: AppContext, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    octx.settings.update(auto_pause=True)  # the opt-in: Madhura may pause the session
    last_input = octx.clock.time()
    monkeypatch.setattr(octx.attention, "input_idle_seconds", lambda: octx.clock.time() - last_input)
    start(octx)
    advance(octx, 60, 1)
    last_input = octx.clock.time()  # last keystroke one minute in, then gone
    miss_until_paused(octx)
    # none of the idle stretch before the first miss is credited as focus
    assert octx.engine.focused_seconds == pytest.approx(60, abs=2)


# --------------------------------------------------------------------------- nudges


@pytest.mark.parametrize("state", ["away", "busy"])
def test_nudges_come_while_away(octx: AppContext, monkeypatch: pytest.MonkeyPatch, state: str) -> None:  # noqa: F811
    set_attention(monkeypatch, octx, state, emit=False)
    assert octx.nudges.eligible_variant() == "next"
    set_attention(monkeypatch, octx, "quiet", emit=False)
    assert octx.nudges.eligible_variant() is None
