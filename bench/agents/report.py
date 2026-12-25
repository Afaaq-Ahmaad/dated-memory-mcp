"""Turn the cached runs of a set of lives into the result files that the README is made from.

    uv run python bench/agents/report.py <set> <name> <start> [<start>]

  bench/results/<name>.json            the counts
  bench/results/<name>_answers.jsonl   every question with the answer and how it was judged

Tool calls and transcripts stay in the cache, because Claude Code puts the account's name in them.
"""

import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path

from run import SETS, background, background_asks, right

ROOT = Path(__file__).parents[2]
CACHE, RESULTS = ROOT / ".cache" / "agents", ROOT / "bench" / "results"
KEEP = (
    "start",
    "life",
    "memory",
    "model",
    "run",
    "kind",
    "about",
    "text",
    "answer",
    "right",
    "turns",
    "tokens_in",
    "tokens_out",
)


def main(lives: str, name: str, *starts: str) -> None:
    rows, told = [], defaultdict(list)
    seed, some = SETS[lives]
    # Judged again here, so that every set is judged by the same rules, also when its runs are older than a rule.
    asks = {(x.name, a.text): a for i, x in enumerate(some) for s in starts for a in (*x.asks, *background_asks(seed + i, s))}
    for start in starts:
        for line in (CACHE / f"{lives}-{start}.jsonl").open():
            r = json.loads(line)
            if r["kind"] == "told":
                told[start, r["memory"], r["model"]].append(r["tokens_in"])
            else:
                r["right"] = right(asks[r["life"], r["text"]], r["answer"])
                rows.append({k: r[k] for k in KEEP})
    groups = defaultdict(list)
    for r in rows:
        groups[r["start"], r["memory"], r["model"]].append(r)
    out = []
    size = {s: round(statistics.mean(len(background(seed + i, s)[0]) for i in range(len(some)))) for s in starts}
    for (start, memory, model), some in groups.items():
        kinds, runs = defaultdict(list), defaultdict(list)
        for r in some:
            kinds["others" if r["about"] == "others" else r["kind"]].append(r["right"])
            runs[r["run"]].append(r["right"])
        out.append(
            {
                "start": start,
                "statements_at_the_start": size[start],
                "memory": memory,
                "model": model,
                "right": sum(r["right"] for r in some),
                "questions": len(some),
                "right_by_run": [sum(v) for _, v in sorted(runs.items())],
                "by_kind": {k: [sum(v), len(v)] for k, v in sorted(kinds.items())},
                "tokens_read_per_question": round(statistics.mean(r["tokens_in"] for r in some)),
                "tokens_read_per_conversation": round(statistics.mean(told[start, memory, model])),
                "turns_per_question": round(statistics.mean(r["turns"] for r in some), 1),
            }
        )
    RESULTS.joinpath(f"{name}.json").write_text(json.dumps(out, indent=1) + "\n")
    RESULTS.joinpath(f"{name}_answers.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    for g in out:
        print(
            g["start"],
            g["memory"],
            g["model"],
            f"{g['right']}/{g['questions']}",
            g["right_by_run"],
            g["by_kind"],
            g["tokens_read_per_question"],
        )


if __name__ == "__main__":
    main(*sys.argv[1:])
