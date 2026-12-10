"""Forward Linux keyboard events to the platform-independent core."""

import logging
from collections.abc import Callable

from evdev import InputDevice, ecodes

from ...models import DeviceType, InputEvent, KeyboardEvent, KeyboardReset, Key
from .discovery import LinuxDiscovery
from .models import DeviceNode

logger = logging.getLogger(__name__)

# Translate native names where they differ from the shared key names.
_KEY_NAMES = {
    "KEY_LEFTCTRL": Key.LEFT_CTRL.value,
    "KEY_RIGHTCTRL": Key.RIGHT_CTRL.value,
    "KEY_LEFTALT": Key.LEFT_ALT.value,
    "KEY_RIGHTALT": Key.RIGHT_ALT.value,
    "KEY_ESC": Key.ESCAPE.value,
}


def _translateKey(code: int) -> str | None:
    """Translate a Linux keyboard code, without applying any binding."""
    names = ecodes.KEY.get(code, ())
    if isinstance(names, str):
        names = (names,)

    for name in names:
        if name.startswith("KEY_"):
            return _KEY_NAMES.get(name, name[4:].lower())

    return None


class LinuxInput:
    """Read keyboard events from both normal and exclusively grabbed devices."""

    def __init__(
        self,
        discovery: LinuxDiscovery,
        openNode: Callable[[DeviceNode, bool], InputDevice],
        getGrabbedHandles: Callable[[str], tuple[InputDevice, ...]]
    ):
        self._discovery = discovery
        self._openNode = openNode
        self._getGrabbedHandles = getGrabbedHandles
        self._callbacks: list[Callable[[InputEvent], None]] = []
        self._observers: dict[tuple[str, str], InputDevice] = {}
        self._sources: dict[tuple[str, str], InputDevice] = {}
        self._dropped: set[tuple[str, str]] = set()
        self._errors: set[str] = set()

    def subscribe(self, callback: Callable[[InputEvent], None]) -> None:
        self._callbacks.append(callback)

    def _emit(self, event: InputEvent) -> None:
        for callback in self._callbacks:
            callback(event)

    def _getSources(self) -> dict[tuple[str, str], InputDevice]:
        """Borrow grabbed handles or open non-exclusive keyboard handles."""
        sources: dict[tuple[str, str], InputDevice] = {}
        needed: set[tuple[str, str]] = set()

        for device in self._discovery.getDevices():
            if DeviceType.KEYBOARD not in device.types:
                continue

            grabbed = self._getGrabbedHandles(device.id)
            if grabbed:
                for handle in grabbed:
                    sources[(device.id, handle.path)] = handle
                continue

            native = self._discovery.getNativeDevice(device.id)
            if native is None:
                continue

            for node in native.nodes:
                identity = (device.id, f"/dev/input/{node.event_name}")
                needed.add(identity)
                try:
                    if identity not in self._observers:
                        self._observers[identity] = self._openNode(node, False)
                    sources[identity] = self._observers[identity]
                except (OSError, ValueError) as error:
                    self._warn(identity[1], error)

        for identity in list(self._observers):
            if identity not in needed:
                self._observers.pop(identity).close()

        return sources

    def _resetSource(self, identity: tuple[str, str]) -> None:
        self._dropped.discard(identity)
        self._emit(KeyboardReset(*identity))

    def _read(self, identity: tuple[str, str], handle: InputDevice) -> bool:
        """Forward one available batch; ignore repeats and non-keyboard events."""
        try:
            if ecodes.EV_KEY not in handle.capabilities():
                return False

            for event in handle.read():
                if event.type == ecodes.EV_SYN and event.code == ecodes.SYN_DROPPED:
                    self._resetSource(identity)
                    self._dropped.add(identity)
                    continue

                if identity in self._dropped:
                    if event.type == ecodes.EV_SYN and event.code == ecodes.SYN_REPORT:
                        self._dropped.discard(identity)
                    continue

                if event.type != ecodes.EV_KEY or event.value not in (0, 1):
                    continue

                key = _translateKey(event.code)
                if key is not None:
                    self._emit(KeyboardEvent(
                        identity[0], key, event.value == 1, identity[1]
                    ))

        except BlockingIOError:
            pass
        except OSError as error:
            self._resetSource(identity)
            self._warn(identity[1], error)
            if identity in self._observers:
                self._observers.pop(identity).close()
            return False

        return True

    def poll(self) -> None:
        """Forward keyboard events on the service event loop."""
        if not self._callbacks:
            return

        sources = self._getSources()

        for identity, handle in self._sources.items():
            if sources.get(identity) is not handle:
                self._resetSource(identity)

        self._sources = sources

        readable = False
        for identity, handle in sources.items():
            if self._read(identity, handle):
                readable = True

        if not readable:
            raise RuntimeError("No readable keyboard input source")

    def _warn(self, node: str, error: Exception) -> None:
        if node not in self._errors:
            logger.warning("Input observation failed for %s: %s", node, error)
            self._errors.add(node)

    def reset(self) -> None:
        """Close owned observers only; control owns exclusive grabs."""
        for handle in self._observers.values():
            handle.close()
        self._observers.clear()
        self._sources.clear()
        self._dropped.clear()
        self._errors.clear()
