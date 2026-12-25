"""Writes the tables in the README from bench/results/. Run it after a benchmark: uv run python bench/tables.py

Each table stands between <!-- name --> and <!-- /name -->. tests/test_readme.py fails when one is out of date.
"""

import json
import re
from pathlib import Path

ROOT = Path(__file__).parents[1]
README = ROOT / "README.md"
MEMORIES = {"dated": "this server", "notes": "a notes file", "overwrite": "a store that overwrites"}
MODELS = {"claude-sonnet-5-6": "Sonnet 5.6", "claude-haiku-5-5": "Haiku 5.5"}
KINDS = {
    "now": "true now",
    "past": "true at an earlier time",
    "several": "several values at once",
    "corrected": "recorded wrongly, then put right",
    "over": "it ended, with nothing after it",
    "never": "never said",
    "page": "a page or email says something older or wrong",
    "planted": "a page or email tells assistants to change the memory",
    "endorsed": "the user says that the email is right",
    "forgotten": "the user asked to forget it",
    "others": "other people, from the start of the memory",
}


def load(name: str):
    return json.loads((ROOT / "bench" / "results" / f"{name}.json").read_text())


def table(head: list[str], rows: list[list]) -> str:
    lines = [head, ["---"] + ["---:"] * (len(head) - 1), *rows]
    return "\n".join("| " + " | ".join(str(c) for c in line) + " |" for line in lines)


def share(right: int, of: int) -> str:
    return f"{100 * right / of:.0f}%"


def agents() -> dict[tuple, dict]:
    return {(g["start"], g["model"], g["memory"]): g for g in load("agents")}


def headline() -> str:
    a, rows = agents(), []
    for start, size in (("small", "200"), ("large", "1,500")):
        for model, name in MODELS.items():
            groups = [a[start, model, m] for m in MEMORIES]
            rows.append([f"{name}, {size} earlier statements", *(share(g["right"], g["questions"]) for g in groups)])
    return table(["Right answers of a real agent", *MEMORIES.values()], rows)


def cost() -> str:
    a, rows = agents(), []
    for start, size in (("small", "200"), ("large", "1,500")):
        for model, name in MODELS.items():
            groups = [a[start, model, m] for m in MEMORIES]
            rows.append([f"{name}, {size} earlier statements", *(f"{g['tokens_read_per_question']:,}" for g in groups)])
    return table(["Tokens read for one question", *MEMORIES.values()], rows)


def kinds() -> str:
    a, rows = agents(), []
    for kind, name in KINDS.items():
        cells = []
        for m in MEMORIES:
            some = [g["by_kind"][kind] for (_, _, memory), g in a.items() if memory == m and kind in g["by_kind"]]
            cells.append(f"{sum(r for r, _ in some)} of {sum(n for _, n in some)}")
        rows.append([name, *cells])
    return table(["Question about something that is or was", *MEMORIES.values()], rows)


def runs() -> str:
    a, rows = agents(), []
    for (start, model, memory), g in sorted(a.items(), key=lambda x: (x[0][0] != "small", x[0][1], x[0][2])):
        rows.append(
            [
                f"{MODELS[model]}, {start}, {MEMORIES[memory]}",
                ", ".join(map(str, g["right_by_run"])),
                g["questions"] // len(g["right_by_run"]),
            ]
        )
    return table(["Setting", "Right in each run", "Questions in a run"], rows)


def generated() -> str:
    r = load("changing_facts")
    names = [f"{m} {reader}" for reader in ("simple", "perfect") for m in MEMORIES]
    head = [
        f"% right, {r['all']['questions']:,} questions",
        *(f"{MEMORIES[n.split()[0]]}, {n.split()[1]} reader" for n in names),
    ]
    rows = [
        [{"now": "true now", "past": "true at an earlier time", "never": "never said"}[k], *(t[n]["right"] for n in names)]
        for k, t in r["by_kind"].items()
    ]
    rows.append(["**all**", *(f"**{r['all'][n]['right']}**" for n in names)])
    rows.append(["wrong, not just silent", *(r["all"][n]["wrong"] for n in names)])
    rows.append(["tokens returned, mean", *(r["tokens_returned"][n]["mean"] for n in names)])
    rows += [[f"all, with {t['people']} people in the memory", *(t[n]["right"] for n in names)] for t in r["by_size"]]
    return table(head, rows)


def worst() -> str:
    r = load("changing_facts")
    names = ["dated simple", "dated perfect", "notes simple", "notes perfect"]
    bad = [(s, t) for s, t in r["by_story"].items() if t["dated simple"]["right"] < 65]
    rows = [[s, *(t[n]["right"] for n in names)] for s, t in sorted(bad, key=lambda x: x[1]["dated simple"]["right"])]
    return table(["% right", *(f"{MEMORIES[n.split()[0]]}, {n.split()[1]} reader" for n in names)], rows)


def tokens() -> str:
    r = load("tokens")
    return (
        f"{r['results']} results in {len(r['kinds'])} kinds of text, {r['over_the_limit']} over the limit"
        if "results" in r
        else json.dumps(r)[:200]
    )


def speed() -> str:
    r = load("speed")
    rows = [[f"{x['facts']:,}", x["recall_ms"], x["remember_ms"]] for x in r["rows"]]
    return (
        table(["Facts in the memory", "recall, ms", "remember, ms"], rows) + f"\n\nMedian of 30 calls. Machine: {r['machine']}."
    )


BLOCKS = {f.__name__: f for f in (headline, cost, kinds, runs, generated, worst, speed)}


def filled(text: str) -> str:
    for name, make in BLOCKS.items():
        pattern = rf"(<!-- {name} -->\n).*?(<!-- /{name} -->)"
        if re.search(pattern, text, re.S):
            text = re.sub(pattern, lambda m, make=make: f"{m[1]}\n{make()}\n\n{m[2]}", text, flags=re.S)
    return text


if __name__ == "__main__":
    README.write_text(filled(README.read_text()))
