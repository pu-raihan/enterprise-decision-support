"""Private lookup helpers shared by in-memory integration validators."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from typing import Protocol, TypeVar


class _HasId(Protocol):
    @property
    def id(self) -> object: ...


T = TypeVar("T", bound=_HasId)


def index_by_first_id(items: Iterable[T]) -> dict[object, T]:
    """Index items by ID; the first supplied occurrence wins for duplicate IDs."""
    index: dict[object, T] = {}
    for item in items:
        index.setdefault(item.id, item)
    return index


def first_duplicate_occurrences(items: tuple[T, ...]) -> tuple[T, ...]:
    """Return the first item of every duplicated ID, in first-occurrence order."""
    counts = Counter(item.id for item in items)
    reported: set[object] = set()
    duplicates: list[T] = []
    for item in items:
        if counts[item.id] > 1 and item.id not in reported:
            reported.add(item.id)
            duplicates.append(item)
    return tuple(duplicates)
