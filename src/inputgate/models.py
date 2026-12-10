from dataclasses import dataclass
from enum import Enum


class DeviceType(Enum):
    """Platform-independent input device classifications."""

    KEYBOARD = "keyboard"
    MOUSE = "mouse"
    GAMEPAD = "gamepad"
    TOUCHPAD = "touchpad"
    TOUCHSCREEN = "touchscreen"
    OTHER = "other"


@dataclass(frozen=True)
class Device:
    """Platform-independent representation of an input device."""

    # Identifier assigned by the adapter for subsequent operations.
    # Its format is platform-specific and should not be interpreted by the core.
    id: str

    # Human-readable device name, e.g. Logitech Mouse.
    name: str

    # A device may expose multiple input types.
    # An empty set means classification has not been performed yet.
    types: frozenset[DeviceType] = frozenset()


class Key(Enum):
    """Keys currently supported by the shared input event contract."""

    LEFT_CTRL = "left_ctrl"
    RIGHT_CTRL = "right_ctrl"
    LEFT_ALT = "left_alt"
    RIGHT_ALT = "right_alt"
    ESCAPE = "escape"


@dataclass(frozen=True)
class KeyboardEvent:
    """A platform-independent change to a keyboard's key state."""

    device_id: str
    key: Key
    pressed: bool
