"""Native input grabs, used only by the privileged Linux service."""

import logging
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
        return released

    def _logShortcutError(self, node: str, error: Exception) -> None:
        """Log a failed shortcut check once per node during a mute session."""
        if node not in self._shortcut_errors:
            logger.warning("Emergency shortcut check failed for %s: %s", node, error)
            self._shortcut_errors.add(node)

    def _shortcutHeld(self, device_id: str) -> bool:
        """Check the three-key chord on one physical keyboard.

        Query current kernel key state, rather than reading or storing
        keystrokes. Use retained handles for grabbed devices.
        """
        device = self._discovery.getNativeDevice(device_id)
        if device is None:
            return False

        keys: set[int] = set()
        grabbed = self._active_grabs.get(device_id)
        shortcut_keys = {
            ecodes.KEY_LEFTCTRL, ecodes.KEY_RIGHTCTRL,
            ecodes.KEY_LEFTALT, ecodes.KEY_RIGHTALT, ecodes.KEY_ESC
        }

        def check(handle: InputDevice) -> None:
            keys.update(shortcut_keys.intersection(handle.active_keys()))

        if grabbed:
            for handle in grabbed:
                try:
                    check(handle)
                except OSError as error:
                    self._logShortcutError(handle.path, error)
        else:
            for node in device.nodes:
                handle = None
                try:
                    handle = self._openNode(node, grab=False)
                    check(handle)
                except (OSError, ValueError) as error:
                    self._logShortcutError(node.event_name, error)
                finally:
                    if handle is not None:
                        handle.close()

        return (
            ecodes.KEY_ESC in keys
            and bool(keys.intersection({ecodes.KEY_LEFTCTRL, ecodes.KEY_RIGHTCTRL}))
            and bool(keys.intersection({ecodes.KEY_LEFTALT, ecodes.KEY_RIGHTALT}))
        )

    def checkEmergencyShortcut(self) -> bool:
        """Release all grabs after Ctrl+Alt+Esc is held for three seconds.

        Return False only when emergency cleanup fails, so the service
        can exit and let the kernel release the remaining handles.
        """
        if not self._active_grabs:
            self._shortcut_started.clear()
            self._shortcut_errors.clear()
            return True

        now = time.monotonic()
        for device in self._discovery.getDevices():
            if DeviceType.KEYBOARD not in device.types:
                continue

            if not self._shortcutHeld(device.id):
                self._shortcut_started.pop(device.id, None)
                continue

            started = self._shortcut_started.setdefault(device.id, now)
            if now - started >= 3:
                logger.info("Emergency unmute shortcut activated")
                self._shortcut_started.clear()
                return self.releaseAll()

        return True
