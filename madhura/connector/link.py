"""The connector's side of the local pipe to the running Madhura.

One call per connection, one line each way: ``call {json}`` → ``reply {json}`` (see
``services.single_instance``). The pipe only accepts the user who runs Madhura.
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import time
from typing import Any

from PySide6.QtNetwork import QLocalSocket

from madhura import paths
from madhura.services.single_instance import CALL_PREFIX, REPLY_PREFIX, server_names

__all__ = ["LinkError", "call", "is_running", "open_madhura"]

log = logging.getLogger(__name__)

_CONNECT_MS = 500
#: A call answers in milliseconds; this covers a PC waking up or a busy database.
_REPLY_MS = 15_000
#: How long a Madhura we just opened may take until it answers.
_START_S = 25.0
_POLL_S = 0.25

NOT_OPEN = "Madhura isn't open, and it couldn't be opened from here. Ask the user to open Madhura, then try again."
NO_ANSWER = (
    "Madhura is open but didn't answer. It may be an older version: ask the user to quit it from the tray icon and open the"
    " newest one."
)


class LinkError(RuntimeError):
    """Madhura could not be reached; the message is written for the user's AI app."""


def _connect() -> QLocalSocket | None:
    for name in server_names(paths.data_dir(create=False)):
        sock = QLocalSocket()
        sock.connectToServer(name)
        if sock.waitForConnected(_CONNECT_MS):
            return sock
        sock.abort()
    return None


def is_running() -> bool:
    """True when a Madhura is listening."""
    sock = _connect()
    if sock is None:
        return False
    sock.disconnectFromServer()
    return True


def _exchange(sock: QLocalSocket, request: dict[str, Any]) -> dict[str, Any]:
    sock.write(CALL_PREFIX + json.dumps(request).encode("ascii") + b"\n")
    sock.flush()
    data = b""
    deadline = time.monotonic() + _REPLY_MS / 1000.0
    while True:
        while b"\n" in data:
            line, data = data.split(b"\n", 1)
            if line.startswith(REPLY_PREFIX):
                reply = json.loads(line[len(REPLY_PREFIX) :])
                if isinstance(reply, dict):
                    return reply
        left = int((deadline - time.monotonic()) * 1000)
        if left <= 0 or not (sock.bytesAvailable() or sock.waitForReadyRead(left)):
            raise LinkError(NO_ANSWER)
        data += bytes(sock.readAll().data())


def call(tool: str, arguments: dict[str, Any], client: str = "") -> dict[str, Any]:
    """Run *tool* in the running Madhura (opening it first when it isn't) and return its reply:
    ``{"ok": true, "result": …}`` or ``{"ok": false, "error": "…"}``. Raises :class:`LinkError`."""
    sock = _connect()
    if sock is None:
        if not open_madhura():
            raise LinkError(NOT_OPEN)
        deadline = time.monotonic() + _START_S
        while sock is None and time.monotonic() < deadline:
            time.sleep(_POLL_S)
            sock = _connect()
        if sock is None:
            raise LinkError(NOT_OPEN)
    try:
        return _exchange(sock, {"tool": tool, "arguments": arguments, "client": client})
    except ValueError as exc:
        raise LinkError(NO_ANSWER) from exc
    finally:
        sock.disconnectFromServer()


def _in_store_package() -> bool:
    """True when this process runs inside a Windows Store app's package (started by the Store
    version of Claude): Madhura must not start in there, its new files would be private to it."""
    if sys.platform != "win32":
        return False
    import ctypes

    size = ctypes.c_uint32(0)
    try:
        return ctypes.windll.kernel32.GetCurrentPackageFullName(ctypes.byref(size), None) != 15700
    except (AttributeError, OSError):
        return False


def _open_with_explorer(env: dict[str, str]) -> None:
    """Windows starts Madhura as if the user had clicked it: outside the AI app's package and job."""
    explorer = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "explorer.exe")
    subprocess.Popen([explorer, sys.executable], env=env, close_fds=True)


def open_madhura() -> bool:
    """Start Madhura in the tray, on its own, outside the AI app. True when it was started."""
    if not getattr(sys, "frozen", False):
        return False  # a source checkout is started by hand
    from madhura.platform.autostart import prepare_relaunch_environment

    env = dict(os.environ)
    prepare_relaunch_environment(env)
    try:
        if sys.platform == "win32":
            if _in_store_package():
                if paths.custom_data_dir() is not None:
                    return False  # Explorer can't pass the folder on, and the wrong plan would open
                _open_with_explorer(env)
                return True
            flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
            command = [sys.executable, "--minimized"]
            try:
                subprocess.Popen(command, env=env, close_fds=True, creationflags=flags | subprocess.CREATE_BREAKAWAY_FROM_JOB)
            except PermissionError:  # the AI app's job lets nothing out, and may end all in it when it closes
                if paths.custom_data_dir() is None:
                    _open_with_explorer(env)
                else:
                    subprocess.Popen(command, env=env, close_fds=True, creationflags=flags)
            return True
        null = subprocess.DEVNULL
        subprocess.Popen(
            [sys.executable, "--minimized"], env=env, close_fds=True, start_new_session=True, stdin=null, stdout=null, stderr=null
        )
        return True
    except OSError:
        log.warning("Could not open Madhura", exc_info=True)
        return False
