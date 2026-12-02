"""Divide the oscillator clock and apply the divider propagation delay."""

from ..config import DividerConfig
from ..events import DividerEdge, OscillatorEdge


class Divider:
    def __init__(self, config: DividerConfig) -> None:
        self.config = config
        self._count = config.initial_count

    def on_oscillator_edge(self, edge: OscillatorEdge) -> DividerEdge | None:
        if self._count == 0:
            self._count = self.config.ratio - 1
            return DividerEdge(edge.time_s + self.config.propagation_delay_s)
        self._count -= 1
        return None
