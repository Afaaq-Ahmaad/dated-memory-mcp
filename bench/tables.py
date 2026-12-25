"""Writes the tables in the README and in docs/measurements.md from bench/results/. Run it after a benchmark:

    uv run python bench/tables.py

Each table stands between <!-- name --> and <!-- /name -->. tests/test_readme.py fails when one is out of date.
"""

import json
import re
from pathlib import Path

ROOT = Path(__file__).parents[1]
PAGES = (ROOT / "README.md", ROOT / "docs" / "measurements.md")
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
    return "100%" if right == of else f"{100 * right / of:.1f}%"


def agents(name: str = "agents") -> dict[tuple, dict]:
    return {(g["start"], g["model"], g["memory"]): g for g in load(name)}


def headline() -> str:
    a, rows = agents(), []
    for start in ("small", "large"):
        for model, name in MODELS.items():
            groups = [a[start, model, m] for m in MEMORIES]
            cells = (f"{share(g['right'], g['questions'])}, {g['tokens_read_per_question'] / 1000:.0f}k" for g in groups)
            size = round(groups[0]["statements_at_the_start"], -2)
            rows.append([f"{name}, about {size:,} statements", *cells])
    return table(["Right answers, tokens read for each", *MEMORIES.values()], rows)


def verdict() -> str:
    a, parts = agents(), []
    for model, name in MODELS.items():
        got = {m: [g for (_, mo, me), g in a.items() if (mo, me) == (model, m)] for m in ("dated", "notes")}
        right = {m: sum(g["right"] for g in some) for m, some in got.items()}
        of = sum(g["questions"] for g in got["dated"])
        parts.append(f"{name} got {right['dated']} of {of} right with this server and {right['notes']} with the file.")
    read = {
        m: sorted(round(g["tokens_read_per_question"] / 1000) for (_, _, me), g in a.items() if me == m)
        for m in ("dated", "notes")
    }
    saved = (
        f"A question took {read['dated'][0]}k to {read['dated'][-1]}k tokens with this server, whatever the size of the "
        f"memory, and {read['notes'][0]}k to {read['notes'][-1]}k with the file."
    )
    return " ".join([*parts, saved])


def kinds() -> str:
    a, rows = agents(), []
    for kind, name in KINDS.items():
        cells = []
        for m in MEMORIES:
            some = [g["by_kind"][kind] for (_, _, memory), g in a.items() if memory == m and kind in g["by_kind"]]
            cells.append(f"{sum(r for r, _ in some)} of {sum(n for _, n in some)}")
        if any(kind in g["by_kind"] for g in a.values()):
            rows.append([name, *cells])
    return table(["Question about something that is or was", *MEMORIES.values()], rows)


def first() -> str:
    a = agents("agents_first")
    rows = [
        [name, *(share(a["small", model, m]["right"], a["small", model, m]["questions"]) for m in MEMORIES)]
        for model, name in MODELS.items()
    ]
    return table([f"Right, of {a['small', next(iter(MODELS)), 'dated']['questions']} answers each", *MEMORIES.values()], rows)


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


def short() -> str:
    r = load("changing_facts")["all"]
    rows = [[f"{reader} reader", *(f"{r[f'{m} {reader}']['right']}%" for m in MEMORIES)] for reader in ("simple", "perfect")]
    return table([f"Right, of {r['questions']:,} questions", *MEMORIES.values()], rows)


def worst() -> str:
    r = load("changing_facts")
    names = ["dated simple", "dated perfect", "notes simple", "notes perfect"]
    bad = [(s, t) for s, t in r["by_story"].items() if t["dated simple"]["right"] < 65]
    rows = [[s, *(t[n]["right"] for n in names)] for s, t in sorted(bad, key=lambda x: x[1]["dated simple"]["right"])]
    return table(["% right", *(f"{MEMORIES[n.split()[0]]}, {n.split()[1]} reader" for n in names)], rows)


def stress() -> str:
    r = load("stress")
    rows = [
        ["calls", f"{r['calls']:,}"],
        ["calls that failed", r["failed_calls"]],
        ["values stored", f"{r['stored']:,}"],
        ["of those, missing at the end", r["lost"]],
        ["values forgotten", r["forgotten"]],
        ["of those, still found in the file", r["forgotten_but_still_in_the_file"]],
        ["attributes with two open values", r["attributes_with_two_open_values"]],
        ["one call, median", f"{r['call_ms_median']:.0f} ms"],
        ["one call, slowest 1 in 100", f"{r['call_ms_99_percent']:,.0f} ms or more"],
    ]
    return table([f"{r['clients']} clients, {r['seconds']} seconds", "Result"], rows) + f"\n\nMachine: {r['machine']}."


def tokens() -> str:
    r = load("tokens")
    rows = [[k, v["bytes_per_real_token"], f"{100 * v['highest_real_over_limit']:.0f}%"] for k, v in r["by_script"].items()]
    text = f"{r['results_checked']} results, {r['over_our_limit']} over the limit by our count and {r['real_over_limit']} by the real one."
    return table(["Text", "Bytes for one real token", "Largest result, share of the limit"], rows) + "\n\n" + text


def speed() -> str:
    r = load("speed")
    rows = [[f"{x['facts']:,}", x["recall_ms"], x["remember_ms"]] for x in r["rows"]]
    return (
        table(["Facts in the memory", "recall, ms", "remember, ms"], rows) + f"\n\nMedian of 30 calls. Machine: {r['machine']}."
    )


BLOCKS = {f.__name__: f for f in (headline, verdict, kinds, short, runs, first, generated, worst, stress, tokens, speed)}


def filled(text: str) -> str:
    for name, make in BLOCKS.items():
        pattern = rf"(<!-- {name} -->\n).*?(<!-- /{name} -->)"
        if re.search(pattern, text, re.S):
            text = re.sub(pattern, lambda m, make=make: f"{m[1]}\n{make()}\n\n{m[2]}", text, flags=re.S)
    return text


if __name__ == "__main__":
    for page in PAGES:
        page.write_text(filled(page.read_text()))
