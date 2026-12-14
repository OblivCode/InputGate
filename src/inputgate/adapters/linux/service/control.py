"""Native input grabs, used only by the privileged Linux service."""

import logging
import os
import re

from evdev import InputDevice

from ..discovery import LinuxDiscovery
from ..models import DeviceNode, LinuxDevice

logger = logging.getLogger(__name__)


class GrabReleaseError(RuntimeError):
    """A retained grab could not be released safely."""


class NativeControl:
    """Resolve device IDs locally and retain exclusive input grabs."""

    def __init__(self, discovery: LinuxDiscovery):
        self._discovery = discovery
        self._active_grabs: dict[str, list[InputDevice]] = {}
        self._grabbed_nodes: dict[str, list[DeviceNode]] = {}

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
            try:
                handle.close()
            except Exception as error:
                # Even a handle not yet recorded in the registry must be released.
                raise GrabReleaseError("Could not close a failed input handle") from error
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
        self._grabbed_nodes[device_id] = list(device.nodes)

        try:
            for node in device.nodes:
                handles.append(self._openNode(node))

            logger.info("Muted %s (%d nodes)", device.name, len(handles))
            return True
        except Exception as error:
            # Roll back every node already grabbed, including unexpected failures.
            logger.exception("Failed to mute %s", device.name)
            if not self.unmuteDevice(device_id):
                raise GrabReleaseError("Could not roll back partial input grab") from error
            if isinstance(error, GrabReleaseError):
                raise
            return False

    def unmuteDevice(self, device_id: str) -> bool:
        handles = self._active_grabs.get(device_id)
        if handles is None:
            return True

        for handle in handles[:]:
            try:
                handle.close()
            except Exception as error:
                logger.error("Failed to close input handle: %s", error)
                continue

            handles.remove(handle)

        if handles:
            return False

        del self._active_grabs[device_id]
        self._grabbed_nodes.pop(device_id, None)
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

    def _handleIsCurrent(self, handle: InputDevice) -> bool:
        """Check that an open descriptor still refers to the current event node."""
        try:
            opened = os.fstat(handle.fd)
            current = os.stat(handle.path)
            # A replug may reuse an event number but create a different inode.
            return (opened.st_dev, opened.st_ino, opened.st_rdev) == (
                current.st_dev, current.st_ino, current.st_rdev
            )
        except (OSError, ValueError):
            return False

    def reconcileGrabs(self, devices: dict[str, LinuxDevice]) -> None:
        """Release grabs for missing or changed peripherals; never re-grab."""
        for device_id in list(self._active_grabs):
            device = devices.get(device_id)
            handles = self._active_grabs[device_id]
            nodes = self._grabbed_nodes.get(device_id, [])
            stale = device is None or set(device.nodes) != set(nodes)
            if not stale:
                for handle in handles:
                    if not self._handleIsCurrent(handle):
                        stale = True
                        break

            # Release the entire peripheral if any of its nodes became stale.
            if stale:
                logger.info("Releasing stale input grabs for %s", device_id)
                if not self.unmuteDevice(device_id):
                    raise GrabReleaseError("Could not release stale input grabs")

    def refreshDevices(self, require_unchanged: bool = False) -> None:
        # Check current hardware before replacing the authoritative registry.
        updated = self._discovery.scanDevices()
        self.reconcileGrabs(updated)
        self._discovery.updateDevices(updated, require_unchanged)

    def validateMute(self, device_id: str) -> None:
        """Check that the requested input device still exists and is eligible."""
        self.refreshDevices(require_unchanged=True)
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
