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

    def getMutedDevices(self) -> set[str]:
        """Return a consistent snapshot of muted device IDs."""
        ...

    def getCountdown(self) -> int:
        """Return remaining recovery seconds, or zero if inactive."""
        ...

    def cancelCountdown(self) -> bool:
        """Cancel active recovery, keeping current mute states."""
        ...
