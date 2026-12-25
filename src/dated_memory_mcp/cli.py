"""dated-memory-mcp: over stdio by default, or over HTTP on this computer only."""

from __future__ import annotations

import argparse
import hmac
import os
import sys

from .server import build
from .store import Store, default_path

HERE = ("127.0.0.1", "localhost", "::1")


class Key:
    """Asks for a bearer token on every HTTP request, when one was set."""

    def __init__(self, app, token: str):
        self.app, self.want = app, f"Bearer {token}".encode()

    async def __call__(self, scope, receive, send) -> None:
        given = next((v for k, v in scope.get("headers", ()) if k == b"authorization"), b"")
        if scope["type"] != "http" or hmac.compare_digest(given, self.want):
            return await self.app(scope, receive, send)
        headers = [(b"www-authenticate", b"Bearer"), (b"content-type", b"text/plain")]
        await send({"type": "http.response.start", "status": 401, "headers": headers})
        await send({"type": "http.response.body", "body": b"A bearer token is needed."})


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        prog="dated-memory-mcp", description="An MCP memory server in which facts have dates and sources."
    )
    p.add_argument(
        "--db", default=os.environ.get("DATED_MEMORY_DB") or default_path(), help="the memory file (default: %(default)s)"
    )
    p.add_argument("--http", action="store_true", help="serve streamable HTTP instead of stdio")
    p.add_argument("--host", default="127.0.0.1", choices=HERE, help="only addresses of this computer are allowed")
    p.add_argument("--port", type=int, default=4330)
    p.add_argument(
        "--max-trust",
        default="user",
        choices=("user", "assistant", "outside"),
        help="the most that anything stored through this process counts as. Use outside for an agent that browses or reads mail",
    )
    a = p.parse_args(argv)
    app = build(Store(a.db, ceiling=a.max_trust))
    if not a.http:
        app.run("stdio")
        return 0

    import uvicorn

    # Stateless and plain JSON: no call depends on an earlier one, for old clients as well as new ones. For a
    # loopback host the SDK also refuses a foreign Host or Origin header, which stops web pages from calling in.
    web = app.streamable_http_app(host=a.host, stateless_http=True, json_response=True)
    token = os.environ.get("DATED_MEMORY_TOKEN")
    print(f"dated-memory on http://{a.host}:{a.port}/mcp, token {'needed' if token else 'not needed'}", file=sys.stderr)
    uvicorn.run(Key(web, token) if token else web, host=a.host, port=a.port, log_level="warning")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
