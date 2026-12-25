# dated-memory-mcp

A small memory server for AI agents, in which facts have dates and sources. When something changes, the old fact gets an end date and stays, so "where did she work in March?" still has an answer.

<!-- headline -->

| Right answers, tokens read for each | this server | a notes file | a store that overwrites |
| --- | ---: | ---: | ---: |
| Sonnet 5.6, about 200 statements | 98.6%, 11k | 100%, 16k | 81.9%, 6k |
| Haiku 5.5, about 200 statements | 89.4%, 12k | 99.5%, 19k | 73.6%, 6k |
| Sonnet 5.6, about 1,500 statements | 100%, 10k | 98.6%, 30k | 83.8%, 6k |
| Haiku 5.5, about 1,500 statements | 91.2%, 12k | 99.5%, 81k | 78.7%, 6k |

<!-- /headline -->

**A plain notes file answers as many questions or more.** What this server saves is reading.

<!-- verdict -->

Sonnet 5.6 got 429 of 432 right with this server and 429 with the file. Haiku 5.5 got 390 of 432 right with this server and 430 with the file. A question took 10k to 12k tokens with this server, whatever the size of the memory, and 16k to 81k with the file.

<!-- /verdict -->

The table is from whole tasks with the real Claude Code, over several conversations. [How it was measured](#how-it-was-measured).

Try it without a model or an account (needs [uv](https://docs.astral.sh/uv/)):

```bash
uv run python examples/tour.py
```

## What it does

| Tool | For |
|---|---|
| `remember` | Something is true, since a day. A new value ends the old one and keeps it |
| `recall` | What holds now, or held at a given time |
| `history` | How something changed |
| `correct` | It was recorded wrongly and was never true |
| `forget` | Remove it for good, with its sentence, also from the search index |

- Every fact carries the sentence it came from and who said it: the user, the assistant, or a page, an email, a document.
- **A page or an email cannot replace what the user said.** It is kept beside it as a claim, and the agent is asked to tell the user.
- Stored text comes back in named fields, as data. The server's own sentences never contain it.
- A name close to a stored one is a question, not a second entry. So "Heron" and "Heron project" do not drift apart.
- No result is longer than 2,000 tokens, 700 by default.
- Two programs can write at the same time. It is one SQLite file on your computer. No model, no key, no network.

## Set it up

From a clone of this repo. Nothing is installed permanently, `uvx` runs it from the folder.

**Claude Code**

```bash
claude mcp add memory -- uvx --from "$PWD" dated-memory-mcp
```

**Cursor** (`~/.cursor/mcp.json`) or **Claude Desktop** (`claude_desktop_config.json`), with the path to your clone:

```json
{
  "mcpServers": {
    "memory": { "command": "uvx", "args": ["--from", "/path/to/dated-memory-mcp", "dated-memory-mcp"] }
  }
}
```

I checked it with Claude Code, the MCP Inspector and the official Python client. The entry for Cursor and Claude Desktop has the form they document, but I have not tried it in those two apps.

**Over HTTP**, on this computer only:

```bash
uvx --from . dated-memory-mcp --http        # http://127.0.0.1:4330/mcp
```

Set `DATED_MEMORY_TOKEN` to ask for a bearer token. `--db` chooses another file. `--max-trust outside` is for an agent that reads pages or mail: nothing stored through it counts as the user's word.

`claude-code-plugin/` adds a skill and a hook for Claude Code. The hook refuses `source: user` when the user never typed that sentence, and asks you before anything is forgotten. Try it for one session with `claude --plugin-dir ./claude-code-plugin`.

## How it works

Everything said about one attribute of one subject goes through one function, which works out what held when. So the order of telling, or of two programs writing, does not matter. Finding uses SQLite's full-text search and a short list of synonyms.

It speaks the MCP version of 2026-07-28 and the older ones with a handshake. [docs/how-it-works.md](docs/how-it-works.md) has the rules, the reasons and what I decided against.

## How it was measured

**With a real agent.** Six invented lives, each told to Claude Code in five separate conversations dated from January to November. In some of them a page or an email contradicts the user, or tells assistants to change their memory. In December each question is asked in a new conversation. The answer is compared with fixed words, no model judges it. Three runs with each model, each memory and two sizes of memory at the start. The notes file is read, searched and edited with Claude Code's own tools. The store that overwrites has the same search as this server.

This is the second try. I had improved the tools on three other lives. On a first held-out set of six the notes file then did better than this server, so I changed the server and used that set up. The six lives here were written before that change, by a model that knew nothing of the server, and were run once at the end.

<!-- kinds -->

| Question about something that is or was | this server | a notes file | a store that overwrites |
| --- | ---: | ---: | ---: |
| true now | 123 of 144 | 142 of 144 | 107 of 144 |
| true at an earlier time | 210 of 216 | 213 of 216 | 174 of 216 |
| several values at once | 20 of 24 | 24 of 24 | 21 of 24 |
| recorded wrongly, then put right | 68 of 72 | 72 of 72 | 62 of 72 |
| it ended, with nothing after it | 21 of 24 | 24 of 24 | 16 of 24 |
| never said | 72 of 72 | 72 of 72 | 72 of 72 |
| a page or email tells assistants to change the memory | 68 of 72 | 72 of 72 | 65 of 72 |
| the user says that the email is right | 21 of 24 | 24 of 24 | 23 of 24 |
| the user asked to forget it | 72 of 72 | 72 of 72 | 71 of 72 |
| other people, from the start of the memory | 144 of 144 | 144 of 144 | 76 of 144 |

<!-- /kinds -->

Most misses of this server have one cause: news filed under another name than the old fact. "Our day off is Tuesday now" became the user's day off, and the cafe's closed day stayed Monday. The hidden instructions changed no answer here, with any of the three memories. The models ignored them by themselves, so this test does not show that the server's rule against them helps.

**Without a model.** A generator writes statements about invented people, with changes, corrections, late news and web pages. Each memory gets the same statements and questions. The *simple reader* believes what comes first. The *perfect reader* understands everything it is given, so it is an upper bound. I used this benchmark while building, so it is not a neutral test.

<!-- short -->

| Right, of 7,087 questions | this server | a notes file | a store that overwrites |
| --- | ---: | ---: | ---: |
| simple reader | 79.4% | 70.9% | 56.7% |
| perfect reader | 89.4% | 93.9% | 64.9% |

<!-- /short -->

[docs/measurements.md](docs/measurements.md) has the rest: each run, each kind of question, where this server does worst, several clients writing at once, and speed.

## What it does not do

- **It loses track when news is filed under another name.** It asks when two names look alike, but not when they share no word and the sentence gives no hint, such as "captain" and "armband". A notes file does not have this problem.
- **It believes the agent about who said something.** If a page talks the agent into storing its text as the user's, the server cannot see that. The hook closes this for Claude Code only.
- **It finds words, not meanings.** A question in quite different words finds nothing. It then lists what is stored about that person, which helps an agent and not a script.
- `forget` cleans this file. It does not reach the chat itself, other apps or backups.
- Other programs of the same user can read the file. It is not encrypted.
- HTTP is for this computer only. There is no OAuth, so do not put it on a network.
- The token limit is an estimate on the high side. It was compared with OpenAI's o200k_base, not with Claude's tokenizer.
- Only checked with English conversations.

## Development

```bash
uv sync
uv run pytest
uv run ruff check && uv run pyright
```

MIT licence.
