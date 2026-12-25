"""Several clients, each with its own server process, write to one memory file at the same time.

    uv run python bench/stress.py "<machine>" --clients 8 --seconds 300

Every write that a client was told is stored must be there at the end, no attribute may have two open values, and
the file must be sound. Some writes read back, correct or forget. Writes bench/results/stress.json.
"""

import argparse
import asyncio
import json
import random
import re
import sqlite3
import statistics
import sys
import tempfile
import time
from pathlib import Path

from mcp import Client, StdioServerParameters
from mcp.client.stdio import stdio_client

PEOPLE = 40


async def client(number: int, db: Path, end: float) -> dict:
    rng, kept, gone, errors, times = random.Random(number), set(), set(), [], []
    command = StdioServerParameters(command=sys.executable, args=["-m", "dated_memory_mcp", "--db", str(db)])
    async with Client(stdio_client(command)) as server:

        async def call(tool: str, **args) -> dict:
            start = time.perf_counter()
            r = await server.call_tool(tool, args)
            times.append(time.perf_counter() - start)
            if r.is_error:
                errors.append(r.content[0].text)
            return r.structured_content or {}

        i = 0
        while time.monotonic() < end:
            i += 1
            # Everybody writes about the same people, so that they meet in the same attributes.
            person, value = (
                f"Person {rng.randrange(PEOPLE)}",
                f"v{number:02}x{i:05}",
            )  # one length, so that no value is the beginning of another
            since = f"{rng.randint(2015, 2025)}-{rng.randint(1, 12):02}"
            about = {"subject": person, "attribute": rng.choice(["employer", "home city", "manager"]), "source": "user"}
            out = await call("remember", **about, value=value, since=since, quote=f"{person}: {value}")
            if "fact" not in out:
                continue
            fact, what = out["fact"]["id"], rng.random()
            if what < 0.05:
                await call("forget", fact_ids=[fact])
                gone.add(value)
                continue
            if what < 0.1:
                await call("correct", fact_id=fact, value=value + "b", quote=f"no, {value}b", source="user")
                value += "b"
            elif what < 0.3:
                await call("recall", query=person)
            kept.add(value)
    return {"kept": kept, "gone": gone, "errors": errors, "times": times}


async def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("machine")
    p.add_argument("--clients", type=int, default=8)
    p.add_argument("--seconds", type=int, default=300)
    a = p.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "m.db"
        done = await asyncio.gather(*(client(n, path, time.monotonic() + a.seconds) for n in range(a.clients)))
        db = sqlite3.connect(path)
        stored = {v for (v,) in db.execute("SELECT value FROM facts")}
        kept, gone = set().union(*(d["kept"] for d in done)), set().union(*(d["gone"] for d in done))
        raw = path.read_bytes()
        times = sorted(t for d in done for t in d["times"])
        result = {
            "machine": a.machine,
            "clients": a.clients,
            "seconds": a.seconds,
            "calls": len(times),
            "failed_calls": sum(len(d["errors"]) for d in done),
            "stored": len(kept),
            "lost": len(kept - stored),
            "forgotten": len(gone),
            "forgotten_but_still_in_the_file": len({m.decode() for m in re.findall(rb"v\d\dx\d{5}", raw)} & gone),
            "attributes_with_two_open_values": db.execute(
                "SELECT count(*) FROM (SELECT 1 FROM facts WHERE ends IS NULL AND until IS NULL AND claim = 0 AND several = 0 "
                "AND corrected_by IS NULL GROUP BY subject_key, attribute_key HAVING count(*) > 1)"
            ).fetchone()[0],
            "file_check": db.execute("PRAGMA integrity_check").fetchone()[0],
            "call_ms_median": round(1000 * statistics.median(times), 1),
            "call_ms_99_percent": round(1000 * times[int(0.99 * len(times))], 1),
        }
        print({e for d in done for e in d["errors"]})
    (Path(__file__).parent / "results" / "stress.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
