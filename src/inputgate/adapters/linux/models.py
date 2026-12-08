from dataclasses import dataclass

from ...models import DeviceType


@dataclass(frozen=True)
class DeviceNode:
    """A single Linux input event node."""

    name: str

    # Kernel-assigned event name, e.g. event5.
    # Corresponds to /dev/input/event5.
    event_name: str

    # Original physical path, e.g. usb-port-1/input0.
    physical_port: str

    # Hardware identification codes in hexadecimal.
    vendor: str = ""   # e.g. 046d (Logitech)
    product: str = ""  # e.g. c539


@dataclass
class LinuxDevice:
    """A peripheral composed of related Linux input event nodes."""

    # Normalised physical connection identifier.
    # e.g. usb-port-1/input0 -> usb-port-1
    id: str

    # The representative node (shortest name) is placed first.
    # e.g. Logitech Mouse, Logitech Mouse Consumer Control
    nodes: list[DeviceNode]

    # Combined input types of the associated nodes.
    types: frozenset[DeviceType] = frozenset()

    @property
    def name(self) -> str:
        """Return the representative device name."""
        return self.nodes[0].name
