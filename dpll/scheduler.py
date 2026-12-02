"""A stable event queue ordered by absolute time, then enqueue order."""

from collections.abc import Iterator
from heapq import heappop, heappush
from itertools import count

from .events import Event


class EventQueue:
    def __init__(self) -> None:
        self._entries: list[tuple[float, int, Event]] = []
        self._sequence = count()

    def push(self, *events: Event | None) -> None:
        for event in events:
            if event is not None:
                heappush(self._entries, (event.time_s, next(self._sequence), event))

    def until(self, stop_time_s: float) -> Iterator[Event]:
        """Include events at the stop time, including newly scheduled events."""
        while self._entries and self._entries[0][0] <= stop_time_s:
            yield heappop(self._entries)[2]
