"""Settings → Connections: one entry is added to (and removed from) each AI app's own settings
file, everything else in there stays, and a file that can't be read safely is never rewritten."""

from __future__ import annotations

import json
import tomllib
from pathlib import Path
from typing import Any

import pytest
from test_o_support import octx  # noqa: F401

from madhura.connector import clients
from madhura.connector.clients import CONNECTED, NOT_CONNECTED, NOT_INSTALLED, OUTDATED, ClientError
from madhura.context import AppContext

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
    finally:
        page.deleteLater()
