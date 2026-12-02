"""Ideal reference edges used as the simulation stimulus."""

from .config import ReferenceConfig
from .events import ReferenceEdge


class ReferenceClock:
    def __init__(self, config: ReferenceConfig) -> None:
        self.config = config

    def edge_at(self, index: int) -> ReferenceEdge:
        return ReferenceEdge(index / self.config.frequency_hz, index)
