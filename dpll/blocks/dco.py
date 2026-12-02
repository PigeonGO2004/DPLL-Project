"""Digitally controlled oscillator with continuous phase across code updates."""

from math import ceil, isfinite
from warnings import warn

from ..config import DcoConfig
from ..events import OscillatorEdge


class Dco:
    """Integrate phase at the current frequency until the next edge or control update."""

    def __init__(self, config: DcoConfig) -> None:
        self.config = config
        self.frequency_hz = config.free_running_hz
        self.control_code = 0  # Signed DCO input after the DLF shift.
        half_range = 1 << (config.bits - 1)
        self._code_min = -half_range
        self._code_max = half_range - 1
        self._phase_cycles = config.initial_phase_cycles
        self._phase_time_s = 0.0
        self._next_edge_index = ceil(config.initial_phase_cycles)
        # Each control-code change advances this version so queued predictions with an older version expire.
        self._revision = 0

    def phase_at(self, time_s: float) -> float:
        """Return accumulated DCO phase in cycles at time_s (seconds). One cycle is 2π radians."""
        return self._phase_cycles + (time_s - self._phase_time_s) * self.frequency_hz

    def next_edge(self) -> OscillatorEdge:
        remaining_cycles = self._next_edge_index - self._phase_cycles
        time_s = self._phase_time_s + remaining_cycles / self.frequency_hz
        if time_s < self._phase_time_s:
            raise RuntimeError("DCO predicted an edge before its current phase timestamp")
        return OscillatorEdge(time_s, self._next_edge_index, self._revision)

    def consume_edge(self, edge: OscillatorEdge) -> OscillatorEdge | None:
        if edge.revision != self._revision:
            return None  # A control update replaced this prediction.
        self._phase_time_s = edge.time_s
        self._phase_cycles = edge.edge_index
        self._next_edge_index = edge.edge_index + 1
        return self.next_edge()

    def apply(self, time_s: float, control_code: int) -> OscillatorEdge | None:
        if type(control_code) is not int:
            raise TypeError("DCO control_code must be an integer")
        if not self._code_min <= control_code <= self._code_max:
            warn(
                f"DCO control_code={control_code} at {time_s:g} s exceeds signed "
                f"{self.config.bits}-bit input [{self._code_min}, {self._code_max}]",
                RuntimeWarning, stacklevel=2,
            )
        if control_code == self.control_code:
            return None
        frequency_hz = self.config.free_running_hz + self.config.gain_hz_per_code * control_code
        if not isfinite(frequency_hz) or frequency_hz <= 0:
            raise ValueError("DCO frequency must remain positive and finite")
        self._phase_cycles = self.phase_at(time_s)
        self._phase_time_s = time_s
        self.control_code = control_code
        self.frequency_hz = frequency_hz
        self._revision += 1
        return self.next_edge()
