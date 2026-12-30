"""The records server in `examples/the-records`, over MCP as Claude Code starts it."""

from __future__ import annotations

import ast
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / "examples" / "the-records" / "records.py"


@pytest.fixture
def records(tmp_path: Path) -> Path:
    folder = tmp_path / "decisions"
    folder.mkdir()
    (folder / "0002-later.md").write_text("# 0002: Later\n\nSecond.\n", encoding="utf-8")
    (folder / "0001-first.md").write_text("# 0001: First\n\nCafé.\n", encoding="utf-8")
    (folder / "notes.txt").write_text("not a record", encoding="utf-8")
    (tmp_path / "UNKNOWNS.md").write_text("# Unknowns\n", encoding="utf-8")
    (tmp_path / "private.md").write_text("# Private\n", encoding="utf-8")
    return tmp_path


def _serve(folder: Path, *lines: str) -> list[dict[str, Any]]:
    """What the server says to these lines, run by the interpreter alone, with no packages."""
    done = subprocess.run(
        [sys.executable, "-I", "-S", SERVER, folder / "decisions", folder / "UNKNOWNS.md"],
        input="".join(f"{line}\n" for line in lines).encode(),
        capture_output=True,
        timeout=30,
        check=False,
    )
    assert done.returncode == 0, done.stderr.decode()
    return [json.loads(line) for line in done.stdout.decode().splitlines()]


def _ask(method: str, params: dict[str, Any] | None = None, number: int = 1) -> str:
    return json.dumps({"jsonrpc": "2.0", "id": number, "method": method, "params": params or {}})


def _call(folder: Path, tool: str, **arguments: object) -> dict[str, Any]:
    [reply] = _serve(folder, _ask("tools/call", {"name": tool, "arguments": arguments}))
    result: dict[str, Any] = reply["result"]
    return result


def test_it_opens_as_mcp_has_it(records: Path) -> None:
    hello = {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t"}}
    opened, tools = _serve(
        records,
        _ask("initialize", hello),
        json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
        _ask("tools/list", number=2),
    )
    assert opened["result"]["protocolVersion"] == "2025-06-18"
    assert opened["result"]["capabilities"] == {"tools": {}}
    assert (opened["id"], tools["id"]) == (1, 2)
    assert [tool["name"] for tool in tools["result"]["tools"]] == ["list", "read"]
    assert all(tool["inputSchema"]["type"] == "object" for tool in tools["result"]["tools"])


def test_list_names_each_record_with_its_title(records: Path) -> None:
    said = _call(records, "list")["content"][0]["text"]
    assert said.splitlines() == [
        "0001-first.md: 0001: First",
        "0002-later.md: 0002: Later",
        "UNKNOWNS.md: Unknowns",
    ]


def test_read_gives_a_record_whole(records: Path) -> None:
    result = _call(records, "read", name="0001-first.md")
    assert result["content"] == [{"type": "text", "text": "# 0001: First\n\nCafé.\n"}]
    assert not result["isError"]


@pytest.mark.parametrize("name", ["../private.md", "private.md", "notes.txt", "", 7, None])
def test_read_gives_nothing_it_doesnt_list(records: Path, name: object) -> None:
    result = _call(records, "read", name=name)
    assert result["isError"]
    assert "list" in result["content"][0]["text"]


def test_what_it_doesnt_know_is_an_error_and_it_goes_on(records: Path) -> None:
    replies = _serve(
        records,
        "not json",
        _ask("resources/list", number=5),
        _ask("tools/call", {"name": "write"}, number=6),
        _ask("ping", number=7),
    )
    codes = [reply.get("error", {}).get("code") for reply in replies]
    assert codes == [-32700, -32601, -32602, None]
    assert replies[-1]["result"] == {}


@pytest.mark.parametrize(
    ("line", "code"),
    [
        ("null", -32600),
        ("7", -32600),
        ('"identity"', -32600),
        ("[1]", -32600),
        ('{"id": 1, "method": "tools/call", "params": [1]}', -32602),
        ('{"id": 1, "method": "initialize", "params": "x"}', -32602),
        ('{"id": 1, "method": "tools/call", "params": {"name": "read", "arguments": "x"}}', -32602),
        ('{"id": 1, "method": "tools/call", "params": {"name": ["list"]}}', -32602),
    ],
)
def test_json_of_the_wrong_shape_is_an_error_and_it_goes_on(
    records: Path, line: str, code: int
) -> None:
    refused, after = _serve(records, line, _ask("ping", number=2))
    assert refused["error"]["code"] == code
    assert after == {"jsonrpc": "2.0", "id": 2, "result": {}}


@pytest.mark.parametrize(
    ("places", "says"),
    [
        ([], "name a folder"),
        (["decisionz"], "decisionz"),
        (["decisions", "missing.md"], "missing.md"),
        (["empty"], "empty"),
        (["latin"], "bad.md"),
        (["decisions", "other/0001-first.md"], "0001-first.md"),
    ],
)
def test_what_it_cant_serve_stops_it_at_the_start(
    records: Path, places: list[str], says: str
) -> None:
    """Claude Code goes on without a server that dies in a moot; one run by hand has to say why."""
    (records / "empty").mkdir()
    (records / "latin").mkdir()
    (records / "latin" / "bad.md").write_bytes(b"# Caf\xe9\n")
    (records / "other").mkdir()
    (records / "other" / "0001-first.md").write_text("# Another\n", encoding="utf-8")
    done = subprocess.run(
        [sys.executable, SERVER, *(records / place for place in places)],
        input=b"",
        capture_output=True,
        timeout=30,
        check=False,
    )
    assert done.returncode != 0
    assert says in done.stderr.decode()
    assert "Traceback" not in done.stderr.decode()


def test_a_folder_named_like_a_record_isnt_one(records: Path) -> None:
    (records / "decisions" / "0003-folder.md").mkdir()
    assert "0003" not in _call(records, "list")["content"][0]["text"]


def test_it_keeps_to_the_syntax_an_older_python_reads() -> None:
    """`python3` on a Mac is 3.9, and it's that one Claude Code starts."""
    ast.parse(SERVER.read_text(encoding="utf-8"), feature_version=(3, 9))


@pytest.mark.enable_socket  # for asyncio's own socket pair; the client is on pipes
def test_a_library_client_can_use_it(records: Path) -> None:
    """The mcp package's own client, so the protocol isn't only this file's reading of it."""
    import asyncio

    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    async def run() -> tuple[list[str], str]:
        given = StdioServerParameters(
            command=sys.executable, args=[str(SERVER), str(records / "decisions")]
        )
        async with stdio_client(given) as (read, write), ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()
            said = await session.call_tool("read", {"name": "0002-later.md"})
            return [tool.name for tool in tools.tools], said.content[0].text  # type: ignore[union-attr]

    names, text = asyncio.run(run())
    assert names == ["list", "read"]
    assert text.startswith("# 0002: Later")
