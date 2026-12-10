from collections.abc import Callable
from typing import Protocol

from ..models import KeyboardEvent, Key


class DeviceInput(Protocol):
    """Contract for subscribing to selected keyboard input events."""

    def subscribe(
        self, keys: frozenset[Key], callback: Callable[[KeyboardEvent], None]
    ) -> None:
        """Deliver changes to the selected keys, not arbitrary typing."""
        ...
