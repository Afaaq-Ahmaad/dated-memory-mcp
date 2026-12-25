# Measurements

The tables are written by `bench/tables.py` from the files in `bench/results/`, and a test fails when they differ.

## With a real agent

`bench/agents/run.py`, results in `agents.json`, every question with its answer in `agents_answers.jsonl`. Claude Code, one new process for each conversation and each question.

<!-- runs -->
<!-- /runs -->

"Small" starts with about 200 statements on 40 other people, "large" with about 1,500 on 296 people. Run it yourself with a signed-in `claude`: it uses your plan and stops before the allowance is used up.

## Without a model

`bench/changing_facts.py`, results in `changing_facts.json`. 20 seeds, and 4 seeds for each size at the bottom. The notes store returns the lines that match best, newest first when equal, within the same token limit as this server.

<!-- generated -->
<!-- /generated -->

Where this server does worst:

<!-- worst -->
<!-- /worst -->

- *Asked in other words* fails for everything here that finds by words, unless the reader can look at the list of what is known.
- *Several at a time, flag forgotten*: the caller stores a second allergy without saying that both hold. Then the first one is ended. The reply says which value was ended, so an agent can repair it.
- *Renamed, an unknown name*: the scripted client insists that the second name is new. A real agent is asked first.
- *A web page is right*: the user's older statement wins on purpose, until the user confirms the news.
- *Changed, told late, without its date*: nobody can know the date, but a question about the time in between has an answer in the benchmark.

## Several clients at once

`bench/stress.py`, results in `stress.json`: eight server processes on one file, with writing, correcting, forgetting and searching about the same 40 people.

<!-- stress -->
<!-- /stress -->

## The token limit

`bench/tokens.py`, results in `tokens.json`: results filled with English, German, Urdu, Chinese, emoji, numbers and links, counted with o200k_base.

<!-- tokens -->
<!-- /tokens -->

## Speed

`bench/speed.py`, results in `speed.json`, without a client in between.

<!-- speed -->
<!-- /speed -->

`recall` reads all facts for each question, so it slows down in proportion. That is fine for one person's memory and not for a big one.
