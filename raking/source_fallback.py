"""Opt-in source isolation for staged consumers; stale records cannot become live input."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Generic, TypeVar

from .upstox import UpstoxError

T = TypeVar("T")


@dataclass(frozen=True)
class SourceResult(Generic[T]):
    """Data and provenance from one read; fallback is always stale."""
    data: T | None
    source: str
    stale: bool
    available: bool

    def fresh_data(self) -> T | None:
        """Reject unavailable or stale records when consumed by live logic."""
        return self.data if self.available and not self.stale else None


def read_source(source: str, primary: Callable[[], T],
                fallback: Callable[[], T] | None = None) -> SourceResult[T]:
    """On a provider error, keep cached data explicitly stale or report unavailable.

    The caller provides an existing last-known-good read (not an invented data
    source). Programming errors are not swallowed; raw exception text is never
    exposed. Existing scanner entrypoints do not use this opt-in helper.
    """
    try:
        return SourceResult(primary(), source, False, True)
    except UpstoxError:
        if fallback is not None:
            try:
                return SourceResult(fallback(), source + ":cached", True, True)
            except (UpstoxError, OSError, ValueError):
                pass
        return SourceResult(None, source, True, False)
