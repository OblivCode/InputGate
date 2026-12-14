"""Linux device control adapter."""

import json

from .transport import LinuxService


class LinuxControl:
    """Linux adapter implementing the DeviceControl port via D-Bus."""

    def __init__(self, service: LinuxService):
        self._service = service

    def muteDevice(self, device_id: str) -> bool:
        return self._service.call("MuteDevice", device_id) is True

    def unmuteDevice(self, device_id: str) -> bool:
        return self._service.call("UnmuteDevice", device_id) is True

    def isMuted(self, device_id: str) -> bool:
        return self._service.call("IsMuted", device_id) is True

    def getMutedDevices(self) -> set[str]:
        """Read the current mute states in one D-Bus request."""
        response = self._service.call("GetMutedDevices")
        if not isinstance(response, str):
            raise RuntimeError("Invalid mute state response")
        devices = json.loads(response)
        if not isinstance(devices, list) or not all(isinstance(item, str) for item in devices):
            raise RuntimeError("Invalid muted device list")
        return set(devices)

    def getCountdown(self) -> int:
        result = self._service.call("GetCountdown")
        if type(result) is not int:
            raise RuntimeError("Invalid countdown response")
        return result

    def cancelCountdown(self) -> bool:
        return self._service.call("CancelCountdown") is True



if __name__ == "__main__":
    from .transport import _testConnection

    raise SystemExit(_testConnection())
