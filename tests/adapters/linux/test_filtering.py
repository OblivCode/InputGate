"""Tests for the Linux device allowlist."""

from dataclasses import replace

import pytest

from inputgate.models import DeviceType
from inputgate.adapters.linux.filtering import isAllowedDevice, filterDevices


def testAllowedDevices(mouseDevice, keyboardDevice):
    assert isAllowedDevice(mouseDevice)
    assert isAllowedDevice(keyboardDevice)


def testExcludedDevice(powerButtonDevice):
    assert not isAllowedDevice(powerButtonDevice)


@pytest.mark.parametrize("types, expected", [
    ({DeviceType.KEYBOARD, DeviceType.MOUSE}, True),
    ({DeviceType.GAMEPAD}, False),
    ({DeviceType.TOUCHPAD}, False),
    ({DeviceType.TOUCHSCREEN}, False),
    (set(), False),
])
def testAdditionalClassifications(mouseDevice, types, expected):
    device = replace(mouseDevice, types=frozenset(types))
    assert isAllowedDevice(device) == expected


def testFilterDevices(devices, mouseDevice, keyboardDevice):
    result = filterDevices(devices)
    assert result == [mouseDevice, keyboardDevice]
    assert result[0] is mouseDevice
    assert result[1] is keyboardDevice


def testEmptyDevices():
    assert filterDevices([]) == []
