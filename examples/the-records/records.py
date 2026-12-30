"""An MCP server over a folder's Markdown files: `list` names them, `read` gives one whole.

    python3 records.py <folder or file> ...

It speaks MCP over stdio itself, on the standard library alone. Claude Code goes on without a server
that won't start, and the `python3` it finds may not be the one council-of-the-wise and its `mcp`
package are installed in. A server of your own would be shorter on that package.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

TOOLS = [
    {
        "name": "list",
        "description": "The records there are, each by its file name and title.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "read",
        "description": "One record, whole.",
        "inputSchema": {
            "type": "object",
            "properties": {"name": {"type": "string", "description": "Its name, as list has it"}},
            "required": ["name"],
        },
    },
]


def records(places: list[str]) -> dict[str, Path]:
    """The files on offer by name. `read` looks a name up here, so no path reaches the disk."""
    found: dict[str, Path] = {}
    for place in map(Path, places):
        for path in sorted(place.glob("*.md")) if place.is_dir() else [place]:
            found[path.name] = path
    return found


def title(path: Path) -> str:
    """A record's first line, without its heading marks."""
    with path.open(encoding="utf-8") as file:
        return file.readline().lstrip("#").strip()


def call(name: str, arguments: dict[str, Any], places: list[str]) -> dict[str, Any]:
    """What a tool gives back: for a name not on offer, an error the agent reads."""
    offered = records(places)
    if name == "list":
        text = "\n".join(f"{key}: {title(path)}" for key, path in offered.items())
        return {"content": [{"type": "text", "text": text}], "isError": False}
    wanted = arguments.get("name")
    if not isinstance(wanted, str) or wanted not in offered:
        text = f"There's no record named {wanted!r}. Use a name that list gives."
        return {"content": [{"type": "text", "text": text}], "isError": True}
    text = offered[wanted].read_text(encoding="utf-8")
    return {"content": [{"type": "text", "text": text}], "isError": False}


def answer(asked: dict[str, Any], places: list[str]) -> dict[str, Any]:
    """The `result` or the `error` for one request."""
    method, params = asked.get("method"), asked.get("params") or {}
    if method == "initialize":
        return {
            "result": {
                "protocolVersion": params.get("protocolVersion", "2025-06-18"),
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "records", "version": "1"},
            }
        }
    if method == "ping":
        return {"result": {}}
    if method == "tools/list":
        return {"result": {"tools": TOOLS}}
    if method == "tools/call":
        name = params.get("name")
        if name not in {tool["name"] for tool in TOOLS}:
            return {"error": {"code": -32602, "message": f"no tool named {name!r}"}}
        return {"result": call(name, params.get("arguments") or {}, places)}
    return {"error": {"code": -32601, "message": f"no method {method!r}"}}


def main(places: list[str]) -> None:
    """Answer each line of standard input until it ends."""
    for line in sys.stdin.buffer:
        try:
            asked = json.loads(line)
        except ValueError:
            asked, said = {}, {"error": {"code": -32700, "message": "not JSON"}}
        else:
            if "id" not in asked:
                continue  # a notification, which takes no answer
            said = answer(asked, places)
        # json.dumps keeps to ASCII, whatever encoding this terminal has.
        print(json.dumps({"jsonrpc": "2.0", "id": asked.get("id"), **said}), flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
