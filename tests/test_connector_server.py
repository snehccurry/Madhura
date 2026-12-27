"""``Madhura --mcp``: both generations of the protocol, and the real pipe to a running app."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtWidgets import QApplication
from test_o_support import octx  # noqa: F401

from madhura import __version__
from madhura.connector import catalog
from madhura.connector.server import MODERN_VERSIONS, McpServer
from madhura.context import AppContext
from madhura.services.connector import ConnectorService
from madhura.services.single_instance import SingleInstance, server_name_for, server_names

REPO_ROOT = Path(__file__).resolve().parent.parent
MODERN = {
    "io.modelcontextprotocol/protocolVersion": MODERN_VERSIONS[-1],
    "io.modelcontextprotocol/clientInfo": {"name": "claude-ai", "version": "1"},
    "io.modelcontextprotocol/clientCapabilities": {},
}


class Client:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any], str]] = []
        self.reply: dict[str, Any] = {"ok": True, "result": {"hello": "नमस्ते"}}
        self.server = McpServer(self._call)
        self._id = 0

    def _call(self, tool: str, args: dict[str, Any], client: str) -> dict[str, Any]:
        self.calls.append((tool, args, client))
        return self.reply

    def __call__(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        self._id += 1
        line = json.dumps({"jsonrpc": "2.0", "id": self._id, "method": method, "params": params or {}})
        answer = self.server.handle_line(line.encode())
        assert answer is not None and "\n" not in answer and answer.isascii()
        out = json.loads(answer)
        assert out["id"] == self._id
        return out


def test_handshake_clients() -> None:
    c = Client()
    for asked, got in (("2025-06-18", "2025-06-18"), ("2024-11-05", "2024-11-05"), ("1999-01-01", "2025-11-25")):
        r = c("initialize", {"protocolVersion": asked, "capabilities": {}, "clientInfo": {"name": "claude-code", "version": "2"}})["result"]
        assert r["protocolVersion"] == got and r["serverInfo"]["version"] == __version__ and "tools" in r["capabilities"]
        assert "resultType" not in r
    assert c.server.handle_line(b'{"jsonrpc":"2.0","method":"notifications/initialized"}') is None
    assert c("ping")["result"] == {}
    tools = c("tools/list")["result"]
    assert [t["name"] for t in tools["tools"]] == [t["name"] for t in catalog.TOOLS] and "ttlMs" not in tools
    r = c("tools/call", {"name": "get_day", "arguments": {"date": "today"}})["result"]
    assert r["isError"] is False and json.loads(r["content"][0]["text"]) == {"hello": "नमस्ते"}
    assert c.calls == [("get_day", {"date": "today"}, "claude-code")]


def test_modern_clients() -> None:
    c = Client()
    d = c("server/discover", {"_meta": MODERN})["result"]
    assert d["supportedVersions"] == list(MODERN_VERSIONS) and d["resultType"] == "complete" and d["cacheScope"] == "public"
    assert d["_meta"]["io.modelcontextprotocol/serverInfo"]["name"] == "madhura"
    t = c("tools/list", {"_meta": MODERN})["result"]
    assert t["resultType"] == "complete" and t["ttlMs"] > 0
    assert c("tools/call", {"name": "get_day", "_meta": MODERN})["result"]["resultType"] == "complete"
    assert c.calls[-1][2] == "claude-ai"
    e = c("tools/list", {"_meta": MODERN | {"io.modelcontextprotocol/protocolVersion": "2099-01-01"}})["error"]
    assert e["code"] == -32022 and e["data"]["requested"] == "2099-01-01" and MODERN_VERSIONS[-1] in e["data"]["supported"]


def test_errors_never_end_the_connection() -> None:
    c = Client()
    for line, code in ((b"{nope", -32700), (b"5", -32600), (b"[]", -32600), (b'{"jsonrpc":"1.0","id":1,"method":"ping"}', -32600), (b"[" * 100_000, -32700)):
        assert json.loads(c.server.handle_line(line) or "")["error"]["code"] == code
    assert c("resources/list")["error"]["code"] == -32601
    assert c("tools/call", {"name": "rm"})["error"]["code"] == -32602
    assert c("tools/call", {"name": "get_day", "arguments": []})["error"]["code"] == -32602
    assert c("prompts/get", {"name": "nope"})["error"]["code"] == -32602
    assert c.server.handle_line(b'{"jsonrpc":"2.0","id":4,"result":{}}') is None
    batch = json.loads(c.server.handle_line(b'[{"jsonrpc":"2.0","id":1,"method":"ping"},{"jsonrpc":"2.0","method":"x"}]') or "")
    assert [m["id"] for m in batch] == [1]
    c.reply = {"ok": False, "error": "There is no goal 9."}
    r = c("tools/call", {"name": "change_goal", "arguments": {"id": 9}})["result"]
    assert r["isError"] is True and r["content"][0]["text"] == "There is no goal 9."


def test_prompts_tell_the_ai_not_to_write_fears() -> None:
    c = Client()
    assert [p["name"] for p in c("prompts/list")["result"]["prompts"]] == ["plan_my_day", "review_my_day"]
    text = c("prompts/get", {"name": "plan_my_day", "arguments": {"about": "dentist at 3"}})["result"]["messages"][0]["content"]["text"]
    assert "dentist at 3" in text and "don't write it for me" in text
    assert "Never write, suggest, guess, reword or translate one." in catalog.INSTRUCTIONS


# --------------------------------------------------------------------------- the real thing


def test_the_folder_as_written_is_tried_too(tmp_path: Path) -> None:
    assert server_names(tmp_path)[0] == server_name_for(tmp_path)
    assert 1 <= len(server_names(tmp_path)) <= 2


def _mcp(data_dir: Path, messages: list[dict[str, Any]], prelude: str = "") -> subprocess.Popen[bytes]:
    """A real ``--mcp`` process that was sent *messages*. (Both ends of a named pipe can't live in
    one process, so the app's side runs here and the connector's side there.)"""
    code = f"import sys\n{prelude}\nfrom madhura.app import main\nsys.exit(main(['madhura', '--mcp']))"
    env = os.environ | {"MADHURA_DATA_DIR": str(data_dir), "PYTHONPATH": str(REPO_ROOT)}
    proc = subprocess.Popen([sys.executable, "-c", code], env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert proc.stdin is not None
    proc.stdin.write("".join(json.dumps(m) + "\n" for m in messages).encode())
    proc.stdin.close()
    proc.stdin = None
    return proc


def _call(rid: int, tool: str, **args: Any) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": rid, "method": "tools/call", "params": {"name": tool, "arguments": args}}


@pytest.fixture
def guard(data_dir: Path, qapp: QApplication) -> Iterator[SingleInstance]:
    guard = SingleInstance(data_dir)
    guard.disabled = False
    yield guard
    guard.release()


def test_a_separate_process_plans_the_day(octx: AppContext, guard: SingleInstance, qtbot: Any) -> None:  # noqa: F811
    """A real ``--mcp`` process on stdin/stdout, through the real pipe, into the running app."""
    octx.settings.update(connector_enabled=True)
    guard.call_handler = ConnectorService(octx).handle
    assert guard.listen()
    hello = {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "claude-ai", "version": "1"}}
    proc = _mcp(
        guard.lock_path.parent,
        [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": hello},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            _call(2, "add_goals", goals=[{"title": "Écrire à Riya 💊", "person": "Riya"}]),
            _call(3, "get_day"),
        ],
    )
    qtbot.waitUntil(lambda: proc.poll() is not None, timeout=30_000)
    out, err = proc.communicate()
    assert proc.returncode == 0, err.decode()
    lines = [json.loads(x) for x in out.splitlines()]
    assert [m["id"] for m in lines] == [1, 2, 3]
    day = json.loads(lines[2]["result"]["content"][0]["text"])
    assert day["goals"][0]["title"] == "Écrire à Riya 💊" and day["goals"][0]["person"] == "Riya"
    assert octx.repo.tasks_for_date(octx.today())[0].title == "Écrire à Riya 💊"


def test_madhura_closed(tmp_path: Path, qapp: QApplication) -> None:
    proc = _mcp(tmp_path / "nowhere", [_call(1, "get_day")])
    out, err = proc.communicate(timeout=60)
    result = json.loads(out)["result"]
    assert proc.returncode == 0, err.decode()
    assert result["isError"] is True and "isn't open" in result["content"][0]["text"]
    assert not (tmp_path / "nowhere").exists()  # looking for Madhura creates nothing


def test_an_older_madhura_never_answers(guard: SingleInstance, qtbot: Any) -> None:
    assert guard.listen()  # it listens for "show", and ignores calls
    proc = _mcp(guard.lock_path.parent, [_call(1, "get_day")], "from madhura.connector import link; link._REPLY_MS = 300")
    qtbot.waitUntil(lambda: proc.poll() is not None, timeout=30_000)
    result = json.loads(proc.communicate()[0])["result"]
    assert result["isError"] is True and "older version" in result["content"][0]["text"]


def test_an_endless_line_is_cut_off(guard: SingleInstance, qtbot: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from madhura.services import single_instance as si

    monkeypatch.setattr(si, "_MAX_BUFFER", 10_000)
    guard.call_handler = lambda _r: pytest.fail("called")
    assert guard.listen()
    code = (
        "import sys, time\nfrom PySide6.QtCore import QCoreApplication\nfrom PySide6.QtNetwork import QLocalSocket\n"
        "app = QCoreApplication([])\ns = QLocalSocket()\ns.connectToServer(sys.argv[1])\nassert s.waitForConnected(5000)\n"
        "for _ in range(200):\n    s.write(b'call ' + b'x' * 5000)\n    if not s.waitForBytesWritten(200): break\n"
        "    if s.waitForDisconnected(5): break\n"
        "print(s.state() == QLocalSocket.LocalSocketState.UnconnectedState)"
    )
    proc = subprocess.Popen([sys.executable, "-c", code, guard.server_name], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    qtbot.waitUntil(lambda: proc.poll() is not None, timeout=30_000)
    out, err = proc.communicate()
    assert out.strip() == b"True", err.decode()
    assert guard.is_listening and guard._clients == []


def test_stopping_with_a_caller_still_connected(guard: SingleInstance, qtbot: Any) -> None:
    assert guard.listen()
    code = (
        "import sys, time\nfrom PySide6.QtCore import QCoreApplication\nfrom PySide6.QtNetwork import QLocalSocket\n"
        "app = QCoreApplication([])\ns = QLocalSocket()\ns.connectToServer(sys.argv[1])\nassert s.waitForConnected(5000)\n"
        "s.write(b'call half')\ns.waitForBytesWritten(1000)\nprint(s.waitForDisconnected(20000))"
    )
    proc = subprocess.Popen([sys.executable, "-c", code, guard.server_name], stdout=subprocess.PIPE)
    qtbot.waitUntil(lambda: any(guard._buffers.values()), timeout=30_000)
    guard.release()
    qtbot.waitUntil(lambda: proc.poll() is not None, timeout=30_000)
    assert proc.communicate()[0].strip() == b"True"


def test_a_custom_data_folder_is_part_of_the_command(octx: AppContext, guard: SingleInstance, qtbot: Any, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """AI apps pass few variables on, so the connector gets the folder as an argument and still finds the open app."""
    from madhura.connector import clients

    octx.settings.update(connector_enabled=True)
    guard.call_handler = ConnectorService(octx).handle
    assert guard.listen()
    monkeypatch.setenv("MADHURA_DATA_DIR", str(guard.lock_path.parent))
    command = clients.server_command()
    assert command[-3:] == ["--mcp", "--data-dir", str(guard.lock_path.parent)] and command[-1] in clients.command_text()
    env = {k: v for k, v in os.environ.items() if k != "MADHURA_DATA_DIR"}
    proc = subprocess.Popen(command, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert proc.stdin is not None
    proc.stdin.write((json.dumps(_call(1, "add_goals", goals=[{"title": "Found it"}])) + "\n").encode())
    proc.stdin.close()
    proc.stdin = None
    qtbot.waitUntil(lambda: proc.poll() is not None, timeout=30_000)
    out, err = proc.communicate()
    assert proc.returncode == 0, err.decode()
    assert json.loads(out)["result"]["isError"] is False
    assert [t.title for t in octx.repo.tasks_for_date(octx.today())] == ["Found it"]


def test_the_standard_data_folder_is_not_spelled_out(monkeypatch: pytest.MonkeyPatch) -> None:
    from madhura.connector import clients

    monkeypatch.delenv("MADHURA_DATA_DIR", raising=False)
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    assert clients.server_command()[-1] == "--mcp"
