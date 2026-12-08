"""Reusable simulated Linux input devices."""

import pytest

from inputgate.adapters.linux.models import DeviceNode, LinuxDevice
from inputgate.models import DeviceType


@pytest.fixture
def mouseNodes() -> list[DeviceNode]:
    """Two event interfaces belonging to one mouse."""
    return [
        DeviceNode("Logitech Mouse", "event5", "usb-port-1/input0", "046d", "c539"),
        DeviceNode("Logitech Mouse Consumer Control", "event6", "usb-port-1/input1", "046d", "c539"),
    ]


@pytest.fixture
def keyboardNodes() -> list[DeviceNode]:
    """Three simulated interfaces belonging to one keyboard."""
    return [
        DeviceNode("USB Keyboard", "event7", "usb-port-2/input0", "1234", "5678"),
        DeviceNode("USB Keyboard Media Keys", "event8", "usb-port-2/input1", "1234", "5678"),
        DeviceNode("USB Keyboard Number Pad", "event9", "usb-port-2/input2", "1234", "5678"),
    ]


@pytest.fixture
def deviceBlocks(mouseNodes, keyboardNodes) -> str:
    """Simulated contents of /proc/bus/input/devices."""
    return "\n\n".join(
        f'I: Vendor={node.vendor} Product={node.product}\n'
        f'N: Name="{node.name}"\n'
        f'P: Phys={node.physical_port}\n'
        f'H: Handlers={node.event_name}'
        for node in mouseNodes + keyboardNodes
    )


@pytest.fixture
def powerButtonNodes() -> list[DeviceNode]:
    """A system power button that is not a supported peripheral."""
    return [
        DeviceNode("Power Button", "event0", "platform-button/input0", "0000", "0001"),
    ]


@pytest.fixture
def mouseDevice(mouseNodes) -> LinuxDevice:
    return LinuxDevice("usb-port-1", mouseNodes, frozenset({DeviceType.MOUSE}))


@pytest.fixture
def keyboardDevice(keyboardNodes) -> LinuxDevice:
    return LinuxDevice("usb-port-2", keyboardNodes, frozenset({DeviceType.KEYBOARD}))


@pytest.fixture
def powerButtonDevice(powerButtonNodes) -> LinuxDevice:
    return LinuxDevice("platform-button", powerButtonNodes, frozenset({DeviceType.OTHER}))


@pytest.fixture
def devices(mouseDevice, keyboardDevice, powerButtonDevice) -> list[LinuxDevice]:
    return [mouseDevice, powerButtonDevice, keyboardDevice]
