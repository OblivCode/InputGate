"""Filter Linux devices by allowed input types."""

import logging

from ...models import DeviceType
from .models import LinuxDevice


logger = logging.getLogger(__name__)

_ALLOWED_TYPES = frozenset({
    DeviceType.KEYBOARD,
    DeviceType.MOUSE
})


def isAllowedDevice(device: LinuxDevice) -> bool:
    """Check whether a device matches the allowed input types."""

    for device_type in device.types:
        if device_type in _ALLOWED_TYPES:
            return True

    return False


def filterDevices(devices: list[LinuxDevice]) -> list[LinuxDevice]:
    """Return only allowed input devices."""

    filtered_devices: list[LinuxDevice] = []

    for device in devices:
        if isAllowedDevice(device):
            filtered_devices.append(device)
        else:
            logger.debug("Filtered out device: %s", device.name)

    return filtered_devices
