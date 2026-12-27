"""Connect Madhura to the AI apps on this computer: Claude, Claude Code and Codex.

Each app keeps a list of MCP servers in a file of its own. Connecting adds one entry named
"madhura" and leaves everything else in that file as it was. The version from before Madhura was
ever added stays next to it as ``<name>.before-madhura``, unless it held nothing of the user's. A file
we can't read safely is never rewritten.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import stat
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from madhura import paths

try:
    import tomllib
except ImportError:  # Python 3.10, only possible from source
    tomllib = None  # type: ignore[assignment]

__all__ = ["Client", "ClientError", "CLIENTS", "server_command", "command_text", "SERVER_KEY"]

log = logging.getLogger(__name__)

SERVER_KEY = "madhura"
#: The user's own version of the file, kept for good, and the one from before the latest Connect.
_BACKUP_SUFFIX = ".before-madhura"
_LATEST_SUFFIX = ".before-madhura-latest"
_CLI_TIMEOUT_S = 60

#: Connection states.
CONNECTED, NOT_CONNECTED, NOT_INSTALLED, OUTDATED = "connected", "not_connected", "not_installed", "outdated"


class ClientError(RuntimeError):
    """Connecting failed; the message is shown to the user."""


def server_command() -> list[str]:
    """argv an AI app uses to start the connector of this copy of Madhura.

    A data folder of the user's own is part of it: AI apps pass few environment variables on, so
    the connector would look for a Madhura that uses the standard folder.
    """
    ours = ["--mcp"]
    folder = paths.custom_data_dir()
    if folder is not None:
        ours += ["--data-dir", str(folder)]
    if getattr(sys, "frozen", False):
        return [sys.executable, *ours]
    from madhura.platform import autostart

    python = Path(sys.executable)
    if python.name.lower() == "pythonw.exe" and python.with_name("python.exe").exists():
        python = python.with_name("python.exe")
    return [str(python), *autostart.source_module_args(), *ours]


def command_text() -> str:
    """The same command as one line, for other apps."""
    command = server_command()
    if sys.platform == "win32":
        return subprocess.list2cmdline(command)
    import shlex

    return shlex.join(command)


# =========================================================================== files


def _create(path: Path, data: bytes, mode: int) -> None:
    """Write a new file only its owner can read, then give it *mode* (these files can hold keys)."""
    path.unlink(missing_ok=True)
    with open(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0), 0o600), "wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    if sys.platform != "win32":
        os.chmod(path, mode)


def _has_theirs(raw: bytes | None) -> bool:
    """True when settings (JSON or TOML) hold anything besides our entry."""
    text = (raw or b"").decode("utf-8-sig", "replace")
    try:
        data = json.loads(text)
    except (ValueError, RecursionError):
        return bool(_without_ours(text).strip())  # TOML, or nothing at all
    if not isinstance(data, dict):
        return True
    servers = data.pop("mcpServers", {})
    return bool(data) or not isinstance(servers, dict) or bool(servers.keys() - {SERVER_KEY})


def _keep_copy(path: Path, previous: bytes, mode: int, *, had_ours: bool) -> None:
    """Keep the user's version from before the change, if there is anything of theirs in it. The
    first copy is never overwritten, and a version that already has our entry never replaces one
    that doesn't."""
    first = path.with_name(path.name + _BACKUP_SUFFIX)
    kept = _read_bytes(first)
    if not _has_theirs(previous) or previous == kept:
        return
    if not _has_theirs(kept):
        _create(first, previous, mode)
    elif not had_ours:
        _create(path.with_name(path.name + _LATEST_SUFFIX), previous, mode)


def _write(path: Path, text: str, previous: bytes | None, *, had_ours: bool) -> None:
    """Replace *path* atomically with *text*, keeping *previous* (what it held when it was read)."""
    path = path.resolve()  # a link (dotfiles folders) stays a link
    path.parent.mkdir(parents=True, exist_ok=True)
    data = text.encode("utf-8")
    mode = 0o600
    if previous is not None:
        if not os.access(path, os.W_OK):
            raise ClientError(f"{path.name} is read-only, so Madhura left it alone.")
        mode = stat.S_IMODE(path.stat().st_mode)
        _keep_copy(path, previous, mode, had_ours=had_ours)
    tmp = path.with_name(path.name + ".madhura-tmp")
    try:
        _create(tmp, data, mode)
        if _read_bytes(path) != previous:
            raise ClientError(f"{path.name} was changed by another app just now. Try again.")
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def _read_bytes(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def _refuse_emptied(path: Path, raw: bytes | None) -> None:
    """An empty file next to a copy of the user's settings means something went wrong with it: say
    so, and name the newest copy."""
    if raw is None or raw.strip():
        return
    real = path.resolve()
    copies = [real.with_name(real.name + suffix) for suffix in (_LATEST_SUFFIX, _BACKUP_SUFFIX)]
    copies = [c for c in copies if _has_theirs(_read_bytes(c))]
    if copies:
        copy = max(copies, key=lambda c: c.stat().st_mtime)
        raise ClientError(f"{path.name} is empty now. Your earlier settings are next to it, in {copy.name}. Put them back first.")


def _load_json(path: Path) -> tuple[dict[str, Any], bytes | None]:
    raw = _read_bytes(path)
    if raw is None or not raw.strip():
        _refuse_emptied(path, raw)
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
    args = entry.get("args") or []
    if not isinstance(args, list):
        return OUTDATED
    return CONNECTED if [str(entry.get("command", "")), *map(str, args)] == server_command() else OUTDATED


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
        had_ours = SERVER_KEY in servers
        if connect:
            servers[SERVER_KEY] = {"command": command[0], "args": command[1:]}
        elif servers.pop(SERVER_KEY, None) is None:
            continue
        data = {**data, "mcpServers": servers}
        text = json.dumps(data, indent=2, ensure_ascii=False)
        try:
            text.encode("utf-8")
        except UnicodeEncodeError:  # half an emoji somewhere: only the escaped form can hold it
            text = json.dumps(data, indent=2)
        _write(path, text + "\n", raw, had_ours=had_ours)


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
    elif _claude_code_state() not in (NOT_CONNECTED, NOT_INSTALLED):
        raise ClientError("Claude Code didn't remove the connection. Try again in a moment.")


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
    """*text* without the ``[mcp_servers.madhura]`` table and its sub-tables. Comments and blank
    lines after our last value stay: they belong to what follows."""
    kept: list[str] = []
    after: list[str] = []
    ours = False
    for line in text.splitlines(keepends=True):
        if _TOML_TABLE.match(line):
            ours = _TOML_OURS.match(line) is not None
            kept += after
            after = []
            if ours:
                continue
        if not ours:
            kept.append(line)
        elif not line.strip() or line.lstrip().startswith("#"):
            after.append(line)
        else:
            after = []
    return "".join(kept + after)


def _others(config: dict[str, Any]) -> dict[str, Any]:
    servers = {k: v for k, v in (config.get("mcp_servers") or {}).items() if k != SERVER_KEY}
    return {**{k: v for k, v in config.items() if k != "mcp_servers"}, "mcp_servers": servers}


def _codex_set(connect: bool) -> None:
    path = codex_config_file()
    if not path.parent.is_dir():
        raise ClientError("Codex wasn't found on this computer.")
    raw = _read_bytes(path)
    _refuse_emptied(path, raw)
    before = _codex_load(raw)
    if not isinstance(before.get("mcp_servers", {}), dict):
        raise ClientError("Codex's config.toml isn't in a form Madhura knows, so it was left alone.")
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
    elif text != old:
        text = text.rstrip() + "\n" if text.strip() else ""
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
    _write(path, text, raw, had_ours=SERVER_KEY in before.get("mcp_servers", {}))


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
