"""[O] AwayService + AwayPanel (spec §1.5: idle ≥ 300 s during FOCUS → keep / remove)."""

from __future__ import annotations

import pytest
from PySide6.QtWidgets import QApplication
from test_o_support import advance, octx, set_idle  # noqa: F401

from madhura.context import AppContext
from madhura.ui.overlays.away_panel import AwayPanel, away_label
from madhura.ui.widgets.popup import PopupStack


class Idle:
    """A controllable input-idle clock: idle grows with the FakeClock until touched."""

    def __init__(self, ctx: AppContext) -> None:
        self._ctx = ctx
        self.last_input = ctx.clock.time()
        self.enabled = True

    def touch(self) -> None:
        self.last_input = self._ctx.clock.time()

    def __call__(self) -> float | None:
        if not self.enabled:
            return None
        return self._ctx.clock.time() - self.last_input


@pytest.fixture
def idle(octx: AppContext, monkeypatch: pytest.MonkeyPatch) -> Idle:  # noqa: F811
    fn = Idle(octx)
    monkeypatch.setattr(octx.attention, "input_idle_seconds", fn)
    # These cover the away-time flow on its own; with ``nudge_when_away`` (the default) missed
    # check-ins pause the session while away — see test_o_keep_asking.py.
    octx.settings.update(nudge_when_away=False)
    return fn


def work(ctx: AppContext, idle: Idle, seconds: float, step: float = 10.0) -> None:
    """At the keyboard for *seconds* (input every step)."""
    remaining = float(seconds)
    while remaining > 1e-9:
        d = min(step, remaining)
        idle.touch()
        advance(ctx, d, d)
        remaining -= d
    idle.touch()


def go_away(ctx: AppContext, idle: Idle, seconds: float) -> None:
    """Work for a bit, then leave the keyboard for *seconds* and come back."""
    idle.touch()
    advance(ctx, seconds, 10)
    idle.touch()
    advance(ctx, 1, 1)


def test_away_label() -> None:
    assert away_label(14 * 60 + 30) == "14 min"
    assert away_label(10) == "1 min"
    assert away_label(72 * 60) == "1h 12m"


def test_short_idle_is_ignored(octx: AppContext, idle: Idle) -> None:  # noqa: F811
    octx.engine.start("Write", 60)
    go_away(octx, idle, 290)
    assert octx.away.panel is None


def test_return_after_away_offers_removal(octx: AppContext, idle: Idle) -> None:  # noqa: F811
    returned: list[int] = []
    octx.away.away_returned.connect(returned.append)
    octx.engine.start("Write", 60)
    advance(octx, 120)
    go_away(octx, idle, 14 * 60)
    panel = octx.away.panel
    assert isinstance(panel, AwayPanel)
    assert PopupStack.instance().is_visible_panel(panel)
    assert returned and returned[0] == pytest.approx(14 * 60, abs=2)
    assert panel.title.text() == "Away for 14 min"
    assert panel.remove_button.text() == "Remove 14 min"
    before = octx.engine.focused_seconds
    panel.remove_button.click()
    assert panel.decision() == "remove"
    assert octx.engine.focused_seconds == pytest.approx(before - 14 * 60, abs=2)
    assert "Removed 14 min" in panel.confirm_label.text()


def test_keep_leaves_the_time(octx: AppContext, idle: Idle) -> None:  # noqa: F811
    octx.engine.start("Write", 60)
    go_away(octx, idle, 10 * 60)
    panel = octx.away.panel
    before = octx.engine.focused_seconds
    panel.keep_button.click()
    assert panel.decision() == "keep"
    assert octx.engine.focused_seconds == pytest.approx(before)
    QApplication.processEvents()


def test_no_answer_keeps(octx: AppContext, idle: Idle) -> None:  # noqa: F811
    octx.engine.start("Write", 60)
    go_away(octx, idle, 10 * 60)
    panel = octx.away.panel
    before = octx.engine.focused_seconds
    assert panel.countdown.is_running() and panel.countdown.duration_ms == 60_000
    panel.hover_changed.emit(True)
    assert panel.countdown.is_paused()
    panel.hover_changed.emit(False)
    assert panel.countdown.remaining_ms() >= 10_000
    panel.countdown.expire_now()
    assert panel.decision() == "keep"
    assert octx.engine.focused_seconds == pytest.approx(before)


def test_offer_is_capped_by_focused_time(octx: AppContext, idle: Idle) -> None:  # noqa: F811
    idle.touch()
    advance(octx, 200)  # idle before the session starts
    octx.engine.start("Write", 60)
    advance(octx, 400, 10)  # idle 600 s in total, 400 s of it focused
    idle.touch()
    advance(octx, 1, 1)
    panel = octx.away.panel
    assert panel is not None
    assert panel.seconds() == pytest.approx(401, abs=2)


def test_panel_outlives_its_session_and_corrects_the_saved_row(octx: AppContext, idle: Idle) -> None:  # noqa: F811
    changed: list[str] = []
    octx.events.data_changed.connect(changed.append)
    sid = octx.engine.start("Write", 60)
    work(octx, idle, 10 * 60)
    go_away(octx, idle, 6 * 60)
    panel = octx.away.panel
    assert panel is not None and octx.away.panel_session_id == sid
    octx.engine.finish()
    assert panel.decision() is None and octx.away.panel is panel  # still asking
    row = octx.repo.get_session(sid)
    assert str(row.outcome) == "ended_early"
    focused, paused = row.focused_seconds, row.paused_seconds
    changed.clear()
    panel.remove_button.click()
    assert panel.decision() == "remove"
    row = octx.repo.get_session(sid)
    assert row.focused_seconds == pytest.approx(focused - 6 * 60, abs=2)
    assert row.paused_seconds == pytest.approx(paused + 6 * 60, abs=2)
    assert "sessions" in changed
    assert "Removed 6 min" in panel.confirm_label.text()


def test_abandon_or_a_new_session_cancels_the_panel(octx: AppContext, idle: Idle) -> None:  # noqa: F811
    octx.engine.start("Write", 60)
    work(octx, idle, 120)
    go_away(octx, idle, 6 * 60)
    panel = octx.away.panel
    octx.engine.abandon()
    assert panel.decision() == "cancel"
    octx.engine.start("Read", 60)
    work(octx, idle, 120)
    go_away(octx, idle, 6 * 60)
    panel = octx.away.panel
    octx.engine.finish()
    octx.engine.start("Next", 30)
    assert panel.decision() == "cancel"


def test_session_completing_just_after_the_return_keeps_the_panel(octx: AppContext, idle: Idle) -> None:  # noqa: F811
    sid = octx.engine.start("Write", 25)
    work(octx, idle, 5 * 60)
    go_away(octx, idle, 19 * 60)  # back with ~1 min left
    panel = octx.away.panel
    assert panel is not None
    advance(octx, 90, 1)  # the block runs out while the panel is still undecided
    assert str(octx.engine.state) == "idle"
    assert str(octx.repo.get_session(sid).outcome) == "completed"
    assert octx.away.panel is panel and panel.decision() is None
    panel.remove_button.click()
    row = octx.repo.get_session(sid)
    assert row.focused_seconds == pytest.approx(25 * 60 - 19 * 60, abs=3)
    assert str(row.outcome) == "completed"


def test_reaching_the_end_while_away_pauses_where_the_user_left(octx: AppContext, idle: Idle) -> None:  # noqa: F811
    """Windows/macOS, lock the PC and leave: the block must not complete with the away time in it."""
    octx.settings.update(auto_pause=True)  # the opt-in: Madhura may pause the session
    away: list[int] = []
    octx.engine.away_detected.connect(away.append)
    finished: list[str] = []
    octx.engine.session_finished.connect(lambda _sid, outcome, _r: finished.append(outcome))
    sid = octx.engine.start("Write", 25)
    work(octx, idle, 5 * 60)  # last input at 5:00
    advance(octx, 30 * 60, 1)
    engine = octx.engine
    assert finished == [] and str(engine.state) == "paused" and engine.session_id == sid
    assert engine.focused_seconds == pytest.approx(5 * 60, abs=2)
    assert engine.remaining_seconds == pytest.approx(20 * 60, abs=2)
    assert away and away[0] == pytest.approx(20 * 60, abs=3)  # away until the planned end
    assert octx.repo.get_session(sid).focused_seconds == pytest.approx(5 * 60, abs=2)
    assert octx.away.paused_while_away
    assert octx.pill.pill.time_text() == "Paused · were you away?"
    idle.touch()  # back: nothing left to remove, so no panel
    advance(octx, 2, 1)
    assert octx.away.panel is None
    engine.resume()
    assert not octx.away.paused_while_away
    assert octx.pill.pill.time_text() != "Paused · were you away?"


def test_long_block_away_after_answering_checkins_is_not_credited(octx: AppContext, idle: Idle) -> None:  # noqa: F811
    """The review probe: 60-min block, 20 min of work answering "Focused", then 60 min away."""
    octx.settings.update(auto_pause=True)  # the opt-in: Madhura may pause the session
    ck = octx.checkins
    sid = octx.engine.start("Write", 60)
    for _ in range(20 * 6):
        work(octx, idle, 10)
        if ck.prompt_mode is not None:
            ck.answer("focused")
    assert ck.counts()["focused"] == 2
    advance(octx, 60 * 60, 5)
    engine = octx.engine
    assert str(engine.state) == "paused" and engine.session_id == sid
    assert engine.focused_seconds == pytest.approx(20 * 60, abs=10)
    engine.finish()
    row = octx.repo.get_session(sid)
    assert str(row.outcome) == "ended_early"
    assert row.focused_seconds == pytest.approx(20 * 60, abs=10)


def test_completion_without_an_away_stretch_is_normal(octx: AppContext, idle: Idle) -> None:  # noqa: F811
    sid = octx.engine.start("Write", 10)
    work(octx, idle, 11 * 60)
    assert str(octx.engine.state) == "idle"
    assert str(octx.repo.get_session(sid).outcome) == "completed"


def test_sleep_during_an_idle_stretch_pauses_at_its_start(octx: AppContext, idle: Idle) -> None:  # noqa: F811
    octx.settings.update(auto_pause=True)  # the opt-in: Madhura may pause the session
    away: list[int] = []
    octx.engine.away_detected.connect(away.append)
    sid = octx.engine.start("Write", 60)
    work(octx, idle, 5 * 60)  # last input at 5:00; the OS puts the machine to sleep after 20 idle minutes
    advance(octx, 20 * 60, 1)
    assert octx.away.is_away()
    octx.clock.advance(2 * 3600)  # type: ignore[attr-defined]
    octx.engine.poll()
    engine = octx.engine
    assert str(engine.state) == "paused" and engine.session_id == sid
    assert engine.focused_seconds == pytest.approx(5 * 60, abs=2)
    assert away == [pytest.approx(2 * 3600 + 20 * 60, abs=3)]
    assert octx.repo.get_session(sid).focused_seconds == pytest.approx(5 * 60, abs=2)
    idle.touch()
    advance(octx, 2, 1)
    assert octx.away.panel is None


def test_sleep_without_an_idle_stretch_still_pauses_at_the_last_poll(octx: AppContext, idle: Idle) -> None:  # noqa: F811
    octx.settings.update(auto_pause=True)  # the opt-in: Madhura may pause the session
    octx.engine.start("Write", 60)
    work(octx, idle, 10 * 60)
    octx.clock.advance(3600)  # type: ignore[attr-defined]
    octx.engine.poll()
    assert str(octx.engine.state) == "paused"
    assert octx.engine.focused_seconds == pytest.approx(10 * 60, abs=1)
    assert not octx.away.paused_while_away


def test_removing_away_time_restarts_the_checkin_schedule(octx: AppContext, idle: Idle) -> None:  # noqa: F811
    ck = octx.checkins
    octx.engine.start("Write", 60)
    work(octx, idle, 3 * 60)
    go_away(octx, idle, 14 * 60)  # the check-ins due meanwhile were suppressed (no record)
    panel = octx.away.panel
    panel.remove_button.click()
    assert octx.engine.focused_seconds == pytest.approx(3 * 60, abs=3)
    assert ck.seconds_until_next() == pytest.approx(7 * 60, abs=1)


def test_pause_during_idle_forgets_the_stretch(octx: AppContext, idle: Idle) -> None:  # noqa: F811
    octx.engine.start("Write", 60)
    idle.touch()
    advance(octx, 400)
    assert octx.away.is_away()
    octx.engine.pause()
    assert not octx.away.is_away()
    octx.engine.resume()
    idle.touch()
    advance(octx, 1, 1)
    assert octx.away.panel is None


def test_unknown_idle_does_nothing(octx: AppContext, idle: Idle) -> None:  # noqa: F811
    idle.enabled = False
    octx.engine.start("Write", 60)
    advance(octx, 900)
    assert octx.away.panel is None and not octx.away.is_away()


def test_second_away_stretch_adds_to_an_open_panel(octx: AppContext, idle: Idle) -> None:  # noqa: F811
    octx.engine.start("Write", 120)
    go_away(octx, idle, 6 * 60)
    panel = octx.away.panel
    go_away(octx, idle, 7 * 60)
    assert octx.away.panel is panel
    assert panel.seconds() == pytest.approx(13 * 60, abs=3)


def test_a_broken_away_probe_never_stops_the_engine(octx: AppContext, idle: Idle) -> None:  # noqa: F811
    def broken() -> float:
        raise RuntimeError("probe failed")

    octx.engine.set_away_probe(broken)
    sid = octx.engine.start("Write", 5)
    work(octx, idle, 6 * 60)
    assert str(octx.engine.state) == "idle"
    assert str(octx.repo.get_session(sid).outcome) == "completed"
    octx.engine.set_away_probe(octx.away.away_since)


def test_ending_while_away_completes_and_offers_the_time_back(octx: AppContext, idle: Idle) -> None:  # noqa: F811
    """Default: nothing pauses. The block completes, and once you're back Madhura offers to take
    the time you were away off the saved session."""
    sid = octx.engine.start("Write", 25)
    work(octx, idle, 5 * 60)  # last input at 5:00
    advance(octx, 30 * 60, 1)
    assert str(octx.engine.state) == "idle"
    row = octx.repo.get_session(sid)
    assert str(row.outcome) == "completed" and row.focused_seconds == 25 * 60
    assert octx.away.panel is None  # nobody there to answer yet
    idle.touch()
    octx.away.check()
    panel = octx.away.panel
    assert panel is not None and octx.away.panel_session_id == sid
    assert panel.seconds() == pytest.approx(20 * 60, abs=3)
    panel.remove_button.click()
    assert octx.repo.get_session(sid).focused_seconds == pytest.approx(5 * 60, abs=3)
    octx.away.check()
    assert not octx.away._return_timer.isActive()  # noqa: SLF001


def test_a_new_session_forgets_the_pending_offer(octx: AppContext, idle: Idle) -> None:  # noqa: F811
    octx.engine.start("Write", 25)
    work(octx, idle, 5 * 60)
    advance(octx, 30 * 60, 1)
    octx.engine.start("Next", 30)
    idle.touch()
    advance(octx, 5, 1)
    assert octx.away.panel is None


@pytest.mark.parametrize("attention_first", [False, True])
def test_sleep_while_away_offers_only_the_time_awake(octx: AppContext, idle: Idle, attention_first: bool) -> None:  # noqa: F811
    """The sleep goes by itself; the 20 minutes before it are the user's to keep or remove. Waking can
    reach the away service before the engine's timer."""
    octx.engine.start("Write", 60)
    work(octx, idle, 5 * 60)
    advance(octx, 20 * 60, 1)
    octx.clock.advance(2 * 3600)  # type: ignore[attr-defined]
    engine = octx.engine
    if attention_first:
        idle.touch()
        octx.attention.changed.emit(octx.attention.state)
    else:
        engine.poll()
        idle.touch()
        advance(octx, 2, 1)
    assert str(engine.state) == "focus"
    assert engine.focused_seconds == pytest.approx(25 * 60, abs=4)
    assert octx.away.panel.seconds() == pytest.approx(20 * 60, abs=4)
    octx.away.panel.remove()
    assert engine.focused_seconds == pytest.approx(5 * 60, abs=6)
    octx.away._cancel_panel()
    advance(octx, 60, 1)
    go_away(octx, idle, 7 * 60)  # a new stretch after waking is offered as usual
    assert octx.away.panel.seconds() == pytest.approx(7 * 60, abs=3)
    engine.pause()
    assert not octx.away.paused_while_away  # the user's own pause, not Madhura's


def test_time_away_before_a_night_is_offered_for_that_day(octx: AppContext, idle: Idle) -> None:  # noqa: F811
    """The session goes on in a row of its own the next morning; the 20 minutes belong to the old one,
    and the timer gets them back like on any other day."""
    sid = octx.engine.start("Write", 60)
    work(octx, idle, 5 * 60)
    advance(octx, 20 * 60, 1)
    octx.clock.advance(20 * 3600)  # type: ignore[attr-defined]
    engine = octx.engine
    engine.poll()
    assert engine.session_id != sid and engine.row_focused_seconds == 0
    assert engine.remaining_seconds == pytest.approx(35 * 60, abs=4)
    idle.touch()
    octx.away.check()
    assert octx.away.panel.seconds() == pytest.approx(20 * 60, abs=4) and octx.away.panel_session_id == sid
    octx.away.panel.remove()
    assert octx.repo.get_session(sid).focused_seconds == pytest.approx(5 * 60, abs=4)
    advance(octx, 30, 1)
    assert engine.row_focused_seconds == pytest.approx(30, abs=1)
    assert engine.remaining_seconds == pytest.approx(55 * 60 - 30, abs=4)


@pytest.mark.parametrize("ran_out", [False, True])
def test_away_in_the_evening_and_the_next_morning_is_one_question(
    octx: AppContext, idle: Idle, ran_out: bool  # noqa: F811
) -> None:
    """The user leaves, the computer goes to sleep 30 minutes later and wakes by itself in the morning."""
    engine, offers = octx.engine, []
    octx.away.away_returned.connect(offers.append)
    sid = engine.start("Write", 60 if ran_out else 90)
    work(octx, idle, 10 * 60)
    advance(octx, 30 * 60, 5)
    octx.clock.advance(20 * 3600)  # type: ignore[attr-defined]
    engine.poll()
    today = engine.session_id
    assert today != sid
    here = 25 * 60 if ran_out else 485  # when the user is back
    advance(octx, here, 5)
    assert str(engine.state) == ("idle" if ran_out else "focus") and octx.away.panel is None
    idle.touch()
    octx.away.check()
    this_morning = 20 * 60 if ran_out else 485
    assert offers == [pytest.approx(30 * 60 + this_morning, abs=2)]
    assert octx.away.panel.seconds() == offers[0]
    evening = octx.repo.get_session(sid).started_at
    octx.away.panel.remove_button.click()
    if ran_out:  # nothing is left of this morning: one row again, the one the summary asks about
        left = octx.repo.get_session(today)
        assert octx.repo.get_session(sid) is None and octx.repo.recent_sessions(5) == [left]
        assert left.focused_seconds == pytest.approx(10 * 60, abs=2) and left.started_at == evening
    else:
        assert octx.repo.get_session(sid).focused_seconds == pytest.approx(10 * 60, abs=2)
        assert engine.row_focused_seconds == pytest.approx(0, abs=2)
        assert engine.focused_seconds == pytest.approx(10 * 60, abs=4)
        assert engine.remaining_seconds == pytest.approx(80 * 60, abs=4)
    assert "38 min" in octx.away.panel.confirm_label.text() or ran_out


def test_back_a_moment_after_a_night_is_still_the_same_stretch(octx: AppContext, idle: Idle) -> None:  # noqa: F811
    engine = octx.engine
    sid = engine.start("Write", 90)
    work(octx, idle, 10 * 60)
    advance(octx, 30 * 60, 5)
    octx.clock.advance(20 * 3600)  # type: ignore[attr-defined]
    engine.poll()
    advance(octx, 120, 5)
    idle.touch()
    octx.away.check()
    assert octx.away.panel.seconds() == pytest.approx(32 * 60, abs=2)
    # The session runs on while the question is open; abandoning it takes the question away.
    assert engine.owns_row(sid) and octx.away.panel_session_id == sid
    engine.abandon()
    assert octx.away.panel is None


def test_finish_in_the_first_minute_still_offers_the_time_away_of_the_evening(octx: AppContext, idle: Idle) -> None:  # noqa: F811
    engine = octx.engine
    sid = engine.start("Write", 41)
    work(octx, idle, 10 * 60)
    advance(octx, 30 * 60 + 30, 5)
    octx.clock.advance(20 * 3600)  # type: ignore[attr-defined]
    engine.poll()
    advance(octx, 31, 1)  # the last half minute runs out with nobody there
    assert str(engine.state) == "idle" and octx.repo.get_session(sid).focused_seconds == 41 * 60
    idle.touch()
    octx.away.check()
    assert octx.away.panel.seconds() == pytest.approx(31 * 60, abs=2)
    octx.away.panel.remove()
    assert octx.repo.get_session(sid).focused_seconds == pytest.approx(10 * 60, abs=2)


def an_evening_away(ctx: AppContext, idle: Idle, *, quiet: bool = False) -> int:
    """18:00 Write, 90 min; the user leaves at 18:10, the computer sleeps at 18:40 until 09:00."""
    ctx.clock.advance(8 * 3600)  # type: ignore[attr-defined]
    sid = ctx.engine.start("Write", 90)
    work(ctx, idle, 10 * 60)
    if quiet:
        ctx.attention.set_quiet(60)
    advance(ctx, 30 * 60, 5)
    ctx.clock.advance(14 * 3600 + 20 * 60)  # type: ignore[attr-defined]
    return sid


@pytest.mark.parametrize("attention_first", [False, True])
@pytest.mark.parametrize("back_after", [0, 8 * 60])
def test_quiet_mode_that_ends_over_a_night_keeps_the_question(
    octx: AppContext, idle: Idle, back_after: int, attention_first: bool  # noqa: F811
) -> None:
    """The pill notices that quiet mode is over while the engine still tells everyone about the new
    row, and that reaches the away service in the middle of it."""
    sid = an_evening_away(octx, idle, quiet=True)
    if back_after == 0:
        idle.touch()
    if attention_first:
        octx.attention.refresh()
    octx.engine.poll()
    assert octx.engine.session_id != sid and not octx.attention.is_quiet()
    if back_after:
        advance(octx, back_after, 5)
        assert octx.away.panel is None  # nobody there yet
        idle.touch()
    advance(octx, 1, 1)
    assert octx.away.panel.seconds() == pytest.approx(30 * 60 + back_after, abs=3)
    octx.away.panel.remove_button.click()
    assert octx.repo.get_session(sid).focused_seconds == pytest.approx(10 * 60, abs=2)


@pytest.mark.parametrize("back_after", [0, 8 * 60])
def test_pausing_first_thing_in_the_morning_still_asks_about_yesterday(
    octx: AppContext, idle: Idle, back_after: int  # noqa: F811
) -> None:
    """The very first input is Space, so no tick lies between it and the pause."""
    sid = an_evening_away(octx, idle)
    octx.engine.poll()
    advance(octx, back_after, 5)
    idle.touch()
    octx.engine.toggle_pause()
    assert str(octx.engine.state) == "paused"
    panel = octx.away.panel
    assert panel.seconds() == pytest.approx(30 * 60 + back_after, abs=3)
    octx.engine.toggle_pause()
    advance(octx, 10, 1)
    assert octx.away.panel is panel and panel.seconds() == pytest.approx(30 * 60 + back_after, abs=3)  # one question
    panel.remove_button.click()
    assert octx.repo.get_session(sid).focused_seconds == pytest.approx(10 * 60, abs=2)
    assert octx.engine.focused_seconds == pytest.approx(10 * 60 + 10, abs=3)


@pytest.mark.parametrize("minutes", [10, 49])  # back during the block, or only after it ran out
def test_a_pause_by_someone_else_asks_when_the_user_is_back(octx: AppContext, idle: Idle, minutes: int) -> None:  # noqa: F811
    """An AI app pauses the session for a moment while nobody is there."""
    sid = an_evening_away(octx, idle)
    octx.engine.poll()
    advance(octx, 60, 5)
    octx.engine.pause()
    octx.away.check()
    assert octx.away.panel is None
    octx.engine.resume()
    advance(octx, minutes * 60, 5)
    assert str(octx.engine.state) == ("focus" if minutes == 10 else "idle") and octx.away.panel is None
    idle.touch()
    advance(octx, 1, 1)
    octx.away.check()
    assert octx.away.panel.seconds() == pytest.approx((31 + minutes) * 60, abs=5) and octx.away.panel_session_id == sid


def test_abandoning_a_session_paused_in_the_morning_asks_nothing(octx: AppContext, idle: Idle) -> None:  # noqa: F811
    an_evening_away(octx, idle)
    octx.engine.poll()
    octx.engine.pause()
    octx.engine.abandon()
    idle.touch()
    octx.away.check()
    assert octx.away.panel is None


def test_a_pause_is_not_time_away(octx: AppContext, idle: Idle) -> None:  # noqa: F811
    """An AI app pauses the session while the user is out, and lets it run again later."""
    engine = octx.engine
    sid = engine.start("Write", 90)
    work(octx, idle, 20 * 60)
    advance(octx, 10 * 60, 5)
    engine.pause()
    advance(octx, 40 * 60, 5)
    engine.resume()
    advance(octx, 10 * 60, 5)
    idle.touch()
    octx.away.check()
    assert octx.away.panel is not None and octx.away.panel.seconds() == pytest.approx(10 * 60, abs=6)
    octx.away.panel.remove()
    engine.finish()
    assert octx.repo.get_session(sid).focused_seconds >= 20 * 60  # the real work is still there


def test_a_session_deleted_just_before_remove_takes_nothing_else_with_it(
    octx: AppContext, idle: Idle, monkeypatch: pytest.MonkeyPatch  # noqa: F811
) -> None:
    """This morning's part was deleted in Insights and its Undo note is still there."""
    engine = octx.engine
    evening = engine.start("Write", 60)
    work(octx, idle, 10 * 60)
    advance(octx, 30 * 60, 5)
    octx.clock.advance(20 * 3600)  # type: ignore[attr-defined]
    engine.poll()
    morning = engine.session_id
    advance(octx, 25 * 60, 5)
    idle.touch()
    octx.away.check()
    panel = octx.away.panel
    assert panel is not None and str(engine.state) == "idle" and morning != evening
    monkeypatch.setattr(octx.window, "flush_toasts", lambda: octx.repo.delete_session(morning), raising=False)
    panel.remove()
    assert octx.repo.get_session(morning) is None
    assert octx.repo.get_session(evening).focused_seconds == pytest.approx(10 * 60, abs=6)
