"""The connector: lets an AI app on this computer (Claude, Codex) read and plan the user's day.

``Madhura --mcp`` is a tiny MCP server on stdin/stdout that the AI app starts (:mod:`.server`).
It holds no data and opens no file: every tool call goes through the local pipe (:mod:`.link`) to
the running Madhura, which does the work (:mod:`madhura.services.connector`). One process writes
the database, the window refreshes at once, and the user can switch it off in Settings.
"""
