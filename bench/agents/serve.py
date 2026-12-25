"""The memory servers that the agent test starts, with the calendar set to the day of the conversation."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Annotated

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

sys.path[:0] = [str(Path(__file__).parents[1]), str(Path(__file__).parents[2] / "src")]
from changing_facts import OneValue  # noqa: E402

from dated_memory_mcp.server import build  # noqa: E402
from dated_memory_mcp.store import Refused, Source, Store  # noqa: E402


def overwrite(store: Store) -> MCPServer:
    """A usual key and value memory: saving again replaces. It searches exactly as the dated one does."""
    app = MCPServer(
        "memory",
        instructions="A long-term memory. Use search before you answer from the user's own history, people, projects or "
        "preferences. Use save when the user tells you something that will matter later.",
        log_level="WARNING",
    )

    @app.tool()
    def save(
        subject: Annotated[
            str, Field(description="Who or what it is about: Sara, Apollo project. For the person you talk to: user")
        ],
        attribute: Annotated[str, Field(description="What is said about them, as a short name: employer, home city, deadline")],
        value: Annotated[str, Field(description="The value. Put several into one value: peanuts, latex")],
    ) -> str:
        """Save one fact. If there is already a value for this subject and attribute, it is replaced."""
        try:
            f = store.remember(subject, attribute, value, Source("user", value)).fact
        except Refused as e:
            raise ToolError(str(e)) from None
        return json.dumps({"saved": {"subject": f.subject, "attribute": f.attribute, "value": f.value}})

    @app.tool()
    def search(
        query: Annotated[str, Field(description="Names and key words: Sara employer. Empty for the newest facts")] = "",
    ) -> str:
        """Search the saved facts by words. Returns an empty list when nothing saved answers the question."""
        found = store.recall(query)
        facts = [
            {"subject": f.subject, "attribute": f.attribute, "value": f.value, "saved": f.sources[0].recorded[:10]}
            for f in found.facts[:20]
        ]
        more = {"unmatched_words": found.unmatched, "known_attributes": found.known} if found.unmatched or found.known else {}
        return json.dumps({"facts": facts, **more}, ensure_ascii=False)

    @app.tool()
    def delete(subject: str, attribute: str) -> str:
        """Delete the saved value of this subject and attribute."""
        facts = store.history(subject, attribute)
        if not facts:
            raise ToolError("Nothing is saved for this subject and attribute.")
        store.forget([f.id for f in facts])
        return json.dumps({"deleted": len(facts)})

    return app


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("kind", choices=("dated", "overwrite"))
    p.add_argument("db")
    p.add_argument("today")
    a = p.parse_args()
    now = datetime.fromisoformat(f"{a.today}T10:00:00+00:00")
    if a.kind == "dated":
        build(Store(a.db, now=lambda: now)).run("stdio")
    else:
        overwrite(OneValue(a.db, now=lambda: now)).run("stdio")


if __name__ == "__main__":
    main()
