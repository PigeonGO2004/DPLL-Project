"""Assemble simulation results and evaluate lock over the final stable interval."""

from dataclasses import dataclass
from math import inf

from .config import Config, LockConfig
from .events import Event
from .recorder import EventLog, ModeTransition, ReferenceSample, RunRecorder


@dataclass(frozen=True, slots=True)
class LockMetrics:
    locked_at_end: bool
    final_stable_start_s: float | None
    locked_mean_frequency_hz: float | None = None
    locked_edge_error_pp_s: float | None = None
    locked_frequency_pp_hz: float | None = None
    final_lock_confirmed_s: float | None = None


@dataclass(frozen=True, slots=True)
class SimulationResult:
    config: Config
    trace: list[ReferenceSample]
    events: list[Event]
    mode_transitions: list[ModeTransition]
    metrics: LockMetrics
    event_log: EventLog

    @classmethod
    def from_recorder(cls, config: Config, recorder: RunRecorder) -> "SimulationResult":
        """Assemble a completed run, reusing its recorded lists."""
        return cls(
            config=config,
            trace=recorder.trace,
            events=recorder.events,
            mode_transitions=recorder.mode_transitions,
            metrics=analyze_lock(recorder.trace, recorder.feedback_times, config.lock),
            event_log=recorder.event_log,
        )


def analyze_lock(
    samples: list[ReferenceSample], feedback_times: list[float], config: LockConfig,
) -> LockMetrics:
    if not feedback_times:
        return LockMetrics(locked_at_end=False, final_stable_start_s=None)

    # Simulation stops on a REF edge. Its positive FB tolerance may still be open.
    end = len(samples) - 1
    if 0 < config.time_tolerance_s < samples[end].time_s - feedback_times[-1]:
        end -= 1

    # Walk the final uninterrupted run backwards, consuming one edge from each clock.
    last = samples[-1]
    min_hz = max_hz = last.out_hz
    min_error_s, max_error_s = inf, -inf
    start = end + 1
    for ref, feedback_s in zip(range(end, -1, -1), reversed(feedback_times)):
        sample = samples[ref]
        error_s = feedback_s - sample.time_s
        if abs(error_s) > config.time_tolerance_s:
            break
        start = ref
        min_error_s = min(min_error_s, error_s)
        max_error_s = max(max_error_s, error_s)
        min_hz = min(min_hz, sample.out_hz)
        max_hz = max(max_hz, sample.out_hz)

    if end - start < config.window_ticks:
        return LockMetrics(locked_at_end=False, final_stable_start_s=None)

    first = samples[start]
    mean_hz = (last.out_phase_cycles - first.out_phase_cycles) / (last.time_s - first.time_s)
    return LockMetrics(
        locked_at_end=True,
        final_stable_start_s=first.time_s,
        final_lock_confirmed_s=samples[start + config.window_ticks].time_s,
        locked_mean_frequency_hz=mean_hz,
        locked_edge_error_pp_s=max_error_s - min_error_s,
        locked_frequency_pp_hz=max_hz - min_hz,
    )
