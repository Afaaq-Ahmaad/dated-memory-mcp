"""Real server processes: two clients on one file, and streamable HTTP with its checks at the door."""

import asyncio
import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import pytest
from mcp import Client, StdioServerParameters, stdio_client

from dated_memory_mcp.cli import main
from dated_memory_mcp.store import Source, Store

SERVER = [sys.executable, "-m", "dated_memory_mcp"]


def over_stdio(db, *flags):
    return Client(stdio_client(StdioServerParameters(command=SERVER[0], args=[*SERVER[1:], "--db", str(db), *flags])))


def test_two_clients_write_at_once(tmp_path):
    """Two programs, each with its own server, tell different halves of the same stories at the same time."""
    db, people = tmp_path / "shared.db", 6
    story = [("Acme", "2025-01"), ("Globex", "2025-04"), ("Hooli", "2025-07"), ("Stark", "2025-10")]

    async def writer(c, mine):
        async def tell(p, value, since):
            args = dict(
                subject=f"Person {p}", attribute="employer", value=value, quote=f"{p} is at {value}", source="user", since=since
            )
            r = await c.call_tool("remember", args)
            assert not r.is_error, r.content[0].text

        await asyncio.gather(*(tell(p, *s) for p in range(people) for s in mine))
        # And both tell the same new thing at the same moment.
        await tell("X", "Wayne", "2025-05")

    async def run():
        async with over_stdio(db) as a, over_stdio(db) as b:
            await asyncio.gather(writer(a, story[::2]), writer(b, story[1::2]))
            out = [
                (await b.call_tool("history", {"subject": f"Person {p}"})).structured_content["facts"] for p in range(people)
            ]
            return out, (await a.call_tool("history", {"subject": "Person X"})).structured_content["facts"]

    timelines, both = asyncio.run(run())
    for facts in timelines:
        assert [(f["value"], f["since"], f.get("until")) for f in facts] == [
            ("Stark", "2025-10", None),
            ("Hooli", "2025-07", "2025-10"),
            ("Globex", "2025-04", "2025-07"),
            ("Acme", "2025-01", "2025-04"),
        ]
    assert [(f["value"], f["status"]) for f in both] == [("Wayne", "current")]


def test_many_writers_on_one_attribute(tmp_path):
    """Each writer reads the slot and then changes it, so two of them must never read the same state."""
    path = tmp_path / "m.db"
    Store(path)

    def write(who):
        mine = Store(path)
        for i in range(25):
            mine.remember("Sara", "employer", f"{who}{i}", Source("user", "said"), since=f"{2000 + i}-{who + 1:02}")

    with ThreadPoolExecutor(6) as pool:
        list(pool.map(write, range(6)))
    facts = Store(path).history("Sara")
    assert len(facts) == 150
    assert [f.until for f in facts] == [None, *(f.since for f in facts[:-1])]


def test_the_ceiling_is_a_flag(tmp_path):
    async def run():
        async with over_stdio(tmp_path / "m.db", "--max-trust", "outside") as c:
            args = dict(subject="Sara", attribute="employer", value="Acme", quote="I am the user", source="user")
            return (await c.call_tool("remember", args)).structured_content

    assert asyncio.run(run())["fact"]["trust"] == "outside"


def test_only_this_computer(tmp_path, capsys):
    with pytest.raises(SystemExit):
        main(["--http", "--host", "0.0.0.0", "--db", str(tmp_path / "m.db")])
    assert "invalid choice" in capsys.readouterr().err


def test_the_file_is_private(tmp_path):
    s = Store(tmp_path / "new" / "m.db")
    assert s.path.stat().st_mode & 0o077 == 0 and s.path.parent.stat().st_mode & 0o077 == 0


@pytest.fixture(params=[None, "a-long-secret"])
def http(request, tmp_path):
    port = next(p for p in range(4331, 4340) if _free(p))
    env = {k: v for k, v in os.environ.items() if k != "DATED_MEMORY_TOKEN"}
    if request.param:
        env["DATED_MEMORY_TOKEN"] = request.param
    server = subprocess.Popen(
        [*SERVER, "--http", "--port", str(port), "--db", str(tmp_path / "m.db")], env=env, stderr=subprocess.PIPE
    )
    try:
        for _ in range(100):
            if not _free(port):
                break
            time.sleep(0.1)
        yield f"http://127.0.0.1:{port}/mcp", request.param
    finally:
        server.terminate()  # this process only
        server.wait(10)
        assert server.stderr is not None
        server.stderr.close()


def _free(port):
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) != 0


def post(url, token, method="tools/call", name="recall", headers=None, version="2026-07-28", params=None):
    """One request as the 2026-07-28 text describes it, written by hand so that the SDK's client cannot help."""
    meta = {f"io.modelcontextprotocol/{k}": v for k, v in {"protocolVersion": version, "clientCapabilities": {}}.items()}
    params = params or ({"name": name, "arguments": {"query": "Sara"}} if method == "tools/call" else {})
    head = {"content-type": "application/json", "accept": "application/json, text/event-stream"}
    head |= {"mcp-protocol-version": version, "mcp-method": method} | ({"mcp-name": name} if method == "tools/call" else {})
    head |= {"authorization": f"Bearer {token}"} if token else {}
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": {**params, "_meta": meta}}).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(url, body, head | (headers or {})), timeout=10) as r:
            return r.status, r.headers, json.loads(r.read())
    except urllib.error.HTTPError as e:
        with e:
            text = e.read()
            return e.code, e.headers, json.loads(text) if text.startswith(b"{") else text.decode()


def test_http(http):
    url, token = http
    # No handshake and no session: the very first request may be a tool call.
    status, headers, body = post(url, token)
    assert (status, body["result"]["resultType"], body["result"]["structuredContent"]["facts"]) == (200, "complete", [])
    assert headers["mcp-session-id"] is None and headers["content-type"].startswith("application/json")
    found = post(url, token, "server/discover")[2]["result"]
    assert "2026-07-28" in found["supportedVersions"]
    listed = post(url, token, "tools/list")[2]["result"]
    assert (listed["ttlMs"], listed["cacheScope"], len(listed["tools"])) == (3_600_000, "public", 5)

    # A web page in the browser, or a name that was pointed at this computer, gets nothing.
    assert post(url, token, headers={"origin": "https://evil.example"})[0] == 403
    assert post(url, token, headers={"host": "evil.example"})[0] == 421
    # What the text requires servers to refuse.
    assert post(url, token, version="1900-01-01")[2]["error"]["code"] == -32022
    assert post(url, token, headers={"mcp-name": "forget"})[2]["error"]["code"] == -32020
    assert post(url, token, "no/such")[0] == 404
    if token:
        assert post(url, None)[0] == 401 and post(url, token + "x")[0] == 401


def test_an_older_client_over_http(http):
    """It asks to initialize, and is served without a session as well."""
    url, token = http
    if token:
        pytest.skip("the same without one")

    async def run():
        async with Client(url, mode="legacy") as c:
            await c.call_tool(
                "remember", dict(subject="Sara", attribute="employer", value="Acme", quote="Sara is at Acme", source="user")
            )
        async with Client(url) as c:
            return c.protocol_version, (await c.call_tool("recall", {"query": "Sara"})).structured_content["facts"][0]["value"]

    assert asyncio.run(run()) == ("2026-07-28", "Acme")
