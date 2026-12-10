"""Platform-independent input event handling."""

import logging
import time
from collections.abc import Callable

from .models import InputEvent, KeyboardReset, Key
from .ports.input import DeviceInput

logger = logging.getLogger(__name__)


class EventHandler:
    """Resolve input bindings. Currently only emergency unmute is registered."""

    KEYS = frozenset({
        Key.LEFT_CTRL, Key.RIGHT_CTRL, Key.LEFT_ALT, Key.RIGHT_ALT, Key.ESCAPE
    })

    def __init__(self, source: DeviceInput, unmuteAll: Callable[[], bool]):
        self._unmuteAll = unmuteAll
        self._pressed: dict[str, dict[str, set[str]]] = {}
        self._started: dict[str, float] = {}
        source.subscribe(self.handleEvent)

    def handleEvent(self, event: InputEvent) -> None:
        if isinstance(event, KeyboardReset):
            sources = self._pressed.get(event.device_id, {})
            sources.pop(event.source_id, None)
            self._started.pop(event.device_id, None)
            self._resolveBinding(event.device_id)
            return

        # Ignore unrelated keys immediately; never log or retain typing.
        if event.key not in self.KEYS:
            return

        sources = self._pressed.setdefault(event.device_id, {})
        keys = sources.setdefault(event.source_id, set())
        if event.pressed:
            keys.add(event.key)
        else:
            keys.discard(event.key)

        self._resolveBinding(event.device_id)

    def _resolveBinding(self, device_id: str) -> None:
        keys: set[str] = set()
        for pressed in self._pressed.get(device_id, {}).values():
            keys.update(pressed)

        if (
            keys.intersection({Key.LEFT_CTRL, Key.RIGHT_CTRL})
            and keys.intersection({Key.LEFT_ALT, Key.RIGHT_ALT})
            and Key.ESCAPE in keys
        ):
            if device_id not in self._started:
                self._started[device_id] = time.monotonic()
                logger.info("Emergency chord detected; waiting for hold")
        else:
            self._started.pop(device_id, None)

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
