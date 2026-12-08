"""Tests for udev-based device classification."""

from unittest.mock import Mock, patch

import pyudev
import pytest

from inputgate.adapters.linux.classification import (
    _classifyNode,
    _getNodeProperties,
    classifyDevice,
)
from inputgate.models import DeviceType


@pytest.mark.parametrize("property_name, expected", [
    ("ID_INPUT_KEYBOARD", DeviceType.KEYBOARD),
    ("ID_INPUT_MOUSE", DeviceType.MOUSE),
    ("ID_INPUT_JOYSTICK", DeviceType.GAMEPAD),
    ("ID_INPUT_TOUCHPAD", DeviceType.TOUCHPAD),
    ("ID_INPUT_TOUCHSCREEN", DeviceType.TOUCHSCREEN),
])
def testRecognisedTypes(property_name, expected):
    assert _classifyNode({property_name: "1"}) == {expected}


def testUnrecognisedAndDisabledTypes():
    assert _classifyNode({"ID_INPUT_KEY": "1", "ID_INPUT_MOUSE": "0"}) == set()


def testMultipleTypesOnOneNode():
    assert _classifyNode({
        "ID_INPUT_MOUSE": "1",
        "ID_INPUT_TOUCHPAD": "1",
    }) == {DeviceType.MOUSE, DeviceType.TOUCHPAD}


def testAggregateTypes(mouseNodes, keyboardNodes):
    with patch("inputgate.adapters.linux.classification.pyudev.Context"), patch(
        "inputgate.adapters.linux.classification._getNodeProperties",
        side_effect=[
            {"ID_INPUT_MOUSE": "1"},
            {"ID_INPUT_KEYBOARD": "1"},
            {"ID_INPUT_KEYBOARD": "1"},
            {},
            {},
        ],
    ):
        assert classifyDevice(mouseNodes + keyboardNodes) == frozenset({
            DeviceType.MOUSE, DeviceType.KEYBOARD
        })


def testOtherWhenNoRecognisedTypes(mouseNodes):
    with patch("inputgate.adapters.linux.classification.pyudev.Context"), patch(
        "inputgate.adapters.linux.classification._getNodeProperties",
        return_value={"ID_INPUT_KEY": "1"},
    ):
        assert classifyDevice(mouseNodes) == frozenset({DeviceType.OTHER})


def testGetNodeProperties(mouseNodes):
    context = Mock()
    device = Mock()
    device.properties = {"ID_INPUT_MOUSE": "1"}
    with patch("pyudev.Devices.from_device_file", return_value=device) as lookup:
        assert _getNodeProperties(mouseNodes[0], context) == {"ID_INPUT_MOUSE": "1"}
        lookup.assert_called_once_with(context, "/dev/input/event5")


def testMissingNode(mouseNodes):
    with patch("pyudev.Devices.from_device_file",
               side_effect=pyudev.DeviceNotFoundError()):
        assert _getNodeProperties(mouseNodes[0], Mock()) == {}
