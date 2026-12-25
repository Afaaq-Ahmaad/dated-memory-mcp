"""How long one call takes as the memory grows, without a client in between: python bench/speed.py <machine name>

Each number is the median of 30 calls, in milliseconds. Writes bench/results/speed.json.
"""

import json
import statistics
import sys
import tempfile
import time
from functools import partial
from pathlib import Path

from dated_memory_mcp.store import Source, Store

SIZES = (1_000, 10_000, 50_000)
CALLS = 30


def median_ms(calls) -> float:
    times = []
    for call in calls:
        start = time.perf_counter()
        call()
        times.append(time.perf_counter() - start)
    return round(1000 * statistics.median(times), 1)


def main() -> None:
    rows = []
    for size in SIZES:
        with tempfile.TemporaryDirectory() as d:
            store = Store(Path(d) / "m.db")
            for i in range(20):  # one by one, so that the tables and the index are as in real use
                store.remember(f"Person {i}", "employer", f"Company {i}", Source("user", f"Person {i} is at Company {i}"))
            with store._write() as db:  # the rest at once, or this would take an hour
                fact = dict(db.execute("SELECT * FROM facts WHERE n = 1").fetchone())
                for i in range(20, size):
                    row = fact | {"n": i + 1, "id": f"x{i}", "subject": f"Person {i}", "subject_key": f"person {i}"}
                    row |= {"value": f"Company {i % 500}", "value_key": f"company {i % 500}"}
                    db.execute(f"INSERT INTO facts ({','.join(row)}) VALUES ({','.join('?' * len(row))})", tuple(row.values()))
                    store._source(db, i + 1, Source("user", f"Person {i} is at Company {i % 500}"), row["recorded"])
                    store._index(db, i + 1)
            ask = [partial(store.recall, f"Where does Person {i} work?") for i in range(CALLS)]
            moved = Source("user", "moved")
            say = [partial(store.remember, f"Person {i}", "employer", f"New {i}", moved, since="2099") for i in range(CALLS)]
            rows.append({"facts": size, "recall_ms": median_ms(ask), "remember_ms": median_ms(say)})
            print(rows[-1])
    result = {"machine": sys.argv[1] if len(sys.argv) > 1 else "not given", "rows": rows}
    (Path(__file__).parent / "results" / "speed.json").write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
