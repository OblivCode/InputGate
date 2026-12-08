from typing import Protocol


class DeviceControl(Protocol):
    """Contract for controlling input devices."""

    def muteDevice(self, device_id: str) -> bool:
        """Mute a device and return whether the operation succeeded."""
        ...

    def unmuteDevice(self, device_id: str) -> bool:
        """Unmute a device and return whether the operation succeeded."""
        ...

    def isMuted(self, device_id: str) -> bool:
        """Return whether the adapter retains an active mute for the device."""
        ...
