"""The connector's tools (``services.connector``) against a running app on the fake clock."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from test_o_support import advance, octx  # noqa: F401
from test_shell_support import shell, tray_shell  # noqa: F401

from madhura.connector import catalog, link
from madhura.context import AppContext
from madhura.services.connector import SWITCHED_OFF, ConnectorService, client_label

HAIR = "I'll lose hair"


class Caller:
    """Calls tools the way the pipe does (JSON text both ways)."""

    def __init__(self, ctx: AppContext) -> None:
        self.ctx = ctx
        self.service = ConnectorService(ctx)
        self.toasts: list[str] = []
        ctx.events.toast.connect(lambda text, _kind: self.toasts.append(text))

    def raw(self, tool: str, **args: Any) -> dict[str, Any]:
        request = {"tool": tool, "arguments": args, "client": "claude-ai"}
        return json.loads(self.service.handle(json.dumps(request)))

    def __call__(self, tool: str, **args: Any) -> Any:
        reply = self.raw(tool, **args)
        assert reply["ok"], reply
        return reply["result"]

    def refused(self, tool: str, **args: Any) -> str:
        reply = self.raw(tool, **args)
        assert not reply["ok"], reply
        return reply["error"]


@pytest.fixture
def ai(octx: AppContext) -> Caller:  # noqa: F811
    octx.settings.update(connector_enabled=True)
    return Caller(octx)


# --------------------------------------------------------------------------- a session over a night


def test_a_session_over_a_night_is_one_session_for_the_ai_app(ai: Caller) -> None:
    ctx = ai.ctx
    goal = ai("add_goals", goals=[{"title": "Write", "minutes": 60}])["added"][0]["id"]
    ai("set_what_if_i_dont", **{"for": "goal", "id": goal, "words": HAIR, "said_by_the_user": True})
    ai("start_focus", goal_id=goal)
    advance(ctx, 50 * 60, 30)
    ctx.clock.advance(20 * 3600)  # type: ignore[attr-defined]
    ctx.engine.poll()
    advance(ctx, 30, 5)
    day = ai("get_day")
    assert day["session"] | {"minutes_left": 0} == {
        "state": "focusing", "title": "Write", "minutes": 60, "focused_minutes": 50, "minutes_left": 0, "goal_id": goal, "what_if_i_dont": HAIR,
    }  # fmt: skip
    assert day["focused_minutes"] == 0 and ai("get_day", date="yesterday")["focused_minutes"] == 50
    ai("set_what_if_i_dont", **{"for": "session", "words": "", "said_by_the_user": True})
    assert ai("change_focus", action="finish") == {"finished": "Write", "focused_minutes": 50, "saved": True}
    assert ai("get_day", date="yesterday")["focused_minutes"] == 50
    ai("start_focus", title="Write")
    assert ctx.engine.fear is None  # removed is removed


# --------------------------------------------------------------------------- the switch


def test_nothing_is_read_or_changed_until_it_is_switched_on(octx: AppContext) -> None:  # noqa: F811
    ai = Caller(octx)
    for tool in catalog.TOOL_NAMES:
        assert ai.refused(tool, goals=[{"title": "x"}], text="x", title="x") == SWITCHED_OFF
    assert octx.repo.tasks_for_date(octx.today()) == [] and octx.repo.open_captures() == []
    assert str(octx.engine.state) == "idle"


@pytest.mark.parametrize("request_text", ["", "nonsense", "[]", "{}", '{"tool": 5}', '{"tool": "get_day", "arguments": []}', '{"tool": "drop_all"}'])
def test_nonsense_calls_are_refused(ai: Caller, request_text: str) -> None:
    assert json.loads(ai.service.handle(request_text))["ok"] is False


def test_every_tool_is_implemented_and_described() -> None:
    names = [t["name"] for t in catalog.TOOLS]
    assert len(names) == len(set(names)) == 13
    for tool in catalog.TOOLS:
        assert hasattr(ConnectorService, f"_{tool['name']}")
        schema = tool["inputSchema"]
        assert schema["additionalProperties"] is False
        assert set(schema.get("required", [])) <= set(schema["properties"])
        assert tool["description"].endswith((".", '"'))


def test_client_names() -> None:
    assert client_label("claude-ai") == client_label("claude-code") == "Claude"
    assert client_label("codex-mcp-client") == client_label("ChatGPT") == "Codex"
    assert client_label("Zed") == "Zed" and client_label("") == "Your AI app"
    assert client_label("<b>x</b>" * 20) == ("bxb" * 20)[:30]


# --------------------------------------------------------------------------- planning a day


def test_plan_a_day(ai: Caller) -> None:
    repo, today = ai.ctx.repo, ai.ctx.today()
    changed: list[str] = []
    ai.ctx.events.data_changed.connect(changed.append)
    added = ai(
        "add_goals",
        goals=[
            {"title": "Send the invoice", "minutes": 30, "time": "9:30", "person": "Riya", "project": "Northwind"},
            {"title": "  Write   the report "},
        ],
    )
    assert "tasks" in changed and ai.toasts == ["Claude added 2 goals"]
    first, second = added["added"]
    assert first | {"id": 0} == {
        "id": 0, "title": "Send the invoice", "time": "09:30", "person": "Riya", "project": "Northwind", "minutes": 30, "done": False,
    }  # fmt: skip
    assert second["title"] == "Write the report" and second["minutes"] == 25

    ai("order_goals", ids=[second["id"]])
    assert [t.id for t in repo.tasks_for_date(today)] == [second["id"], first["id"]]
    moved = ai("change_goal", id=first["id"], date="tomorrow", time="", person="")
    assert moved["date"] == "2026-10-15" and "time" not in moved and "person" not in moved
    assert ai("change_goal", id=second["id"], done=True)["done"] is True
    assert repo.get_task(second["id"]).completed_at is not None
    day = ai("get_day", date="tomorrow")
    assert [g["title"] for g in day["goals"]] == ["Send the invoice"] and day["is_today"] is False and "session" not in day
    assert ai("delete_goal", id=first["id"])["deleted"]["title"] == "Send the invoice"
    assert repo.get_task(first["id"]) is None


def test_get_day_has_what_a_planner_needs(ai: Caller) -> None:
    ctx = ai.ctx
    old = ctx.repo.add_task("Old one", plan_date=ctx.today() - timedelta(days=2))
    goal = ctx.repo.add_task("Send the invoice", 30, fear="I'll lose the client", person="Riya", at="11:00")
    ctx.repo.add_habit("Take meds", time="09:00", reminder=True, fear=HAIR)
    ctx.repo.add_habit("Shower")
    ctx.repo.add_capture("Buy milk")
    ctx.engine.start("Send the invoice", 30, planned_task_id=goal)
    advance(ctx, 600)
    day = ai("get_day")
    assert (day["date"], day["weekday"], day["is_today"], day["now"]) == ("2026-10-14", "Wednesday", True, "2026-10-14 10:10")
    assert day["session"]["state"] == "focusing" and day["session"]["focused_minutes"] == 10
    assert day["session"]["what_if_i_dont"] == "I'll lose the client" and day["focused_minutes"] == 10
    assert day["goals"][0]["person"] == "Riya" and day["planned_minutes_left"] == 30
    assert [(h["name"], h["status"], h["reminds"]) for h in day["habits"]] == [("Take meds", "not_done", True), ("Shower", "not_done", False)]
    assert [g["id"] for g in day["unfinished_from_earlier"]] == [old]
    assert day["saved_thoughts"][0]["text"] == "Buy milk"
    assert [m.split(": ")[1] for m in day["no_what_if_i_dont_yet"]] == ["Shower"]


def test_progress(ai: Caller) -> None:
    ctx = ai.ctx
    ctx.engine.start("Write", 25, "Thesis")
    advance(ctx, 1500, 30)
    p = ai("get_progress", days=3)
    assert (p["from"], p["to"]) == ("2026-10-12", "2026-10-14")
    assert p["focus_minutes_by_day"]["2026-10-14 Wed"] == 25
    assert p["projects"] == [{"project": "Thesis", "minutes": 25}]


@pytest.mark.parametrize(
    ("tool", "args", "why"),
    [
        ("add_goals", {}, "goals"),
        ("add_goals", {"goals": []}, "goals"),
        ("add_goals", {"goals": [{"minutes": 5}]}, "title"),
        ("add_goals", {"goals": [{"title": "x" * 201}]}, "too long"),
        ("add_goals", {"goals": [{"title": "x", "minutes": 4}]}, "between"),
        ("add_goals", {"goals": [{"title": "x", "minutes": True}]}, "whole number"),
        ("add_goals", {"goals": [{"title": "x", "time": "25:00"}]}, "HH:MM"),
        ("add_goals", {"goals": [{"title": "ok"}, {"title": " "}]}, "empty"),
        ("add_goals", {"date": "2026-10-13", "goals": [{"title": "x"}]}, "over"),
        ("add_goals", {"date": "soon", "goals": [{"title": "x"}]}, "YYYY-MM-DD"),
        ("add_goals", {"date": "3026-01-01", "goals": [{"title": "x"}]}, "far"),
        ("change_goal", {"id": 99}, "no goal 99"),
        ("order_goals", {"ids": [99]}, "Not on"),
        ("order_goals", {"ids": ["a"]}, "ids"),
        ("save_habit", {}, "name"),
        ("save_habit", {"name": "x", "days": ["monday"]}, "days"),
        ("save_habit", {"name": "x", "remind": True}, "time"),
        ("mark_habit", {"id": 1, "status": "done"}, "no habit"),
        ("start_focus", {}, "goal_id or title"),
        ("change_focus", {"action": "pause"}, "No session"),
        ("change_focus", {"action": "explode"}, "No session"),
        ("clear_thought", {"id": 4}, "no open thought"),
        ("save_thought", {"text": ["x"]}, "text"),
    ],
)
def test_bad_arguments_change_nothing(ai: Caller, tool: str, args: dict[str, Any], why: str) -> None:
    before = ai.ctx.repo.export_dict()
    assert why in ai.refused(tool, **args)
    after = ai.ctx.repo.export_dict()
    assert {k: v for k, v in after.items() if k != "exported_at"} == {k: v for k, v in before.items() if k != "exported_at"}


# --------------------------------------------------------------------------- habits


def test_habits(ai: Caller) -> None:
    ctx = ai.ctx
    h = ai("save_habit", name="Take meds", time="08:00", days=["mon", "wed"], cue="After breakfast")
    row = ctx.repo.get_habit(h["id"])
    assert (row.days, row.time, row.reminder, row.fear) == (0b101, "08:00", True, None)
    assert ai("mark_habit", id=h["id"], status="done")["status"] == "done"
    assert ai("get_day")["habits"][0]["status"] == "done"
    ai("mark_habit", id=h["id"], status="not_done")
    assert ctx.repo.habit_logs_for_date(ctx.today()) == []
    ai("save_habit", id=h["id"], time="")
    row = ctx.repo.get_habit(h["id"])
    assert row.time is None and row.reminder is False  # no time, nothing to remind at
    ai("save_habit", id=h["id"], archived=True)
    assert ctx.repo.habits() == [] and ctx.repo.get_habit(h["id"]).archived


# --------------------------------------------------------------------------- the user's own words


def test_only_the_users_own_words_are_saved(ai: Caller) -> None:
    ctx = ai.ctx
    goal = ctx.repo.add_task("Send the invoice")
    habit = ctx.repo.add_habit("Take meds")
    for said in ({}, {"said_by_the_user": False}):
        assert "Only the user writes these" in ai.refused("set_what_if_i_dont", **{"for": "habit", "id": habit, "words": HAIR}, **said)
    assert ctx.repo.get_habit(habit).fear is None
    ai("set_what_if_i_dont", **{"for": "habit", "id": habit, "words": HAIR, "said_by_the_user": True})
    assert ctx.repo.get_habit(habit).fear == HAIR
    ctx.engine.start("Send the invoice", 25, planned_task_id=goal)
    ai("set_what_if_i_dont", **{"for": "goal", "id": goal, "words": "They leave", "said_by_the_user": True})
    assert ctx.repo.get_task(goal).fear == ctx.engine.fear == "They leave"  # the running session too
    assert "“They leave”" in ai.toasts[-1]  # the words themselves, so a made-up one is noticed at once
    assert "Only the user removes these" in ai.refused("set_what_if_i_dont", **{"for": "session", "words": "", "said_by_the_user": False})
    assert ctx.engine.fear == "They leave"
    ai("set_what_if_i_dont", **{"for": "session", "words": "", "said_by_the_user": True})
    assert ctx.engine.fear is None and "removed your words: “They leave”" in ai.toasts[-1]
    ai("set_what_if_i_dont", **{"for": "nudges", "words": "A day gone", "said_by_the_user": True})
    assert ctx.settings.get("nudge_fear") == "A day gone"


def test_no_other_tool_takes_a_fear(ai: Caller) -> None:
    for tool in catalog.TOOLS:
        if tool["name"] != "set_what_if_i_dont":
            assert "what_if" not in json.dumps(tool["inputSchema"]) and "fear" not in json.dumps(tool["inputSchema"])
    ai("add_goals", goals=[{"title": "x", "fear": "invented", "what_if_i_dont": "invented"}])
    assert ai.ctx.repo.tasks_for_date(ai.ctx.today())[0].fear is None


# --------------------------------------------------------------------------- sessions


def test_focus_session(ai: Caller) -> None:
    ctx = ai.ctx
    goal = ctx.repo.add_task("Send the invoice", 30, "Northwind")
    assert ai("start_focus", goal_id=goal)["title"] == "Send the invoice"
    assert ctx.engine.planned_task_id == goal and ctx.engine.planned_seconds == 1800 and ctx.engine.project == "Northwind"
    assert "already running" in ai.refused("start_focus", title="Another")
    assert "focusing on this goal" in ai.refused("delete_goal", id=goal)
    advance(ctx, 120)
    assert ai("change_focus", action="pause")["state"] == "paused"
    assert ai("change_focus", action="resume")["state"] == "focusing"
    assert ai("change_focus", action="add_minutes", minutes=15)["minutes"] == 45
    assert "running" in ai.refused("change_focus", action="start_break")
    done = ai("change_focus", action="finish")
    assert done == {"finished": "Send the invoice", "focused_minutes": 2, "saved": True}
    assert ai("change_focus", action="start_break", minutes=5)["state"] == "break"
    assert str(ctx.engine.state) == "break"


def test_strict_mode_still_counts_rest(ai: Caller) -> None:
    ai.ctx.settings.update(nudge_mode="strict", rest_max_minutes=10)
    assert "strict mode" in ai.refused("change_focus", action="start_break", minutes=60)
    assert str(ai.ctx.engine.state) == "idle"


def test_thoughts(ai: Caller) -> None:
    saved = ai("save_thought", text="Call the bank")
    assert [c.text for c in ai.ctx.repo.open_captures()] == ["Call the bank"]
    ai("clear_thought", id=saved["id"])
    assert ai.ctx.repo.open_captures() == []


# --------------------------------------------------------------------------- the user stays in charge


def test_every_change_to_a_session_is_announced(ai: Caller) -> None:
    ai("start_focus", title="Write")
    for args, words in (
        ({"action": "pause"}, "paused your session"),
        ({"action": "resume"}, "resumed your session"),
        ({"action": "add_minutes", "minutes": 5}, "added 5 min"),
        ({"action": "finish"}, "finished “Write”"),
        ({"action": "start_break", "minutes": 5}, "started a 5-minute break"),
    ):
        ai("change_focus", **args)
        assert words in ai.toasts[-1]


def _notes(ctx: AppContext) -> list[str]:
    """Every toast the user gets to see, one after another."""
    host = ctx.window.toasts  # type: ignore[union-attr]
    seen = []
    while host.is_showing():
        seen.append(host.widget().label.text())
        host.dismiss()
    return seen


@pytest.mark.parametrize("hidden", [False, True])
def test_all_saved_words_are_shown_one_after_another(tray_shell: AppContext, hidden: bool) -> None:  # noqa: F811
    ctx, window = tray_shell, tray_shell.window
    ctx.settings.update(connector_enabled=True)
    window.show_main()
    if hidden:
        window.hide_main()
    ai = Caller(ctx)
    words = ["They'll find another freelancer, I miss the rent and have to ask my brother for money again", HAIR, "She stops calling"]
    for text in words:
        goal = ctx.repo.add_task(text[:5])
        ai("set_what_if_i_dont", **{"for": "goal", "id": goal, "words": text, "said_by_the_user": True})
    ai("set_what_if_i_dont", **{"for": "goal", "id": goal, "words": "", "said_by_the_user": True})
    for i in range(6):
        ai("add_goals", goals=[{"title": f"Goal {i}"}])
    window.show_main()
    notes = _notes(ctx)
    assert notes[:4] == [*(f"Claude saved your words: “{w}”" for w in words), "Claude removed your words: “She stops calling”"]
    assert notes[4:] == ["Claude added a goal"] * 3


def test_a_note_does_not_hide_what_madhura_says(shell: AppContext) -> None:  # noqa: F811
    shell.settings.update(connector_enabled=True)
    shell.window.show_main()
    ai = Caller(shell)
    ai("start_focus", title="Write")
    assert ai("change_focus", action="finish")["saved"] is False
    assert _notes(shell) == ["Too short to save", "Claude finished “Write”"]


def test_a_goal_deleted_in_up_next_is_gone_for_the_ai(ai: Caller) -> None:
    from PySide6.QtWidgets import QWidget

    from madhura.ui.pages.focus.idle_view import UpNextCard

    ctx = ai.ctx
    kept, going = ctx.repo.add_task("Keep"), ctx.repo.add_task("Going")
    host = QWidget()
    try:
        card = UpNextCard(ctx, host)
        card.refresh()
        card.delete_task(going)  # Undo is still on screen
        assert [g["id"] for g in ai("get_day")["goals"]] == [kept]
        assert "no goal" in ai.refused("change_goal", id=going, minutes=50)
        assert [g["id"] for g in ai("order_goals", ids=[kept])["goals"]] == [kept]
    finally:
        host.deleteLater()


def test_a_new_time_moves_only_that_goal(ai: Caller) -> None:
    repo, today = ai.ctx.repo, ai.ctx.today()
    ids = {t: repo.add_task(t, at=at) for t, at in (("U1", None), ("T10", "10:00"), ("U2", None), ("T12", "12:00"))}
    ai("change_goal", id=ids["T10"], time="13:00")
    assert [t.title for t in repo.tasks_for_date(today)] == ["U1", "U2", "T12", "T10"]
    ai("change_goal", id=ids["T10"], time="")  # without a time it stays where it is
    assert [t.title for t in repo.tasks_for_date(today)] == ["U1", "U2", "T12", "T10"]
    ai("change_goal", id=ids["T12"], minutes=50, title="Lunch")
    assert [t.title for t in repo.tasks_for_date(today)] == ["U1", "U2", "Lunch", "T10"]


def test_a_goal_cannot_be_moved_to_a_day_that_is_over(ai: Caller) -> None:
    ctx = ai.ctx
    goal = ctx.repo.add_task("Write")
    assert "day is over" in ai.refused("change_goal", id=goal, date="yesterday")
    assert ctx.repo.get_task(goal).plan_date == ctx.today()
    ai("change_goal", id=goal, date="yesterday", done=True)  # it was done that day
    assert ctx.repo.get_task(goal).plan_date == ctx.today() - timedelta(days=1)


def test_a_habit_keeps_its_reminder_choice(ai: Caller) -> None:
    habit = ai.ctx.repo.add_habit("Shower", reminder=True)
    ai("save_habit", id=habit, emoji="🚿")
    assert ai.ctx.repo.get_habit(habit).reminder  # no time yet: it reminds as soon as there is one
    ai("save_habit", id=habit, time="08:00")
    assert ai.ctx.repo.get_habit(habit).reminder
    ai("save_habit", id=habit, time="")
    assert not ai.ctx.repo.get_habit(habit).reminder


def test_an_open_habit_sheet_keeps_what_was_saved_meanwhile(ai: Caller) -> None:
    from PySide6.QtWidgets import QWidget

    from madhura.ui.pages.habit_editor import HabitEditorSheet

    ctx = ai.ctx
    habit = ctx.repo.add_habit("Shower")
    host = QWidget()
    try:
        sheet = HabitEditorSheet(ctx, habit, parent=host)
        ai("save_habit", id=habit, time="07:30")
        ai("set_what_if_i_dont", **{"for": "habit", "id": habit, "words": HAIR, "said_by_the_user": True})
        sheet.cue_field.set_text("After waking up")
        sheet.save()
        saved = ctx.repo.get_habit(habit)
        assert (saved.cue, saved.time, saved.fear) == ("After waking up", "07:30", HAIR)
    finally:
        host.deleteLater()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows jobs and Explorer")
@pytest.mark.parametrize(
    ("job", "own_folder", "expected"),
    [
        ("open", False, "Madhura.exe --minimized"),
        ("closed", False, "explorer.exe Madhura.exe"),
        ("closed", True, "Madhura.exe --minimized"),  # Explorer can't pass the folder on
    ],
)
def test_a_closed_madhura_is_opened_outside_the_ai_apps_job(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, job: str, own_folder: bool, expected: str
) -> None:
    """Some AI apps end everything in their job when they close; Madhura must not go with them."""
    started: list[str] = []

    def popen(command: list[str], *, creationflags: int = 0, **_kwargs: object) -> None:
        if job == "closed" and creationflags & subprocess.CREATE_BREAKAWAY_FROM_JOB:
            raise PermissionError(13, "Access is denied")
        started.append(" ".join([os.path.basename(command[0]), *(os.path.basename(a) for a in command[1:])]))

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", r"C:\Program Files\Madhura\Madhura.exe")
    monkeypatch.setattr(link.subprocess, "Popen", popen)
    monkeypatch.setattr(link, "_in_store_package", lambda: False)
    monkeypatch.setattr(link.paths, "custom_data_dir", lambda: tmp_path if own_folder else None)
    assert link.open_madhura() is True
    assert started == [expected]
