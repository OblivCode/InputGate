from typing import Protocol

from ..models import Device


class DeviceDiscovery(Protocol):
    """Contract for discovering input devices."""

    def getDevices(self) -> list[Device]:
        ...