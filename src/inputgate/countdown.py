"""A monotonic countdown independent of the UI and platform."""

import math
import time


class Countdown:
    def __init__(self, duration: int = 10):
        self._duration = duration
        self._deadline: float | None = None

    def start(self) -> None:
        if self._deadline is None:
            self._deadline = time.monotonic() + self._duration

    def cancel(self) -> None:
        self._deadline = None

    def isActive(self) -> bool:
        return self._deadline is not None

    def getRemainingTime(self) -> int:
        if self._deadline is None:
            return 0
        return max(0, math.ceil(self._deadline - time.monotonic()))
