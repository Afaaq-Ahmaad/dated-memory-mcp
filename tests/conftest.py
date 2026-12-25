from datetime import datetime

import pytest

from dated_memory_mcp.store import Source, Store


class Clock:
    def __init__(self, day="2026-06-10"):
        self.day = day

    def __call__(self):
        return datetime.fromisoformat(f"{self.day}T12:00:00+00:00")


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def store(tmp_path, clock):
    return Store(tmp_path / "memory.db", now=clock)


def user(quote="as the user said it"):
    return Source("user", quote)


def web(quote="as the page said it", ref="https://example.test/page"):
    return Source("web", quote, ref)


def assistant(quote="as concluded"):
    return Source("assistant", quote)


def values(found):
    return [f.value for f in found.facts]
