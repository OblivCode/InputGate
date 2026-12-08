"""Tests for Linux discovery without accessing real input hardware."""

from unittest.mock import mock_open, patch

import pytest

from inputgate.adapters.linux.discovery import (
    LinuxDiscovery,
    _blockToDeviceNode,
    _discoverDeviceNodes,
    _getFieldFromDeviceBlock,
    _groupDeviceNodes,
)
from inputgate.models import Device, DeviceType


@pytest.fixture(autouse=True)
def mockUdev(monkeypatch):
    """Keep discovery tests independent of real event devices."""
    properties = {
        "event5": {"ID_INPUT_MOUSE": "1"},
        "event7": {"ID_INPUT_KEYBOARD": "1"},
        "event9": {"ID_INPUT_KEYBOARD": "1"},
    }

    def getProperties(node, context):
        return properties.get(node.event_name, {})

    monkeypatch.setattr("inputgate.adapters.linux.classification.pyudev.Context", lambda: object())
    monkeypatch.setattr("inputgate.adapters.linux.classification._getNodeProperties", getProperties)


class TestFieldExtraction:
    @pytest.mark.parametrize(
        "block, field, prefix, expected",
        [
            ('N: Name="Logitech Mouse"', "Name", None, "Logitech Mouse"),
            ("I: Vendor=046d Product=c539", "Vendor", None, "046d"),
            ("I: Vendor=046d Product=c539", "Product", None, "c539"),
            ("P: Phys=usb-port-1/input0", "Phys", None, "usb-port-1/input0"),
            ("H: Handlers=mouse0 event5", "Handlers", "event", "event5"),
            ("H: Handlers=mouse0", "Handlers", "event", None),
            ("H: Handlers=event5", "Name", None, None),
            ("P: Phys=\nH: Handlers=event5", "Phys", None, None),
        ],
        ids=["name", "vendor", "product", "physical-port", "event-handler",
             "missing-event", "missing-field", "empty-field"],
    )
    def testExtractField(self, block, field, prefix, expected):
        assert _getFieldFromDeviceBlock(block, field, prefix) == expected


class TestDeviceNodeParsing:
    def testValidBlock(self, deviceBlocks, mouseNodes):
        assert _blockToDeviceNode(deviceBlocks.split("\n\n")[0]) == mouseNodes[0]

    @pytest.mark.parametrize("field", ["Vendor", "Product", "Name", "Phys", "Handlers"])
    def testMissingRequiredField(self, deviceBlocks, field):
        block = deviceBlocks.split("\n\n")[0]
        # Remove just the selected field, including its value.
        import re
        block = re.sub(rf'{field}=(?:"[^"]*"|[^\s]+)', "", block)
        assert _blockToDeviceNode(block) is None

    def testEmptyBlock(self):
        assert _blockToDeviceNode("") is None


class TestDeviceNodeDiscovery:
    def testReadDeviceBlocks(self, deviceBlocks, mouseNodes, keyboardNodes):
        with patch("builtins.open", mock_open(read_data=deviceBlocks)) as read:
            assert _discoverDeviceNodes() == mouseNodes + keyboardNodes
            read.assert_called_once_with("/proc/bus/input/devices", "r")

    def testSkipInvalidBlocks(self, deviceBlocks, mouseNodes, keyboardNodes):
        with patch("builtins.open", mock_open(read_data=deviceBlocks + "\n\ninvalid")):
            assert _discoverDeviceNodes() == mouseNodes + keyboardNodes

    def testEmptyFile(self):
        with patch("builtins.open", mock_open(read_data="")):
            assert _discoverDeviceNodes() == []


class TestDeviceGrouping:
    def testGroupByPhysicalPort(self, mouseNodes, keyboardNodes):
        # Interleave the two peripherals and put secondary interfaces first.
        nodes = [keyboardNodes[2], mouseNodes[1], keyboardNodes[1],
                 mouseNodes[0], keyboardNodes[0]]
        devices = {device.id: device for device in _groupDeviceNodes(nodes)}

        assert set(devices) == {"usb-port-1", "usb-port-2"}

        mouse = devices["usb-port-1"]
        keyboard = devices["usb-port-2"]

        assert len(mouse.nodes) == 2
        assert len(keyboard.nodes) == 3
        assert mouse.nodes[0] == mouseNodes[0]
        assert keyboard.nodes[0] == keyboardNodes[0]
        assert mouse.types == frozenset({DeviceType.MOUSE})
        assert keyboard.types == frozenset({DeviceType.KEYBOARD})
        assert mouse.name == "Logitech Mouse"
        assert keyboard.name == "USB Keyboard"
        assert set(mouse.nodes) == set(mouseNodes)
        assert set(keyboard.nodes) == set(keyboardNodes)

    def testEmptyNodes(self):
        assert _groupDeviceNodes([]) == []


class TestLinuxDiscovery:
    def testInitialScanAndCachedRetrieval(self, mouseNodes, keyboardNodes):
        with patch(
            "inputgate.adapters.linux.discovery._discoverDeviceNodes",
            return_value=mouseNodes + keyboardNodes,
        ) as scan:
            discovery = LinuxDiscovery()

            expected = [
                Device(id="usb-port-1", name="Logitech Mouse", types=frozenset({DeviceType.MOUSE})),
                Device(id="usb-port-2", name="USB Keyboard", types=frozenset({DeviceType.KEYBOARD})),
            ]
            assert discovery.getDevices() == expected
            assert discovery.getDevices() == expected
            scan.assert_called_once_with()

            native = discovery.getNativeDevice("usb-port-2")
            assert native is not None
            assert native.nodes == keyboardNodes
            assert discovery.getNativeDevice("unknown") is None
            scan.assert_called_once_with()

    def testRefreshReplacesRegistry(self, mouseNodes, keyboardNodes):
        with patch(
            "inputgate.adapters.linux.discovery._discoverDeviceNodes",
            side_effect=[mouseNodes, keyboardNodes, []],
        ) as scan:
            discovery = LinuxDiscovery()
            assert discovery.getNativeDevice("usb-port-1") is not None

            discovery.refreshDevices()

            assert discovery.getNativeDevice("usb-port-1") is None
            assert discovery.getDevices() == [
                Device(id="usb-port-2", name="USB Keyboard", types=frozenset({DeviceType.KEYBOARD}))
            ]

            discovery.refreshDevices()
            assert discovery.getDevices() == []
            assert discovery.getNativeDevice("usb-port-2") is None
            assert scan.call_count == 3

    def testDiscoveryPipeline(self, deviceBlocks):
        # Mock OS data sources; exercise parsing, grouping and model conversion.
        with patch("builtins.open", mock_open(read_data=deviceBlocks)):
            discovery = LinuxDiscovery()
            assert discovery.getDevices() == [
                Device(id="usb-port-1", name="Logitech Mouse", types=frozenset({DeviceType.MOUSE})),
                Device(id="usb-port-2", name="USB Keyboard", types=frozenset({DeviceType.KEYBOARD})),
            ]

    def testExcludedDeviceNotRegistered(self, mouseNodes, powerButtonNodes):
        with patch(
            "inputgate.adapters.linux.discovery._discoverDeviceNodes",
            return_value=mouseNodes + powerButtonNodes,
        ):
            discovery = LinuxDiscovery()
            assert discovery.getNativeDevice("platform-button") is None
            assert discovery.getDevices() == [
                Device(id="usb-port-1", name="Logitech Mouse", types=frozenset({DeviceType.MOUSE}))
            ]
