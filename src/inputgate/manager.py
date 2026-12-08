from threading import Lock

from .models import Device
from .ports.discovery import DeviceDiscovery
from .ports.control import DeviceControl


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
            self._discovery.refreshDevices()

    def getDevices(self) -> list[Device]:
        """Return the currently discovered devices without refreshing."""
        with self._lock:
            return self._discovery.getDevices()

    def setMuted(self, device_id: str, mute: bool) -> bool:
        """Set the desired mute state and return the resulting state."""
        with self._lock:
            if mute:
                if not any(
                    device.id == device_id
                    for device in self._discovery.getDevices()
                ):
                    raise ValueError(f"Unknown device ID: {device_id}")

                self._control.muteDevice(device_id)
            else:
                # Release retained grabs even if the device has disconnected.
                self._control.unmuteDevice(device_id)

            # Read the resulting state, including after an unsuccessful operation.
            return self._control.isMuted(device_id)

    def isMuted(self, device_id: str) -> bool:
        """Return the current mute state of a device."""
        with self._lock:
            return self._control.isMuted(device_id)
