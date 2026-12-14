"""Linux input control and the experimental D-Bus client."""

import json
import logging

from .journal import ServiceJournal


logger = logging.getLogger(__name__)

class LinuxControl:
    """Linux adapter implementing the DeviceControl port via D-Bus."""

    def __init__(self, service: "LinuxService"):
        self._service = service

    def muteDevice(self, device_id: str) -> bool:
        return self._service._call("MuteDevice", device_id) is True

    def unmuteDevice(self, device_id: str) -> bool:
        return self._service._call("UnmuteDevice", device_id) is True

    def isMuted(self, device_id: str) -> bool:
        return self._service._call("IsMuted", device_id) is True

    def getMutedDevices(self) -> set[str]:
        """Read the current mute states in one D-Bus request."""
        response = self._service._call("GetMutedDevices")
        if not isinstance(response, str):
            raise RuntimeError("Invalid mute state response")
        devices = json.loads(response)
        if not isinstance(devices, list) or not all(isinstance(item, str) for item in devices):
            raise RuntimeError("Invalid muted device list")
        return set(devices)

    def getCountdown(self) -> int:
        result = self._service._call("GetCountdown")
        if type(result) is not int:
            raise RuntimeError("Invalid countdown response")
        return result

    def cancelCountdown(self) -> bool:
        return self._service._call("CancelCountdown") is True


class LinuxService:
    """Connect to the system-managed privileged service."""

    def __init__(self):
        self._bus = None
        self._authorised = False
        self._journal = ServiceJournal()

    def connect(self) -> None:
        """Connect to the system bus and activate the service with Ping."""

        from PySide6.QtDBus import QDBusConnection

        bus = QDBusConnection.systemBus()
        if not bus.isConnected():
            raise RuntimeError(bus.lastError().message())

        self._bus = bus

        try:
            self._journal.start()
            logger.info("Connecting to InputGate system service")
            logger.info("InputGate system service replied: %s", self.ping())
            # Reject stale service installations before authorising control.
            from .service import PROTOCOL_VERSION
            try:
                version = self._call("GetProtocolVersion")
            except RuntimeError as error:
                raise RuntimeError("Reinstall the InputGate service: version check failed.") from error
            if version != PROTOCOL_VERSION:
                raise RuntimeError("Reinstall the InputGate service: protocol mismatch.")

            if self._call("OpenSession", timeout=120000) is not True:
                raise RuntimeError("InputGate control authorisation denied.")
            self._authorised = True
            logger.info("InputGate control session authorised")
        except BaseException:
            self.disconnect()
            raise

    def disconnect(self) -> None:
        """Close the authorised session; the system manages the service."""
        if self._authorised:
            try:
                self._call("CloseSession")
            except RuntimeError as error:
                logger.warning("Could not close control session: %s", error)
            finally:
                self._authorised = False

        self._bus = None
        self._journal.stop()

    def _call(self, method: str, *args, timeout: int = 15000):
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
        if method == "OpenSession":
            request.setInteractiveAuthorizationAllowed(True)

        message = self._bus.call(request, QDBus.CallMode.Block, timeout)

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
