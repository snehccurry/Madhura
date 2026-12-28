"""Goals in the repository: chain order, placing, moving between days, people, undo of a delete."""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest

from madhura.core.clock import FakeClock
from madhura.data.repository import Repository

DAY = date(2026, 10, 14)
NEXT = DAY + timedelta(days=1)


@pytest.fixture
def repo() -> Repository:
    r = Repository(":memory:", FakeClock(datetime(2026, 10, 14, 10, 0)))
    yield r
    r.close()


def titles(repo: Repository, d: date = DAY) -> list[str]:
    return [t.title for t in repo.tasks_for_date(d)]


def test_a_goal_with_a_time_is_read_in_time_order(repo: Repository) -> None:
    repo.add_task("walk", plan_date=DAY)
    repo.add_task("late", plan_date=DAY, at="15:00")
    repo.add_task("read", plan_date=DAY)
    repo.add_task("early", plan_date=DAY, at="09:00")
    assert titles(repo) == ["walk", "early", "late", "read"]
    assert [t.title for t in repo.tasks_between(DAY, NEXT)] == ["walk", "early", "late", "read"]


def test_the_day_start_hour_decides_what_is_late(repo: Repository) -> None:
    repo.add_task("night", plan_date=DAY, at="01:00")
    repo.add_task("evening", plan_date=DAY, at="22:00")
    assert titles(repo) == ["evening", "night"]
    repo.day_start_fn = lambda: 0
    assert titles(repo) == ["night", "evening"]


def test_place_in_the_middle_renumbers_the_day(repo: Repository) -> None:
    a, b, c = (repo.add_task(t, plan_date=DAY) for t in "abc")
    assert repo.place_task(c, DAY, 1) == 1
    assert titles(repo) == ["a", "c", "b"]
    assert [t.position for t in repo.tasks_for_date(DAY)] == [0, 1, 2]
    assert repo.place_task(a, DAY) == 2
    assert titles(repo) == ["c", "b", "a"]
    assert b


def test_place_moves_to_another_day_and_keeps_times_in_order(repo: Repository) -> None:
    a = repo.add_task("a", plan_date=DAY, at="10:00")
    repo.add_task("x", plan_date=NEXT, at="09:00")
    repo.add_task("y", plan_date=NEXT)
    repo.add_task("z", plan_date=NEXT, at="11:00")
    assert repo.place_task(a, NEXT, 0) == 1  # not before 09:00
    assert titles(repo, NEXT) == ["x", "a", "y", "z"]
    assert titles(repo) == []
    assert repo.place_task(a, NEXT, 9) == 2  # not after 11:00
    assert titles(repo, NEXT) == ["x", "y", "a", "z"]


def test_place_a_goal_that_is_gone(repo: Repository) -> None:
    assert repo.place_task(99, DAY, 0) is None


def test_restore_brings_back_every_field(repo: Repository) -> None:
    repo.add_task("first", plan_date=DAY)
    tid = repo.add_task("Call", 45, "Home", DAY, fear="it rings out", person="Riya", at="15:00")
    repo.set_task_done(tid, True)
    before = repo.get_task(tid)
    repo.delete_task(tid)
    assert titles(repo) == ["first"]
    assert repo.restore_task(before) == tid  # type: ignore[arg-type]
    assert repo.get_task(tid) == before


def test_an_id_is_never_used_twice(repo: Repository) -> None:
    """Sessions, reminders, open forms and AI apps know a goal by its id: a deleted goal must not
    come back as another one."""
    repo.add_task("first", plan_date=DAY)
    old = repo.add_task("old", plan_date=DAY)
    task = repo.get_task(old)
    repo.delete_task(old)
    new = repo.add_task("new", plan_date=DAY)
    assert new > old
    assert repo.restore_task(task) == old  # type: ignore[arg-type]  # Undo still gets its own back
    repo.delete_task(new)
    repo.delete_task(old)
    assert repo.add_task("newer", plan_date=DAY) > new
    # a database from before this rule: the goal is gone, its session still names it
    repo.create_session("Work", None, 90, datetime(2026, 10, 14, 9), 1500)
    assert repo.add_task("after", plan_date=DAY) == 91


def test_restore_twice_gets_a_new_id(repo: Repository) -> None:
    tid = repo.add_task("old", plan_date=DAY)
    old = repo.get_task(tid)
    back = repo.restore_task(old)  # type: ignore[arg-type]
    assert back != tid and titles(repo) == ["old", "old"]


def test_a_new_time_leaves_the_others_where_they_are(repo: Repository) -> None:
    repo.add_task("u1", plan_date=DAY)
    ten = repo.add_task("t10", plan_date=DAY, at="10:00")
    repo.add_task("u2", plan_date=DAY)
    repo.add_task("t12", plan_date=DAY, at="12:00")
    repo.add_task("u3", plan_date=DAY)
    repo.update_task(ten, at="13:00")
    repo.place_task(ten, DAY, 1)
    assert titles(repo) == ["u1", "u2", "t12", "t10", "u3"]


def test_tasks_with_a_person(repo: Repository) -> None:
    repo.add_task("then", plan_date=DAY - timedelta(days=3), person="Riya")
    repo.add_task("later", plan_date=NEXT, person="riya", at="15:00")
    repo.add_task("sooner", plan_date=NEXT, person="Riya", at="09:00")
    repo.add_task("other", plan_date=NEXT, person="Leo")
    assert [t.title for t in repo.tasks_with("RIYA", DAY)] == ["sooner", "later"]
    assert [t.title for t in repo.tasks_with("Riya")] == ["then", "sooner", "later"]
    assert repo.tasks_with("Nobody") == []


# --------------------------------------------------------------------------- skipped goals


def _block(repo: Repository, goal_id: int | None, outcome: str = "completed", start: datetime = datetime(2026, 10, 14, 9)) -> None:
    sid = repo.create_session("Work", None, goal_id, start, 1500)
    repo.update_session(sid, focused_seconds=1500, outcome=outcome, ended_at=start + timedelta(minutes=25))


def test_a_completed_block_skips_the_unfinished_goals_above(repo: Repository) -> None:
    done, a, b, c, d = (repo.add_task(t, plan_date=DAY) for t in ("Done", "A", "B", "C", "D"))
    repo.set_task_done(done, True)
    assert repo.skipped_goals() == set()
    _block(repo, c)
    assert repo.skipped_goals() == {a, b}
    _block(repo, d, "ended_early")
    assert repo.skipped_goals() == {a, b}  # only a completed block passes goals over
    _block(repo, d)
    assert repo.skipped_goals() == {a, b, c}  # C was never ticked off
    _block(repo, b, "ended_early")
    assert repo.skipped_goals() == {a}  # worked on after all, and C follows it
    repo.reset_all()
    assert repo.skipped_goals() == set()


def test_a_block_ended_early_skips_once_its_goal_is_ticked_off(repo: Repository) -> None:
    a, b, c, d = (repo.add_task(t, plan_date=DAY) for t in "ABCD")
    _block(repo, c, "ended_early")
    assert (repo.skipped_goals(), repo.skipped_goals(ticked=True)) == (set(), {a, b})
    repo.set_task_done(c, True)
    assert (repo.skipped_goals(), repo.skipped_goals(ticked=False)) == ({a, b}, set())
    repo.set_task_done(c, False)  # an undo
    assert repo.skipped_goals() == set()
    repo.set_task_done(c, True)
    repo.place_task(b, DAY, 0)
    assert repo.skipped_goals() == {a}
    _block(repo, d, "ended_early")
    assert repo.skipped_goals() == {a}  # kept when another block follows


def test_reordering_brings_back_the_goals_from_the_one_that_moves(repo: Repository) -> None:
    a, b, c, d, e = (repo.add_task(t, plan_date=DAY) for t in "ABCDE")
    _block(repo, d)
    repo.set_task_done(d, True)
    repo.reorder_tasks([a, b, e, c, d])
    assert repo.skipped_goals() == {a, b}  # E moved, and on from there C is below it
    other = [repo.add_task(t, plan_date=NEXT) for t in "XY"]
    repo.reorder_tasks(other[::-1])
    assert repo.skipped_goals() == {a, b}  # another day
    repo.reorder_tasks([b, a, e, c, d])
    assert repo.skipped_goals() == set()


def test_abandoning_a_block_on_a_skipped_goal_leaves_everything_as_it_was(repo: Repository) -> None:
    """Started by mistake: the goals above are still skipped."""
    a, b, c, d = (repo.add_task(t, plan_date=DAY) for t in "ABCD")
    _block(repo, c)
    repo.set_task_done(c, True)
    assert repo.skipped_goals() == {a, b}
    _block(repo, a, "abandoned")
    assert repo.skipped_goals() == {a, b}
    short = repo.create_session("A", None, a, datetime(2026, 10, 14, 9), 1500)
    repo.delete_session(short)  # under a minute
    assert repo.skipped_goals() == {a, b}
    _block(repo, a)
    assert repo.skipped_goals() == set()
    repo.delete_session(repo.recent_sessions(1)[0].id)  # deleted later on: the work was done
    assert repo.skipped_goals() == set() and d


def test_an_abandoned_block_leaves_the_one_before_it_the_last(repo: Repository) -> None:
    a, b, c, d = (repo.add_task(t, plan_date=DAY) for t in "ABCD")
    _block(repo, c, "ended_early")
    _block(repo, d, "abandoned")
    repo.set_task_done(c, True)
    assert repo.skipped_goals() == {a, b}


def test_deleting_the_goal_that_was_finished_early_keeps_the_place(repo: Repository) -> None:
    a, b, c = (repo.add_task(t, plan_date=DAY) for t in "ABC")
    _block(repo, b, "ended_early")
    repo.set_task_done(b, True)
    assert repo.skipped_goals() == {a}
    repo.delete_task(b)
    assert repo.skipped_goals() == {a} and c


@pytest.mark.parametrize(("outcome", "after"), [("completed", "B"), ("ended_early", ""), ("abandoned", "")])
def test_goals_count_as_skipped_while_the_block_runs(repo: Repository, outcome: str, after: str) -> None:
    """Those that stood above when it began; later on only when it was completed."""
    a, b, c, d = (repo.add_task(t, plan_date=DAY) for t in "ABCD")
    sid = repo.create_session("C", None, c, datetime(2026, 10, 14, 9), 1500)
    assert repo.skipped_goals() == {a, b}
    repo.place_task(d, DAY, 0)
    repo.place_task(a, DAY, 2)
    assert titles(repo) == ["D", "B", "A", "C"] and repo.skipped_goals() == {b}  # the user's own order
    goal = repo.get_task(b)
    assert goal is not None
    repo.delete_task(b)
    repo.place_task(repo.restore_task(goal), DAY, 1, skipped=True)  # an undo
    assert repo.skipped_goals() == {b}
    repo.update_session(sid, outcome=outcome)
    assert "".join(t.title for t in repo.tasks_for_date(DAY) if t.id in repo.skipped_goals()) == after


def test_only_todays_blocks_on_todays_goals_skip(repo: Repository) -> None:
    _a, b = (repo.add_task(t, plan_date=DAY) for t in "AB")
    _c, d = (repo.add_task(t, plan_date=NEXT) for t in "CD")
    _block(repo, d)
    _block(repo, None)
    _block(repo, 99)
    _block(repo, b, start=datetime(2026, 10, 13, 9))
    assert repo.skipped_goals() == set()
    _block(repo, b)
    assert repo.skipped_goals()
    assert isinstance(repo.clock, FakeClock)
    repo.clock.set(datetime(2026, 10, 15, 10))
    assert repo.skipped_goals() == set()  # a new day starts afresh


def test_a_skipped_goal_that_is_moved_is_not_skipped_any_more(repo: Repository) -> None:
    a, b, c, d = (repo.add_task(t, plan_date=DAY) for t in "ABCD")
    _block(repo, c)
    repo.place_task(d, DAY, 0)
    assert repo.skipped_goals() == {a, b}  # D went past them: they didn't move
    repo.place_task(a, DAY, 1)
    repo.update_task(a, title="A2", minutes=50)
    assert repo.skipped_goals() == {a, b}  # it is there already
    repo.place_task(a, DAY, 3)
    assert repo.skipped_goals() == {b}
    repo.update_task(b, at="15:00")
    assert repo.skipped_goals() == set()


def test_other_ways_to_move_a_skipped_goal(repo: Repository) -> None:
    a, b, c = (repo.add_task(t, plan_date=DAY) for t in "ABC")
    _block(repo, c)
    repo.move_tasks_to_date([a], NEXT)
    repo.move_tasks_to_date([a], DAY)
    assert repo.skipped_goals() == {b}
    repo.reorder_tasks([b, c, a])  # an order of the user's own, even when it is the same one
    assert repo.skipped_goals() == set()


def test_an_undo_brings_a_skipped_goal_back_as_one(repo: Repository) -> None:
    a, _b, c = (repo.add_task(t, plan_date=DAY) for t in "ABC")
    _block(repo, c)
    before, goal = repo.skipped_goals(), repo.get_task(a)
    assert goal is not None
    repo.place_task(a, NEXT)
    repo.place_task(a, DAY, 0, skipped=True)
    assert repo.skipped_goals() == before
    repo.delete_task(a)
    repo.place_task(repo.restore_task(goal), DAY, 0, skipped=True)
    assert repo.skipped_goals() == before
