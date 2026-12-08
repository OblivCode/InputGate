from dataclasses import dataclass


@dataclass(frozen=True)
class Device:
    """Platform-independent representation of an input device."""

    # Identifier assigned by the adapter for subsequent operations.
    # Its format is platform-specific and should not be interpreted by the core.
    id: str

    # Human-readable device name, e.g. Logitech Mouse.
    name: str
