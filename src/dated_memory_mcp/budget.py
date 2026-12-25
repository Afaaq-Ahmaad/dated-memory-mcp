"""The limit on what a tool returns, counted in tokens over the whole JSON text."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from math import ceil

from pydantic import BaseModel

MOST = 2000  # tokens. No result is longer, whatever a caller asks for
USUAL = 700
LEAST = 200
BYTES_PER_TOKEN = 2.0


def as_json(result: BaseModel) -> str:
    return result.model_dump_json(exclude_none=True)


def count(text: str) -> int:
    """An estimate on the high side. Tokenizers differ and none is installed here, so this counts one
    token for every two bytes. bench/tokens.py compares it with real ones."""
    return ceil(len(text.encode()) / BYTES_PER_TOKEN)


def fit[T: BaseModel](build: Callable[[Sequence, int], T], items: Sequence, limit: int) -> T:
    """The result with as many items as the limit allows, best first. `build` also gets the number left out."""
    low, high = 0, len(items)
    while low < high:
        middle = (low + high + 1) // 2
        if count(as_json(build(items[:middle], len(items) - middle))) <= limit:
            low = middle
        else:
            high = middle - 1
    return build(items[:low], len(items) - low)
