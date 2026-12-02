"""Successive approximation from a held voltage to the ADC output code."""

from ..config import SarConfig
from ..events import AdcResult, SarBitDone, TvcResult


class SarAdc:
    def __init__(self, config: SarConfig) -> None:
        self.config = config
        self._busy = False
        self._ready_s = 0.0
        self._voltage_v = 0.0  # Held TVC input in volts (float, either polarity).
        self._code = 0  # Unsigned offset-binary SAR register, 0 through 2**bits - 1.
        self._midpoint = 1 << (config.bits - 1)  # Unsigned code corresponding to 0 V.

    def start(self, sample: TvcResult) -> SarBitDone:
        if sample.time_s < self._ready_s:
            raise RuntimeError(
                f"SAR timing conflict: conversion at {sample.time_s:g} s during reset "
                f"(ready at {self._ready_s:g} s); check front-end timing"
            )
        if self._busy:
            raise RuntimeError("SAR received a second TVC sample while busy")
        voltage_v = sample.voltage_v
        assert voltage_v is not None
        self._busy = True
        self._voltage_v = voltage_v
        self._code = 0
        time_s = sample.time_s + self.config.start_delay_s + self.config.bit_delays_s[0]
        return SarBitDone(time_s, sample.reference_index, self.config.bits - 1)

    def decide(self, bit: SarBitDone) -> SarBitDone | AdcResult:
        if not self._busy:
            raise RuntimeError("SAR bit decision has no active conversion")
        trial_code = self._code + (1 << bit.bit_position)  # Unsigned trial code.
        threshold_v = (trial_code - self._midpoint - 0.5) * self.config.lsb_v  # Bipolar threshold in volts.
        if self._voltage_v >= threshold_v:
            self._code = trial_code

        if bit.bit_position > 0:
            next_delay_s = self.config.bit_delays_s[self.config.bits - bit.bit_position]
            return SarBitDone(bit.time_s + next_delay_s, bit.reference_index, bit.bit_position - 1)
        return AdcResult(
            bit.time_s + self.config.output_delay_s, bit.reference_index,
            self._code - self._midpoint, self._code,
        )

    def begin_reset(self, time_s: float) -> None:
        self._busy = False
        self._ready_s = time_s + self.config.reset_duration_s
