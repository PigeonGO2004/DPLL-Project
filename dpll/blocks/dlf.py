"""Shared two's-complement PI filter and its output wiring to the DCO."""

from warnings import warn

from ..config import DlfConfig
from ..events import AdcResult, BbpdDecision, ControlUpdate


class Dlf:
    def __init__(self, config: DlfConfig) -> None:
        self.config = config
        self.integral_code = 0
        self.filter_word = 0  # Signed dlf.bits-wide PI output before the DCO control-code shift.
        self._half_range = 1 << (config.bits - 1)
        self._busy = False

    def _wrap(self, value: int) -> int:
        """Wrap an integer sum to the signed range of the DLF."""
        half = self._half_range
        return (value + half) % (half << 1) - half

    def start(self, decision: BbpdDecision | AdcResult) -> ControlUpdate:
        reference_index = decision.reference_index
        source = decision.kind
        if self._busy:
            raise RuntimeError(f"DLF received {source} while busy (reference {reference_index})")

        if isinstance(decision, BbpdDecision):
            error = 1 if decision.out_bit else -1
            gains = self.config.acquisition
        else:
            error = decision.signed_code
            gains = self.config.tracking

        integral_sum = self.integral_code + gains.ki * error
        integral = self._wrap(integral_sum)
        pi_sum = integral + gains.kp * error
        filter_word = self._wrap(pi_sum)
        shift = self.config.output_shift
        control_code = filter_word << shift if shift >= 0 else filter_word >> -shift

        self._busy = True
        return ControlUpdate(
            time_s=decision.time_s + gains.compute_delay_s,
            reference_index=reference_index,
            source=source,
            integral_code=integral,
            filter_word=filter_word,
            control_code=control_code,
            overflow=(integral != integral_sum or filter_word != pi_sum),
        )

    def commit(self, update: ControlUpdate) -> None:
        self.integral_code = update.integral_code
        self.filter_word = update.filter_word
        self._busy = False
        if update.overflow:
            warn(
                f"DLF signed {self.config.bits}-bit addition overflow at {update.time_s:g} s "
                f"({update.source}, reference {update.reference_index}): "
                f"committed integral_code={update.integral_code}, filter_word={update.filter_word}",
                RuntimeWarning, stacklevel=2,
            )
