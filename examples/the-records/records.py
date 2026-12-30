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


def records(places: list[str]) -> dict[str, str]:
    """Each record's text by its file name, read once, before anything is asked.

    What can't be served stops the server here, where whoever runs it by hand sees why. `read` looks
    a name up in this, and no path an agent sends reaches the disk.
    """
    if not places:
        sys.exit("records.py: name a folder of Markdown files, or a file")
    found: dict[str, str] = {}
    for place in map(Path, places):
        paths = sorted(p for p in place.glob("*.md") if p.is_file()) if place.is_dir() else [place]
        if not paths:
            sys.exit(f"records.py: no Markdown files in {place}")
        for path in paths:
            if path.name in found:
                sys.exit(f"records.py: two records are named {path.name}; the second is {path}")
            try:
                found[path.name] = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError) as error:
                sys.exit(f"records.py: can't read {path}: {error}")
    return found


def title(text: str) -> str:
    """A record's first line, without its heading marks."""
    return text.partition("\n")[0].lstrip("#").strip()


def call(tool: str, wanted: object, offered: dict[str, str]) -> dict[str, Any]:
    """What a tool gives back: for a name not on offer, an error the agent reads."""
    missing = False
    if tool == "list":
        text = "\n".join(f"{name}: {title(record)}" for name, record in offered.items())
    elif isinstance(wanted, str) and wanted in offered:
        text = offered[wanted]
    else:
        missing = True
        text = f"There's no record named {wanted!r}. Use a name that list gives."
    return {"content": [{"type": "text", "text": text}], "isError": missing}


def refusal(code: int, message: str) -> dict[str, Any]:
    """An error as JSON-RPC has it."""
    return {"error": {"code": code, "message": message}}


def answer(asked: dict[str, Any], offered: dict[str, str]) -> dict[str, Any]:
    """The `result` or the `error` for one request."""
    method, params = asked.get("method"), asked.get("params") or {}
    if not isinstance(params, dict):
        return refusal(-32602, "params isn't an object")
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
        tool, arguments = params.get("name"), params.get("arguments") or {}
        if tool not in [each["name"] for each in TOOLS]:
            return refusal(-32602, f"no tool named {tool!r}")
        if not isinstance(arguments, dict):
            return refusal(-32602, "arguments isn't an object")
        return {"result": call(str(tool), arguments.get("name"), offered)}
    return refusal(-32601, f"no method {method!r}")


def main(places: list[str]) -> None:
    """Answer each line of standard input until it ends."""
    offered = records(places)
    for line in sys.stdin.buffer:
        number = None
        try:
            asked = json.loads(line)
        except ValueError:
            said = refusal(-32700, "not JSON")
        else:
            if not isinstance(asked, dict):
                said = refusal(-32600, "not a request")
            elif "id" not in asked:
                continue  # a notification, which takes no answer
            else:
                number, said = asked["id"], answer(asked, offered)
        # json.dumps keeps to ASCII, whatever encoding this terminal has.
        print(json.dumps({"jsonrpc": "2.0", "id": number, **said}), flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
