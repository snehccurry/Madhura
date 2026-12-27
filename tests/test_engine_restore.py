from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import pytest

from madhura.core.clock import FakeClock
from madhura.core.models import Outcome
from madhura.services.engine import EngineState, FocusEngine


class Recorder:
    """Records engine signals in emission order."""

    def __init__(self, engine: FocusEngine) -> None:
        self.events: list[tuple[Any, ...]] = []
        engine.state_changed.connect(lambda s: self.events.append(("state", s)))
        engine.tick.connect(lambda: self.events.append(("tick",)))
        engine.session_started.connect(lambda i: self.events.append(("started", i)))
        engine.session_finished.connect(lambda i, o, r: self.events.append(("finished", i, o, r)))
        engine.break_started.connect(lambda s: self.events.append(("break_started", s)))
        engine.break_finished.connect(lambda n: self.events.append(("break_finished", n)))
        engine.away_detected.connect(lambda s: self.events.append(("away", s)))
        engine.gap_skipped.connect(lambda s: self.events.append(("gap", s)))

    def without_ticks(self) -> list[tuple[Any, ...]]:
        return [e for e in self.events if e[0] != "tick"]


def run(engine: FocusEngine, clock: FakeClock, seconds: float, step: float = 1.0) -> None:
    """Advance the fake clock in live-sized steps, polling like the timer would."""
    remaining = seconds
    while remaining > 1e-9:
        delta = min(step, remaining)
        clock.advance(delta)
        engine.poll()
        remaining -= delta


@pytest.fixture
def fresh(qapp, repo, settings_store, fake_clock):
    """Factory for a second engine instance (simulates an app restart on the same database)."""
    made: list[FocusEngine] = []

    def make() -> FocusEngine:
        engine = FocusEngine(repo, settings_store, fake_clock)
        made.append(engine)
        return engine

    yield make
    for engine in made:
        engine.stop_timer()


def crash_during_focus(engine: FocusEngine, clock: FakeClock, minutes: int = 25, run_for: float = 600) -> int:
    sid = engine.start("Task", minutes, project="P", planned_task_id=9)
    run(engine, clock, run_for, step=1)
    engine.stop_timer()  # the process dies: no more polls or checkpoints
    return sid


def test_restore_without_snapshot_is_idle(fresh) -> None:
    engine = fresh()
    rec = Recorder(engine)
    engine.restore()
    assert engine.state is EngineState.IDLE
    assert rec.events == []


def test_restore_short_gap_resumes_focus_and_counts_gap(engine, fresh, repo, fake_clock) -> None:
    sid = crash_during_focus(engine, fake_clock)  # last heartbeat at 600 s
    fake_clock.advance(60)
    restored = fresh()
    rec = Recorder(restored)
    restored.restore()
    assert restored.state is EngineState.FOCUS
    assert restored.session_id == sid
    assert (restored.task, restored.project, restored.planned_task_id) == ("Task", "P", 9)
    assert restored.started_at == datetime(2026, 10, 14, 10, 0)
    assert restored.focused_seconds == pytest.approx(660)
    assert rec.without_ticks() == [("state", "focus")]
    assert repo.kv_get("engine_snapshot")["last_alive"] == pytest.approx(fake_clock.time())


def test_restore_after_a_clean_stop_never_counts_the_gap(engine, fresh, repo, fake_clock) -> None:
    crash_during_focus(engine, fake_clock)
    engine.checkpoint(clean=True)
    fake_clock.advance(60)
    restored = fresh()
    rec = Recorder(restored)
    restored.restore()
    assert restored.focused_seconds == pytest.approx(600) and restored.paused_seconds == pytest.approx(60)
    assert rec.without_ticks() == [("state", "focus"), ("gap", 60)]
    # Logging off was cancelled: Madhura runs on, and a crash later is a crash.
    restored.checkpoint(clean=True)
    run(restored, fake_clock, 45)
    restored.stop_timer()
    fake_clock.advance(20)
    again = fresh()
    again.restore()
    assert again.focused_seconds == pytest.approx(665)


def test_restore_long_gap_pauses_with_away(engine, fresh, repo, settings_store, fake_clock) -> None:
    settings_store.update(auto_pause=True)
    sid = crash_during_focus(engine, fake_clock)
    last_alive = repo.kv_get("engine_snapshot")["last_alive"]
    fake_clock.advance(3 * 3600)
    restored = fresh()
    rec = Recorder(restored)
    restored.restore()
    assert restored.state is EngineState.PAUSED
    assert restored.session_id == sid
    assert restored.focused_seconds == pytest.approx(600)
    assert restored.paused_since == datetime(2026, 10, 14, 10, 10)
    gap = int(round(fake_clock.time() - last_alive))
    assert rec.without_ticks() == [("state", "paused"), ("away", gap)]
    assert gap == 3 * 3600
    restored.resume()
    run(restored, fake_clock, 900, step=30)
    assert restored.state is EngineState.IDLE
    row = repo.get_session(sid)
    assert row.outcome is Outcome.COMPLETED
    assert row.focused_seconds == 1500
    assert row.paused_seconds == pytest.approx(3 * 3600, abs=1)


def test_restore_long_gap_carries_on_by_default(engine, fresh, repo, fake_clock) -> None:
    sid = crash_during_focus(engine, fake_clock)
    fake_clock.advance(3 * 3600)
    restored = fresh()
    rec = Recorder(restored)
    restored.restore()
    assert restored.state is EngineState.FOCUS and restored.session_id == sid
    assert restored.focused_seconds == pytest.approx(600)
    assert rec.without_ticks() == [("state", "focus"), ("gap", 3 * 3600)]
    run(restored, fake_clock, 900, step=30)
    row = repo.get_session(sid)
    assert row.outcome is Outcome.COMPLETED and row.focused_seconds == 1500
    assert row.paused_seconds == pytest.approx(3 * 3600, abs=1)


def test_restore_session_completed_while_closed(engine, fresh, repo, fake_clock) -> None:
    sid = crash_during_focus(engine, fake_clock, minutes=25, run_for=1490)
    snap = repo.kv_get("engine_snapshot")
    # Pretend the app kept running (heartbeat) right up to the planned end before dying.
    snap["last_alive"] = snap["segment_start"] + 1500 + 5
    repo.kv_set("engine_snapshot", snap)
    fake_clock.advance(4 * 3600)
    restored = fresh()
    rec = Recorder(restored)
    restored.restore()
    assert rec.without_ticks() == [("finished", sid, "completed", True)]
    assert restored.state is EngineState.IDLE
    row = repo.get_session(sid)
    assert row.outcome is Outcome.COMPLETED
    assert row.focused_seconds == 1500
    assert row.ended_at == datetime(2026, 10, 14, 10, 25)
    assert repo.kv_get("engine_snapshot") is None


def test_restore_paused_stays_paused(engine, fresh, fake_clock) -> None:
    engine.start("Task", 25)
    run(engine, fake_clock, 120)
    engine.pause()
    engine.stop_timer()
    fake_clock.advance(5 * 3600)
    restored = fresh()
    rec = Recorder(restored)
    restored.restore()
    assert restored.state is EngineState.PAUSED
    assert restored.focused_seconds == pytest.approx(120)
    assert restored.paused_since == datetime(2026, 10, 14, 10, 2)
    assert rec.without_ticks() == [("state", "paused")]


def test_restore_break_running_and_expired(engine, fresh, repo, fake_clock) -> None:
    engine.start_break(10, "Lunch")
    engine.stop_timer()
    fake_clock.advance(120)
    restored = fresh()
    rec = Recorder(restored)
    restored.restore()
    assert restored.state is EngineState.BREAK
    assert restored.break_label == "Lunch"
    assert restored.break_remaining_whole_seconds == 480
    assert rec.without_ticks() == [("state", "break")]
    restored.stop_timer()

    fake_clock.advance(3600)
    again = fresh()
    rec2 = Recorder(again)
    again.restore()
    assert again.state is EngineState.IDLE
    assert rec2.events == []  # silently
    assert repo.kv_get("engine_snapshot") is None


@pytest.mark.parametrize(
    "snapshot",
    [
        None,
        "garbage",
        {"v": 2, "state": "focus"},
        {"v": 1, "state": "dancing", "last_alive": 1.0},
        {"v": 1, "state": "focus", "last_alive": "yesterday"},
        {"v": 1, "state": "focus", "session_id": "1", "planned_seconds": 60, "segment_start": 1.0, "last_alive": 1.0},
        {"v": 1, "state": "focus", "session_id": 1, "planned_seconds": 0, "segment_start": 1.0, "last_alive": 1.0},
        {"v": 1, "state": "focus", "session_id": 1, "planned_seconds": 60, "segment_start": None, "last_alive": 1.0},
        {"v": 1, "state": "paused", "session_id": 1, "planned_seconds": 60, "pause_start": None, "last_alive": 1.0},
        {"v": 1, "state": "break", "break_total": 0, "break_start": 1.0, "last_alive": 1.0},
        {"v": 1, "state": "break", "break_total": 60, "break_start": None, "last_alive": 1.0},
    ],
)
def test_invalid_snapshot_is_discarded(fresh, repo, snapshot: Any) -> None:
    repo.kv_set("engine_snapshot", snapshot)
    engine = fresh()
    engine.restore()
    assert engine.state is EngineState.IDLE
    assert repo.kv_get("engine_snapshot") is None


def test_snapshot_with_missing_or_finished_row_is_discarded(engine, fresh, repo, fake_clock) -> None:
    sid = crash_during_focus(engine, fake_clock, run_for=120)
    snap = repo.kv_get("engine_snapshot")
    repo.update_session(sid, outcome="completed")
    restored = fresh()
    restored.restore()
    assert restored.state is EngineState.IDLE
    assert repo.kv_get("engine_snapshot") is None

    repo.kv_set("engine_snapshot", snap)
    repo.delete_session(sid)
    again = fresh()
    again.restore()
    assert again.state is EngineState.IDLE


def test_orphan_active_rows_are_closed(fresh, repo) -> None:
    start = datetime(2026, 10, 13, 9, 0)
    long_id = repo.create_session("Long orphan", None, None, start, 3600)
    repo.update_session(long_id, focused_seconds=1200)
    short_id = repo.create_session("Short orphan", None, None, start, 3600)
    repo.update_session(short_id, focused_seconds=59)
    engine = fresh()
    engine.restore()
    row = repo.get_session(long_id)
    assert row.outcome is Outcome.ENDED_EARLY
    assert row.ended_at == start + timedelta(seconds=1200)
    assert repo.get_session(short_id) is None
    assert repo.active_sessions() == []


def test_orphans_closed_but_snapshot_session_kept(engine, fresh, repo, fake_clock) -> None:
    orphan = repo.create_session("Orphan", None, None, datetime(2026, 10, 14, 8, 0), 1500)
    repo.update_session(orphan, focused_seconds=300)
    sid = crash_during_focus(engine, fake_clock, run_for=120)
    fake_clock.advance(30)
    restored = fresh()
    restored.restore()
    assert restored.session_id == sid
    assert restored.state is EngineState.FOCUS
    assert repo.get_session(orphan).outcome is Outcome.ENDED_EARLY
    assert [s.id for s in repo.active_sessions()] == [sid]


def test_restore_after_clock_set_back(engine, fresh, fake_clock) -> None:
    crash_during_focus(engine, fake_clock, run_for=300)
    fake_clock.advance(-3600)  # clock moved back while closed
    restored = fresh()
    restored.restore()
    assert restored.state is EngineState.FOCUS
    assert restored.focused_seconds == pytest.approx(300)
    run(restored, fake_clock, 60)
    assert restored.focused_seconds == pytest.approx(360)


def test_restore_twice_is_ignored(engine, fresh, fake_clock) -> None:
    crash_during_focus(engine, fake_clock, run_for=60)
    restored = fresh()
    restored.restore()
    rec = Recorder(restored)
    restored.restore()
    assert rec.events == []


def test_a_new_day_that_cannot_be_saved_changes_nothing(engine, fresh, repo, fake_clock, monkeypatch) -> None:
    import sqlite3

    sid = crash_during_focus(engine, fake_clock)
    fake_clock.advance(20 * 3600)

    def full(*_a: Any, **_k: Any) -> int:
        raise sqlite3.OperationalError("disk full")

    monkeypatch.setattr(repo, "create_session", full)
    restored = fresh()
    rec = Recorder(restored)
    restored.restore()
    assert restored.state is EngineState.FOCUS and restored.session_id == sid and restored.planned_seconds == 1500
    assert restored.focused_seconds == pytest.approx(600) and restored.paused_seconds == pytest.approx(20 * 3600)
    assert rec.without_ticks() == [("state", "focus"), ("gap", 20 * 3600)]
    assert repo.get_session(sid).outcome is Outcome.ACTIVE


def test_a_few_seconds_of_the_day_before_get_no_row_of_their_own(engine, fresh, repo, fake_clock) -> None:
    sid = crash_during_focus(engine, fake_clock, run_for=30)
    repo.add_checkin(sid, datetime(2026, 10, 14, 10, 0, 30), "focused")
    fake_clock.advance(20 * 3600)
    restored = fresh()
    restored.restore()
    assert [s.id for s in repo.recent_sessions(5)] == [] and [s.id for s in repo.active_sessions()] == [restored.session_id]
    assert restored.remaining_seconds == 1470 and restored.started_at == datetime(2026, 10, 15, 6, 0, 30)
    again = fresh()  # what was saved is complete: a kill right after loses nothing
    again.restore()
    assert again.session_id == restored.session_id and again.remaining_seconds == 1470
    run(again, fake_clock, 1471, 30)
    row = repo.recent_sessions(1)[0]
    assert (row.focused_seconds, row.planned_seconds) == (1500, 1500) and row.started_at == datetime(2026, 10, 15, 6, 0, 30)
    assert row.paused_seconds == 0 and repo.checkin_counts(row.id)["focused"] == 1


# --------------------------------------------------------------------------- one session over several days


def nights(engine: FocusEngine, clock: FakeClock, *minutes: float, plan: int = 60) -> list[int]:
    """A session worked on for these minutes on one day after the other. Returns the ids of its rows."""
    rows = [engine.start("Write", plan, "Work", 7, "They leave")]
    for i, done in enumerate(minutes):
        if i:
            clock.advance(86400)
            engine.poll()
            rows.append(engine.session_id)
        run(engine, clock, done * 60, 15)
    return rows


def saved(repo, rows: list[int]) -> list[tuple[str, int, int]]:
    return [(str(s.outcome), s.focused_seconds, s.planned_seconds) for s in map(repo.get_session, rows)]


def test_a_session_over_nights_stays_one_session(engine, fresh, repo, fake_clock) -> None:
    start = fake_clock.now()
    rows = nights(engine, fake_clock, 20, 15, 5)
    assert len(set(rows)) == 3 and engine.session_id == rows[-1]
    engine.checkpoint()
    engine.stop_timer()
    restored = fresh()
    restored.restore()
    for e in (engine, restored):
        assert e.focused_seconds == pytest.approx(2400) and e.planned_seconds == 3600 and e.remaining_seconds == pytest.approx(1200)
        assert e.row_focused_seconds == pytest.approx(300) and e.started_at == start and e.progress == pytest.approx(2 / 3)
        assert all(e.owns_row(r) for r in rows) and not e.owns_row(99) and not e.owns_row(None)
        assert e.rows_of(rows[0]) == rows and e.rows_of(99) == [99]
    whole = restored.whole_session(rows[-1])
    assert (whole.started_at, whole.focused_seconds, whole.planned_seconds, whole.ended_at) == (start, 2400, 3600, None)
    assert saved(repo, rows) == [("ended_early", 1200, 3600), ("ended_early", 900, 2400), ("active", 300, 1500)]

    assert restored.extend(480) == (480 - 60) * 60  # eight hours for all of it, not for each day
    run(restored, fake_clock, 7 * 3600 + 21 * 60, 60)
    assert restored.state is EngineState.IDLE and not restored.owns_row(rows[-1])
    assert saved(repo, rows)[-1] == ("completed", 480 * 60 - 2100, 480 * 60 - 2100)
    whole = fresh().whole_session(rows[-1])  # also after a restart
    assert (whole.id, whole.started_at, whole.focused_seconds, whole.planned_seconds) == (rows[-1], start, 28800, 28800)
    assert whole.ended_at == repo.get_session(rows[-1]).ended_at


@pytest.mark.parametrize(("command", "outcome"), [("finish", "ended_early"), ("abandon", "abandoned")])
def test_less_than_a_minute_today_stays_with_the_day_before(engine, repo, fake_clock, command: str, outcome: str) -> None:
    rows = nights(engine, fake_clock, 20, 15, 0.5)
    repo.add_checkin(rows[-1], fake_clock.now(), "drifted", "Phone")
    thought = repo.add_capture("Call Ana", rows[-1])
    rec = Recorder(engine)
    assert getattr(engine, command)() == outcome
    assert rec.without_ticks() == [("finished", rows[1], outcome, False), ("state", "idle")]
    assert repo.get_session(rows[2]) is None and saved(repo, rows[:2]) == [(outcome, 1200, 3600), (outcome, 930, 2400)]
    assert repo.get_session(rows[1]).ended_at == fake_clock.now()  # it has only just ended
    assert repo.checkin_counts(rows[1])["drifted"] == 1
    assert [(c.id, c.session_id) for c in repo.open_captures()] == [(thought, rows[1])]
    assert engine.whole_session(rows[1]).focused_seconds == 2130
    # The id that is free again is another session, not a part of this one.
    engine.start("Else", 25)
    assert engine.session_id == rows[2] and engine.rows_of(rows[2]) == [rows[2]]


def test_words_changed_the_next_morning_are_changed_for_the_whole_session(engine, repo, fake_clock) -> None:
    rows = nights(engine, fake_clock, 20, 0.5)
    assert engine.fear == "They leave"
    engine.set_fear("")
    engine.finish()
    assert repo.get_session(rows[0]).fear is None and repo.fear_for_title("Write") is None


def test_time_taken_off_an_earlier_day_is_to_do_again(engine, fresh, repo, fake_clock) -> None:
    rows = nights(engine, fake_clock, 20, 15)
    assert engine.discard_focused(600, rows[0]) == 600
    assert engine.discard_focused(3600) == pytest.approx(900)  # never more than today's row holds
    assert engine.focused_seconds == pytest.approx(600) and engine.remaining_seconds == pytest.approx(3000)
    assert saved(repo, rows) == [("ended_early", 600, 3600), ("active", 0, 3000)]
    assert repo.get_session(rows[0]).paused_seconds == 600 and repo.get_session(rows[1]).paused_seconds == 900
    engine.stop_timer()
    restored = fresh()
    restored.restore()
    run(restored, fake_clock, 3001, 60)
    assert saved(repo, rows) == [("ended_early", 600, 3600), ("completed", 3000, 3000)]


def test_a_part_that_loses_all_its_time_goes_to_the_one_next_to_it(engine, repo, fake_clock) -> None:
    start = fake_clock.now()
    rows = nights(engine, fake_clock, 20, 15, 10)
    engine.extend(5)
    engine.finish()
    ended = repo.get_session(rows[2]).ended_at

    def remove_all(row: int) -> None:
        repo.add_checkin(row, fake_clock.now(), "focused")
        repo.add_capture("Call Ana", row)
        s = repo.get_session(row)
        repo.update_session(row, focused_seconds=0, paused_seconds=s.paused_seconds + s.focused_seconds)
        paused = engine.whole_session(rows[2]).paused_seconds
        engine.join_short_parts(row)
        whole = engine.whole_session(rows[2])
        assert (whole.started_at, whole.ended_at, whole.planned_seconds, whole.paused_seconds) == (start, ended, 3900, paused)

    engine.join_short_parts(rows[1])
    assert engine.rows_of(rows[2]) == rows  # none is short
    morning = repo.get_session(rows[2]).started_at
    remove_all(rows[1])  # the second day: its row goes to the third
    assert repo.get_session(rows[1]) is None and engine.rows_of(rows[2]) == [rows[0], rows[2]]
    assert saved(repo, [rows[0], rows[2]]) == [("ended_early", 1200, 3600), ("ended_early", 600, 2700)]
    assert repo.get_session(rows[2]).started_at == morning
    remove_all(rows[2])  # the last day: it stays with the day before, in the row the summary knows
    assert repo.get_session(rows[0]) is None and engine.rows_of(rows[2]) == [rows[2]]
    assert saved(repo, [rows[2]]) == [("ended_early", 1200, 3900)]
    assert repo.checkin_counts(rows[2])["focused"] == 2 and {c.session_id for c in repo.open_captures()} == {rows[2]}


def test_a_part_deleted_meanwhile_is_no_part_any_more(engine, repo, fake_clock) -> None:
    rows = nights(engine, fake_clock, 20, 0.5)
    repo.delete_session(rows[0])
    assert engine.finish() == "abandoned" and repo.get_session(rows[1]) is None  # half a minute is all there is


def test_a_snapshot_with_unreadable_rows_is_not_trusted(engine, fresh, repo, fake_clock) -> None:
    rows = nights(engine, fake_clock, 20, 15)
    engine.checkpoint()
    engine.stop_timer()
    for bad in (5, [1], [[1, 2]], [["a", 1, 2]]):
        repo.kv_set("engine_snapshot", repo.kv_get("engine_snapshot") | {"earlier": bad})
        assert FocusEngine._valid_snapshot(repo.kv_get("engine_snapshot")) is None  # noqa: SLF001
    restored = fresh()
    restored.restore()
    assert restored.state is EngineState.IDLE
    assert saved(repo, rows) == [("ended_early", 1200, 3600), ("ended_early", 900, 2400)]  # nothing counted twice


def test_a_session_from_a_restored_backup_waits_paused(engine, fresh, repo, fake_clock) -> None:
    sid = crash_during_focus(engine, fake_clock)
    fake_clock.advance(5 * 86400)
    restored = fresh()
    restored.restore(carry_on=False)
    assert restored.state is EngineState.PAUSED and restored.session_id == sid
    assert restored.focused_seconds == pytest.approx(600)
    fake_clock.advance(600)
    restored.poll()
    assert restored.focused_seconds == pytest.approx(600)
