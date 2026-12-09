"""Linux input control and the experimental D-Bus client."""

import fcntl
import logging
import subprocess
import sys
import time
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
        self._service.connect()

    def close(self) -> None:
        """Clean up resources owned by the Linux adapter."""
        self._service.disconnect()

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
    """Manage the temporary privileged development service."""

    def __init__(self):
        self._bus = None
        self._process: subprocess.Popen | None = None

    def connect(self) -> None:
        """Connect to the system bus and activate the service with Ping."""

        from PySide6.QtDBus import QDBusConnection

        bus = QDBusConnection.systemBus()
        if not bus.isConnected():
            raise RuntimeError(bus.lastError().message())

        self._bus = bus

        from .service import SERVICE_NAME

        # Refuse to reuse a service that we did not start.
        registered = bus.interface().isServiceRegistered(SERVICE_NAME)
        if not registered.isValid():
            self.disconnect()
            raise RuntimeError("Unable to check InputGate service ownership.")
        if registered.value():
            self.disconnect()
            raise RuntimeError("InputGate system service is already running.")

        try:
            logger.info("Starting privileged InputGate development service")
            # Explicit elevation for this run only; never install an activation
            # entry pointing to the writable development environment.
            subprocess.run(["sudo", "-v"], check=True)
            self._process = subprocess.Popen(
                ["sudo", "-n", "--", sys.executable, "-I", "-m",
                 "inputgate.adapters.linux.service.main", "--system"],
                stdin=subprocess.DEVNULL
            )

            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                if self._process.poll() is not None:
                    raise RuntimeError("Privileged service exited during startup.")

                registered = bus.interface().isServiceRegistered(SERVICE_NAME)
                if registered.isValid() and registered.value():
                    logger.info("InputGate system service replied: %s", self.ping())
                    return

                time.sleep(0.1)

            raise RuntimeError("Privileged service did not register on the system bus.")
        except BaseException:
            self.disconnect()
            raise

    def disconnect(self) -> None:
        """Stop the explicitly elevated development process."""
        self._bus = None
        process = self._process
        if process is None:
            return

        try:
            if process.poll() is None:
                # sudo forwards SIGTERM to the command it manages.
                process.terminate()
                process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            logger.error("Service did not stop; inspect the privileged process manually.")
        finally:
            self._process = None

    def _call(self, method: str, *args):
        """Call a remote method, on the system bus."""

        from PySide6.QtDBus import QDBus, QDBusMessage
        from .service import SERVICE_NAME, OBJECT_PATH, INTERFACE_NAME

        if self._bus is None:
            raise RuntimeError("InputGate D-Bus service is not connected.")

        request = QDBusMessage.createMethodCall(
            SERVICE_NAME,
            OBJECT_PATH,
            INTERFACE_NAME,
            method
        )
        request.setArguments(list(args))

        message = self._bus.call(request, QDBus.CallMode.Block, 15000)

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
        """Verify communication with the system service."""

        result = self._call("Ping")
        if result != "Pong":
            raise RuntimeError(f"Unexpected Ping reply: {result!r}")

        return result


def _testConnection() -> int:
    """Start and check the system service without opening the GUI."""

    import argparse
    from PySide6.QtCore import QCoreApplication

    parser = argparse.ArgumentParser(description="InputGate system service connection check")
    parser.add_argument("--system", action="store_true", help="Use the system bus (default)")
    parser.parse_args()

    app = QCoreApplication([])
    service = LinuxService()

    try:
        service.connect()
        print("Pong")
        return 0
    except RuntimeError as error:
        logger.error("D-Bus connection test failed: %s", error)
        return 1
    finally:
        service.disconnect()


if __name__ == "__main__":
    raise SystemExit(_testConnection())
