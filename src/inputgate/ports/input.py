from collections.abc import Callable
from typing import Protocol

from ..models import InputEvent


class DeviceInput(Protocol):
    """Contract for subscribing to input events."""

    def subscribe(self, callback: Callable[[InputEvent], None]) -> None:
        """Deliver input events without interpreting bindings."""
        ...
