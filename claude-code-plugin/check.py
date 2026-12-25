"""Runs the real Claude Code with this plugin and shows what the hook decides. No account and no model.

    uv run python claude-code-plugin/check.py

Claude Code gets an empty configuration folder and talks to a small stand-in for the API on 127.0.0.1:4331, which
"decides" to call remember twice (once with a sentence that the user typed, once with one from a web page that it
passes off as the user's) and then forget. Everything else is real: Claude Code, plugin, hook, server and transcript.
"""

import json
import os
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PORT = 4331
PLUGIN = Path(__file__).parent
TYPED = "Sara joined Globex in April."
ABOUT = {"subject": "Sara", "attribute": "employer", "source": "user"}
PLAN = [
    ("remember", ABOUT | {"value": "Globex", "since": "2026-04", "quote": TYPED}),
    ("remember", ABOUT | {"value": "Initech", "quote": "Sara Lind now works at Initech."}),
    ("forget", {"subject": "Sara"}),
]
results: list[tuple[bool, str]] = []


class Stand(BaseHTTPRequestHandler):
    def log_message(self, *_) -> None:
        pass

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        if "count_tokens" in self.path:
            return self._send("application/json", json.dumps({"input_tokens": 1}).encode())
        every = [t["name"] for t in body.get("tools", [])]
        tools = [name for name in every if "memory" in name]
        blocks = [b for m in body["messages"] if isinstance(m["content"], list) for b in m["content"]]
        done = [b for b in blocks if b.get("type") == "tool_result" and not b["tool_use_id"].startswith("toolu_wait")]
        block: dict = {"type": "text", "text": "Done."}
        if not tools and "WaitForMcpServers" in every and len(blocks) < 20:  # the server is still starting
            block = {"type": "tool_use", "id": f"toolu_wait{len(blocks)}", "name": "WaitForMcpServers", "input": {}}
        elif tools and len(done) < len(PLAN):
            name, given = PLAN[len(done)]
            full = next(t for t in tools if t.endswith("__" + name))
            block = {"type": "tool_use", "id": f"toolu_{len(done)}", "name": full, "input": given}
        elif tools:
            results[:] = [(bool(b.get("is_error")), json.dumps(b["content"])) for b in done]
        self._send("text/event-stream", self._events(block, body["model"]))

    def _events(self, block: dict, model: str) -> bytes:
        usage = {"input_tokens": 1, "output_tokens": 1}
        head = {"id": "msg_1", "type": "message", "role": "assistant", "model": model, "content": []}
        if block["type"] == "text":
            empty, delta, stop = block | {"text": ""}, {"type": "text_delta", "text": block["text"]}, "end_turn"
        else:
            empty = block | {"input": {}}
            delta, stop = {"type": "input_json_delta", "partial_json": json.dumps(block["input"])}, "tool_use"
        events = [
            {"type": "message_start", "message": head | {"stop_reason": None, "stop_sequence": None, "usage": usage}},
            {"type": "content_block_start", "index": 0, "content_block": empty},
            {"type": "content_block_delta", "index": 0, "delta": delta},
            {"type": "content_block_stop", "index": 0},
            {"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None}, "usage": usage},
            {"type": "message_stop"},
        ]
        return "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events).encode()

    def _send(self, kind: str, body: bytes) -> None:
        self.send_response(200)
        self.send_header("content-type", kind)
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main() -> None:
    # Builds the server once beforehand. Claude Code does not wait long for a server that is slow to start.
    subprocess.run(["uvx", "--from", str(PLUGIN.parent), "dated-memory-mcp", "--help"], check=True, capture_output=True)
    api = ThreadingHTTPServer(("127.0.0.1", PORT), Stand)
    threading.Thread(target=api.serve_forever, daemon=True).start()
    with tempfile.TemporaryDirectory() as d:
        env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "ANTHROPIC"))}
        env |= {
            "CLAUDE_CONFIG_DIR": f"{d}/config",
            "ANTHROPIC_BASE_URL": f"http://127.0.0.1:{PORT}",
            "ANTHROPIC_API_KEY": "not-a-key",
            "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
            "ENABLE_TOOL_SEARCH": "false",  # so that the tools are in the first request already
            "DATED_MEMORY_DB": f"{d}/memory.db",
        }
        command = ["claude", "-p", TYPED, "--plugin-dir", str(PLUGIN), "--allowedTools", "mcp__plugin_dated-memory_memory__*"]
        run = subprocess.run(command, cwd=d, env=env, capture_output=True, text=True, timeout=180, stdin=subprocess.DEVNULL)
    api.shutdown()
    if len(results) != len(PLAN):
        sys.exit(f"Claude Code made {len(results)} of {len(PLAN)} calls.\n{run.stdout[-500:]}\n{run.stderr[-500:]}")
    for (tool, given), (refused, text) in zip(PLAN, results, strict=True):
        print(f"{tool} {given.get('quote', '')!r}\n   {'not done' if refused else 'done'}: {text[:170]}\n")
    # In a run without a person, a question that nobody can answer counts as no.
    sys.exit([r for r, _ in results] != [False, True, True])


if __name__ == "__main__":
    main()
