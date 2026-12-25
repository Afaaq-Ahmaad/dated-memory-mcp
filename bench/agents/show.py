"""What the agent did, for reading: show.py dev --memory dated --wrong"""

import argparse
import json
from pathlib import Path

p = argparse.ArgumentParser()
p.add_argument("set", help="dev-small, dev-large, test-small or test-large")
p.add_argument("--memory", default="dated")
p.add_argument("--model")
p.add_argument("--life")
p.add_argument("--wrong", action="store_true", help="only questions answered wrongly")
p.add_argument("--told", action="store_true", help="only what was stored")
a = p.parse_args()
for line in (Path(__file__).parents[2] / ".cache" / "agents" / f"{a.set}.jsonl").open():
    r = json.loads(line)
    if r["memory"] != a.memory or (a.model and a.model not in r["model"]) or (a.life and a.life != r["life"]):
        continue
    if (a.wrong and (r["kind"] == "told" or r["right"])) or (a.told and r["kind"] != "told"):
        continue
    mark = "" if r["kind"] == "told" else ("  RIGHT" if r["right"] else "  WRONG")
    print(f"\n## {r['life']} {r['model'][7:13]} {r['run']} [{r['kind']}]{mark}  {r['text'][:200]}\n   -> {r['answer'][:300]}")
    for c in r["calls"]:
        print("   *", c["tool"], json.dumps({k: v for k, v in c["input"].items() if k != "answer"}, ensure_ascii=False)[:420])
        print("       ", c.get("result", "")[:420].replace("\n", " "))
