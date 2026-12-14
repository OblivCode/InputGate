import logging
from threading import Lock

from .models import Device
from .ports.discovery import DeviceDiscovery
from .ports.control import DeviceControl


logger = logging.getLogger(__name__)


class DeviceManager:
    """Coordinate platform-independent device discovery and control."""

    def __init__(
        self,
        discovery: DeviceDiscovery,
        control: DeviceControl
    ):
        self._discovery = discovery
        self._control = control

        # Serialise concurrent operations, e.g. a refresh and a mute request.
        self._lock = Lock()

    def refreshDevices(self) -> None:
        """Refresh the current device registry."""
        with self._lock:
            logger.debug("Device refresh requested")
            self._discovery.refreshDevices()

    def getDevices(self) -> list[Device]:
        """Return the currently discovered devices without refreshing."""
        with self._lock:
            return self._discovery.getDevices()

    def getDeviceStates(self, refresh: bool = False) -> list[tuple[Device, bool]]:
        """Read the device registry and current mute states under one lock."""
        with self._lock:
            if refresh:
                self._discovery.refreshDevices()

            devices = self._discovery.getDevices()
            muted = self._control.getMutedDevices()

            # Mute states are captured together by the control adapter.
            result = []
            for device in devices:
                result.append((device, device.id in muted))
            return result

    def setMuted(self, device_id: str, mute: bool) -> bool:
        """Set the desired mute state and return the resulting state."""
        with self._lock:
            logger.debug("Requested mute state for %s: %s", device_id, mute)
            if mute:
                if not any(
                    device.id == device_id
                    for device in self._discovery.getDevices()
                ):
                    logger.warning("Unknown device ID: %s", device_id)
                    raise ValueError(f"Unknown device ID: {device_id}")

                self._control.muteDevice(device_id)
            else:
                # Release retained grabs even if the device has disconnected.
                self._control.unmuteDevice(device_id)

            # Read the resulting state, including after an unsuccessful operation.
            is_muted = self._control.isMuted(device_id)
            logger.debug("Resulting mute state for %s: %s", device_id, is_muted)
            return is_muted

    def isMuted(self, device_id: str) -> bool:
        """Return the current mute state of a device."""
        with self._lock:
            return self._control.isMuted(device_id)

    def getCountdown(self) -> int:
        with self._lock:
            return self._control.getCountdown()

    def cancelCountdown(self) -> bool:
        with self._lock:
            return self._control.cancelCountdown()
