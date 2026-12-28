"""Settings → Connections: one entry is added to (and removed from) each AI app's own settings
file, everything else in there stays, and a file that can't be read safely is never rewritten."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

import pytest
from test_o_support import octx  # noqa: F401

from madhura.connector import clients
from madhura.connector.clients import CONNECTED, NOT_CONNECTED, NOT_INSTALLED, OUTDATED, ClientError
from madhura.context import AppContext

try:
    import tomllib
except ImportError:  # Python 3.10: Madhura says that Codex needs 3.11
    tomllib = None  # type: ignore[assignment]

COMMAND = [r"D:\Apps\Madhura 2\Madhura.exe", "--mcp"]
CLAUDE = {c.key: c for c in clients.CLIENTS}["claude"]
CODE = {c.key: c for c in clients.CLIENTS}["claude_code"]
CODEX = {c.key: c for c in clients.CLIENTS}["codex"]


@pytest.fixture(autouse=True)
def _command(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(clients, "server_command", lambda: list(COMMAND))


# --------------------------------------------------------------------------- the Claude app


@pytest.fixture
def claude_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[Path]:
    files = [tmp_path / name / "claude_desktop_config.json" for name in ("store", "classic")]
    for f in files:
        f.parent.mkdir()
    monkeypatch.setattr(clients, "claude_config_files", lambda: files)
    return files


def test_claude_keeps_everything_else(claude_files: list[Path]) -> None:
    store, classic = claude_files
    old = '{"mcpServers": {"files": {"command": "npx", "args": ["x"]}}, "preferences": {"name": "Zoë"}}'
    store.write_text(old, encoding="utf-8")
    assert CLAUDE.state() == NOT_CONNECTED
    CLAUDE.set(True)
    data = json.loads(store.read_text(encoding="utf-8"))
    assert data["mcpServers"]["madhura"] == {"command": COMMAND[0], "args": ["--mcp"]}
    assert data["mcpServers"]["files"] == {"command": "npx", "args": ["x"]} and data["preferences"] == {"name": "Zoë"}
    assert store.with_name(store.name + ".before-madhura").read_text(encoding="utf-8") == old
    assert json.loads(classic.read_text())["mcpServers"]["madhura"]["command"] == COMMAND[0]
    assert CLAUDE.state() == CONNECTED
    CLAUDE.set(False)
    assert json.loads(store.read_text(encoding="utf-8")) == json.loads(old) and CLAUDE.state() == NOT_CONNECTED


def test_claude_moved_copy_is_noticed(claude_files: list[Path], monkeypatch: pytest.MonkeyPatch) -> None:
    CLAUDE.set(True)
    monkeypatch.setattr(clients, "server_command", lambda: [r"D:\New\Madhura.exe", "--mcp"])
    assert CLAUDE.state() == OUTDATED
    CLAUDE.set(True)
    assert CLAUDE.state() == CONNECTED


@pytest.mark.parametrize("broken", ["{oops", "[]", '{"mcpServers": 5}', "\udcff".encode("utf-8", "surrogatepass").decode("latin-1")])
def test_claude_broken_file_is_left_alone(claude_files: list[Path], broken: str) -> None:
    store, classic = claude_files
    classic.write_text("{}", encoding="utf-8")
    store.write_text(broken, encoding="utf-8")
    with pytest.raises(ClientError, match="left (it )?alone|was left alone"):
        CLAUDE.set(True)
    assert store.read_text(encoding="utf-8") == broken and classic.read_text() == "{}"  # neither one


def test_claude_not_installed() -> None:
    assert CLAUDE.state() == NOT_INSTALLED
    with pytest.raises(ClientError, match="wasn't found"):
        CLAUDE.set(True)


# --------------------------------------------------------------------------- Codex

CODEX_OLD = """# my settings
model = "gpt-5"

[mcp_servers.node_repl]
command = "node"

[mcp_servers.node_repl.env]
KEY = "value"  # keep me

[projects.'D:\\work']
trust_level = "trusted"
"""


@pytest.fixture
def codex_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    if tomllib is None:
        pytest.skip("Codex's settings are read from Python 3.11 on")
    path = tmp_path / ".codex" / "config.toml"
    path.parent.mkdir()
    monkeypatch.setattr(clients, "codex_config_file", lambda: path)
    return path


def test_codex_keeps_everything_else(codex_file: Path) -> None:
    codex_file.write_text(CODEX_OLD, encoding="utf-8")
    CODEX.set(True)
    text = codex_file.read_text(encoding="utf-8")
    assert text.startswith(CODEX_OLD.rstrip()) and "# keep me" in text
    assert tomllib.loads(text)["mcp_servers"]["madhura"] == {"command": COMMAND[0], "args": ["--mcp"]}
    CODEX.set(True)  # again: still one entry
    assert codex_file.read_text(encoding="utf-8") == text and CODEX.state() == CONNECTED
    CODEX.set(False)
    assert tomllib.loads(codex_file.read_text(encoding="utf-8")) == tomllib.loads(CODEX_OLD) and CODEX.state() == NOT_CONNECTED


def test_codex_replaces_an_old_entry_in_the_middle(codex_file: Path) -> None:
    codex_file.write_text('[mcp_servers."madhura"]\ncommand = "old"\n\n[mcp_servers.madhura.env]\nA = "1"\n\n[tui]\nx = 1\n', encoding="utf-8")
    assert CODEX.state() == OUTDATED
    CODEX.set(True)
    assert tomllib.loads(codex_file.read_text(encoding="utf-8")) == {
        "tui": {"x": 1},
        "mcp_servers": {"madhura": {"command": COMMAND[0], "args": ["--mcp"]}},
    }


@pytest.mark.parametrize(
    "text",
    ["model = ", 'mcp_servers = { other = { command = "x" } }\n', 'notes = """\n[mcp_servers.madhura]\nnot a table\n"""\n'],
)
def test_codex_unsafe_file_is_left_alone(codex_file: Path, text: str) -> None:
    codex_file.write_text(text, encoding="utf-8")
    with pytest.raises(ClientError, match="left (it )?alone"):
        CODEX.set(True)
    assert codex_file.read_text(encoding="utf-8") == text


# --------------------------------------------------------------------------- Claude Code


def test_claude_code_uses_its_own_command(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    runs: list[tuple[str, ...]] = []

    class Done:
        returncode, stdout, stderr = 0, "", ""

    monkeypatch.setattr(clients, "_claude_cli", lambda: "claude")
    monkeypatch.setattr(clients, "_run_claude", lambda _cli, *a: runs.append(a) or Done)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    assert CODE.state() == NOT_CONNECTED
    CODE.set(True)
    assert runs == [("mcp", "remove", "--scope", "user", "madhura"), ("mcp", "add", "--scope", "user", "madhura", "--", *COMMAND)]
    (tmp_path / ".claude.json").write_text(json.dumps({"mcpServers": {"madhura": {"command": COMMAND[0], "args": COMMAND[1:]}}}))
    assert CODE.state() == CONNECTED
    Done.returncode = 1
    with pytest.raises(ClientError, match="didn't accept"):
        CODE.set(True)


# --------------------------------------------------------------------------- the page


def test_settings_page_connects_and_disconnects(octx: AppContext, claude_files: list[Path], qtbot: Any) -> None:  # noqa: F811
    from madhura.ui.pages.settings_page import SettingsPage

    page = SettingsPage(octx)
    try:
        row, button = page.client_rows["claude"], page.client_buttons["claude"]
        assert row.description_label.text() == "Not connected" and button.text() == "Connect"
        assert not page.client_buttons["codex"].isEnabled()  # not installed here
        assert not octx.settings.get("connector_enabled")
        button.click()
        assert button.text() == "Working…" and not button.isEnabled()
        qtbot.waitUntil(lambda: button.text() == "Disconnect", timeout=5000)
        assert octx.settings.get("connector_enabled") and row.description_label.text() == "Connected"
        assert "open it again" in octx.window.toasts[-1][0]
        button.click()
        qtbot.waitUntil(lambda: button.text() == "Connect", timeout=5000)
        assert CLAUDE.state() == NOT_CONNECTED
        claude_files[0].write_text("{oops")
        button.click()
        qtbot.waitUntil(lambda: button.isEnabled(), timeout=5000)
        assert octx.window.toasts[-1][1] == "error" and claude_files[0].read_text() == "{oops"
        # The row keeps saying it, until the next try.
        page.on_shown()
        assert row.description_label.text() == octx.window.toasts[-1][0] and "a mistake in it" in row.description_label.text()
        assert row.description_label.property("tone") == "warning" and button.text() == "Connect"
        claude_files[0].write_text("{}")
        button.click()
        assert "mistake" not in row.description_label.text()
        qtbot.waitUntil(lambda: button.text() == "Disconnect", timeout=5000)
        assert row.description_label.text() == "Connected"
    finally:
        page.deleteLater()


# --------------------------------------------------------------------------- the user's own copy


def _copy(path: Path, suffix: str = ".before-madhura") -> Path:
    return path.with_name(path.name + suffix)


def test_the_first_copy_is_never_overwritten(claude_files: list[Path]) -> None:
    store = claude_files[0]
    original = '{"mcpServers": {"files": {"command": "npx"}},   "note": "my own layout"}'
    store.write_text(original, encoding="utf-8")
    for _ in range(2):
        CLAUDE.set(True)
        CLAUDE.set(False)
    assert _copy(store).read_text(encoding="utf-8") == original
    store.write_text('{"mcpServers": {"new": {"command": "x"}}}', encoding="utf-8")
    CLAUDE.set(True)
    assert _copy(store).read_text(encoding="utf-8") == original
    assert "new" in _copy(store, ".before-madhura-latest").read_text(encoding="utf-8")


@pytest.mark.parametrize("app", ["claude", "codex"])
def test_an_emptied_file_is_not_taken_for_a_new_one(claude_files: list[Path], codex_file: Path, app: str) -> None:
    client, path, old = (CLAUDE, claude_files[0], '{"mcpServers": {"a": {"command": "x"}}}') if app == "claude" else (CODEX, codex_file, CODEX_OLD)
    path.write_text(old, encoding="utf-8")
    client.set(True)
    path.write_text("", encoding="utf-8")
    with pytest.raises(ClientError, match="is empty now.*before-madhura"):
        client.set(True)
    assert _copy(path).read_text(encoding="utf-8") == old and path.read_text() == ""


@pytest.mark.parametrize("before", [None, "", "\n", "{}"])
@pytest.mark.parametrize("app", ["claude", "codex"])
def test_a_file_with_nothing_but_madhura_connects_again_and_again(
    claude_files: list[Path], codex_file: Path, app: str, before: str | None
) -> None:
    """The user never had settings of their own: there is nothing to keep, and nothing to put back."""
    client, path = (CLAUDE, claude_files[0]) if app == "claude" else (CODEX, codex_file)
    if before is not None and not (app == "codex" and before == "{}"):
        path.write_text(before, encoding="utf-8")
    for _ in range(3):
        client.set(True)
        assert client.state() == CONNECTED
        client.set(False)
        assert client.state() == NOT_CONNECTED
    assert not list(path.parent.glob("*before-madhura*"))
    if app == "claude":
        path.write_text("", encoding="utf-8")
        client.set(True)  # emptied, but nothing was lost
        assert client.state() == CONNECTED


@pytest.mark.parametrize("app", ["claude", "codex"])
def test_a_copy_that_holds_only_madhura_is_no_copy(claude_files: list[Path], codex_file: Path, app: str) -> None:
    """Such copies were made before; they must neither lock the user out nor stand for their settings."""
    client, path = (CLAUDE, claude_files[0]) if app == "claude" else (CODEX, codex_file)
    client.set(True)
    _copy(path).write_bytes(path.read_bytes())
    path.write_text("", encoding="utf-8")
    client.set(True)
    assert client.state() == CONNECTED
    client.set(False)
    mine = '{"mcpServers": {"mine": {"command": "npx"}}}' if app == "claude" else 'model = "x"\n'
    path.write_text(mine, encoding="utf-8")
    client.set(True)
    assert _copy(path).read_text(encoding="utf-8") == mine


@pytest.mark.parametrize("app", ["claude", "codex"])
def test_an_emptied_file_names_the_newest_copy(claude_files: list[Path], codex_file: Path, app: str) -> None:
    if app == "claude":
        client, path = CLAUDE, claude_files[0]
        old, new = '{"theme": "dark"}', '{"theme": "dark", "mcpServers": {"mine": {"command": "npx"}}}'
    else:
        client, path = CODEX, codex_file
        old, new = 'model = "x"\n', 'model = "x"\n[mcp_servers.mine]\ncommand = "npx"\n'
    path.write_text(old, encoding="utf-8")
    client.set(True)
    client.set(False)
    path.write_text(new, encoding="utf-8")  # months later, with servers of their own
    client.set(True)
    path.write_text("", encoding="utf-8")
    with pytest.raises(ClientError) as said:
        client.set(True)
    named = next(c for c in path.parent.iterdir() if f"in {c.name}. Put" in str(said.value))
    assert named.read_text(encoding="utf-8") == new and _copy(path).read_text(encoding="utf-8") == old


def test_codex_comments_below_our_entry_stay(codex_file: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    codex_file.write_text(CODEX_OLD, encoding="utf-8")
    CODEX.set(True)
    mine = '\n# a note\n# [mcp_servers.old]\n# command = "x"\n\n# VPN only\n[mcp_servers.gh]\ncommand = "gh"\n# the end\n'
    codex_file.write_text(codex_file.read_text(encoding="utf-8") + mine, encoding="utf-8")
    comments = [line for line in mine.splitlines() if line.startswith("#")]
    monkeypatch.setattr(clients, "server_command", lambda: [r"D:\New\Madhura.exe", "--mcp"])
    for connect in (True, False):
        CODEX.set(connect)
        text = codex_file.read_text(encoding="utf-8")
        assert [line for line in text.splitlines() if line in comments] == comments
        assert text.index("# VPN only") < text.index("[mcp_servers.gh]")
        assert ("madhura" in text) is connect


def test_a_linked_settings_file_stays_a_link(codex_file: Path, tmp_path: Path) -> None:
    real = tmp_path / "dotfiles" / "codex.toml"
    real.parent.mkdir()
    real.write_text(CODEX_OLD, encoding="utf-8")
    try:
        codex_file.symlink_to(real)
    except OSError:
        pytest.skip("links need a permission here")
    CODEX.set(True)
    assert codex_file.is_symlink() and "madhura" in real.read_text(encoding="utf-8")
    assert _copy(real).read_text(encoding="utf-8") == CODEX_OLD


@pytest.mark.skipif(sys.platform == "win32", reason="Windows files take their folder's permissions")
def test_a_private_file_stays_private(codex_file: Path) -> None:
    codex_file.write_text(CODEX_OLD, encoding="utf-8")
    codex_file.chmod(0o600)
    CODEX.set(True)
    assert codex_file.stat().st_mode & 0o777 == _copy(codex_file).stat().st_mode & 0o777 == 0o600


def test_a_read_only_file_is_left_alone(codex_file: Path) -> None:
    codex_file.write_text(CODEX_OLD, encoding="utf-8")
    codex_file.chmod(0o444)
    try:
        if os.access(codex_file, os.W_OK):
            pytest.skip("this user may write anything")
        with pytest.raises(ClientError, match="read-only"):
            CODEX.set(True)
        assert codex_file.read_text(encoding="utf-8") == CODEX_OLD
    finally:
        codex_file.chmod(0o644)


def test_a_change_made_meanwhile_is_not_lost(claude_files: list[Path], monkeypatch: pytest.MonkeyPatch) -> None:
    store = claude_files[0]
    store.write_text("{}", encoding="utf-8")
    fsync = os.fsync

    def other_app_writes(fd: int) -> None:
        fsync(fd)
        store.write_text('{"theirs": 1}', encoding="utf-8")

    monkeypatch.setattr(clients.os, "fsync", other_app_writes)
    with pytest.raises(ClientError, match="another app"):
        CLAUDE.set(True)
    assert store.read_text(encoding="utf-8") == '{"theirs": 1}' and not list(store.parent.glob("*.madhura-tmp"))


def test_odd_values_in_the_files(claude_files: list[Path], codex_file: Path) -> None:
    store = claude_files[0]
    store.write_text('{"half": "\\ud83d", "mcpServers": {"madhura": {"command": "x", "args": 5}}}', encoding="utf-8")
    assert CLAUDE.state() == OUTDATED
    CLAUDE.set(True)
    assert json.loads(store.read_text(encoding="utf-8"))["half"] == "\ud83d" and CLAUDE.state() == CONNECTED
    codex_file.write_text('[[mcp_servers]]\nname = "x"\n', encoding="utf-8")
    assert CODEX.state() == NOT_CONNECTED
    with pytest.raises(ClientError, match="left alone"):
        CODEX.set(True)


def test_claude_code_that_keeps_the_entry_is_not_called_disconnected(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    class Failed:
        returncode, stdout, stderr = 1, "", "no"

    monkeypatch.setattr(clients, "_claude_cli", lambda: "claude")
    monkeypatch.setattr(clients, "_run_claude", lambda _cli, *_a: Failed)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    (tmp_path / ".claude.json").write_text(json.dumps({"mcpServers": {"madhura": {"command": COMMAND[0], "args": COMMAND[1:]}}}))
    with pytest.raises(ClientError, match="didn't remove"):
        CODE.set(False)


def test_the_button_comes_back_whatever_goes_wrong(octx: AppContext, qtbot: Any) -> None:  # noqa: F811
    from madhura.ui.pages.settings_page import SettingsPage

    def explode(_connect: bool) -> None:
        raise RecursionError("odd file")

    page = SettingsPage(octx)
    try:
        page.set_client(clients.Client("claude", "Claude app", lambda: NOT_CONNECTED, explode, ""), connect=True)
        qtbot.waitUntil(lambda: page.client_buttons["claude"].text() != "Working…", timeout=5000)
        assert octx.window.toasts[-1][1] == "error" and not octx.settings.get("connector_enabled")
    finally:
        page.deleteLater()
