"""``Madhura --mcp``: a Model Context Protocol server on stdin/stdout.

Speaks both generations of the protocol: ``initialize`` (2024-11-05 to 2025-11-25) and the
2026-07-28 style, where each request names its version in ``_meta`` and ``server/discover``
replaces the handshake. One JSON message per line; nothing else is ever written to stdout.
"""

from __future__ import annotations

import json
import logging
import os
import sys
from collections.abc import Callable, Mapping
from typing import Any, BinaryIO

from madhura import APP_NAME, __version__
from madhura.connector import catalog

__all__ = ["McpServer", "run", "HANDSHAKE_VERSIONS", "MODERN_VERSIONS"]

log = logging.getLogger(__name__)

HANDSHAKE_VERSIONS: tuple[str, ...] = ("2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25")
MODERN_VERSIONS: tuple[str, ...] = ("2026-07-28",)

_META_VERSION = "io.modelcontextprotocol/protocolVersion"
_META_CLIENT = "io.modelcontextprotocol/clientInfo"
_META_SERVER = "io.modelcontextprotocol/serverInfo"

_PARSE_ERROR, _INVALID_REQUEST, _METHOD_NOT_FOUND, _INVALID_PARAMS, _INTERNAL = -32700, -32600, -32601, -32602, -32603
_UNSUPPORTED_VERSION = -32022
#: The lists only change with a new version of Madhura.
_LIST_TTL_MS = 3_600_000
#: Longest line accepted (a call is a few KB at most).
_MAX_LINE = 1_000_000

#: (tool, arguments, client name) → {"ok": bool, "result": …, "error": str}
Caller = Callable[[str, dict[str, Any], str], Mapping[str, Any]]


class _RpcError(Exception):
    def __init__(self, code: int, message: str, data: Any = None) -> None:
        super().__init__(message)
        self.code, self.message, self.data = code, message, data


class McpServer:
    """Turns one incoming message into at most one answer (no I/O here, so it is easy to test)."""

    def __init__(self, caller: Caller) -> None:
        self._call = caller
        self._client = ""

    # ------------------------------------------------------------------ messages
    def handle_line(self, line: bytes) -> str | None:
        """Answer one line; None for notifications and empty lines."""
        if not line.strip():
            return None
        if len(line) > _MAX_LINE:
            return self._dump(self._error(None, _INVALID_REQUEST, "Message too long"))
        try:
            message = json.loads(line)
        except (ValueError, RecursionError):
            return self._dump(self._error(None, _PARSE_ERROR, "Not valid JSON"))
        if isinstance(message, list):  # batches, 2025-03-26
            replies = [r for r in (self.handle(m) for m in message) if r is not None]
            if not message:
                return self._dump(self._error(None, _INVALID_REQUEST, "Empty batch"))
            return self._dump(replies) if replies else None
        reply = self.handle(message)
        return None if reply is None else self._dump(reply)

    def handle(self, message: Any) -> dict[str, Any] | None:
        """Answer one decoded message; None for notifications and answers."""
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
            return self._error(None, _INVALID_REQUEST, "Not a JSON-RPC 2.0 message")
        method, rid = message.get("method"), message.get("id")
        if not isinstance(method, str):
            return None if "result" in message or "error" in message else self._error(rid, _INVALID_REQUEST, "No method")
        if "id" not in message:
            return None  # a notification
        if isinstance(rid, bool) or not isinstance(rid, (str, int)):
            return self._error(None, _INVALID_REQUEST, "Bad id")
        params = message.get("params")
        if params is None:
            params = {}
        if not isinstance(params, dict):
            return self._error(rid, _INVALID_PARAMS, "params must be an object")
        try:
            modern = self._check_version(params)
            result = self._dispatch(method, params)
        except _RpcError as exc:
            return self._error(rid, exc.code, exc.message, exc.data)
        except Exception:  # noqa: BLE001 - one bad call must not end the connection
            log.exception("%s failed", method)
            return self._error(rid, _INTERNAL, "Something went wrong in Madhura's connector")
        if modern or method == "server/discover":
            result = {"resultType": "complete", **result, "_meta": {_META_SERVER: _server_info()}}
        else:
            result = {k: v for k, v in result.items() if k not in ("ttlMs", "cacheScope")}
        return {"jsonrpc": "2.0", "id": rid, "result": result}

    def _check_version(self, params: dict[str, Any]) -> bool:
        """True for a 2026-07-28 style request; raises when it asks for a version we don't speak."""
        meta = params.get("_meta")
        if not isinstance(meta, dict):
            return False
        self._remember_client(meta.get(_META_CLIENT))
        version = meta.get(_META_VERSION)
        if version is None:
            return False
        if version not in MODERN_VERSIONS:
            supported = [*MODERN_VERSIONS, *reversed(HANDSHAKE_VERSIONS)]
            raise _RpcError(_UNSUPPORTED_VERSION, "Unsupported protocol version", {"supported": supported, "requested": str(version)})
        return True

    def _remember_client(self, info: Any) -> None:
        if isinstance(info, dict) and isinstance(info.get("name"), str):
            self._client = info["name"][:60]

    # ------------------------------------------------------------------ methods
    def _dispatch(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        if method == "initialize":
            self._remember_client(params.get("clientInfo"))
            asked = params.get("protocolVersion")
            version = asked if asked in HANDSHAKE_VERSIONS else HANDSHAKE_VERSIONS[-1]
            return {
                "protocolVersion": version,
                "capabilities": _capabilities(),
                "serverInfo": _server_info(),
                "instructions": catalog.INSTRUCTIONS,
            }
        if method == "server/discover":
            return {
                "supportedVersions": list(MODERN_VERSIONS),
                "capabilities": _capabilities(),
                "instructions": catalog.INSTRUCTIONS,
                "ttlMs": _LIST_TTL_MS,
                "cacheScope": "public",
            }
        if method == "ping":
            return {}
        if method == "tools/list":
            return {"tools": list(catalog.TOOLS), "ttlMs": _LIST_TTL_MS, "cacheScope": "public"}
        if method == "prompts/list":
            return {"prompts": list(catalog.PROMPTS), "ttlMs": _LIST_TTL_MS, "cacheScope": "public"}
        if method == "prompts/get":
            return self._get_prompt(params)
        if method == "tools/call":
            return self._call_tool(params)
        raise _RpcError(_METHOD_NOT_FOUND, f"Unknown method: {method[:80]}")

    def _get_prompt(self, params: dict[str, Any]) -> dict[str, Any]:
        name, arguments = params.get("name"), params.get("arguments")
        prompt = next((p for p in catalog.PROMPTS if p["name"] == name), None)
        if prompt is None:
            raise _RpcError(_INVALID_PARAMS, "Unknown prompt")
        messages = catalog.prompt_messages(prompt["name"], arguments if isinstance(arguments, dict) else None)
        return {"description": prompt["description"], "messages": messages}

    def _call_tool(self, params: dict[str, Any]) -> dict[str, Any]:
        name, arguments = params.get("name"), params.get("arguments")
        if name not in catalog.TOOL_NAMES:
            raise _RpcError(_INVALID_PARAMS, f"Unknown tool: {str(name)[:80]}")
        if arguments is None:
            arguments = {}
        if not isinstance(arguments, dict):
            raise _RpcError(_INVALID_PARAMS, "arguments must be an object")
        from madhura.connector.link import LinkError

        try:
            reply = self._call(str(name), arguments, self._client)
        except LinkError as exc:
            reply = {"ok": False, "error": str(exc)}
        ok = bool(reply.get("ok"))
        text = json.dumps(reply.get("result"), ensure_ascii=False) if ok else str(reply.get("error") or "That didn't work.")
        return {"content": [{"type": "text", "text": text}], "isError": not ok}

    # ------------------------------------------------------------------ shapes
    @staticmethod
    def _error(rid: Any, code: int, message: str, data: Any = None) -> dict[str, Any]:
        error: dict[str, Any] = {"code": code, "message": message}
        if data is not None:
            error["data"] = data
        return {"jsonrpc": "2.0", "id": rid, "error": error}

    @staticmethod
    def _dump(message: Any) -> str:
        return json.dumps(message, separators=(",", ":"))  # ASCII: any text survives any pipe


def _capabilities() -> dict[str, Any]:
    return {"tools": {"listChanged": False}, "prompts": {"listChanged": False}}


def _server_info() -> dict[str, str]:
    return {"name": APP_NAME.lower(), "title": APP_NAME, "version": __version__}


# =========================================================================== stdin / stdout


def _windows_stream(which: int, mode: str) -> BinaryIO | None:
    """The pipe the AI app gave a windowed exe, where Python itself may have set no sys.stdin."""
    import ctypes
    import msvcrt

    kernel32 = ctypes.windll.kernel32
    kernel32.GetStdHandle.restype = ctypes.c_void_p
    handle = kernel32.GetStdHandle(which)
    if not handle or handle == ctypes.c_void_p(-1).value:
        return None
    flags = os.O_BINARY | (os.O_RDONLY if "r" in mode else os.O_WRONLY)
    try:
        return os.fdopen(msvcrt.open_osfhandle(handle, flags), mode, closefd=False)
    except OSError:
        return None


def _streams() -> tuple[BinaryIO, BinaryIO] | None:
    stdin = getattr(sys.stdin, "buffer", None)
    stdout = getattr(sys.stdout, "buffer", None)
    if sys.platform == "win32":
        stdin = stdin or _windows_stream(-10, "rb")
        stdout = stdout or _windows_stream(-11, "wb")
    return (stdin, stdout) if stdin is not None and stdout is not None else None


def run() -> int:
    """Serve until the AI app closes our stdin. Returns the exit code."""
    streams = _streams()
    if streams is None:
        return 2  # started by hand, without anyone to talk to
    stdin, stdout = streams
    sys.stdout = sys.stderr  # a stray print() must never end up inside the protocol
    logging.basicConfig(level=logging.WARNING, stream=sys.stderr) if sys.stderr is not None else logging.disable()

    from madhura.connector import link

    server = McpServer(link.call)
    for line in iter(stdin.readline, b""):
        reply = server.handle_line(line)
        if reply is None:
            continue
        try:
            stdout.write(reply.encode("ascii") + b"\n")
            stdout.flush()
        except OSError:
            break  # the AI app is gone
    return 0
