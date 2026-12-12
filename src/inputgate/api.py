from .manager import DeviceManager


class Api:
    """Expose device operations to the frontend."""

    def __init__(self, manager: DeviceManager):
        self._manager = manager

    def getDevices(self) -> list[dict]:
        """Return the current devices and their mute states."""

        devices = self._manager.getDevices()
        result = []

        for device in devices:
            result.append({
                "id": device.id,
                "name": device.name,
                "is_muted": self._manager.isMuted(device.id)
            })

        return result

    def refreshDevices(self) -> list[dict]:
        """Refresh discovery and return the updated device list."""

        self._manager.refreshDevices()
        return self.getDevices()

    def setMuted(self, device_id: str, mute: bool) -> bool:
        """Set a device's mute state and return its resulting state."""

        return self._manager.setMuted(device_id, mute)

    def getCountdown(self) -> int:
        return self._manager.getCountdown()

    def cancelCountdown(self) -> bool:
        return self._manager.cancelCountdown()
