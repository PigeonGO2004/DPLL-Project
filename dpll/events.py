"""Circuit messages with absolute timestamps in seconds."""

from dataclasses import dataclass
from typing import ClassVar, Literal


@dataclass(frozen=True, slots=True)
class ReferenceEdge:
    kind: ClassVar[Literal["REF_EDGE"]] = "REF_EDGE"
    time_s: float
    reference_index: int


@dataclass(frozen=True, slots=True)
class OscillatorEdge:
    kind: ClassVar[Literal["DCO_EDGE"]] = "DCO_EDGE"
    time_s: float
    edge_index: int
    revision: int


@dataclass(frozen=True, slots=True)
class DividerEdge:
    kind: ClassVar[Literal["DIV_EDGE"]] = "DIV_EDGE"
    time_s: float


@dataclass(frozen=True, slots=True)
class FeedbackEdge:
    kind: ClassVar[Literal["FB_EDGE"]] = "FB_EDGE"
    time_s: float


@dataclass(frozen=True, slots=True)
class BbpdDecision:
    kind: ClassVar[Literal["BBPD_DONE"]] = "BBPD_DONE"
    time_s: float
    reference_index: int
    reference_time_s: float
    feedback_time_s: float
    out_bit: bool
    in_dead_zone: bool


@dataclass(frozen=True, slots=True)
class TvcResult:
    kind: ClassVar[Literal["TVC_RESULT"]] = "TVC_RESULT"
    time_s: float
    reference_index: int | None = None
    reference_time_s: float | None = None
    feedback_time_s: float | None = None
    time_error_s: float | None = None
    voltage_v: float | None = None
    out_of_range: bool | None = None


@dataclass(frozen=True, slots=True)
class SarBitDone:
    kind: ClassVar[Literal["SAR_BIT_DONE"]] = "SAR_BIT_DONE"
    time_s: float
    reference_index: int | None
    bit_position: int  # SAR register bit, from bits - 1 (MSB) down to 0 (LSB).


@dataclass(frozen=True, slots=True)
class AdcResult:
    kind: ClassVar[Literal["ADC_DONE"]] = "ADC_DONE"
    time_s: float
    reference_index: int | None
    signed_code: int  # DLF input: unsigned_code minus midpoint (-64 to +63 at 7 bits).
    unsigned_code: int  # Final offset-binary SAR code (0 to 127 at 7 bits).


@dataclass(frozen=True, slots=True)
class ControlUpdate:
    kind: ClassVar[Literal["DLF_DONE"]] = "DLF_DONE"
    time_s: float
    reference_index: int | None
    source: Literal["BBPD_DONE", "ADC_DONE"]
    integral_code: int  # Shared integral register, in DLF codes.
    filter_word: int  # Signed PI sum after adder wraparound.
    control_code: int  # Shifted DCO input, before the oscillator gain.
    overflow: bool


Event = (
    ReferenceEdge
    | OscillatorEdge
    | DividerEdge
    | FeedbackEdge
    | BbpdDecision
    | TvcResult
    | SarBitDone
    | AdcResult
    | ControlUpdate
)
