"""Classify Linux input devices using udev metadata."""

import logging

import pyudev

from ...models import DeviceType
from .models import DeviceNode


logger = logging.getLogger(__name__)


def _getNodeProperties(
    node: DeviceNode,
    context: pyudev.Context
) -> dict[str, str]:
    """Retrieve udev properties for an input event node."""

    try:
        device = pyudev.Devices.from_device_file(
            context,
            f"/dev/input/{node.event_name}"
        )
        return dict(device.properties)
    except pyudev.DeviceNotFoundError:
        logger.warning(
            "Unable to retrieve udev properties for %s",
            node.event_name
        )
        return {}


def _classifyNode(properties: dict[str, str]) -> set[DeviceType]:
    """Identify the input types of an individual node."""

    types: set[DeviceType] = set()

    if properties.get("ID_INPUT_KEYBOARD") == "1":
        types.add(DeviceType.KEYBOARD)

    if properties.get("ID_INPUT_MOUSE") == "1":
        types.add(DeviceType.MOUSE)

    if properties.get("ID_INPUT_JOYSTICK") == "1":
        types.add(DeviceType.GAMEPAD)

    if properties.get("ID_INPUT_TOUCHPAD") == "1":
        types.add(DeviceType.TOUCHPAD)

    if properties.get("ID_INPUT_TOUCHSCREEN") == "1":
        types.add(DeviceType.TOUCHSCREEN)

    return types


def classifyDevice(nodes: list[DeviceNode]) -> frozenset[DeviceType]:
    """Identify the combined input types of a device."""

    context = pyudev.Context()
    types: set[DeviceType] = set()

    for node in nodes:
        properties = _getNodeProperties(node, context)
        node_types = _classifyNode(properties)
        logger.debug("Node %s types: %s", node.event_name, node_types)
        types.update(node_types)

    if not types:
        types.add(DeviceType.OTHER)

    return frozenset(types)
