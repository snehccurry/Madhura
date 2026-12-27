"""Shared pytest fixtures for Madhura.

Environment is forced headless and silent at import time (before any Qt import):
QT_QPA_PLATFORM=offscreen, MADHURA_NO_SINGLE_INSTANCE=1, MADHURA_NO_SOUND=1.
Every test gets its own MADHURA_DATA_DIR under tmp_path.
"""

from __future__ import annotations

import gc
import os
import sys

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["MADHURA_NO_SINGLE_INSTANCE"] = "1"
os.environ["MADHURA_NO_SOUND"] = "1"

from collections.abc import Iterator  # noqa: E402
from datetime import datetime  # noqa: E402
from pathlib import Path  # noqa: E402
from types import SimpleNamespace  # noqa: E402
from typing import TYPE_CHECKING, Any  # noqa: E402

import pytest  # noqa: E402

from madhura.core.clock import FakeClock  # noqa: E402

if TYPE_CHECKING:
    from madhura.data.repository import Repository
    from madhura.data.settings import SettingsStore
    from madhura.services.engine import FocusEngine

#: Wednesday 2026-10-14 10:00 local — the canonical "now" for tests.
FAKE_NOW = datetime(2026, 10, 14, 10, 0, 0)
#: Where the pointer is on Qt's offscreen platform until a test moves it.
POINTER_HOME = (10, 10)


def pytest_collection_finish(session: pytest.Session) -> None:
    """Move everything alive after collection (modules, Qt bindings, test functions) out of the
    garbage collector's reach so the per-test ``gc.collect()`` below only scans test objects."""
    gc.collect()
    gc.freeze()


@pytest.fixture(autouse=True)
def _system_clock_24h() -> Iterator[None]:
    """Pin the OS time format that ``time_format = "system"`` resolves to: 24-hour, like CI's
    Linux C locale. Without this, the clock-text assertions depend on the machine running the
    tests (a 12-hour Windows locale reads "10:00 AM")."""
    from madhura import context

    saved = list(context._SYSTEM_24H)
    context._SYSTEM_24H[:] = [True]
    yield
    context._SYSTEM_24H[:] = saved


@pytest.fixture(autouse=True)
def _no_real_ai_apps(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Settings → Connections never reads or changes this machine's Claude or Codex settings:
    no test sees one unless it makes its own (see test_connector_clients.py)."""
    from madhura.connector import clients

    monkeypatch.setattr(clients, "claude_config_files", lambda: [])
    monkeypatch.setattr(clients, "_claude_cli", lambda: None)
    monkeypatch.setattr(clients, "codex_config_file", lambda: tmp_path / "no-codex" / "config.toml")


class _RegistryKey:
    def __init__(self, path: str) -> None:
        self.path = path

    def __enter__(self) -> _RegistryKey:
        return self

    def __exit__(self, *exc: object) -> None:
        return None


def fake_winreg(store: dict[str, dict[str, Any]]) -> SimpleNamespace:
    """Just enough of ``winreg`` (HKCU only) for the Run / StartupApproved keys."""

    def open_key(_root: int, path: str, _reserved: int = 0, _access: int = 0) -> _RegistryKey:
        if path not in store:
            raise FileNotFoundError(path)
        return _RegistryKey(path)

    def create_key(_root: int, path: str, _reserved: int = 0, _access: int = 0) -> _RegistryKey:
        store.setdefault(path, {})
        return _RegistryKey(path)

    def query(key: _RegistryKey, name: str) -> tuple[Any, int]:
        if name not in store[key.path]:
            raise FileNotFoundError(name)
        return store[key.path][name], 1

    def set_value(key: _RegistryKey, name: str, _reserved: int, _kind: int, value: Any) -> None:
        store[key.path][name] = value

    def delete_value(key: _RegistryKey, name: str) -> None:
        if store[key.path].pop(name, None) is None:
            raise FileNotFoundError(name)

    return SimpleNamespace(
        HKEY_CURRENT_USER=1,
        KEY_READ=0x20019,
        KEY_SET_VALUE=0x0002,
        KEY_WRITE=0x20006,
        REG_SZ=1,
        OpenKey=open_key,
        CreateKeyEx=create_key,
        QueryValueEx=query,
        SetValueEx=set_value,
        DeleteValue=delete_value,
    )


@pytest.fixture(autouse=True)
def _no_real_launch_at_login(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """No test makes the copy of Madhura under test start with this computer, or takes the user's own
    entry away: Windows gets a registry in memory, macOS a folder of the test (on Linux, tests that
    get this far set XDG_CONFIG_HOME)."""
    from madhura.platform import autostart

    if sys.platform == "win32":
        monkeypatch.setitem(sys.modules, "winreg", fake_winreg({}))
    agents = tmp_path / "Library" / "LaunchAgents"
    monkeypatch.setattr(autostart, "launch_agent_path", lambda: agents / f"{autostart.LAUNCH_AGENT_LABEL}.plist")


@pytest.fixture(autouse=True)
def _no_real_user_input(monkeypatch: pytest.MonkeyPatch) -> None:
    """The app's attention monitor never reads this machine's real keyboard/mouse idle time or
    presentation state: tests see "can't tell" (None) and "available", as on headless CI. Without
    this, moving the mouse while the suite runs (idle < 2 s holds back firm nudges) or a
    full-screen app (busy) changes the outcome. Tests that need idle time set it themselves;
    ``madhura.platform.idle`` itself stays real for the platform tests."""
    from madhura.services import attention

    monkeypatch.setattr(attention, "platform_idle", SimpleNamespace(get_idle_seconds=lambda: None))
    monkeypatch.setattr(attention, "platform_attention", SimpleNamespace(system_attention=lambda: "available"))


@pytest.fixture(autouse=True)
def _qt_hygiene() -> Iterator[None]:
    """Leave no Qt state behind: after every test (and after its own fixtures' teardown) drop the
    popup stack, hide open popups, delete every leftover parentless window (pills, panels, main
    windows), collect garbage at a safe point and run the resulting deferred deletes, let go of the
    mouse buttons (a double click of ``qtbot`` keeps one down, and then nothing is hovered any more)
    and put the pointer back in its corner: a window of a later test would open under it, with a row
    hovered.

    Without this, windows from earlier tests pile up — each theme/QSS change re-polishes all of
    them (the suite slowed down quadratically) — and cyclic garbage holding Qt objects is
    collected at random moments, possibly inside a later test's signal emission.
    """
    yield
    if "PySide6.QtWidgets" not in sys.modules:
        return
    from PySide6.QtCore import QCoreApplication, QEvent, Qt
    from PySide6.QtGui import QCursor, QWindow
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        return
    popup = sys.modules.get("madhura.ui.widgets.popup")
    if popup is not None:
        popup.PopupStack.reset()
    for w in QApplication.topLevelWidgets():
        # Only real windows. Popup-type windows (QCompleter popups, menus) are owned by their
        # completer/menu object even though they have no parent: deleting one here would leave
        # its owner with a dangling pointer that it deletes again later (segfault).
        if w.windowType() == Qt.WindowType.Popup:
            if w.isVisible():
                w.hide()  # an open popup would grab the mouse in the next tests
        elif w.parent() is None:
            w.hide()
            w.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    gc.collect()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    gc.freeze()  # survivors are long-lived (modules, caches): keep the next collection small
    if app.mouseButtons() != Qt.MouseButton.NoButton:
        window = QWindow()
        window.create()
        for button in (Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton, Qt.MouseButton.MiddleButton):
            if app.mouseButtons() & button:
                QTest.mouseRelease(window, button)
        window.destroy()
    if (QCursor.pos().x(), QCursor.pos().y()) != POINTER_HOME:
        QCursor.setPos(*POINTER_HOME)
    theme = sys.modules.get("madhura.ui.theme")
    if theme is not None:
        theme.set_current(None)
    if app.styleSheet():
        app.setStyleSheet("")


@pytest.fixture(autouse=True)
def _isolated_data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point MADHURA_DATA_DIR at a fresh temp directory for every test."""
    data = tmp_path / "madhura-data"
    data.mkdir()
    monkeypatch.setenv("MADHURA_DATA_DIR", str(data))
    return data


@pytest.fixture
def data_dir(_isolated_data_dir: Path) -> Path:
    """The per-test data directory (same as MADHURA_DATA_DIR)."""
    return _isolated_data_dir


@pytest.fixture
def fake_clock() -> FakeClock:
    """FakeClock at Wednesday 2026-10-14 10:00 (naive, no DST)."""
    return FakeClock(FAKE_NOW)


@pytest.fixture
def repo(fake_clock: FakeClock) -> Iterator[Repository]:
    """Repository on a temp database file, using the fake clock."""
    from madhura import paths
    from madhura.data.repository import Repository

    repository = Repository(paths.db_path(), clock=fake_clock)
    yield repository
    repository.close()


@pytest.fixture
def settings_store(qapp) -> Iterator[SettingsStore]:
    """SettingsStore on a temp settings.json (flushed at teardown)."""
    from madhura import paths
    from madhura.data.settings import SettingsStore

    store = SettingsStore(paths.settings_path())
    yield store
    store.flush()


@pytest.fixture
def engine(qapp, repo, settings_store, fake_clock) -> Iterator[FocusEngine]:
    """FocusEngine wired to the fake clock, temp repo and settings (its timer is stopped at teardown)."""
    from madhura.services.engine import FocusEngine

    focus_engine = FocusEngine(repo, settings_store, fake_clock)
    yield focus_engine
    focus_engine.stop_timer()
