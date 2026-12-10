"""Platform-independent input event handling."""

import logging
import time
from collections.abc import Callable

from .models import KeyboardEvent, Key
from .ports.input import DeviceInput

logger = logging.getLogger(__name__)


class EventHandler:
    """Recognise the emergency chord and invoke the supplied recovery action."""

    KEYS = frozenset({
        Key.LEFT_CTRL, Key.RIGHT_CTRL, Key.LEFT_ALT, Key.RIGHT_ALT, Key.ESCAPE
    })

    def __init__(self, source: DeviceInput, unmuteAll: Callable[[], bool]):
        self._unmuteAll = unmuteAll
        self._pressed: dict[str, set[Key]] = {}
        self._started: dict[str, float] = {}
        source.subscribe(self.KEYS, self.handleEvent)

    def handleEvent(self, event: KeyboardEvent) -> None:
        keys = self._pressed.setdefault(event.device_id, set())
        if event.pressed:
            keys.add(event.key)
        else:
            keys.discard(event.key)

        if (
            keys.intersection({Key.LEFT_CTRL, Key.RIGHT_CTRL})
            and keys.intersection({Key.LEFT_ALT, Key.RIGHT_ALT})
            and Key.ESCAPE in keys
        ):
            if event.device_id not in self._started:
                self._started[event.device_id] = time.monotonic()
                logger.info("Emergency chord detected; waiting for hold")
        else:
            self._started.pop(event.device_id, None)

    def tick(self) -> bool:
        """Check hold durations even when no further key events arrive."""
        now = time.monotonic()
        for started in self._started.values():
            if now - started >= 3:
                logger.warning("Emergency unmute shortcut activated")
                self.reset()
                return self._unmuteAll()
        return True

    def reset(self) -> None:
        self._pressed.clear()
        self._started.clear()
