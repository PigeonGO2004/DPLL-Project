"""Time-to-voltage conversion and sample-and-hold behavior."""

from warnings import warn

from ..config import TvcConfig
from ..events import FeedbackEdge, ReferenceEdge, TvcResult


class Tvc:
    def __init__(self, config: TvcConfig) -> None:
        self.config = config
        self._reference: ReferenceEdge | None = None
        self._feedback: FeedbackEdge | None = None
        self._holding = False
        self._ready_s = 0.0

    def accept(self, edge: ReferenceEdge | FeedbackEdge) -> TvcResult | None:
        """Record an edge and schedule completion only on the first arrival."""
        if edge.time_s < self._ready_s:
            warn(
                f"TVC ignored {edge.kind} at {edge.time_s:g} s during reset (ready at {self._ready_s:g} s)",
                RuntimeWarning, stacklevel=2,
            )
            return None
        if self._holding:
            warn(
                f"TVC ignored {edge.kind} at {edge.time_s:g} s while holding the sample for the ADC",
                RuntimeWarning, stacklevel=2,
            )
            return None
        starts_window = self._reference is None and self._feedback is None
        if isinstance(edge, ReferenceEdge):
            if self._reference is None:
                self._reference = edge
        elif self._feedback is None:
            self._feedback = edge
        if starts_window:
            return TvcResult(time_s=edge.time_s + self.config.measurement_window_s)
        return None

    def complete(self, time_s: float) -> TvcResult:
        """Read the time difference when the first-edge window expires."""
        reference, feedback = self._reference, self._feedback
        window_s = self.config.measurement_window_s
        if reference is None:
            time_error_s = -window_s
        elif feedback is None:
            time_error_s = window_s
        else:
            time_error_s = max(-window_s, min(window_s, feedback.time_s - reference.time_s))

        self._reference = None
        self._feedback = None
        self._holding = True
        return TvcResult(
            time_s=time_s,
            reference_index=reference.reference_index if reference is not None else None,
            reference_time_s=reference.time_s if reference is not None else None,
            feedback_time_s=feedback.time_s if feedback is not None else None,
            time_error_s=time_error_s,
            voltage_v=self.config.gain_v_per_second * time_error_s,
            out_of_range=reference is None or feedback is None,
        )

    def begin_reset(self, time_s: float) -> None:
        self._holding = False
        self._ready_s = time_s + self.config.reset_duration_s
