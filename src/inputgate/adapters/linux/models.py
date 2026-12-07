from dataclasses import dataclass


@dataclass(frozen=True)
class DeviceNode:
    """One Linux input event node. Represents a single /dev/input/eventX file."""

    name: str
    event_name: str # Event node name. e.g. event0
    physical_port: str #
    vendor: str = ""
    product: str = ""


@dataclass
class LinuxDevice:
    """A physical peripheral and its event nodes."""

    muted: bool = False
    id: str
    nodes: list[DeviceNode]
    group_id: int = -1
