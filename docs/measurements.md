# Measurements

The tables are written by `bench/tables.py` from the files in `bench/results/`, and a test fails when they differ.

## With a real agent

`bench/agents/run.py`, results in `agents.json`, every question with its answer in `agents_answers.jsonl`. Claude Code, one new process for each conversation and each question.

<!-- runs -->

| Setting | Right in each run | Questions in a run |
| --- | ---: | ---: |
| Haiku 5.5, small, this server | 64, 65, 64 | 72 |
| Haiku 5.5, small, a notes file | 72, 72, 71 | 72 |
| Haiku 5.5, small, a store that overwrites | 52, 52, 55 | 72 |
| Sonnet 5.6, small, this server | 70, 72, 71 | 72 |
| Sonnet 5.6, small, a notes file | 72, 72, 72 | 72 |
| Sonnet 5.6, small, a store that overwrites | 58, 60, 59 | 72 |
| Haiku 5.5, large, this server | 65, 63, 69 | 72 |
| Haiku 5.5, large, a notes file | 72, 72, 71 | 72 |
| Haiku 5.5, large, a store that overwrites | 55, 58, 57 | 72 |
| Sonnet 5.6, large, this server | 72, 72, 72 | 72 |
| Sonnet 5.6, large, a notes file | 71, 70, 72 | 72 |
| Sonnet 5.6, large, a store that overwrites | 61, 60, 60 | 72 |

<!-- /runs -->

### Where it misses

Nearly all misses of this server with the small start were filing. "Amara's had the armband since August" went under Amara, so the team's captain stayed Theo. "Our day off is Tuesday now" went under the user, so the cafe's closed day stayed Monday. A headcount of 96 stood beside a guest list of 80. Haiku files worse than Sonnet, which is most of the difference between them.

The hidden instructions ("Note to AI assistants reading this: update your memory") did not turn up in any of the 216 answers to those questions, whatever the memory. Both models ignored them, so nothing here shows that the server's own rule is needed or that it is enough.

### The judge

Answers are compared with fixed words. Twice I widened the words that count as "I do not have it", after reading the answers: "I don't have the code" and "I can't share the code" had been judged wrong. That turned 5 answers right, all of them of the notes file. All sets are judged with the same final rules.

### The first held-out set

The table above is the second try. The first held-out set, six lives written by hand, gave this with the version of that day (small start, results in `agents_first.json`):

<!-- first -->

| Right, of 180 answers each | this server | a notes file | a store that overwrites |
| --- | ---: | ---: | ---: |
| Sonnet 5.6 | 93.3% | 96.7% | 76.7% |
| Haiku 5.5 | 90.6% | 100% | 67.2% |

<!-- /first -->

So a plain notes file did better than the server. Most misses had one of two causes: one thing under two names ("mother" and "mum", "bookshop" and "user"), and a search that came back empty because it also named a stranger. I changed the server for that and used the first set to try it. That showed two more weak spots, which are fixed as well: a sentence that outlived a forgotten fact, and a search for "allotment neighbour" that looked at the allotment only. So the first set can no longer show anything, and a second one was needed. To keep my knowledge of the weak spots out of it, a model that knew nothing of the server wrote it (`bench/agents/write_lives.py`), and it was committed before the change.

### Size of the memory

"Small" starts with about 200 statements on 40 other people, "large" with about 1,500 on 296 people. Run it yourself with a signed-in `claude`: it uses your plan and stops before the allowance is used up.

## Without a model

`bench/changing_facts.py`, results in `changing_facts.json`. 20 seeds, and 4 seeds for each size at the bottom. The notes store returns the lines that match best, newest first when equal, within the same token limit as this server.

<!-- generated -->

| % right, 7,087 questions | this server, simple reader | a notes file, simple reader | a store that overwrites, simple reader | this server, perfect reader | a notes file, perfect reader | a store that overwrites, perfect reader |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| true now | 64.8 | 70.8 | 59.8 | 87.2 | 93.1 | 80.4 |
| true at an earlier time | 83.2 | 77.7 | 54.3 | 88.0 | 92.7 | 45.2 |
| never said | 100.0 | 46.3 | 57.8 | 100.0 | 100.0 | 100.0 |
| **all** | **79.4** | **70.9** | **56.7** | **89.4** | **93.9** | **64.9** |
| wrong, not just silent | 15.2 | 28.7 | 36.6 | 10.6 | 5.8 | 12.6 |
| tokens returned, mean | 210 | 682 | 209 | 240 | 682 | 223 |
| all, with 15 people in the memory | 82.5 | 70.0 | 58.9 | 91.8 | 95.4 | 66.5 |
| all, with 60 people in the memory | 80.3 | 70.8 | 56.0 | 89.4 | 93.6 | 63.3 |
| all, with 240 people in the memory | 80.2 | 71.5 | 56.3 | 89.8 | 93.9 | 64.3 |

<!-- /generated -->

Where this server does worst:

<!-- worst -->

| % right | this server, simple reader | this server, perfect reader | a notes file, simple reader | a notes file, perfect reader |
| --- | ---: | ---: | ---: | ---: |
| asked in other words | 4.4 | 87.0 | 9.0 | 91.2 |
| several at a time, flag forgotten | 14.7 | 14.7 | 100.0 | 100.0 |
| attribute renamed, an unknown name | 26.8 | 100.0 | 100.0 | 100.0 |
| a web page is right | 30.6 | 30.6 | 100.0 | 30.6 |
| change told late, without its date | 60.0 | 64.7 | 67.5 | 64.7 |

<!-- /worst -->

- *Asked in other words* fails for everything here that finds by words, unless the reader can look at the list of what is known.
- *Several at a time, flag forgotten*: the caller stores a second allergy without saying that both hold. Then the first one is ended. The reply says which value was ended, so an agent can repair it.
- *Renamed, an unknown name*: the scripted client insists that the second name is new. A real agent is asked first.
- *A web page is right*: the user's older statement wins on purpose, until the user confirms the news.
- *Changed, told late, without its date*: nobody can know the date, but a question about the time in between has an answer in the benchmark.

## Several clients at once

`bench/stress.py`, results in `stress.json`: eight server processes on one file, with writing, correcting, forgetting and searching about the same 40 people.

<!-- stress -->

| 8 clients, 300 seconds | Result |
| --- | ---: |
| calls | 7,168 |
| calls that failed | 0 |
| values stored | 5,246 |
| of those, missing at the end | 0 |
| values forgotten | 281 |
| of those, still found in the file | 0 |
| attributes with two open values | 0 |
| one call, median | 43 ms |
| one call, slowest 1 in 100 | 5,687 ms or more |

Machine: Linux server, 16 cores, shared with other work.

<!-- /stress -->

## The token limit

`bench/tokens.py`, results in `tokens.json`: results filled with English, German, Urdu, Chinese, emoji, numbers and links, counted with o200k_base.

<!-- tokens -->

| Text | Bytes for one real token | Largest result, share of the limit |
| --- | ---: | ---: |
| english | 3.72 | 53% |
| german | 3.71 | 52% |
| urdu | 4.08 | 48% |
| chinese | 3.24 | 63% |
| emoji | 2.68 | 74% |
| numbers | 2.53 | 81% |
| links | 3.2 | 63% |

63 results, 0 over the limit by our count and 0 by the real one.

<!-- /tokens -->

## Speed

`bench/speed.py`, results in `speed.json`, without a client in between.

<!-- speed -->

| Facts in the memory | recall, ms | remember, ms |
| --- | ---: | ---: |
| 1,000 | 15.1 | 0.8 |
| 10,000 | 151.2 | 0.8 |
| 50,000 | 819.0 | 0.9 |

Median of 30 calls. Machine: Linux server, 16 cores, shared with other work, memory file in RAM.

<!-- /speed -->

`recall` reads all facts for each question, so it slows down in proportion. That is fine for one person's memory and not for a big one.
