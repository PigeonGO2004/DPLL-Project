"""Record reference snapshots, feedback times, mode transitions and selected events."""

from dataclasses import dataclass
from enum import StrEnum

from .blocks.dco import Dco
from .blocks.dlf import Dlf
from .blocks.mode_control import Mode
from .events import BbpdDecision, DividerEdge, Event, FeedbackEdge, OscillatorEdge, ReferenceEdge


class EventLog(StrEnum):
    NONE = "none"
    TRANSACTIONS = "transactions"
    ALL = "all"


@dataclass(frozen=True, slots=True)
class ReferenceSample:
    time_s: float
    out_phase_cycles: float
    out_hz: float
    integral_code: int
    filter_word: int
    control_code: int
    tracking: bool


@dataclass(frozen=True, slots=True)
class ModeTransition:
    time_s: float
    reference_index: int
    mode: Mode


class RunRecorder:
    def __init__(self, event_log: EventLog, initial_mode: Mode) -> None:
        self.event_log = EventLog(event_log)
        self._last_mode = initial_mode
        self.trace: list[ReferenceSample] = []
        self.events: list[Event] = []
        self.mode_transitions: list[ModeTransition] = []
        self.feedback_times: list[float] = []

    def record(self, event: Event, dco: Dco, dlf: Dlf, mode: Mode) -> None:
        if isinstance(event, ReferenceEdge):
            self.trace.append(ReferenceSample(
                time_s=event.time_s,
                out_phase_cycles=dco.phase_at(event.time_s),
                out_hz=dco.frequency_hz,
                integral_code=dlf.integral_code,
                filter_word=dlf.filter_word,
                control_code=dco.control_code,
                tracking=mode is Mode.TRACKING,
            ))
        elif isinstance(event, FeedbackEdge):
            self.feedback_times.append(event.time_s)
        elif isinstance(event, BbpdDecision) and mode is not self._last_mode:
            self.mode_transitions.append(ModeTransition(event.time_s, event.reference_index, mode))
            self._last_mode = mode

        if self.event_log is EventLog.ALL or (
            self.event_log is EventLog.TRANSACTIONS
            and not isinstance(event, (OscillatorEdge, DividerEdge, ReferenceEdge, FeedbackEdge))
        ):
            self.events.append(event)
