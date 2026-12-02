"""Typed circuit parameters, independent of the simulator and reporting."""

from dataclasses import dataclass
from importlib.resources import files
from math import isfinite
from pathlib import Path
import tomllib


@dataclass(frozen=True, slots=True)
class ReferenceConfig:
    frequency_hz: float


@dataclass(frozen=True, slots=True)
class DividerConfig:
    ratio: int
    propagation_delay_s: float
    initial_count: int = 0  # DCO edges to skip before the first divider pulse.


@dataclass(frozen=True, slots=True)
class RetimerConfig:
    clock_to_output_delay_s: float


@dataclass(frozen=True, slots=True)
class DcoConfig:
    bits: int
    free_running_hz: float
    gain_hz_per_code: float
    initial_phase_cycles: float


@dataclass(frozen=True, slots=True)
class BbpdConfig:
    dead_zone_s: float
    done_delay_s: float
    reset_pulse_s: float


@dataclass(frozen=True, slots=True)
class TvcConfig:
    gain_v_per_second: float
    measurement_window_s: float
    reset_duration_s: float


@dataclass(frozen=True, slots=True)
class SarConfig:
    bits: int
    lsb_v: float
    start_delay_s: float
    bit_delays_s: tuple[float, ...]
    output_delay_s: float
    reset_duration_s: float


@dataclass(frozen=True, slots=True)
class FilterGains:
    kp: int
    ki: int
    compute_delay_s: float


@dataclass(frozen=True, slots=True)
class DlfConfig:
    bits: int
    output_shift: int
    acquisition: FilterGains
    tracking: FilterGains


@dataclass(frozen=True, slots=True)
class ModeConfig:
    start_in_acquisition: bool
    in_zone_count_to_enter_tracking: int


@dataclass(frozen=True, slots=True)
class LockConfig:
    window_ticks: int
    time_tolerance_s: float


@dataclass(frozen=True, slots=True)
class Config:
    samples: int
    reference: ReferenceConfig
    divider: DividerConfig
    retimer: RetimerConfig
    dco: DcoConfig
    bbpd: BbpdConfig
    tvc: TvcConfig
    sar: SarConfig
    dlf: DlfConfig
    mode: ModeConfig
    lock: LockConfig

    @property
    def target_hz(self) -> float:
        return self.reference.frequency_hz * self.divider.ratio

    def validate(self) -> None:
        for label, value, minimum in (
            ("samples", self.samples, 2),
            ("divider.ratio", self.divider.ratio, 2),
            ("dlf.bits", self.dlf.bits, 1),
            ("dco.bits", self.dco.bits, 1),
            ("mode.in_zone_count_to_enter_tracking", self.mode.in_zone_count_to_enter_tracking, 1),
            ("lock.window_ticks", self.lock.window_ticks, 1),
        ):
            if type(value) is not int or value < minimum:
                raise ValueError(f"{label} must be an integer >= {minimum}")

        if type(self.divider.initial_count) is not int or not 0 <= self.divider.initial_count < self.divider.ratio:
            raise ValueError("divider.initial_count must be an integer from 0 to divider.ratio - 1")
        if type(self.mode.start_in_acquisition) is not bool:
            raise ValueError("mode.start_in_acquisition must be a boolean")
        if type(self.sar.bits) is not int or not 2 <= self.sar.bits <= 16:
            raise ValueError("sar.bits must be an integer from 2 to 16")
        if len(self.sar.bit_delays_s) != self.sar.bits:
            raise ValueError("sar.bit_delays_s must contain exactly sar.bits delays (MSB to LSB)")
        if type(self.dlf.output_shift) is not int:
            raise ValueError("dlf.output_shift must be an integer (positive left, negative right)")

        if self.dlf.bits < self.sar.bits:
            raise ValueError("dlf.bits must be at least the SAR width to hold the signed ADC input")
        for section, gains, maximum in (
            ("dlf.acquisition", self.dlf.acquisition, (1 << (self.dlf.bits - 1)) - 1),
            ("dlf.tracking", self.dlf.tracking, 1 << (self.dlf.bits - self.sar.bits)),
        ):
            for name, gain in (("kp", gains.kp), ("ki", gains.ki)):
                if type(gain) is not int or not 1 <= gain <= maximum:
                    raise ValueError(f"{section}.{name} must be a positive integer <= {maximum}")

        positive = {
            "reference.frequency_hz": self.reference.frequency_hz,
            "dco.free_running_hz": self.dco.free_running_hz,
            "dco.gain_hz_per_code": self.dco.gain_hz_per_code,
            "bbpd.dead_zone_s": self.bbpd.dead_zone_s,
            "tvc.measurement_window_s": self.tvc.measurement_window_s,
            "sar.lsb_v": self.sar.lsb_v,
        }
        nonnegative = {
            "divider.propagation_delay_s": self.divider.propagation_delay_s,
            "retimer.clock_to_output_delay_s": self.retimer.clock_to_output_delay_s,
            "bbpd.done_delay_s": self.bbpd.done_delay_s,
            "bbpd.reset_pulse_s": self.bbpd.reset_pulse_s,
            "sar.start_delay_s": self.sar.start_delay_s,
            "sar.output_delay_s": self.sar.output_delay_s,
            "sar.reset_duration_s": self.sar.reset_duration_s,
            "tvc.reset_duration_s": self.tvc.reset_duration_s,
            "dlf.acquisition.compute_delay_s": self.dlf.acquisition.compute_delay_s,
            "dlf.tracking.compute_delay_s": self.dlf.tracking.compute_delay_s,
            "lock.time_tolerance_s": self.lock.time_tolerance_s,
        }
        nonnegative.update(
            (f"sar.bit_delays_s[{index}]", delay)
            for index, delay in enumerate(self.sar.bit_delays_s)
        )
        unrestricted = {
            "dco.initial_phase_cycles": self.dco.initial_phase_cycles,
            "tvc.gain_v_per_second": self.tvc.gain_v_per_second,
        }
        for label, value in (positive | nonnegative | unrestricted).items():
            if type(value) not in (float, int) or not isfinite(value):
                raise ValueError(f"{label} must be a finite number")
        for label, value in positive.items():
            if value <= 0:
                raise ValueError(f"{label} must be greater than zero")
        for label, value in nonnegative.items():
            if value < 0:
                raise ValueError(f"{label} must be nonnegative")


def load_config(path: str | Path | None = None) -> Config:
    """Load a complete TOML configuration. With no path, use the packaged defaults."""
    source = Path(path) if path is not None else files("dpll") / "defaults.toml"
    with source.open("rb") as file:
        data = tomllib.load(file)

    sar = data.pop("sar")
    dlf = data.pop("dlf")
    data["sar"] = SarConfig(bit_delays_s=tuple(sar.pop("bit_delays_s")), **sar)
    data["dlf"] = DlfConfig(
        acquisition=FilterGains(**dlf.pop("acquisition")),
        tracking=FilterGains(**dlf.pop("tracking")),
        **dlf,
    )
    for section, config_type in (
        ("reference", ReferenceConfig),
        ("divider", DividerConfig),
        ("retimer", RetimerConfig),
        ("dco", DcoConfig),
        ("bbpd", BbpdConfig),
        ("tvc", TvcConfig),
        ("mode", ModeConfig),
        ("lock", LockConfig),
    ):
        data[section] = config_type(**data[section])
    config = Config(**data)
    config.validate()
    return config
