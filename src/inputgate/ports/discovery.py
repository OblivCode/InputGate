from typing import Protocol

from ..models import Device


class DeviceDiscovery(Protocol):
    """Contract for discovering input devices."""

    def refreshDevices(self) -> None:
        """Refresh the current device registry."""
        ...

    def getDevices(self) -> list[Device]:
        """Return the currently discovered devices without refreshing."""
        ...
