"""Connect Madhura to the AI apps on this computer: Claude, Claude Code and Codex.

Each app keeps a list of MCP servers in a file of its own. Connecting adds one entry named
"madhura" and leaves everything else in that file as it was; the previous version is kept next to
it as ``<name>.before-madhura``. A file we can't read safely is never rewritten.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

try:
    import tomllib
except ImportError:  # Python 3.10, only possible from source
    tomllib = None  # type: ignore[assignment]

__all__ = ["Client", "ClientError", "CLIENTS", "server_command", "command_text", "SERVER_KEY"]

log = logging.getLogger(__name__)

SERVER_KEY = "madhura"
_BACKUP_SUFFIX = ".before-madhura"
_CLI_TIMEOUT_S = 60

#: Connection states.
CONNECTED, NOT_CONNECTED, NOT_INSTALLED, OUTDATED = "connected", "not_connected", "not_installed", "outdated"


class ClientError(RuntimeError):
    """Connecting failed; the message is shown to the user."""


def server_command() -> list[str]:
    """argv an AI app uses to start the connector of this copy of Madhura."""
    if getattr(sys, "frozen", False):
        return [sys.executable, "--mcp"]
    from madhura.platform import autostart

    python = Path(sys.executable)
    if python.name.lower() == "pythonw.exe" and python.with_name("python.exe").exists():
        python = python.with_name("python.exe")
    return [str(python), *autostart.source_module_args(), "--mcp"]


def command_text() -> str:
    """The same command as one line, for other apps."""
    command = server_command()
    if sys.platform == "win32":
        return subprocess.list2cmdline(command)
    import shlex

    return shlex.join(command)


# =========================================================================== files


def _write(path: Path, text: str, previous: bytes | None) -> None:
    """Replace *path* atomically, keeping the version before it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if previous is not None:
        path.with_name(path.name + _BACKUP_SUFFIX).write_bytes(previous)
    tmp = path.with_name(path.name + ".madhura-tmp")
    try:
        with open(tmp, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except OSError:
        tmp.unlink(missing_ok=True)
        raise


def _read_bytes(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def _load_json(path: Path) -> tuple[dict[str, Any], bytes | None]:
    raw = _read_bytes(path)
    if raw is None or not raw.strip():
        return {}, raw
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except ValueError as exc:
        raise ClientError(f"{path.name} has a mistake in it, so Madhura left it alone.") from exc
    if not isinstance(data, dict) or not isinstance(data.get("mcpServers", {}), dict):
        raise ClientError(f"{path.name} isn't in a form Madhura knows, so it was left alone.")
    return data, raw


def _entry_state(entry: Any) -> str:
    if not isinstance(entry, dict):
        return NOT_CONNECTED
    command = server_command()
    same = [str(entry.get("command", "")), *map(str, entry.get("args") or [])] == command
    return CONNECTED if same else OUTDATED


def _combined(states: list[str]) -> str:
    """One state for several copies of a config file."""
    if not states:
        return NOT_INSTALLED
    if all(s == CONNECTED for s in states):
        return CONNECTED
    return NOT_CONNECTED if all(s == NOT_CONNECTED for s in states) else OUTDATED


# =========================================================================== the Claude app


def claude_config_files() -> list[Path]:
    """``claude_desktop_config.json`` of every installed Claude app. The Windows Store version
    keeps its own copy of AppData, so there can be more than one."""
    name = "claude_desktop_config.json"
    if sys.platform == "win32":
        folders = []
        if os.environ.get("APPDATA"):
            folders.append(Path(os.environ["APPDATA"]) / "Claude")
        packages = Path(os.environ.get("LOCALAPPDATA", "")) / "Packages"
        if os.environ.get("LOCALAPPDATA") and packages.is_dir():
            folders += sorted(p / "LocalCache" / "Roaming" / "Claude" for p in packages.glob("*Claude*"))
    elif sys.platform == "darwin":
        folders = [Path.home() / "Library" / "Application Support" / "Claude"]
    else:
        folders = [Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "Claude"]
    return [f / name for f in folders if f.is_dir()]


def _claude_state() -> str:
    states = []
    for path in claude_config_files():
        try:
            data, _raw = _load_json(path)
        except (ClientError, OSError):
            states.append(NOT_CONNECTED)
            continue
        states.append(_entry_state(data.get("mcpServers", {}).get(SERVER_KEY)))
    return _combined(states)


def _claude_set(connect: bool) -> None:
    files = claude_config_files()
    if not files:
        raise ClientError("The Claude app wasn't found on this computer.")
    loaded = [(path, *_load_json(path)) for path in files]  # all readable before any is changed
    command = server_command()
    for path, data, raw in loaded:
        servers = dict(data.get("mcpServers", {}))
        if connect:
            servers[SERVER_KEY] = {"command": command[0], "args": command[1:]}
        elif servers.pop(SERVER_KEY, None) is None:
            continue
        data = {**data, "mcpServers": servers}
        _write(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n", raw)


# =========================================================================== Claude Code


def _claude_cli() -> str | None:
    found = shutil.which("claude")
    if found:
        return found
    name = "claude.exe" if sys.platform == "win32" else "claude"
    local = Path.home() / ".local" / "bin" / name
    return str(local) if local.is_file() else None


def _claude_code_state() -> str:
    if _claude_cli() is None:
        return NOT_INSTALLED
    folder = os.environ.get("CLAUDE_CONFIG_DIR")
    path = (Path(folder) if folder else Path.home()) / ".claude.json"
    try:
        if f'"{SERVER_KEY}"'.encode() not in (_read_bytes(path) or b""):
            return NOT_CONNECTED  # this file can be megabytes: only parse it when it matters
        data, _raw = _load_json(path)
    except (ClientError, OSError):
        return NOT_CONNECTED
    return _entry_state(data.get("mcpServers", {}).get(SERVER_KEY))


def _run_claude(cli: str, *args: str) -> subprocess.CompletedProcess[str]:
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        return subprocess.run(
            [cli, *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            stdin=subprocess.DEVNULL,
            cwd=Path.home(),
            timeout=_CLI_TIMEOUT_S,
            creationflags=flags,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ClientError("Claude Code didn't answer. Try again in a moment.") from exc


def _claude_code_set(connect: bool) -> None:
    """Claude Code rewrites its own settings while it runs, so its command does the change."""
    cli = _claude_cli()
    if cli is None:
        raise ClientError("Claude Code wasn't found on this computer.")
    _run_claude(cli, "mcp", "remove", "--scope", "user", SERVER_KEY)  # fails when there is none: fine
    if connect:
        done = _run_claude(cli, "mcp", "add", "--scope", "user", SERVER_KEY, "--", *server_command())
        if done.returncode != 0:
            log.warning("claude mcp add failed: %s", (done.stderr or done.stdout).strip()[:500])
            raise ClientError("Claude Code didn't accept the connection.")


# =========================================================================== Codex


def codex_config_file() -> Path:
    """Codex's settings, shared by its app, command and editor extension."""
    return Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "config.toml"


def _codex_load(raw: bytes | None) -> dict[str, Any]:
    if tomllib is None:
        raise ClientError("This needs Python 3.11 or newer. Copy the command below into Codex instead.")
    try:
        return tomllib.loads((raw or b"").decode("utf-8-sig"))
    except ValueError as exc:
        raise ClientError("Codex's config.toml has a mistake in it, so Madhura left it alone.") from exc


def _codex_state() -> str:
    path = codex_config_file()
    if not path.parent.is_dir():
        return NOT_INSTALLED
    try:
        servers = _codex_load(_read_bytes(path)).get("mcp_servers")
    except (ClientError, OSError):
        return NOT_CONNECTED
    return _entry_state(servers.get(SERVER_KEY) if isinstance(servers, dict) else None)


_TOML_TABLE = re.compile(r"^\s*\[")
_TOML_OURS = re.compile(rf"""^\s*\[\s*mcp_servers\s*\.\s*["']?{SERVER_KEY}["']?\s*[.\]]""")


def _without_ours(text: str) -> str:
    """*text* without the ``[mcp_servers.madhura]`` table and its sub-tables."""
    kept: list[str] = []
    ours = False
    for line in text.splitlines(keepends=True):
        if _TOML_TABLE.match(line):
            ours = _TOML_OURS.match(line) is not None
        if not ours:
            kept.append(line)
    return "".join(kept)


def _others(config: dict[str, Any]) -> dict[str, Any]:
    servers = {k: v for k, v in (config.get("mcp_servers") or {}).items() if k != SERVER_KEY}
    return {**{k: v for k, v in config.items() if k != "mcp_servers"}, "mcp_servers": servers}


def _codex_set(connect: bool) -> None:
    path = codex_config_file()
    if not path.parent.is_dir():
        raise ClientError("Codex wasn't found on this computer.")
    raw = _read_bytes(path)
    before = _codex_load(raw)
    old = (raw or b"").decode("utf-8-sig")
    text = _without_ours(old)
    if connect:
        command = server_command()
        text = text.rstrip() + ("\n\n" if text.strip() else "")
        text += (
            f"[mcp_servers.{SERVER_KEY}]\n"
            f"command = {json.dumps(command[0], ensure_ascii=False)}\n"
            f"args = {json.dumps(command[1:], ensure_ascii=False)}\n"
        )
    if text == old:
        return
    try:
        after = _codex_load(text.encode("utf-8"))
    except ClientError:
        after = None
    entry = (after or {}).get("mcp_servers", {}).get(SERVER_KEY)
    right = _entry_state(entry) == CONNECTED if connect else entry is None
    if after is None or not right or _others(after) != _others(before):
        raise ClientError("Codex's config.toml is written in a way Madhura can't change safely, so it was left alone.")
    _write(path, text, raw)


# =========================================================================== the list


@dataclass(frozen=True)
class Client:
    """One AI app: ``state()`` is quick; ``set(True/False)`` connects or disconnects (may take
    seconds, raises :class:`ClientError` or OSError)."""

    key: str
    name: str
    state: Callable[[], str]
    set: Callable[[bool], None]
    #: What the user does next, after connecting.
    then: str


CLIENTS: tuple[Client, ...] = (
    Client("claude", "Claude app", _claude_state, _claude_set, "Quit Claude completely and open it again."),
    Client("claude_code", "Claude Code", _claude_code_state, _claude_code_set, "It's there in your next Claude Code session."),
    Client("codex", "Codex", _codex_state, _codex_set, "Quit Codex and open it again."),
)
