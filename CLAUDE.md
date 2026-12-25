# dated-memory-mcp

An MCP server with five tools over SQLite. Facts have dates and sources. Read `docs/how-it-works.md` before changing behaviour.

```bash
uv sync
uv run pytest                 # about 40 seconds; starts real servers on ports 4331 to 4339
uv run ruff check && uv run ruff format --check && uv run pyright
uv run python bench/changing_facts.py --workers 2     # no model, writes bench/results/
uv run python bench/agents/run.py --help              # real agent, needs a signed-in `claude`, uses your plan
```

- `timeline.py` stays a pure function. A slot's timeline must not depend on the order of writing.
- Stored text never goes into `message` or `hint` in `server.py`. Those are the server speaking.
- `forget` must leave no byte of the text in any file. If you touch the journal mode or the index, run `tests/test_forget.py`.
- Numbers in the README come from `bench/results/`, and `tests/test_readme.py` fails if they differ. Run the benchmark, then change the README.
- `bench/agents/lives.py`: DEV is for tuning. Do not tune on TEST.
- `.cache/agents` holds answers of real runs and is not committed.
- Plain English, short sentences, no em dashes.
