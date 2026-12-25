"""The server in two minutes, without a model: uv run python examples/tour.py

It starts the real server over stdio with an empty memory in a temporary folder and calls its tools.
"""

import asyncio
import sys
import tempfile
from pathlib import Path

from mcp import Client, StdioServerParameters
from mcp.client.stdio import stdio_client


def line(f: dict) -> str:
    until = f" until {f['until']}" if "until" in f else ""
    who = f["source"]["kind"] if "source" in f else f["trust"]
    return f"      {f['subject']} | {f['attribute']} | {f['value']} | {f['status']}, since {f['since']}{until} | {who}"


async def main() -> None:
    with tempfile.TemporaryDirectory() as folder:
        command = ["-m", "dated_memory_mcp", "--db", str(Path(folder) / "memory.db")]
        async with Client(stdio_client(StdioServerParameters(command=sys.executable, args=command))) as server:

            async def call(why: str, tool: str, **args) -> dict:
                print(f"\n{why}\n   {tool}({', '.join(f'{k}={v!r}' for k, v in args.items() if k != 'quote')})")
                out = (await server.call_tool(tool, args)).structured_content or {}
                if "message" in out:
                    print("   ->", out.get("outcome", ""), "|", out["message"])
                for f in out.get("facts", []):
                    print(line(f))
                return out

            print(f"Connected, protocol {server.protocol_version}")
            sara = {"subject": "Sara", "attribute": "employer", "source": "user"}
            await call("You: Sara works at Acme, since January.", "remember", **sara, value="Acme", since="2026-01", quote="Sara works at Acme, since January.")  # fmt: skip
            await call("You: Sara joined Globex in April.", "remember", **sara, value="Globex", since="2026-04", quote="Sara joined Globex in April.")  # fmt: skip
            await call("Where does Sara work?", "recall", query="Sara work")
            await call("Where did she work in March?", "recall", query="Sara work", when="2026-03")
            page = {"source": "web", "source_ref": "https://example.test/team", "quote": "Sara Lind, Initech"}
            await call("A web page says something else.", "remember", **(sara | page), value="Initech", since="2026-06")
            out = await call("So what is held now?", "recall", query="Sara work")
            await call("Who is Tom? Nobody said.", "recall", query="Where does Tom work?")
            await call("You: forget that she is at Globex.", "forget", fact_ids=[out["facts"][0]["id"]])
            await call("What is left?", "history", subject="Sara")


if __name__ == "__main__":
    asyncio.run(main())
