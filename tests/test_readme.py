"""Every number in the README comes from a file in bench/results."""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "bench"))
import tables  # noqa: E402

TEXT = (ROOT / "README.md").read_text()
PAGES = [ROOT / "README.md", ROOT / "CLAUDE.md", *(ROOT / "docs").glob("*.md"), *(ROOT / "claude-code-plugin").rglob("*.md")]


def test_the_tables_are_what_the_result_files_say():
    pages = [page.read_text() for page in tables.PAGES]
    assert [tables.filled(p) for p in pages] == pages, "run: uv run python bench/tables.py"
    assert all(sum(f"<!-- {name} -->" in p for p in pages) == 1 for name in tables.BLOCKS)


def test_the_limits_named_in_the_text_are_the_real_ones():
    from dated_memory_mcp.budget import MOST, USUAL

    assert f"longer than {MOST:,} tokens, {USUAL} by default" in TEXT
    checked = tables.load("tokens")
    assert (checked["over_our_limit"], checked["real_over_limit"]) == (0, 0)
    stress = tables.load("stress")
    assert (stress["lost"], stress["failed_calls"], stress["attributes_with_two_open_values"]) == (0, 0, 0)
    assert stress["forgotten_but_still_in_the_file"] == 0


def test_links_lead_somewhere_and_the_wording_is_plain():
    for page in PAGES:
        text = page.read_text()
        for link in re.findall(r"\]\((?!https?://|#)([^)]+)\)", text):
            assert (page.parent / link).exists(), f"{page.name}: {link}"
        assert "\u2014" not in text and "\u2013" not in text, page.name
        assert not re.search(r"production-ready|injection-proof|seamless|blazing|robust", text, re.I), page.name
