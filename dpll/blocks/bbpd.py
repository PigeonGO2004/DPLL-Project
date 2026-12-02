"""Bang-bang phase decision, dead-zone indication, and reset timing."""

from warnings import warn

from ..config import BbpdConfig
from ..events import BbpdDecision, FeedbackEdge, ReferenceEdge


class Bbpd:
    def __init__(self, config: BbpdConfig) -> None:
        self.config = config
        self._reference: ReferenceEdge | None = None
        self._feedback: FeedbackEdge | None = None
        self._reset_release_s = 0.0

    def accept(self, edge: ReferenceEdge | FeedbackEdge) -> BbpdDecision | None:
        if edge.time_s < self._reset_release_s:
            warn(
                f"BBPD ignored {edge.kind} at {edge.time_s:g} s; "
                f"it rearms at {self._reset_release_s:g} s",
                RuntimeWarning, stacklevel=2,
            )
            return None
        self._latch_edge(edge)
        reference, feedback = self._reference, self._feedback
        if reference is None or feedback is None:
            return None

        self._reference = None
        self._feedback = None
        delta_s = feedback.time_s - reference.time_s
        done_s = max(reference.time_s, feedback.time_s) + self.config.done_delay_s
        self._reset_release_s = done_s + self.config.reset_pulse_s
        return BbpdDecision(
            time_s=done_s,
            reference_index=reference.reference_index,
            reference_time_s=reference.time_s,
            feedback_time_s=feedback.time_s,
            out_bit=delta_s >= 0,
            in_dead_zone=abs(delta_s) < self.config.dead_zone_s,
        )

    def _latch_edge(self, edge: ReferenceEdge | FeedbackEdge) -> None:
        """Keep the first arrival on each side until the comparison."""
        if isinstance(edge, ReferenceEdge):
            if self._reference is None:
                self._reference = edge
        elif self._feedback is None:
            self._feedback = edge
