"""Linux input control and the experimental D-Bus client."""

import fcntl
import logging
import subprocess
import sys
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

        self._service = LinuxService()
        self._service.start()

    def close(self) -> None:
        """Clean up resources owned by the Linux adapter."""
        self._service.stop()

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


class LinuxService:
    """Manage the Linux service process and D-Bus connection."""

    def __init__(self, system: bool = False):
        self._system = system
        self._process: subprocess.Popen | None = None
        self._bus = None
        self._interface = None

    def start(self) -> None:
        """Start the temporary unprivileged service in the same terminal."""

        # System-bus activation will eventually replace this local process.
        if self._system:
            self.connect()
            return

        if self._process is not None and self._process.poll() is None:
            return

        logger.info("Starting InputGate D-Bus service")
        self._process = subprocess.Popen(
            [sys.executable, "-m", "inputgate.adapters.linux.service.main"],
            stdin=subprocess.DEVNULL,
            start_new_session=True
        )

    def stop(self) -> None:
        """Stop only a service process owned by this instance."""

        self.disconnect()

        process = self._process
        if process is None:
            return

        logger.info("Stopping InputGate D-Bus service")

        if process.poll() is None:
            process.terminate()

            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()

        self._process = None

    def connect(self) -> None:
        """Connect to a running service after Qt has been initialised."""

        from PySide6.QtDBus import QDBusConnection, QDBusInterface
        from .service import SERVICE_NAME, OBJECT_PATH, INTERFACE_NAME

        if self._system:
            bus = QDBusConnection.systemBus()
        else:
            bus = QDBusConnection.sessionBus()

        if not bus.isConnected():
            raise RuntimeError(bus.lastError().message())

        interface = QDBusInterface(
            SERVICE_NAME,
            OBJECT_PATH,
            INTERFACE_NAME,
            bus
        )
        if not interface.isValid():
            raise RuntimeError(interface.lastError().message())

        interface.setTimeout(5000)
        self._bus = bus
        self._interface = interface

    def disconnect(self) -> None:
        """Release our references to the D-Bus interface and shared bus."""
        self._interface = None
        self._bus = None

    def _call(self, method: str, *args):
        """Call a remote method and return its result."""
        from PySide6.QtDBus import QDBusMessage

        if self._interface is None:
            raise RuntimeError("InputGate D-Bus service is not connected.")

        message = self._interface.call(method, *args)
        if message.type() == QDBusMessage.MessageType.ErrorMessage:
            raise RuntimeError(f"{message.errorName()}: {message.errorMessage()}")
        if message.type() != QDBusMessage.MessageType.ReplyMessage:
            raise RuntimeError(f"No valid D-Bus reply for {method}")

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
    import argparse
    from PySide6.QtCore import QCoreApplication

    parser = argparse.ArgumentParser(description="InputGate D-Bus connection check")
    parser.add_argument("--system", action="store_true", help="Use the system bus")
    args = parser.parse_args()

    app = QCoreApplication([])
    try:
        service = LinuxService(system=args.system)
        service.connect()
        print(service.ping())
        return 0
    except RuntimeError as error:
        logger.error("D-Bus connection test failed: %s", error)
        return 1


if __name__ == "__main__":
    raise SystemExit(_testConnection())
