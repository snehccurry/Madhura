""" "What if I don't?": the user's own words are stored, reused and shown with every reminder —
and never written by Madhura."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

import pytest
from test_o_support import advance, octx  # noqa: F401

from madhura.context import AppContext
from madhura.core.models import FEAR_MAX, clean_fear
from madhura.data import db as dbmod
from madhura.data.repository import Repository

HAIR = "I'll lose hair"
CLIENT = "I'll lose the client"


# --------------------------------------------------------------------------- storage


def test_clean_fear_keeps_the_words() -> None:
    assert clean_fear("  I'll   lose\nhair ") == HAIR
    assert clean_fear("   ") is None and clean_fear(None) is None
    assert len(clean_fear("x" * 400) or "") == FEAR_MAX


def test_an_old_database_gains_the_column_and_keeps_its_rows(tmp_path: Path) -> None:
    path = tmp_path / "madhura.db"
    conn = sqlite3.connect(path)
    for statement in dbmod.MIGRATIONS[1]:
        conn.execute(statement)
    conn.execute("PRAGMA user_version=1")
    conn.execute("INSERT INTO habits(name, days, created_at) VALUES ('Meds', 127, '2026-10-01T09:00:00')")
    conn.execute("INSERT INTO tasks(title, plan_date, created_at) VALUES ('Write', '2026-10-14', '2026-10-01T09:00:00')")
    conn.execute(
        "INSERT INTO sessions(task, started_at, planned_seconds, outcome) VALUES ('Write', '2026-10-01T09:00:00', 1500, 'completed')"
    )
    conn.commit()
    conn.close()
    repo = Repository(path)
    try:
        assert dbmod.user_version(repo.conn) == dbmod.SCHEMA_VERSION == 2
        assert [(h.name, h.fear) for h in repo.habits()] == [("Meds", None)]
        assert repo.get_task(1).fear is None and repo.get_session(1).fear is None
        repo.update_habit(1, fear=HAIR)
        assert repo.get_habit(1).fear == HAIR
        assert repo.export_dict()["habits"][0]["fear"] == HAIR
        assert (tmp_path / "madhura.db.bak-v1").exists()
    finally:
        repo.close()


def test_a_goal_can_have_a_person_and_a_time(repo: Repository) -> None:
    from datetime import date

    d1, d2 = date(2026, 10, 14), date(2026, 10, 15)
    b = repo.add_task("Call", plan_date=d2, person=" Riya ", at="9:05")
    a = repo.add_task("Write", plan_date=d1, person="Sam")
    c = repo.add_task("Call again", plan_date=d2, person="riya")
    assert [t.id for t in repo.tasks_between(d1, d2)] == [a, b, c]
    assert (repo.get_task(b).person, repo.get_task(b).at) == ("Riya", "09:05")
    assert [p.lower() for p in repo.people()] == ["riya", "sam"]
    repo.update_task(b, person="", at=None)
    assert (repo.get_task(b).person, repo.get_task(b).at) == (None, None)
    with pytest.raises(ValueError):
        repo.update_task(b, at="25:00")


def test_repository_round_trip(repo: Repository) -> None:
    hid = repo.add_habit("Take meds", fear=f"  {HAIR}  ")
    tid = repo.add_task("Send invoice", fear=CLIENT)
    assert repo.get_habit(hid).fear == HAIR and repo.get_task(tid).fear == CLIENT
    repo.update_task(tid, fear="  ")
    assert repo.get_task(tid).fear is None


# --------------------------------------------------------------------------- sessions


def test_a_session_takes_the_words_of_its_task(octx: AppContext) -> None:  # noqa: F811
    tid = octx.repo.add_task("Send invoice", 25, fear=CLIENT)
    sid = octx.engine.start("Send invoice", 25, planned_task_id=tid)
    assert octx.engine.fear == CLIENT and octx.repo.get_session(sid).fear == CLIENT
    advance(octx, 120)
    octx.engine.finish()
    assert octx.engine.fear is None
    octx.engine.start("send INVOICE", 25)  # the same thing again, without a task: the user's last words
    assert octx.engine.fear == CLIENT


def test_no_words_means_no_words(octx: AppContext) -> None:  # noqa: F811
    octx.engine.start("Shower", 25)
    assert octx.engine.fear is None
    octx.engine.finish()
    octx.repo.add_task("Send invoice", 25, fear=CLIENT)
    octx.engine.start("Send invoice", 25, fear="")  # cleared on purpose
    assert octx.engine.fear is None


def test_set_fear_on_the_running_session_survives_a_restart(octx: AppContext) -> None:  # noqa: F811
    from madhura.services.engine import FocusEngine

    assert not octx.engine.set_fear(CLIENT)  # nothing running
    sid = octx.engine.start("Write", 25)
    assert octx.engine.set_fear(CLIENT) and octx.repo.get_session(sid).fear == CLIENT
    octx.engine.stop_timer()
    again = FocusEngine(octx.repo, octx.settings, octx.clock)
    again.restore()
    try:
        assert again.fear == CLIENT
    finally:
        again.stop_timer()


# --------------------------------------------------------------------------- reminders


def test_habit_reminder_shows_the_words(octx: AppContext) -> None:  # noqa: F811
    octx.repo.add_habit("Take meds", time="10:00", reminder=True, fear=HAIR)
    octx.habit_reminders.check()
    popup = octx.habit_reminders.popup
    note = popup.rows()[0].fear_note
    assert note.text() == HAIR and not note.isHidden()
    assert HAIR in popup.accessibleDescription()


def test_several_habits_show_only_the_written_ones(octx: AppContext) -> None:  # noqa: F811
    octx.repo.add_habit("Take meds", time="10:00", reminder=True, fear=HAIR)
    octx.repo.add_habit("Stretch", time="10:00", reminder=True)
    octx.habit_reminders.check()
    notes = [r.fear_note for r in octx.habit_reminders.popup.rows()]
    assert [n.text() for n in notes] == [HAIR, ""]
    assert [n.isHidden() for n in notes] == [False, True]


def test_checkin_popup_shows_the_words(octx: AppContext) -> None:  # noqa: F811
    octx.engine.start("Send invoice", 25, fear=CLIENT)
    advance(octx, 5)
    assert octx.checkins.fire_now()
    assert octx.checkins.popup.fear_note.text() == CLIENT
    octx.checkins.answer("focused")
    octx.engine.set_fear(None)
    assert octx.checkins.fire_now()
    note = octx.checkins.popup.fear_note
    assert note.text() == "" and note.isHidden()


@pytest.mark.parametrize("mode", ["gentle", "strict"])
def test_nudge_shows_the_words_of_what_comes_next(octx: AppContext, mode: str) -> None:  # noqa: F811
    from madhura.ui.overlays.nudge_popup import NudgePopup
    from madhura.ui.overlays.strict_nudge import StrictNudgeOverlay

    def note() -> Any:
        w = NudgePopup(octx, octx.nudges) if mode == "gentle" else StrictNudgeOverlay(octx, octx.nudges)
        try:
            return w.fear_note.text(), w.fear_note.isHidden()
        finally:
            w.deleteLater()

    assert note() == ("", True)
    octx.settings.update(nudge_fear="Another day gone")
    assert note() == ("Another day gone", False)
    octx.repo.add_task("Send invoice", 25, fear=CLIENT)
    assert note() == (CLIENT, False)


def test_paused_nudge_uses_the_session(octx: AppContext) -> None:  # noqa: F811
    octx.settings.update(nudge_fear="Another day gone")
    octx.engine.start("Send invoice", 25, fear=CLIENT)
    octx.engine.pause()
    assert octx.nudges.fear() == CLIENT


# --------------------------------------------------------------------------- where it is written


def test_plan_card_keeps_and_clears_the_words(octx: AppContext) -> None:  # noqa: F811
    from madhura.ui.pages.focus.idle_view import PlanCard

    card = PlanCard(octx)
    try:
        tid = octx.repo.add_task("Send invoice", 25, fear=CLIENT)
        card.prefill(octx.repo.get_task(tid))
        assert card.fear_field.text() == CLIENT and card.fear() == CLIENT
        card.task_field.line_edit.selectAll()
        card.task_field.line_edit.insert("Something else")
        card.task_field.textEdited.emit("Something else")
        assert card.fear_field.text() == "" and card.fear() is None  # it was about the other task
        card.prefill(octx.repo.get_task(tid))
        card.fear_field.set_text("")
        card.fear_field.textEdited.emit("")
        assert card.fear() == ""
        assert card.start() is not None
        assert octx.engine.fear is None and octx.repo.get_task(tid).fear is None
        assert card.fear_field.text() == "" and card.fear() is None
    finally:
        card.deleteLater()


def test_up_next_row_edits_the_words(octx: AppContext) -> None:  # noqa: F811
    from madhura.ui.pages.focus.idle_view import UpNextCard

    card = UpNextCard(octx)
    try:
        card.show()
        tid = octx.repo.add_task("Send invoice", 25)
        card.refresh()
        assert card.edit_fear(tid) is not None
        card.fear_editor().set_text(CLIENT)
        card.fear_editor().returnPressed.emit()
        assert octx.repo.get_task(tid).fear == CLIENT
        assert CLIENT in card.row_for(tid).toolTip()
    finally:
        card.hide()
        card.deleteLater()


def test_habit_editor_never_fills_it_in(octx: AppContext) -> None:  # noqa: F811
    from madhura.ui.pages.habit_editor import SUGGESTIONS, HabitEditorSheet

    sheet = HabitEditorSheet(octx)
    try:
        for s in SUGGESTIONS:
            sheet.apply_preset(s.as_preset())
            assert sheet.values()["fear"] is None
        sheet.fear_field.set_text(HAIR)
        hid = sheet.save()
        assert octx.repo.get_habit(hid).fear == HAIR
        assert HabitEditorSheet(octx, hid).fear_field.text() == HAIR
    finally:
        sheet.deleteLater()


def test_settings_field_saves_the_nudge_words(octx: AppContext) -> None:  # noqa: F811
    from madhura.ui.pages.settings_page import SettingsPage

    page = SettingsPage(octx)
    try:
        page.fear_field.set_text("  Another   day gone ")
        page.fear_field.line_edit.editingFinished.emit()
        assert octx.settings.get("nudge_fear") == "Another day gone"
        assert not octx.settings.get("auto_pause")
    finally:
        page.deleteLater()
