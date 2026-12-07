from dataclasses import dataclass


@dataclass(frozen=True)
class Device:
    """Platform-independent representation of an input device."""

    id: str  
    name: str