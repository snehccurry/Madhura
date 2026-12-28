"""The order of a day's goals, clashes, and goals typed in one line (madhura.core.chain/goal_text)."""

from __future__ import annotations

import itertools
from datetime import date, datetime

import pytest

from madhura.core import chain
from madhura.core.goal_text import QuickGoal, parse_goal
from madhura.core.models import PlannedTask

DAY = date(2026, 10, 14)


def goal(gid: int, at: str | None = None, minutes: int = 30, done: bool = False) -> PlannedTask:
    created = datetime(2026, 10, 13, 9, 0)
    return PlannedTask(gid, f"g{gid}", None, minutes, DAY, 0, done, created, at=at)


def ids(goals: list[PlannedTask]) -> list[int]:
    return [g.id for g in goals]


# --------------------------------------------------------------------------- order


def test_goals_without_a_time_keep_their_order() -> None:
    assert ids(chain.order([goal(3), goal(1), goal(2)])) == [3, 1, 2]


def test_times_in_order_leave_everything_alone() -> None:
    goals = [goal(1), goal(2, "09:00"), goal(3), goal(4), goal(5, "11:00"), goal(6)]
    assert ids(chain.order(goals)) == [1, 2, 3, 4, 5, 6]


def test_a_time_added_last_lands_before_the_first_later_one() -> None:
    goals = [goal(1, "09:00"), goal(2), goal(3, "15:00"), goal(4), goal(5, "10:00")]
    assert ids(chain.order(goals)) == [1, 2, 5, 3, 4]


def test_the_day_starts_at_the_day_start_hour() -> None:
    goals = [goal(1, "01:00"), goal(2, "23:00"), goal(3, "09:00")]
    assert ids(chain.order(goals, 4)) == [3, 2, 1]
    assert ids(chain.order(goals, 0)) == [1, 3, 2]
    assert chain.day_minute("04:00", 4) == 0
    assert chain.day_minute("03:59", 4) == 24 * 60 - 1


def test_order_is_stable_and_always_in_time_order() -> None:
    base = [goal(1, "09:00"), goal(2), goal(3, "08:00"), goal(4, "12:00"), goal(5)]
    for perm in itertools.permutations(base):
        once = chain.order(perm)
        times = [chain.day_minute(g.at) for g in once if g.at]
        assert times == sorted(times)
        assert ids(chain.order(once)) == ids(once)
        assert [g.id for g in once if not g.at] == [g.id for g in perm if not g.at]


def test_slot_puts_a_goal_without_a_time_exactly_there() -> None:
    day = [goal(1, "09:00"), goal(2), goal(3, "15:00")]
    assert [chain.slot(day, None, i) for i in range(-1, 5)] == [0, 0, 1, 2, 3, 3]
    assert chain.slot(day, None) == 3


def test_slot_keeps_a_timed_goal_between_its_neighbours() -> None:
    day = [goal(1, "09:00"), goal(2), goal(3), goal(4, "15:00"), goal(5)]
    assert [chain.slot(day, "10:00", i) for i in range(6)] == [1, 1, 2, 3, 3, 3]
    assert chain.slot(day, "16:00", 0) == 4
    assert chain.slot(day, "08:00", 5) == 0
    assert chain.slot(day, "09:00", 0) == 1  # same time: after the one already there


def test_a_time_that_can_not_be_read_counts_as_none() -> None:
    assert chain.day_minute("25:00") is None
    assert chain.day_minute("soon") is None
    assert ids(chain.order([goal(1, "09:00"), goal(2, "soon")])) == [1, 2]


# --------------------------------------------------------------------------- due, clashes, next


def test_due_at_after_midnight_is_the_next_date() -> None:
    assert chain.due_at(goal(1, "15:00"), 4) == datetime(2026, 10, 14, 15, 0)
    assert chain.due_at(goal(1, "01:30"), 4) == datetime(2026, 10, 15, 1, 30)
    assert chain.due_at(goal(1, "01:30"), 0) == datetime(2026, 10, 14, 1, 30)
    assert chain.due_at(goal(1)) is None


def test_clashes_only_when_times_really_overlap() -> None:
    a, b, c = goal(1, "09:00", 60), goal(2, "10:00", 30), goal(3, "10:15", 30)
    assert chain.clashes([a, b]) == {}
    assert chain.clashes([a, b, c]) == {3: b}


def test_clash_with_a_long_goal_that_spans_others() -> None:
    long, short, late = goal(1, "09:00", 180), goal(2, "09:30", 15), goal(3, "11:00", 30)
    found = chain.clashes([long, short, late])
    assert found == {2: long, 3: long}


def test_finished_goals_and_goals_without_a_time_never_clash() -> None:
    assert chain.clashes([goal(1, "09:00", 60, done=True), goal(2, "09:30"), goal(3)]) == {}


def test_clash_across_midnight() -> None:
    assert set(chain.clashes([goal(1, "23:30", 60), goal(2, "00:15")], 4)) == {2}


def test_planned_minutes_counts_everything() -> None:
    assert chain.planned_minutes([goal(1, None, 25), goal(2, None, 50, done=True)]) == 75


def test_next_goal_is_the_first_one_that_was_not_skipped() -> None:
    day = [goal(1), goal(2, done=True), goal(3), goal(4)]
    assert chain.next_goal(day).id == 1  # type: ignore[union-attr]
    assert chain.next_goal(day, {1}).id == 3  # type: ignore[union-attr]
    assert chain.next_goal(day, {1, 3, 4}).id == 1  # type: ignore[union-attr]  # only skipped ones are left
    assert chain.next_goal(day, {99}).id == 1  # type: ignore[union-attr]
    assert chain.next_goal([goal(1, done=True)]) is None


def test_next_goal_is_never_the_one_being_worked_on() -> None:
    day = [goal(1), goal(2), goal(3)]
    assert chain.next_goal(day, busy_id=1).id == 2  # type: ignore[union-attr]
    assert chain.next_goal(day, {1}, busy_id=2).id == 3  # type: ignore[union-attr]
    assert chain.next_goal(day, {1}, busy_id=1).id == 2  # type: ignore[union-attr]
    assert chain.next_goal([goal(1)], busy_id=1) is None


def test_open_above_are_the_unfinished_goals_higher_up() -> None:
    day = [goal(1), goal(2, done=True), goal(3), goal(4)]
    assert chain.open_above(day, 4) == {1, 3} and chain.open_above(day, 1) == set()
    assert chain.open_above(day, 99) == set() and chain.open_above(day, None) == set()


# --------------------------------------------------------------------------- one typed line


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Call Riya 15:00 30m", QuickGoal("Call Riya", "15:00", 30)),
        ("Call Riya at 3pm for 30 min", QuickGoal("Call Riya", "15:00", 30)),
        ("9:05 stand up", QuickGoal("stand up", "09:05")),
        ("Gym 6:30 pm 1h", QuickGoal("Gym", "18:30", 60)),
        ("Gym 12am", QuickGoal("Gym", "00:00")),
        ("Lunch 12 pm", QuickGoal("Lunch", "12:00")),
        ("Write intro 1h30", QuickGoal("Write intro", None, 90)),
        ("Write intro 1h 30m", QuickGoal("Write intro", None, 90)),
        ("Write intro 1.5 hours", QuickGoal("Write intro", None, 90)),
        ("Review 15:00-15:45", QuickGoal("Review", "15:00", 45)),
        ("Review 3pm to 4pm", QuickGoal("Review", "15:00", 60)),
        ("Night shift 23:30-00:30", QuickGoal("Night shift", "23:30", 60)),
        ("Lunch with Riya", QuickGoal("Lunch", person="Riya")),
        ("Lunch with Riya Sen 13:00", QuickGoal("Lunch", "13:00", person="Riya Sen")),
        ("Talk with Riya about rent", QuickGoal("Talk with Riya about rent", person="Riya")),
        ("Plan trip @Leo", QuickGoal("Plan trip", person="Leo")),
        ("Draft chapter 2 #Thesis 50m", QuickGoal("Draft chapter 2", None, 50, project="Thesis")),
        ("  Read   a book ", QuickGoal("Read a book")),
        ("", QuickGoal("")),
    ],
)
def test_what_a_line_means(text: str, expected: QuickGoal) -> None:
    assert parse_goal(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "Read 10 pages",
        "Chapter 3",
        "Win 3:2",
        "Ratio 16:9 mockup",
        "Version 1.30",
        "Swim 500m",
        "Walk 100 m",
        "Issue #42",
        "Deal with emails",
        "Move call 15:00 or 16:00",
        "Either 30m or 45m",
        "Cook 25:00",
        "Buy 2 hammers",
        "ABC-15:00",
    ],
)
def test_words_that_are_not_clear_stay_in_the_title(text: str) -> None:
    assert parse_goal(text) == QuickGoal(text)


def test_people_already_in_use_are_recognised() -> None:
    people = ["Riya", "Riya Sen", "Leo"]
    assert parse_goal("Call Riya 15:00", people) == QuickGoal("Call Riya", "15:00", person="Riya")
    assert parse_goal("Call Riya Sen", people).person == "Riya Sen"
    assert parse_goal("lunch with leo", people) == QuickGoal("lunch", person="Leo")
    assert parse_goal("Trip @riya sen", people) == QuickGoal("Trip", person="Riya Sen")
    assert parse_goal("Call Riyaz", people).person is None
    assert parse_goal("Feed leopards", people).person is None


@pytest.mark.parametrize(
    ("text", "title", "person"),
    [
        ("Buy gift for @Riya's birthday", "Buy gift for Riya's birthday", "Riya"),
        ("Buy gift for @Zoë’s birthday", "Buy gift for Zoë’s birthday", "Zoë"),
        ("Call @Riya, then Sam", "Call Riya, then Sam", "Riya"),
        ("Call @Sam, then Riya", "Call Sam, then Riya", "Sam"),
        ("Talk to @Sam about rent", "Talk to Sam about rent", "Sam"),
        ("Ask @riya sen for the keys", "Ask riya sen for the keys", "Riya Sen"),
        ("Meet @Dr. Rao", "Meet", "Dr. Rao"),
        ("Meet @Dr. Rao about the scan", "Meet Dr. Rao about the scan", "Dr. Rao"),
        ("Lunch with Dr. Rao", "Lunch", "Dr. Rao"),
        ("Dinner @Sam!", "Dinner", "Sam"),
        ("Dinner @O'Neil", "Dinner", "O'Neil"),
        ("Go to @Riya's", "Go to Riya's", "Riya"),
        ("@Riya lunch 13:00", "lunch", "Riya"),
        ("13:00 @riya sen lunch", "lunch", "Riya Sen"),
        ("@Riya send the invoice", "send the invoice", "Riya"),
        ("@Riya's birthday", "Riya's birthday", "Riya"),
        ("@Riya, then Sam", "Riya, then Sam", "Riya"),
        ("@Riya and Sam lunch", "Riya and Sam lunch", "Riya"),
        ("@Riya & Sam lunch", "Riya & Sam lunch", "Riya"),
        ("@Riya + Sam lunch", "Riya + Sam lunch", "Riya"),
        ("@Riya / Sam lunch", "Riya / Sam lunch", "Riya"),
        ("@Riya or Sam lunch", "Riya or Sam lunch", "Riya"),
        ("@Riya @Sam lunch", "Riya @Sam lunch", "Riya"),
        ("@Riya is coming at 15:00", "Riya is coming", "Riya"),
        ("@Zoë Kaya lunch 13:00", "Zoë Kaya lunch", "Zoë"),
        ("@Riya order cake", "order cake", "Riya"),
        ("@Riya issue 12", "issue 12", "Riya"),
        ("@Riya Lunch 13:00", "Riya Lunch", "Riya"),
        ("@Riya Sen Gupta 13:00", "Gupta", "Riya Sen"),
        ("@Riya PR review", "PR review", "Riya"),
        ("@Riya Sen Lunch with the team", "Lunch with the team", "Riya Sen"),
        ("@Zoë Kaya 13:00", "Zoë Kaya", "Zoë"),
        ("@Riya with Sam lunch", "Riya with Sam lunch", "Riya"),
        ("@Riya isn't coming", "Riya isn't coming", "Riya"),
    ],
)
def test_a_name_inside_a_sentence_leaves_the_sentence_whole(text: str, title: str, person: str) -> None:
    goal = parse_goal(text, ["Riya", "Riya Sen"])
    assert (goal.title, goal.person) == (title, person)


def test_a_part_can_be_turned_off_and_its_words_stay() -> None:
    line = "Call Riya 15:00 30m"
    assert parse_goal(line, ["Riya"], ignore={"at"}) == QuickGoal("Call Riya 15:00", None, 30, "Riya")
    assert parse_goal(line, ["Riya"], ignore={"minutes"}) == QuickGoal("Call Riya 30m", "15:00", None, "Riya")
    assert parse_goal(line, ["Riya"], ignore={"person"}).person is None
    assert parse_goal(line, ["Riya"]).found() == ("at", "minutes", "person")


def test_a_line_of_only_details_has_no_title() -> None:
    assert parse_goal("15:00 30m") == QuickGoal("", "15:00", 30)
    assert parse_goal("with Riya").title == "with Riya"
