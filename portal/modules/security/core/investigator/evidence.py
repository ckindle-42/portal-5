"""What an investigation may ask of an estate. Sources are read-only and bounded; they hold no security knowledge."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class Window:
    """The period under investigation, epoch seconds. Earlier events are history the model may use."""

    start: float
    end: float


class SourceDownError(Exception):
    """The search server could not be reached: the run pauses and resumes, and no query is spent."""


@dataclass(frozen=True)
class QueryResult:
    """One answer. ``state`` names it; ``absent`` is true only for a verified NO_ROWS."""

    columns: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]
    truncated: bool
    seconds: float
    error: str | None = None
    absent: bool = False
    state: str = ""
    control_count: int | None = None
    control_spl: str | None = None


class EvidenceSource(Protocol):
    """An estate the model can query in the source's own language."""

    language: str
    guide: str

    def census(self, window: Window) -> str:
        """The whole estate, counted: indexes, sourcetypes, hosts, volumes before and inside the window."""
        ...

    def trace(self, value: str, window: Window) -> QueryResult:
        """Everywhere one exact value appears: host, source, events before and inside the window, first and last time."""
        ...

    def parts(self, window: Window, most: int) -> tuple[str, ...]:
        """The estate divided into at most ``most`` parts of hosts that log alike, each described in full with counts."""
        ...

    def query(self, text: str, window: Window) -> QueryResult:
        """Run one read-only query under the source's limits. Never raises for a bad query."""
        ...
