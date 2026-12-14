"""A monotonic countdown independent of the UI and platform."""

import math
import time


class Countdown:
    """Track a recovery deadline using monotonic time, not wall-clock time."""

    def __init__(self, duration: int = 10):
        self._duration = duration
        self._deadline: float | None = None

    def start(self) -> None:
        """Arm once; repeated requests must not extend the deadline."""
        if self._deadline is None:
            self._deadline = time.monotonic() + self._duration

    def cancel(self) -> None:
        """Clear the deadline without changing any device state."""
        self._deadline = None

    def isActive(self) -> bool:
        """Return whether a deadline is armed, even if it has just expired."""
        return self._deadline is not None

    def getRemainingTime(self) -> int:
        """Return whole seconds rounded up, or zero when due or inactive."""
        if self._deadline is None:
            return 0
        return max(0, math.ceil(self._deadline - time.monotonic()))
