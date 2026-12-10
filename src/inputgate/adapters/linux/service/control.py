"""Native input grabs, used only by the privileged Linux service."""

import logging
import os
import re
import time

from evdev import InputDevice, ecodes

from ....models import DeviceType

from ..discovery import LinuxDiscovery
from ..models import DeviceNode

logger = logging.getLogger(__name__)


class NativeControl:
    """Resolve device IDs locally and retain exclusive input grabs."""

    def __init__(self):
        self._discovery = LinuxDiscovery()
        self._active_grabs: dict[str, list[InputDevice]] = {}
        self._shortcut_started: dict[str, float] = {}
        self._shortcut_errors: set[str] = set()
        self._shortcut_observers: dict[str, dict[str, InputDevice]] = {}
        self._shortcut_states: dict[str, dict[str, set[int]]] = {}

    def _openNode(self, node: DeviceNode, grab: bool = True) -> InputDevice:
        """Open a kernel event node and verify its identity before grabbing."""
        if not re.fullmatch(r"event[0-9]+", node.event_name):
            raise ValueError("Invalid input event name")

        handle = InputDevice(f"/dev/input/{node.event_name}")

        try:
            # Event numbers can be reused after hotplug. Check the opened
            # device itself, not a path or event number supplied by a client.
            if (
                handle.phys != node.physical_port
                or handle.name.strip() != node.name
                or handle.info.vendor != int(node.vendor, 16)
                or handle.info.product != int(node.product, 16)
            ):
                raise OSError("Input device changed during discovery")

            if grab:
                handle.grab()
            return handle
        except BaseException:
            handle.close()
            raise

    def muteDevice(self, device_id: str) -> bool:
        if self.isMuted(device_id):
            return True

        # The privileged process maintains its own trusted discovery registry.
        self._discovery.refreshDevices()
        device = self._discovery.getNativeDevice(device_id)
        if device is None or not device.nodes:
            logger.warning("No eligible device for %s", device_id)
            return False

        handles: list[InputDevice] = []
        self._active_grabs[device_id] = handles

        try:
            for node in device.nodes:
                handles.append(self._openNode(node))

            logger.info("Muted %s (%d nodes)", device.name, len(handles))
            self._shortcut_states.pop(device_id, None)
            return True
        except (OSError, ValueError) as error:
            logger.error("Failed to mute %s: %s", device.name, error)
            self.unmuteDevice(device_id)
            return False

    def unmuteDevice(self, device_id: str) -> bool:
        handles = self._active_grabs.get(device_id)
        if handles is None:
            return True

        for handle in handles[:]:
            try:
                handle.close()
            except OSError as error:
                logger.error("Failed to close input handle: %s", error)
                continue

            handles.remove(handle)

        if handles:
            return False

        del self._active_grabs[device_id]
        self._shortcut_states.pop(device_id, None)
        self._shortcut_started.pop(device_id, None)
        logger.info("Unmuted device %s", device_id)
        return True

    def isMuted(self, device_id: str) -> bool:
        return bool(self._active_grabs.get(device_id))

    def releaseAll(self) -> bool:
        """Release all input grabs when the authorised session ends."""
        released = True
        for device_id in list(self._active_grabs):
            if not self.unmuteDevice(device_id):
                released = False

        self._shortcut_started.clear()
        self._closeShortcutObservers()
        self._shortcut_states.clear()
        return released

    def _logShortcutError(self, node: str, error: Exception) -> None:
        """Log a failed shortcut check once per node during a mute session."""
        if node not in self._shortcut_errors:
            logger.warning("Emergency shortcut check failed for %s: %s", node, error)
            self._shortcut_errors.add(node)

    _SHORTCUT_KEYS = {
        ecodes.KEY_LEFTCTRL, ecodes.KEY_RIGHTCTRL,
        ecodes.KEY_LEFTALT, ecodes.KEY_RIGHTALT, ecodes.KEY_ESC
    }

    def _closeShortcutObservers(self, device_id: str | None = None) -> None:
        """Close non-exclusive handles used to observe active keyboards."""
        device_ids = [device_id] if device_id is not None else list(self._shortcut_observers)

        for current_id in device_ids:
            handles = self._shortcut_observers.pop(current_id, {})
            for handle in handles.values():
                try:
                    handle.close()
                except OSError as error:
                    self._logShortcutError(handle.path, error)
            self._shortcut_states.pop(current_id, None)

    def _syncShortcutObservers(self) -> None:
        """Keep non-exclusive observers open for keyboards that are not muted."""
        keyboards = self._discovery.getDevices()
        keyboard_ids = {
            device.id for device in keyboards
            if DeviceType.KEYBOARD in device.types
        }

        for device_id in list(self._shortcut_observers):
            if device_id not in keyboard_ids or device_id in self._active_grabs:
                self._closeShortcutObservers(device_id)

        for device in keyboards:
            if DeviceType.KEYBOARD not in device.types or device.id in self._active_grabs:
                continue

            native_device = self._discovery.getNativeDevice(device.id)
            if native_device is None:
                continue

            handles = self._shortcut_observers.setdefault(device.id, {})
            states = self._shortcut_states.setdefault(device.id, {})

            for node in native_device.nodes:
                if node.event_name in handles:
                    continue

                handle = None
                try:
                    handle = self._openNode(node, grab=False)
                    handles[node.event_name] = handle
                    states[node.event_name] = self._SHORTCUT_KEYS.intersection(
                        handle.active_keys()
                    )
                    logger.debug(
                        "Emergency shortcut observing %s (%s)",
                        device.name, node.event_name
                    )
                except (OSError, ValueError) as error:
                    if handle is not None:
                        handle.close()
                    self._logShortcutError(node.event_name, error)

    def _readShortcutEvents(
        self,
        device_id: str,
        handles: dict[str, InputDevice]
    ) -> set[int]:
        """Read only the emergency chord's key transitions from open handles."""
        states = self._shortcut_states.setdefault(device_id, {})

        for node_name, handle in handles.items():
            pressed = states.setdefault(node_name, set())

            while True:
                try:
                    event = handle.read_one()
                except BlockingIOError:
                    break
                except OSError as error:
                    self._logShortcutError(node_name, error)
                    break

                if event is None:
                    break

                if event.type == ecodes.EV_SYN and event.code == ecodes.SYN_DROPPED:
                    pressed.clear()
                    try:
                        pressed.update(self._SHORTCUT_KEYS.intersection(handle.active_keys()))
                    except OSError as error:
                        self._logShortcutError(node_name, error)
                    continue

                if event.type != ecodes.EV_KEY or event.code not in self._SHORTCUT_KEYS:
                    continue

                if event.value == 1:
                    pressed.add(event.code)
                elif event.value == 0:
                    pressed.discard(event.code)

        combined: set[int] = set()
        for pressed in states.values():
            combined.update(pressed)

        return combined

    def checkEmergencyShortcut(self) -> bool:
        """Release all grabs when Ctrl+Alt+Esc is held for three seconds.

        Active keyboards are observed through non-exclusive handles. Muted
        keyboards are observed through the handles already holding EVIOCGRAB.
        Only the three shortcut key states are retained.
        """
        if not self._active_grabs:
            self._shortcut_started.clear()
            self._shortcut_errors.clear()
            self._closeShortcutObservers()
            self._shortcut_states.clear()
            return True

        self._syncShortcutObservers()
        now = time.monotonic()

        for device in self._discovery.getDevices():
            if DeviceType.KEYBOARD not in device.types:
                continue

            if device.id in self._active_grabs:
                handles = {}
                for handle in self._active_grabs[device.id]:
                    node_name = os.path.basename(handle.path)
                    handles[node_name] = handle
                    self._shortcut_states.setdefault(device.id, {}).setdefault(
                        node_name,
                        self._SHORTCUT_KEYS.intersection(handle.active_keys())
                    )
            else:
                handles = self._shortcut_observers.get(device.id, {})

            if not handles:
                self._shortcut_started.pop(device.id, None)
                continue

            pressed = self._readShortcutEvents(device.id, handles)
            control_held = bool(pressed.intersection({
                ecodes.KEY_LEFTCTRL, ecodes.KEY_RIGHTCTRL
            }))
            alt_held = bool(pressed.intersection({
                ecodes.KEY_LEFTALT, ecodes.KEY_RIGHTALT
            }))
            escape_held = ecodes.KEY_ESC in pressed

            if not (control_held and alt_held and escape_held):
                self._shortcut_started.pop(device.id, None)
                continue

            started = self._shortcut_started.setdefault(device.id, now)
            if now - started >= 3:
                logger.warning(
                    "Emergency unmute shortcut activated on %s", device.name
                )
                self._shortcut_started.clear()
                return self.releaseAll()

        return True
