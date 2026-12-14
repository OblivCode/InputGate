from .manager import DeviceManager
from .models import Device


class Api:
    """Expose device operations to the frontend."""

    def __init__(self, manager: DeviceManager):
        self._manager = manager

    def getDevices(self) -> list[dict]:
        """Return the current devices and their mute states."""

        return self._serializeDevices(self._manager.getDeviceStates())

    def _serializeDevices(self, states: list[tuple[Device, bool]]) -> list[dict]:
        """Convert a device-state snapshot into fresh frontend data."""
        result = []

        for device, is_muted in states:
            result.append({
                "id": device.id,
                "name": device.name,
                "is_muted": is_muted
            })

        return result

    def refreshDevices(self) -> list[dict]:
        """Refresh discovery and return the updated device list."""

        return self._serializeDevices(self._manager.getDeviceStates(refresh=True))

    def setMuted(self, device_id: str, mute: bool) -> bool:
        """Set a device's mute state and return its resulting state."""

        return self._manager.setMuted(device_id, mute)

    def getCountdown(self) -> int:
        return self._manager.getCountdown()

    def cancelCountdown(self) -> bool:
        return self._manager.cancelCountdown()
