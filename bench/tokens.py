"""Is the token limit really a limit? Fills results in several scripts and counts them with a real tokenizer.

    uv run python bench/tokens.py <folder with node_modules/gpt-tokenizer>

Needs `npm install gpt-tokenizer` in that folder, so it is not part of the tests. Its result is in
results/tokens.json. o200k_base is used because its vocabulary can be had offline. It is not Claude's.
"""

import json
import random
import subprocess
import sys
import tempfile
from pathlib import Path

from dated_memory_mcp.budget import MOST, count
from dated_memory_mcp.server import build
from dated_memory_mcp.store import Source, Store

SCRIPTS = {
    "english": "Sara said that she moved to the Globex office near the river after the summer and likes it there",
    "german": "Übermorgen beginnt die Wohnungsübergabe mit der Hausverwaltung und dem Handwerksbetrieb in Köln",
    "urdu": "سارہ نے بتایا کہ وہ گرمیوں کے بعد دریا کے قریب نئے دفتر میں کام کرنے لگی ہے اور خوش ہے",
    "chinese": "萨拉说她在夏天之后搬到了河边的新办公室工作并且很喜欢那里的环境和同事们",
    "emoji": "🎂 🧳 🚲 🏠 🧪 🎹 🛠️ 📦 🥐 🌧️ 🚉 🪴 🧭 🔧 🪁 🧊",
    "numbers": "2026-03-14 88213 0.5521 192.168.4.17 #A7F3 +353-1-5550182 9f86d081884c 1,284.50",
    "links": "https://example.test/a8Zk2/pages?id=9931&ref=xK7Qp#part-3 see also ftp://files.example.test/x_91.tar.gz",
}


async def payloads() -> list[dict]:
    from mcp import Client

    rng = random.Random(7)
    out = []
    for script, words in SCRIPTS.items():
        with tempfile.TemporaryDirectory() as d:
            store = Store(Path(d) / "m.db")
            for i in range(40):
                bits = words.split() if script != "chinese" else list(words)
                rng.shuffle(bits)
                text = ("" if script == "chinese" else " ").join(bits)
                kind = rng.choice(["user", "web"])
                source = Source(kind, text[:480], f"https://example.test/{rng.getrandbits(40):x}" if kind == "web" else None)
                store.remember(
                    f"Subject {i}", f"topic {i}", text[: rng.randint(8, 60)], source, since=rng.choice([None, "2026-03"])
                )
            async with Client(build(store)) as c:
                for limit in (200, 700, MOST):
                    for tool, args in (
                        ("recall", {"query": ""}),
                        ("recall", {"query": "topic"}),
                        ("history", {"subject": "Subject 3"}),
                    ):
                        text = (await c.call_tool(tool, {**args, "max_tokens": limit})).content[0].text
                        out.append(
                            {"script": script, "limit": limit, "ours": count(text), "bytes": len(text.encode()), "text": text}
                        )
    return out


def main() -> None:
    import asyncio

    rows = asyncio.run(payloads())
    code = """
import { readFileSync } from 'node:fs'; import { createRequire } from 'node:module';
const { encode } = createRequire(process.argv[1] + '/')('gpt-tokenizer/encoding/o200k_base');
console.log(JSON.stringify(JSON.parse(readFileSync(0)).map(t => encode(t).length)));"""
    folder = str(Path(sys.argv[1]).resolve())
    ran = subprocess.run(
        ["node", "--input-type=module", "-e", code, folder],
        input=json.dumps([r["text"] for r in rows]),
        capture_output=True,
        text=True,
        check=True,
    )
    for r, n in zip(rows, json.loads(ran.stdout), strict=True):
        r["real"] = n
        del r["text"]
    by = {}
    for s in SCRIPTS:
        mine = [r for r in rows if r["script"] == s]
        by[s] = {
            "bytes_per_real_token": round(sum(r["bytes"] for r in mine) / sum(r["real"] for r in mine), 2),
            "highest_real_over_limit": round(max(r["real"] / r["limit"] for r in mine), 2),
        }
    result = {
        "tokenizer": "o200k_base from gpt-tokenizer",
        "results_checked": len(rows),
        "over_our_limit": sum(r["ours"] > r["limit"] for r in rows),
        "real_over_limit": sum(r["real"] > r["limit"] for r in rows),
        "real_over_our_estimate": sum(r["real"] > r["ours"] for r in rows),
        "by_script": by,
    }
    (Path(__file__).parent / "results" / "tokens.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


main()
