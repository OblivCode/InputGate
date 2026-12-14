"""Linux input device discovery and peripheral grouping."""

import logging

from ...models import Device
from .models import DeviceNode, LinuxDevice
from .classification import classifyDevice
from .filtering import filterDevices

logger = logging.getLogger(__name__)

# Example device block:
# Block 1
# I: Vendor=046d Product=c539
# N: Name="Logitech Mouse"
# P: Phys=usb-port-1/input0
# H: Handlers=mouse0 event5

def _getFieldFromDeviceBlock(block: str, field: str, prefix: str | None = None) -> str | None:
    """Get a field from a device block.

    Args:
        block: A string representing a block of text from /proc/bus/input/devices.
        field: The field to get (e.g. "Name", "Phys", "Handlers").
        prefix: The prefix to look for.

    Returns:
        The value of the field, or None if not found. 
    """

    index = block.find(f"{field}=")
    if index == -1:
        return None

    
    # Move block up to the start of the field value
    index += len(field) + 1
    block = block[index:]
    # Isolate the line containing the field value
    block = block.split("\n", 1)[0].strip()

    # If prefix exists then move block up to the start of the prefix
    if prefix:
        index = block.find(prefix) 
        if index != -1:
            block = block[index:] 
        else:
            return None

    if not block:
        return None
            
    # Get the value of the field
    value = None
    # If start isn't a quote, return the value until the next whitespace or newline
    if block[0] != "\"":
        value = block.split(None, 1)[0]
    # Else, return the value until the next quote
    else:
        value = block[1:].split("\"", 1)[0]
    
    return value.strip(" \"") # Strip whitespaces, quotes, and newlines from the value

def _blockToDeviceNode(block: str) -> DeviceNode | None:
    """Convert a block of text from /proc/bus/input/devices into a DeviceNode object.

    Args:
        block: A string representing a block of text from /proc/bus/input/devices.
    
    Returns:
        A DeviceNode object representing the input event node described by the block.
    """

    vendor = _getFieldFromDeviceBlock(block, "Vendor")
    product = _getFieldFromDeviceBlock(block, "Product")
    name = _getFieldFromDeviceBlock(block, "Name")
    physical_port = _getFieldFromDeviceBlock(block, "Phys")
    event_name = _getFieldFromDeviceBlock(block, "Handlers", "event")

    if not all((vendor, product, name, physical_port, event_name)):
        return None
   
    return DeviceNode(
        vendor=vendor,
        product=product,
        name=name,
        physical_port=physical_port,
        event_name=event_name
    )



def _discoverDeviceNodes() -> list[DeviceNode]:
    """Discover all Linux input event nodes.

    Returns:
        A list of discovered DeviceNode objects.
    """

    # Read the input devices file and split it into device blocks
    with open("/proc/bus/input/devices", "r") as f:
        device_blocks = f.read().split("\n\n")

    # Parse device blocks into DeviceNode objects
    device_nodes: list[DeviceNode] = []
    if not device_blocks:
        return device_nodes

    for block in device_blocks:
        if not block.strip():
            continue

        if logger.isEnabledFor(logging.DEBUG):
            # Uniq can contain a hardware serial number; omit it from logs.
            diagnostic_lines = []
            for line in block.splitlines():
                if line.startswith("U:"):
                    diagnostic_lines.append("U: Uniq=<redacted>")
                else:
                    diagnostic_lines.append(line)
            logger.debug("Raw device block:\n%s", "\n".join(diagnostic_lines))

        device_node = _blockToDeviceNode(block)
        if device_node:
            device_nodes.append(device_node)
            logger.debug("Parsed node: %s", device_node)
        else:
            logger.debug("Skipped block with missing required fields")

    logger.info("Discovered %d input nodes", len(device_nodes))
    return device_nodes




def _groupDeviceNodes(device_nodes: list[DeviceNode]) -> list[LinuxDevice]:
    """Group DeviceNode objects into LinuxDevice objects based on their physical port. 
    """

    # Group DeviceNode objects by physical port
    grouped_nodes: dict[str, list[DeviceNode]] = {}
    
    for node in device_nodes:
        # Remove the input interface suffix (e.g. /input0) from the physical port
        port = node.physical_port.rsplit("/input", 1)[0]
        # Add dictionary entry if port hasn't already
        if port not in grouped_nodes:
            grouped_nodes[port] = []
        # Append the node to the list of nodes for this port
        grouped_nodes[port].append(node)

    # Create Device objects from the grouped DeviceNode objects
    devices: list[LinuxDevice] = []
    for port, nodes in grouped_nodes.items():
        # Find the node with the shortest name
        shortest_index = min(
            range(len(nodes)),
            key=lambda i: len(nodes[i].name)
        )
        # Swap the shortest name node to the front of the list
        nodes[0], nodes[shortest_index] = nodes[shortest_index], nodes[0]


        device = LinuxDevice(
            id=port,
            nodes=nodes,
            types=classifyDevice(nodes)
        )
        devices.append(device)
        logger.debug("Grouped device: %s (%s)", device.name, device.id)
        logger.debug("Device types: %s", device.types)
        for node in device.nodes:
            logger.debug("  %s: %s", node.event_name, node.name)

    return devices

class LinuxDiscovery:
    """Linux adapter implementing the DeviceDiscovery port."""

    def __init__(self):
        # Connection ID -> native device, e.g. "usb-port-1" -> LinuxDevice(...).
        self._devices: dict[str, LinuxDevice] = {}
        self.refreshDevices()

    def scanDevices(self) -> dict[str, LinuxDevice]:
        """Read the current hardware without changing the registry."""
        devices = _groupDeviceNodes(_discoverDeviceNodes())
        filtered_devices = filterDevices(devices)
        logger.info("Filtered out %d devices", len(devices) - len(filtered_devices))
        return {device.id: device for device in filtered_devices}

    def updateDevices(self, updated: dict[str, LinuxDevice], require_unchanged: bool = False) -> None:
        """Replace the registry, or reject changes during a mute preflight."""
        if require_unchanged and updated != self._devices:
            raise ValueError("Input devices changed. Refresh the device list before muting.")
        self._devices = updated
        logger.info("Discovery registry contains %d devices", len(self._devices))

    def refreshDevices(self) -> None:
        """Scan Linux and replace the current native device registry."""
        self.updateDevices(self.scanDevices())

    def getNativeDevice(self, device_id: str) -> LinuxDevice | None:
        """Retrieve a native device without rescanning."""

        return self._devices.get(device_id)

    def getDevices(self) -> list[Device]:
        """Return shared models from the current registry without rescanning."""

        return [
            Device(id=device.id, name=device.name, types=device.types)
            for device in self._devices.values()
        ]
