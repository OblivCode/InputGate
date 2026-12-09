"""Linux input control and the experimental D-Bus client."""

import fcntl
import logging
from io import BufferedReader

from .discovery import LinuxDiscovery


logger = logging.getLogger(__name__)

# Linux EVIOCGRAB ioctl request: 1 acquires a grab, 0 releases it.
EVIOCGRAB = 0x40044590


class LinuxControl:
    """Linux adapter implementing the DeviceControl port."""

    def __init__(self, discovery: LinuxDiscovery):
        self._discovery = discovery

        # Connection ID -> open event handles.
        # e.g. "usb-port-1" -> handles for event5 and event6.
        self._active_grabs: dict[str, list[BufferedReader]] = {}

    def muteDevice(self, device_id: str) -> bool:
        """Acquire exclusive grabs on the device's event nodes."""

        if self.isMuted(device_id):
            return True

        device = self._discovery.getNativeDevice(device_id)
        if device is None or not device.nodes:
            logger.warning("No event nodes available for %s", device_id)
            return False

        handles: list[BufferedReader] = []

        try:
            for node in device.nodes:
                # e.g. event5 -> /dev/input/event5
                logger.debug("Acquiring grab on %s", node.event_name)
                handle = open(f"/dev/input/{node.event_name}", "rb")

                try:
                    fcntl.ioctl(handle.fileno(), EVIOCGRAB, 1)
                except OSError:
                    handle.close()
                    raise

                handles.append(handle)
                logger.debug("Acquired grab on %s", node.event_name)

            self._active_grabs[device_id] = handles
            logger.info("Muted %s (%d nodes)", device.name, len(handles))
            return True

        except OSError as error:
            logger.error("Failed to mute %s: %s", device.name, error)

            # Retain acquired handles until cleanup succeeds.
            if handles:
                self._active_grabs[device_id] = handles
                self.unmuteDevice(device_id)

            return False

    def unmuteDevice(self, device_id: str) -> bool:
        """Release retained event handles, even if discovery removed the device."""

        handles = self._active_grabs.get(device_id)
        if handles is None:
            return True

        for handle in handles[:]:
            try:
                # Closing the event handle releases its exclusive grab.
                logger.debug("Releasing grab on %s", handle.name)
                handle.close()
            except OSError as error:
                logger.error("Failed to release %s: %s", handle.name, error)

            if handle.closed:
                handles.remove(handle)

        if handles:
            logger.warning("%d grabs remain for %s", len(handles), device_id)
            return False

        del self._active_grabs[device_id]
        logger.info("Unmuted device %s", device_id)
        return True

    def isMuted(self, device_id: str) -> bool:
        """Return whether any acquired event handles remain for this device."""

        return device_id in self._active_grabs


class DBusControl:
    """Experimental client for the unprivileged session-bus service."""

    def __init__(self):
        from PySide6.QtDBus import QDBusConnection, QDBusInterface
        from .service import SERVICE_NAME, OBJECT_PATH, INTERFACE_NAME

        self._bus = QDBusConnection.sessionBus()
        if not self._bus.isConnected():
            raise RuntimeError(self._bus.lastError().message())

        self._interface = QDBusInterface(
            SERVICE_NAME,
            OBJECT_PATH,
            INTERFACE_NAME,
            self._bus
        )
        if not self._interface.isValid():
            error = self._interface.lastError()
            if error.isValid():
                raise RuntimeError(f"{error.name()}: {error.message()}")
            raise RuntimeError("Unable to create the InputGate D-Bus interface.")

        self._interface.setTimeout(5000)

    def _call(self, method: str, *args):
        """Call a remote method and return its result."""

        from PySide6.QtDBus import QDBusMessage

        message = self._interface.call(method, *args)

        if message.type() == QDBusMessage.MessageType.ErrorMessage:
            error_name = message.errorName() or "D-Bus error"
            error_message = message.errorMessage() or "No further details were provided."
            raise RuntimeError(f"{error_name}: {error_message}")

        if message.type() != QDBusMessage.MessageType.ReplyMessage:
            error = self._interface.lastError()
            if error.isValid():
                raise RuntimeError(f"{error.name()}: {error.message()}")

            raise RuntimeError(
                f"No valid D-Bus reply received for method {method!r}."
            )

        arguments = message.arguments()

        if not arguments:
            return None

        if len(arguments) == 1:
            return arguments[0]

        return tuple(arguments)

    def ping(self) -> str:
        """Verify communication with the experimental service."""
        result = self._call("Ping")
        if result != "Pong":
            raise RuntimeError(f"Unexpected Ping reply: {result!r}")

        return result


def _testConnection() -> int:
    """Run the standalone D-Bus smoke test without opening the GUI."""
    from PySide6.QtCore import QCoreApplication

    app = QCoreApplication([])
    try:
        control = DBusControl()
        print(control.ping())
        return 0
    except RuntimeError as error:
        logger.error("D-Bus connection test failed: %s", error)
        return 1


if __name__ == "__main__":
    raise SystemExit(_testConnection())
