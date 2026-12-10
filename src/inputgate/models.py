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


class Key(str, Enum):
    """Shared names for keys used by core bindings."""

    LEFT_CTRL = "left_ctrl"
    RIGHT_CTRL = "right_ctrl"
    LEFT_ALT = "left_alt"
    RIGHT_ALT = "right_alt"
    ESCAPE = "escape"


@dataclass(frozen=True)
class KeyboardEvent:
    """A keyboard press or release, independent of native key codes."""

    device_id: str
    key: str
    pressed: bool
    source_id: str = ""


@dataclass(frozen=True)
class KeyboardReset:
    """A source was replaced, disconnected or lost events."""

    device_id: str
    source_id: str


InputEvent = KeyboardEvent | KeyboardReset
