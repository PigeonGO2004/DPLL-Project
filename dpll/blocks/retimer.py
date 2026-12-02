"""Retime the divided feedback clock to oscillator edges."""

from ..config import RetimerConfig
from ..events import FeedbackEdge


class Retimer:
    """Latch a divider edge and sample that state on an oscillator rising edge."""

    def __init__(self, config: RetimerConfig) -> None:
        self.config = config
        self._pending = False

    def latch_divider(self) -> None:
        self._pending = True

    def sample(self, time_s: float) -> FeedbackEdge | None:
        if not self._pending:
            return None
        self._pending = False
        return FeedbackEdge(time_s + self.config.clock_to_output_delay_s)
