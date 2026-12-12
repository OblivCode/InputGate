"""Read shared device models from the privileged service."""

import json

from ...models import Device, DeviceType
from .control import LinuxService


class RemoteDiscovery:
    """Implement the discovery port without a second native registry."""

    def __init__(self, service: LinuxService):
        self._service = service

    def refreshDevices(self) -> None:
        # Refresh the authoritative registry through the shared session.
        if self._service._call("RefreshDevices") is not True:
            raise RuntimeError("Unable to refresh input devices")

    def getDevices(self) -> list[Device]:
        # Convert transport data back into shared device models.
        response = self._service._call("GetDevices")
        if not isinstance(response, str):
            raise RuntimeError("Invalid device discovery response")

        devices = []
        for item in json.loads(response):
            devices.append(Device(
                id=item["id"],
                name=item["name"],
                types=frozenset(DeviceType(kind) for kind in item["types"])
            ))
        return devices
