"""Select the coarse or fine path for the next measurement."""

from enum import StrEnum

from ..config import ModeConfig


class Mode(StrEnum):
    ACQUISITION = "acquisition"
    TRACKING = "tracking"


class ModeController:
    def __init__(self, config: ModeConfig) -> None:
        self._required_count = config.in_zone_count_to_enter_tracking
        self.mode = Mode.ACQUISITION if config.start_in_acquisition else Mode.TRACKING
        self._in_zone_count = 0

    def update_mode(self, in_dead_zone: bool) -> None:
        """Use the BBPD zone indication to select the mode for the next edge pair."""
        if not in_dead_zone:
            self.mode = Mode.ACQUISITION
            self._in_zone_count = 0
        elif self.mode is Mode.ACQUISITION:
            self._in_zone_count += 1
            if self._in_zone_count == self._required_count:
                self.mode = Mode.TRACKING
                self._in_zone_count = 0
