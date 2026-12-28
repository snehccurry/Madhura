"""What the user typed under "What if I don't?" is never lost, and never replaces what they wrote before
without a way back [P1]: whatever starts a session or a break, whatever happens to the goal meanwhile, on
a page switch and when Madhura quits."""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from test_connector import Caller
from test_p1_support import TODAY, advance, choose, focus, key, no_summary, page_of, pump, show, win_of  # noqa: F401
from test_shell_support import dispose_shell, make_shell

from madhura.context import AppContext
from madhura.ui.overlays.nudge_popup import NudgePopup
from madhura.ui.overlays.session_complete import CompletionPanel
from madhura.ui.pages.focus.idle_view import PlanCard, UpNextCard
from madhura.ui.tray import Tray

WORDS = "The client leaves"
NEXT = TODAY + timedelta(days=1)


def _card(ctx: AppContext) -> PlanCard:
    return page_of(ctx).idle_view.plan_card


def _up(ctx: AppContext) -> UpNextCard:
    return page_of(ctx).idle_view.up_next


def _add(ctx: AppContext, title: str, **fields: Any) -> int:
    goal = ctx.repo.add_task(title, 25, plan_date=TODAY, **fields)
    ctx.events.data_changed.emit("tasks")
    return goal


def _fear(ctx: AppContext, goal_id: int) -> str | None:
    goal = ctx.repo.get_task(goal_id)
    assert goal is not None
    return goal.fear


def _type_words(ctx: AppContext, words: str = WORDS) -> None:
    """Click into the words field of the plan card and type *words* over what is there."""
    edit = _card(ctx).fear_field.line_edit
    QTest.mouseClick(edit, Qt.MouseButton.LeftButton)
    assert edit.hasFocus()
    edit.selectAll()
    QTest.keyClick(edit, Qt.Key.Key_Delete)
    QTest.keyClicks(edit, words)
    assert edit.text() == words


def _shortcut(ctx: AppContext, keys: str) -> None:
    next(sc for sc in win_of(ctx).shortcuts() if sc.key().toString() == keys).activated.emit()
    pump()


def _back_to_idle(ctx: AppContext) -> None:
    """The session or break runs for a while and ends."""
    advance(ctx, 120)
    if ctx.engine.is_active:
        ctx.engine.finish()
    else:
        ctx.engine.skip_break()
    pump()
    assert str(ctx.engine.state) == "idle" and page_of(ctx).is_idle_shown()


# =========================================================================== every way to start


def _ai(ctx: AppContext, tool: str, **args: Any) -> None:
    ctx.settings.update(connector_enabled=True)
    Caller(ctx)(tool, **args)


def _break_picker(ctx: AppContext) -> None:
    QTest.mouseClick(_card(ctx).not_focus_link, Qt.MouseButton.LeftButton)
    picker = _card(ctx).break_picker()
    assert picker is not None
    QTest.mouseClick(picker[2], Qt.MouseButton.LeftButton)


def _row_enter(ctx: AppContext, goal_id: int) -> None:
    QTest.mouseClick(_up(ctx).row_for(goal_id), Qt.MouseButton.LeftButton, pos=QPoint(120, 20))
    key(_up(ctx).list, Qt.Key.Key_Return)


def _banner(ctx: AppContext) -> Any:
    view = page_of(ctx).idle_view
    view.set_nudge_banner(True)
    return view


def _plan(ctx: AppContext, goal_id: int) -> None:
    _shortcut(ctx, "Ctrl+2")
    page: Any = win_of(ctx).pages["plan"]
    page.chain.setFocus()
    page.chain.select(("goal", goal_id))
    key(page.chain, Qt.Key.Key_S)


def _reminder(ctx: AppContext, goal_id: int) -> None:
    assert ctx.goal_reminders is not None
    ctx.goal_reminders.start(goal_id)


def _strict(ctx: AppContext, act: Callable[[Any], object]) -> None:
    ctx.settings.update(nudge_mode="strict")
    act(ctx.nudges)


def _panel(ctx: AppContext, act: str) -> None:
    """The panel of the block before, still open in a corner of the screen."""
    session = ctx.repo.recent_sessions(1)[0]
    getattr(CompletionPanel(ctx, session.id), act)()


def _carry_on(ctx: AppContext) -> None:
    assert ctx.nudges is not None
    ctx.nudges._continue(ctx.repo.recent_sessions(1)[0].id)  # noqa: SLF001


def _next_block(ctx: AppContext) -> None:
    _break_picker(ctx)
    pump()
    key(page_of(ctx).active_view.next_field.line_edit, Qt.Key.Key_Return)


#: Every way a session can start, given the goal on the plan card and another one. (The tray's "Start
#: focus…" only opens the card, see below.)
SESSIONS: dict[str, Callable[[AppContext, int, int], object]] = {
    "Up next: Start on the same goal": lambda c, a, b: _up(c).row_for(a).start_button.click(),  # type: ignore[union-attr]
    "Up next: Enter on the same goal": lambda c, a, b: _row_enter(c, a),
    "Up next: Start on another goal": lambda c, a, b: _up(c).row_for(b).start_button.click(),  # type: ignore[union-attr]
    "Plan: the same goal": lambda c, a, b: _plan(c, a),
    "Plan: another goal": lambda c, a, b: _plan(c, b),
    "the nudge": lambda c, a, b: NudgePopup(c, c.nudges).primary_button.click(),
    "the nudge in the window": lambda c, a, b: _banner(c).nudge_banner.action_buttons()[0].click(),
    "the strict nudge": lambda c, a, b: _strict(c, lambda n: n.strict_lock_in("Client call", 25)),
    "the nudge: carry on with the last block": lambda c, a, b: _carry_on(c),
    "a goal reminder": lambda c, a, b: _reminder(c, a),
    "a goal reminder of another goal": lambda c, a, b: _reminder(c, b),
    "a break: Enter in Next block": lambda c, a, b: _next_block(c),
    "the summary: Start next": lambda c, a, b: _panel(c, "start_next"),
    "the summary: Keep going": lambda c, a, b: _panel(c, "keep_going"),
    "an AI app: the same goal": lambda c, a, b: _ai(c, "start_focus", goal_id=a),
    "an AI app: another goal": lambda c, a, b: _ai(c, "start_focus", goal_id=b),
    "an AI app: something else": lambda c, a, b: _ai(c, "start_focus", title="Tidy up", minutes=15),
}
#: Every way a break can start.
BREAKS: dict[str, Callable[[AppContext, int, int], object]] = {
    "the card: Not a focus block?": lambda c, a, b: _break_picker(c),
    "the nudge: In a meeting": lambda c, a, b: c.nudges.start_meeting(30),  # type: ignore[union-attr]
    "the nudge in the window: In a meeting": lambda c, a, b: _banner(c)._meeting(30),  # noqa: SLF001
    "the strict nudge: Log rest": lambda c, a, b: _strict(c, lambda n: n.strict_rest(5)),
    "the summary: Take a break": lambda c, a, b: _panel(c, "_on_primary"),
    "an AI app: a break": lambda c, a, b: _ai(c, "change_focus", action="start_break", minutes=5),
}
#: The plan card's own ways, which use the words on it.
OWN: dict[str, Callable[[AppContext], object]] = {
    "Lock in": lambda c: QTest.mouseClick(_card(c).lock_in, Qt.MouseButton.LeftButton),
    "Enter": lambda c: key(_card(c).fear_field.line_edit, Qt.Key.Key_Return),
    "Ctrl+Enter": lambda c: _shortcut(c, "Ctrl+Return"),
}


@pytest.fixture
def ready(focus: AppContext) -> AppContext:  # noqa: F811
    """The Focus page after a first block, with no check-ins in the way."""
    focus.settings.update(checkin_enabled=False)
    focus.engine.start("Warm-up", 25)
    _back_to_idle(focus)
    return focus


@pytest.mark.parametrize("way", [*SESSIONS, *BREAKS])
def test_words_for_a_goal_are_saved_whatever_starts(ready: AppContext, way: str) -> None:
    client, gym = _add(ready, "Client call", at="11:00"), _add(ready, "Gym")
    assert _card(ready).planned_task_id() == client
    _type_words(ready)
    (SESSIONS | BREAKS)[way](ready, client, gym)
    pump()
    engine = ready.engine
    assert str(engine.state) == ("break" if way in BREAKS else "focus")
    assert _fear(ready, client) == WORDS and _fear(ready, gym) is None
    if engine.planned_task_id == client:  # and this session shows them too
        session = ready.repo.get_session(engine.session_id)  # type: ignore[arg-type]
        assert session is not None and session.fear == engine.fear == WORDS
        assert WORDS in page_of(ready).active_view.fear_label.text()
    else:
        assert engine.fear is None
    _back_to_idle(ready)
    card = _card(ready)
    assert card.planned_task_id() == client and card.fear_field.text() == WORDS


@pytest.mark.parametrize("way", [*SESSIONS, *BREAKS])
def test_words_without_a_goal_stay_on_the_card_whatever_starts(ready: AppContext, way: str) -> None:
    client, gym = _add(ready, "Client call", fear="They wait"), _add(ready, "Gym")
    card = _card(ready)
    QTest.mouseClick(card.task_field.line_edit, Qt.MouseButton.LeftButton)
    card.task_field.line_edit.selectAll()
    QTest.keyClicks(card.task_field.line_edit, "Email Bob")
    card.set_minutes(45)
    _type_words(ready, "Bob is angry")
    (SESSIONS | BREAKS)[way](ready, client, gym)
    pump()
    assert str(ready.engine.state) == ("break" if way in BREAKS else "focus") and ready.engine.task != "Email Bob"
    assert _fear(ready, client) == "They wait" and _fear(ready, gym) is None
    _back_to_idle(ready)
    assert (card.task_field.text(), card.fear_field.text(), card.minutes()) == ("Email Bob", "Bob is angry", 45)
    key(card.fear_field.line_edit, Qt.Key.Key_Return)
    assert (ready.engine.task, ready.engine.fear) == ("Email Bob", "Bob is angry")
    _back_to_idle(ready)
    assert card.planned_task_id() == client and card.fear_field.text() == "They wait"


@pytest.mark.parametrize("next_block", ["Read a book", "Client call"])
def test_words_without_a_goal_wait_when_the_break_names_the_next_block(ready: AppContext, next_block: str) -> None:
    """They are about "Email Bob" and nothing else: they come back with it once the next block has run."""
    client, card = _add(ready, "Client call", fear="They wait"), _card(ready)
    card.task_field.line_edit.selectAll()
    QTest.keyClicks(card.task_field.line_edit, "Email Bob")
    _type_words(ready, "Bob is angry")
    _break_picker(ready)
    field = page_of(ready).active_view.next_field.line_edit
    field.selectAll()
    QTest.keyClicks(field, next_block)
    _back_to_idle(ready)
    own = "They wait" if next_block == "Client call" else ""
    assert (card.task_field.text(), card.fear_field.text()) == (next_block, own)
    key(card.task_field.line_edit, Qt.Key.Key_Return)
    assert (ready.engine.task, ready.engine.fear) == (next_block, own or None)
    _back_to_idle(ready)
    assert (card.task_field.text(), card.fear_field.text()) == ("Email Bob", "Bob is angry")
    key(card.fear_field.line_edit, Qt.Key.Key_Return)
    assert (ready.engine.task, ready.engine.fear) == ("Email Bob", "Bob is angry")
    _back_to_idle(ready)
    assert card.planned_task_id() == client and _fear(ready, client) == "They wait"


@pytest.mark.parametrize("words_for", ["a goal", "no goal"])
def test_words_survive_the_tray(ready: AppContext, words_for: str) -> None:
    """The window is closed to the tray, and "Start focus…" there opens the card again."""
    client, card = _add(ready, "Client call"), _card(ready)
    title = "Client call" if words_for == "a goal" else "Email Bob"
    if words_for == "no goal":
        card.task_field.line_edit.selectAll()
        QTest.keyClicks(card.task_field.line_edit, title)
    _type_words(ready)
    win_of(ready).hide()
    pump()
    assert _fear(ready, client) == (WORDS if words_for == "a goal" else None)
    tray = Tray(ready)
    tray.action("start").trigger()
    pump()
    assert (card.task_field.text(), card.fear_field.text()) == (title, WORDS)
    key(card.task_field.line_edit, Qt.Key.Key_Return)
    assert (ready.engine.task, ready.engine.fear) == (title, WORDS)
    tray.hide()


@pytest.mark.parametrize("way", OWN)
def test_the_cards_own_start_uses_the_words(ready: AppContext, way: str) -> None:
    client = _add(ready, "Client call")
    _type_words(ready)
    OWN[way](ready)
    assert ready.engine.planned_task_id == client and ready.engine.fear == WORDS == _fear(ready, client)


# =========================================================================== the goal changes under it


def test_ticking_the_goal_off_saves_the_words_and_goes_on(ready: AppContext) -> None:
    client, gym = _add(ready, "Client call"), _add(ready, "Gym", fear="My back hurts")
    card = _card(ready)
    _type_words(ready)
    QTest.mouseClick(_up(ready).row_for(client).check, Qt.MouseButton.LeftButton)  # type: ignore[union-attr]
    assert ready.repo.get_task(client).done and _fear(ready, client) == WORDS  # type: ignore[union-attr]
    assert (card.planned_task_id(), card.fear_field.text()) == (gym, "My back hurts")
    key(card.fear_field.line_edit, Qt.Key.Key_Return)
    assert ready.engine.planned_task_id == gym and _fear(ready, gym) == "My back hurts"


def test_the_card_goes_on_when_the_words_are_written(ready: AppContext) -> None:
    """An AI app renames the goal and puts another one first in the middle of a sentence."""
    client, card = _add(ready, "Client call"), _card(ready)
    _type_words(ready, "The client")
    _ai(ready, "change_goal", id=client, title="Call the client")
    urgent = _add(ready, "Urgent")
    _ai(ready, "order_goals", ids=[urgent, client])
    assert ready.nudges is not None and ready.nudges.first_task().id == urgent  # type: ignore[union-attr]
    assert (card.task_field.text(), card.fear_field.text()) == ("Call the client", "The client")
    QTest.keyClicks(card.fear_field.line_edit, " leaves")
    QTest.mouseClick(_up(ready).add_field.line_edit, Qt.MouseButton.LeftButton)
    assert _fear(ready, client) == WORDS and _fear(ready, urgent) is None
    assert (card.planned_task_id(), card.fear_field.text()) == (urgent, "")


@pytest.mark.parametrize("change", ["done", "tomorrow", "a new day"])
def test_the_card_waits_for_the_end_of_the_sentence(ready: AppContext, change: str) -> None:
    """The goal is finished or moved while its words are typed: the rest doesn't land in the next goal."""
    client, card = _add(ready, "Client call"), _card(ready)
    after = ready.repo.add_task("Gym", 25, plan_date=NEXT if change == "a new day" else TODAY, fear="My back hurts")
    _type_words(ready, "The client")
    if change == "done":
        _ai(ready, "change_goal", id=client, done=True)
    elif change == "tomorrow":
        _ai(ready, "change_goal", id=client, date="tomorrow")
    else:
        ready.clock.advance(24 * 3600)  # type: ignore[attr-defined]
        ready.day_watcher.check()  # type: ignore[union-attr]
    QTest.keyClicks(QApplication.focusWidget(), " leaves")
    assert (card.task_field.text(), card.fear_field.text()) == ("Client call", WORDS)
    if change == "done":
        key(card.fear_field.line_edit, Qt.Key.Key_Return)  # nothing to start any more: it only saves
        assert not ready.engine.is_active
    else:
        QTest.mouseClick(_up(ready).add_field.line_edit, Qt.MouseButton.LeftButton)
    assert (_fear(ready, client), _fear(ready, after)) == (WORDS, "My back hurts")
    assert (card.planned_task_id(), card.fear_field.text()) == (after, "My back hurts")


@pytest.mark.parametrize("others", [0, 1])
def test_words_come_back_with_a_deleted_goal(ready: AppContext, others: int) -> None:
    client, card, up = _add(ready, "Client call"), _card(ready), _up(ready)
    for i in range(others):
        _add(ready, f"Other {i}")
    _type_words(ready)
    QTest.mouseClick(up.row_for(client), Qt.MouseButton.LeftButton, pos=QPoint(120, 20))
    key(up.list, Qt.Key.Key_Delete)
    assert ready.repo.get_task(client) is None and card.fear_field.text() == ""
    assert card.task_field.text() == ("Other 0" if others else "")
    win_of(ready).toasts.trigger_action()
    assert (card.planned_task_id(), card.fear_field.text()) == (client, WORDS)


def test_an_ai_app_deletes_the_goal_in_the_middle_of_a_sentence(ready: AppContext) -> None:
    """Nothing to save them to: they stay on the card, with the name they were written for."""
    client, gym, card = _add(ready, "Client call"), _add(ready, "Gym"), _card(ready)
    _type_words(ready)
    _ai(ready, "delete_goal", id=client)
    for _ in range(2):
        assert (card.task_field.text(), card.fear_field.text()) == ("Client call", WORDS)
        _break_picker(ready)
        _back_to_idle(ready)
    QTest.mouseClick(card.fear_field.line_edit, Qt.MouseButton.LeftButton)
    key(card.fear_field.line_edit, Qt.Key.Key_Escape)
    ready.events.data_changed.emit("tasks")
    assert card.planned_task_id() == gym


def test_only_esc_throws_the_words_away(ready: AppContext) -> None:
    client, card = _add(ready, "Client call", fear="They wait"), _card(ready)
    _type_words(ready)
    key(card.fear_field.line_edit, Qt.Key.Key_Escape)
    assert card.fear_field.text() == "They wait"
    _shortcut(ready, "Ctrl+2")
    assert _fear(ready, client) == "They wait"


def _toast(ctx: AppContext) -> str:
    return win_of(ctx).toasts.text()


@pytest.mark.parametrize("way", ["another page", "an AI app", "quitting the row's field"])
def test_an_emptied_field_removes_nothing_by_itself(ready: AppContext, way: str) -> None:
    """The user has selected the old words to write them anew when something comes in between."""
    client, card = _add(ready, "Client call", fear="They wait"), _card(ready)
    if way == "quitting the row's field":
        _open_field(ready, client, "")
        QTest.mouseClick(page_of(ready).idle_view.header, Qt.MouseButton.LeftButton)
        pump()
        assert _up(ready).fear_editor() is None
    else:
        _type_words(ready, "")
        _shortcut(ready, "Ctrl+2") if way == "another page" else _ai(ready, "start_focus", title="Tidy up")
    assert _fear(ready, client) == "They wait" == card.fear_field.text() and _toast(ready) in ("", "Claude started “Tidy up”")


def test_an_emptied_field_removes_the_words_when_it_is_entered(ready: AppContext) -> None:
    client = _add(ready, "Client call", fear="They wait")
    _open_field(ready, client, "")
    key(_up(ready).fear_editor().line_edit, Qt.Key.Key_Return)  # type: ignore[union-attr]
    assert _fear(ready, client) is None
    ready.repo.update_task(client, fear="They wait")
    ready.events.data_changed.emit("tasks")
    _type_words(ready, "")
    key(_card(ready).fear_field.line_edit, Qt.Key.Key_Return)
    assert _fear(ready, client) is None and ready.engine.fear is None


@pytest.mark.parametrize("field", ["the card", "the row"])
@pytest.mark.parametrize("way", ["another page", "an AI app starts it"])
def test_older_words_that_were_replaced_can_be_put_back(ready: AppContext, field: str, way: str) -> None:
    """ "I los" is as far as the user got: the note shows the old sentence, and Undo restores it."""
    client = _add(ready, "Client call", fear="They wait")
    _type_words(ready, "I los") if field == "the card" else _open_field(ready, client, "I los")
    _shortcut(ready, "Ctrl+2") if way == "another page" else _ai(ready, "start_focus", goal_id=client)
    pump()
    assert _fear(ready, client) == "I los"
    toasts = win_of(ready).toasts
    if way != "another page":
        assert ready.engine.fear == "I los"
        while "New words" not in toasts.text():  # what the AI app did is said first or after it
            assert toasts.is_showing()
            toasts.dismiss()
    assert toasts.text() == "New words saved for ‘Client call’. Before: “They wait”"
    ready.window.show_toast("Something else")  # type: ignore[union-attr]
    toasts.dismiss()
    assert toasts.action_text() == "Undo"  # it comes back, with its Undo
    toasts.trigger_action()
    assert _fear(ready, client) == "They wait"
    assert ready.engine.fear == ("They wait" if way != "another page" else None)


@pytest.mark.parametrize("gone", ["hidden", "minimised"])
def test_the_note_waits_until_the_window_is_back(ready: AppContext, gone: str) -> None:
    """A session starts and Madhura shrinks to its mini timer before anybody could read the note."""
    client, gym = _add(ready, "Client call", fear="They wait"), _add(ready, "Gym")
    _type_words(ready, "I los")
    _up(ready).row_for(gym).start_button.click()  # type: ignore[union-attr]
    window, toasts = win_of(ready), win_of(ready).toasts
    assert "They wait" in toasts.text()
    toasts._timer.setInterval(50)  # noqa: SLF001
    window.hide() if gone == "hidden" else window.showMinimized()
    assert toasts.is_held()
    QTest.qWait(150)
    assert "They wait" in toasts.text()
    assert window.flush_toasts() == ["New words saved for ‘Client call’. Before: “They wait”"]  # nor is it read
    window.showNormal()
    pump()
    assert not toasts.is_held()
    toasts.trigger_action()
    assert _fear(ready, client) == "They wait"


def test_undo_goes_back_to_what_was_written_on_purpose(ready: AppContext) -> None:
    """Interrupted twice: still one note, with the last words the user entered."""
    client, toasts = _add(ready, "Client call", fear="They wait"), win_of(ready).toasts
    for words in ("I los", "I lose them"):
        _type_words(ready, words)
        _shortcut(ready, "Ctrl+2")
        _shortcut(ready, "Ctrl+1")
    assert _fear(ready, client) == "I lose them" and "Before: “They wait”" in toasts.text()
    toasts.trigger_action()
    assert _fear(ready, client) == "They wait" and not toasts.is_showing()


def test_a_reset_takes_the_notes_with_it(ready: AppContext) -> None:
    """Undo would write the old words on the first goal of the new start."""
    _add(ready, "Client call", fear="They wait")
    _type_words(ready, "I los")
    window = win_of(ready)
    window.show_page("settings")
    assert "They wait" in window.toasts.text()
    assert window.page("settings").reset_all_data()
    assert window.toasts.text() == "All data was reset. A backup was saved first."
    window.toasts.dismiss()
    assert not window.toasts.is_showing() and window.flush_toasts() == []
    assert not ready.repo.kv_get("plan_card_words")


def test_undo_of_a_goal_that_is_gone_says_so(ready: AppContext) -> None:
    client, toasts = _add(ready, "Client call", fear="They wait"), win_of(ready).toasts
    _type_words(ready, "I los")
    _shortcut(ready, "Ctrl+2")
    ready.repo.delete_task(client)
    toasts.trigger_action()
    assert toasts.text() == "‘Client call’ was deleted. You had written: “They wait”"


@pytest.mark.parametrize("end", ["abandon", "finish"])
def test_a_block_that_was_too_short_gives_its_words_back(ready: AppContext, end: str) -> None:
    card = _card(ready)
    card.task_field.line_edit.selectAll()
    QTest.keyClicks(card.task_field.line_edit, "Email Bob")
    _type_words(ready, "Bob is angry")
    for seconds, kept in ((20, True), (90, False)):
        key(card.fear_field.line_edit, Qt.Key.Key_Return)
        assert ready.engine.fear == "Bob is angry"
        advance(ready, seconds)
        getattr(ready.engine, end)()
        pump()
        assert (card.task_field.text(), card.fear_field.text()) == (("Email Bob", "Bob is angry") if kept else ("", ""))
    assert ready.repo.fear_for_title("Email Bob") == "Bob is angry"


@pytest.mark.parametrize("typed", ["x", ""])
def test_words_of_a_goal_the_card_did_not_show_are_not_replaced(ready: AppContext, typed: str) -> None:
    """Only the title that was typed matches a goal further down."""
    _add(ready, "Client call")
    gym, card = _add(ready, "Gym", fear="My back hurts"), _card(ready)
    card.task_field.line_edit.selectAll()
    QTest.keyClicks(card.task_field.line_edit, "Gym")
    _type_words(ready, "x")
    if not typed:
        QTest.keyClick(card.fear_field.line_edit, Qt.Key.Key_Backspace)
    key(card.fear_field.line_edit, Qt.Key.Key_Return)
    assert ready.engine.planned_task_id == gym
    assert _fear(ready, gym) == ready.engine.fear == (typed or "My back hurts")
    if typed:
        assert "Before: “My back hurts”" in _toast(ready)
        win_of(ready).toasts.trigger_action()
        assert _fear(ready, gym) == ready.engine.fear == "My back hurts"


def test_esc_lets_the_card_go_on_when_its_goal_is_done(ready: AppContext) -> None:
    client, gym = _add(ready, "Client call"), _add(ready, "Gym")
    _type_words(ready)
    _ai(ready, "change_goal", id=client, done=True)
    assert _card(ready).task_field.text() == "Client call"
    key(_card(ready).fear_field.line_edit, Qt.Key.Key_Escape)
    assert _card(ready).planned_task_id() == gym and _fear(ready, client) is None


def test_words_on_the_card_are_safe_a_moment_after_the_last_key(ready: AppContext) -> None:
    """For a crash: nothing else was clicked or left."""
    _add(ready, "Client call")
    _card(ready)._keep_timer.setInterval(20)  # noqa: SLF001
    _type_words(ready)
    QTest.qWait(80)
    assert ready.repo.kv_get("plan_card_words")[0]["words"] == WORDS  # type: ignore[index]


def test_words_added_to_a_goal_named_as_the_next_block_are_saved(ready: AppContext) -> None:
    client, card = _add(ready, "Client call", fear="They wait"), _card(ready)
    _break_picker(ready)
    field = page_of(ready).active_view.next_field.line_edit
    field.selectAll()
    QTest.keyClicks(field, "Client call")
    _back_to_idle(ready)
    assert card.fear_field.text() == "They wait"
    _type_words(ready, "They wait and leave")
    _shortcut(ready, "Ctrl+2")
    assert _fear(ready, client) == "They wait and leave"


@pytest.mark.parametrize("field", ["the card", "the row"])
def test_words_that_are_entered_need_no_note(ready: AppContext, field: str) -> None:
    client = _add(ready, "Client call", fear="They wait")
    if field == "the card":
        _type_words(ready)
        key(_card(ready).fear_field.line_edit, Qt.Key.Key_Return)
    else:
        _open_field(ready, client)
        key(_up(ready).fear_editor().line_edit, Qt.Key.Key_Return)  # type: ignore[union-attr]
    assert _fear(ready, client) == WORDS and _toast(ready) == ""


@pytest.mark.parametrize("busy", ["the title", "an empty spot", "Custom length"])
def test_words_typed_first_are_for_the_title_that_follows(ready: AppContext, busy: str) -> None:
    """The user stays on the card: the goal that was there keeps its own words."""
    client, card = _add(ready, "Client call", fear="They wait"), _card(ready)
    _type_words(ready, "Bob is angry")
    if busy == "an empty spot":
        QTest.mouseClick(page_of(ready).idle_view.header, Qt.MouseButton.LeftButton)
    elif busy == "Custom length":
        card.open_custom_duration()
        assert card.custom_popover() is not None
        card.custom_popover().dismiss()  # type: ignore[union-attr]
    pump()
    assert _fear(ready, client) == "They wait"
    card.task_field.line_edit.selectAll()
    QTest.keyClicks(card.task_field.line_edit, "Email Bob")
    key(card.task_field.line_edit, Qt.Key.Key_Return)
    assert (ready.engine.task, ready.engine.fear) == ("Email Bob", "Bob is angry") and _fear(ready, client) == "They wait"


def test_minimising_leaves_everything_open(ready: AppContext) -> None:
    client = _add(ready, "Client call", fear="They wait")
    _open_field(ready, client, "I los")
    win_of(ready).showMinimized()
    pump()
    win_of(ready).showNormal()
    pump()
    field = _up(ready).fear_editor()
    assert field is not None and field.text() == "I los" and _fear(ready, client) == "They wait"


# =========================================================================== Up next's own field


def _open_field(ctx: AppContext, goal_id: int, words: str = WORDS) -> None:
    """⋯ → What if I don't?…, and type *words* over what is there."""
    _up(ctx).open_menu(goal_id)
    choose("What if I don't?…")
    field = _up(ctx).fear_editor()
    assert field is not None and field.line_edit.hasFocus()
    field.line_edit.selectAll()
    QTest.keyClick(field.line_edit, Qt.Key.Key_Delete)
    QTest.keyClicks(field.line_edit, words)


#: Every way the field of an Up next row can close, except Esc.
CLOSINGS: dict[str, Callable[[AppContext, int], object]] = {
    "Enter": lambda c, a: key(_up(c).fear_editor().line_edit, Qt.Key.Key_Return),  # type: ignore[union-attr]
    "a click elsewhere": lambda c, a: QTest.mouseClick(page_of(c).idle_view.header, Qt.MouseButton.LeftButton),
    "another page": lambda c, a: _shortcut(c, "Ctrl+2"),
    "another day": lambda c, a: _ai(c, "change_goal", id=a, date="tomorrow"),
    "an AI app starts the goal": lambda c, a: _ai(c, "start_focus", goal_id=a),
    "an AI app starts something else": lambda c, a: _ai(c, "start_focus", title="Tidy up"),
    "a break": lambda c, a: _ai(c, "change_focus", action="start_break", minutes=5),
}


@pytest.mark.parametrize("closing", CLOSINGS)
def test_the_field_of_a_row_saves_however_it_closes(ready: AppContext, closing: str) -> None:
    _add(ready, "Gym")
    client = _add(ready, "Client call")
    _open_field(ready, client)
    CLOSINGS[closing](ready, client)
    pump()
    assert _up(ready).fear_editor() is None and _fear(ready, client) == WORDS
    if ready.engine.is_active:
        assert ready.engine.fear == (WORDS if ready.engine.planned_task_id == client else None)
        focused = QApplication.focusWidget()
        assert focused is None or not page_of(ready).active_view.isAncestorOf(focused)  # Space would press it
    rows = [w for w in _up(ready).list.children() if hasattr(w, "task") and not w.isHidden()]  # type: ignore[attr-defined]
    page_of(ready).idle_view.refresh()
    assert len(rows) <= len(ready.repo.tasks_for_date(TODAY))  # no row twice


def test_esc_closes_the_field_of_a_row_without_saving(ready: AppContext) -> None:
    client = _add(ready, "Client call")
    _open_field(ready, client)
    QTest.keyClick(_up(ready).fear_editor().line_edit, Qt.Key.Key_Escape)  # type: ignore[union-attr]
    assert _up(ready).fear_editor() is None and _fear(ready, client) is None


def test_an_ai_app_deletes_the_goal_while_its_words_are_typed(ready: AppContext) -> None:
    said: list[tuple[str, str]] = []
    ready.events.toast.connect(lambda text, kind: said.append((text, kind)))
    client = _add(ready, "Client call")
    _open_field(ready, client)
    _ai(ready, "delete_goal", id=client)
    assert (f"‘Client call’ was deleted. You had written: “{WORDS}”", "words") in said


# =========================================================================== the card at the start, and quitting


@pytest.fixture
def restart(qapp: QApplication, data_dir: Path, fake_clock: Any, no_summary: list[Any]) -> Any:  # noqa: F811
    """Quits Madhura and starts it again: ``restart(ctx)`` → the new context."""
    running: list[AppContext] = []

    def run(before: AppContext | None = None) -> AppContext:
        if before is not None:
            dispose_shell(before, qapp)
            running.remove(before)
        ctx = make_shell(qapp, data_dir, fake_clock)
        ctx.settings.update(after_start="stay", time_format="24h", checkin_enabled=False)
        show(ctx)
        running.append(ctx)
        return ctx

    yield run
    for ctx in running:
        dispose_shell(ctx, qapp)


def test_the_card_offers_the_next_goal_after_a_start(restart: Any) -> None:
    ctx = restart()
    assert _card(ctx).task_field.text() == ""
    first = _up(ctx).add_task("Write", 45)
    assert (_card(ctx).planned_task_id(), _card(ctx).minutes()) == (first, 45)  # the first goal of a new user
    second = _up(ctx).add_task("Call", 15)
    ctx = restart(ctx)
    assert (_card(ctx).planned_task_id(), _card(ctx).task_field.text(), _card(ctx).minutes()) == (first, "Write", 45)
    _up(ctx).toggle_done(first)
    assert _card(ctx).planned_task_id() == second


def test_quitting_saves_the_words_of_a_goal(restart: Any) -> None:
    ctx = restart()
    client, other = _add(ctx, "Client call"), _add(ctx, "Gym")
    _type_words(ctx)
    ctx = restart(ctx)
    assert _fear(ctx, client) == WORDS == _card(ctx).fear_field.text()
    _open_field(ctx, other)
    ctx = restart(ctx)
    assert _fear(ctx, other) == WORDS


def test_quitting_with_the_goal_form_open_keeps_the_words(restart: Any) -> None:
    ctx = restart()
    client = _add(ctx, "Client call", fear="Old words")
    plan: Any = win_of(ctx).pages["plan"]
    sheet = plan.edit_goal(client)
    sheet.title_field.set_text("Not saved")
    sheet.fear_field.line_edit.selectAll()
    QTest.keyClicks(sheet.fear_field.line_edit, WORDS)
    ctx = restart(ctx)
    goal = ctx.repo.get_task(client)
    assert goal is not None and (goal.title, goal.fear) == ("Client call", WORDS)
    sheet = win_of(ctx).pages["plan"].new_goal(NEXT)  # type: ignore[attr-defined]
    QTest.keyClicks(sheet.title_field.line_edit, "Email Bob")
    QTest.keyClicks(sheet.fear_field.line_edit, "Bob is angry")
    ctx = restart(ctx)
    assert (_card(ctx).task_field.text(), _card(ctx).fear_field.text()) == ("Email Bob", "Bob is angry")
    assert ctx.repo.tasks_for_date(NEXT) == []  # a form that wasn't saved makes no goal


def test_words_without_a_goal_are_there_again_after_quitting(restart: Any) -> None:
    ctx = restart()
    client = _add(ctx, "Client call")
    for _ in range(2):
        QTest.mouseClick(_card(ctx).task_field.line_edit, Qt.MouseButton.LeftButton)
        _card(ctx).task_field.line_edit.selectAll()
        QTest.keyClicks(_card(ctx).task_field.line_edit, "Email Bob")
        _card(ctx).set_minutes(35)
        _type_words(ctx, "Bob is angry")
        ctx = restart(restart(ctx))
        card = _card(ctx)
        assert (card.task_field.text(), card.fear_field.text(), card.minutes()) == ("Email Bob", "Bob is angry", 35)
        key(card.task_field.line_edit, Qt.Key.Key_Return)
        assert (ctx.engine.task, ctx.engine.fear) == ("Email Bob", "Bob is angry")
        _back_to_idle(ctx)
        ctx = restart(ctx)  # used: the next goal is offered again
        assert (_card(ctx).planned_task_id(), _card(ctx).fear_field.text()) == (client, "")


def test_resetting_all_data_also_clears_the_card(restart: Any) -> None:
    ctx = restart()
    QTest.keyClicks(_card(ctx).task_field.line_edit, "Email Bob")
    _type_words(ctx, "Bob is angry")
    _shortcut(ctx, "Ctrl+5")
    assert win_of(ctx).pages["settings"].reset_all_data()  # type: ignore[attr-defined]
    ctx = restart(ctx)
    assert _card(ctx).task_field.text() == _card(ctx).fear_field.text() == ""
