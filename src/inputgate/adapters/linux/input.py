"""Translate Linux keyboard state into shared input events."""

import logging
from collections.abc import Callable

from evdev import InputDevice, ecodes

from ...models import DeviceType, KeyboardEvent, Key
from .discovery import LinuxDiscovery
from .models import DeviceNode

logger = logging.getLogger(__name__)

_KEY_MAP = {
    ecodes.KEY_LEFTCTRL: Key.LEFT_CTRL,
    ecodes.KEY_RIGHTCTRL: Key.RIGHT_CTRL,
    ecodes.KEY_LEFTALT: Key.LEFT_ALT,
    ecodes.KEY_RIGHTALT: Key.RIGHT_ALT,
    ecodes.KEY_ESC: Key.ESCAPE,
}


class LinuxInput:
    """Observe selected keyboard keys without taking additional exclusive grabs."""

    def __init__(
        self,
        discovery: LinuxDiscovery,
        openNode: Callable[[DeviceNode, bool], InputDevice],
        getGrabbedHandles: Callable[[str], tuple[InputDevice, ...]]
    ):
        self._discovery = discovery
        self._openNode = openNode
        self._getGrabbedHandles = getGrabbedHandles
        self._subscriptions: list[
            tuple[frozenset[Key], Callable[[KeyboardEvent], None]]
        ] = []
        self._previous: dict[str, set[Key]] = {}
        self._observers: dict[tuple[str, str], InputDevice] = {}
        self._errors: set[str] = set()

    def subscribe(
        self, keys: frozenset[Key], callback: Callable[[KeyboardEvent], None]
    ) -> None:
        self._subscriptions.append((keys, callback))

    def _emit(self, event: KeyboardEvent) -> None:
        for keys, callback in self._subscriptions:
            if event.key in keys:
                callback(event)

    def _closeObserver(self, identity: tuple[str, str]) -> None:
        handle = self._observers.pop(identity)
        handle.close()

    def poll(self) -> None:
        """Publish changes in subscribed key state on the service event loop."""
        selected: set[Key] = set()
        for keys, _ in self._subscriptions:
            selected.update(keys)
        if not selected:
            return

        current: dict[str, set[Key]] = {}
        needed: set[tuple[str, str]] = set()
        readable_keyboard = False

        for device in self._discovery.getDevices():
            if DeviceType.KEYBOARD not in device.types:
                continue
            native = self._discovery.getNativeDevice(device.id)
            if native is None:
                continue

            handles = list(self._getGrabbedHandles(device.id))
            if not handles:
                for node in native.nodes:
                    identity = (device.id, node.event_name)
                    needed.add(identity)
                    try:
                        if identity not in self._observers:
                            self._observers[identity] = self._openNode(node, False)
                        handles.append(self._observers[identity])
                    except (OSError, ValueError) as error:
                        self._warn(node.event_name, error)

            pressed: set[Key] = set()
            supported: set[Key] = set()
            for handle in handles:
                try:
                    codes = handle.capabilities().get(ecodes.EV_KEY, [])
                    # Drain queued events to avoid overflow on retained handles.
                    # Never retain or forward arbitrary keystrokes.
                    try:
                        for _ in handle.read():
                            pass
                    except BlockingIOError:
                        pass
                    active = handle.active_keys()
                    for code in codes:
                        key = _KEY_MAP.get(code)
                        if key in selected:
                            supported.add(key)
                    for code in active:
                        key = _KEY_MAP.get(code)
                        if key in selected:
                            pressed.add(key)
                except OSError as error:
                    self._warn(handle.path, error)

            if (supported.intersection({Key.LEFT_CTRL, Key.RIGHT_CTRL})
                and supported.intersection({Key.LEFT_ALT, Key.RIGHT_ALT})
                and Key.ESCAPE in supported):
                readable_keyboard = True
            current[device.id] = pressed

        for identity in list(self._observers):
            if identity not in needed:
                self._closeObserver(identity)

        for device_id in self._previous.keys() | current.keys():
            previous = self._previous.get(device_id, set())
            pressed = current.get(device_id, set())
            for key in previous - pressed:
                self._emit(KeyboardEvent(device_id, key, False))
            for key in pressed - previous:
                self._emit(KeyboardEvent(device_id, key, True))

        self._previous = current
        if not readable_keyboard:
            raise RuntimeError("No readable keyboard for registered input events")

    def _warn(self, node: str, error: Exception) -> None:
        if node not in self._errors:
            logger.warning("Input observation failed for %s: %s", node, error)
            self._errors.add(node)

    def reset(self) -> None:
        """Stop observation and clear state; borrowed grabs are not closed here."""
        for identity in list(self._observers):
            self._closeObserver(identity)
        self._previous.clear()
        self._errors.clear()
