"""Native input grabs, used only by the privileged Linux service."""

import logging
import re

from evdev import InputDevice

from ..discovery import LinuxDiscovery
from ..models import DeviceNode

logger = logging.getLogger(__name__)


class NativeControl:
    """Resolve device IDs locally and retain exclusive input grabs."""

    def __init__(self, discovery: LinuxDiscovery):
        self._discovery = discovery
        self._active_grabs: dict[str, list[InputDevice]] = {}

    def _openNode(self, node: DeviceNode) -> InputDevice:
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

            handle.grab()
            return handle
        except BaseException:
            handle.close()
            raise

    def muteDevice(self, device_id: str) -> bool:
        if self.isMuted(device_id):
            return True

        # Use the registry validated by the service before this operation.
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

    def unmuteAll(self) -> bool:
        """Release every retained input grab."""
        released = True
        for device_id in list(self._active_grabs):
            if not self.unmuteDevice(device_id):
                released = False
        return released

    def validateMute(self, device_id: str) -> None:
        """Check that the requested input device still exists and is eligible."""
        self._discovery.refreshDevices(require_unchanged=True)
        device = self._discovery.getNativeDevice(device_id)
        if device is None or not device.nodes:
            raise ValueError(f"Unknown or ineligible input device: {device_id}")

    def willAllDevicesBeMuted(self, device_id: str) -> bool:
        """Predict the mute state without changing any grabs."""
        devices = self._discovery.getDevices()
        if not devices or self._discovery.getNativeDevice(device_id) is None:
            raise ValueError("Cannot determine recovery state for an unknown device")

        # Treat the requested device as muted and check every other device.
        for device in devices:
            if device.id != device_id and not self.isMuted(device.id):
                return False
        return True
