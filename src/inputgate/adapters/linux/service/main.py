"""InputGate system service using QtDBus."""

import argparse
import logging
import json
import os
import signal
import time

from PySide6.QtCore import QCoreApplication, QObject, QTimer, Slot, Qt
from PySide6.QtDBus import QDBusConnection, QDBusMessage

from . import SERVICE_NAME, OBJECT_PATH, INTERFACE_NAME, PROTOCOL_VERSION
from ..discovery import LinuxDiscovery
from .control import NativeControl, GrabReleaseError
from ....countdown import Countdown
from .permissions import requestAuthorization


logger = logging.getLogger(__name__)


class InputGateService(QObject):
    """Authorize one client and perform input control on its behalf."""

    def __init__(self, bus: QDBusConnection):
        super().__init__()
        self._bus = bus
        # Discovery and control share one authoritative registry.
        self._discovery = LinuxDiscovery()
        self._control = NativeControl(self._discovery)
        self._countdown = Countdown()
        # Recovery uses a dedicated single-shot timer, not the frontend.
        self._recoveryTimer = QTimer(self)
        self._recoveryTimer.setSingleShot(True)
        self._recoveryTimer.setTimerType(Qt.TimerType.PreciseTimer)
        self._recoveryTimer.timeout.connect(self._recoverInput)
        self._owner: str | None = None
        self._pending: QDBusMessage | None = None
        self._authorization = None
        self._deadline = 0.0

        # Poll the helper and caller ownership without blocking Qt's event loop.
        self._timer = QTimer(self)
        self._timer.setInterval(250)
        self._timer.timeout.connect(self._checkSession)
        self._timer.start()

    def _callerExists(self, sender: str) -> bool:
        if not sender.startswith(":") or not self._bus.isConnected():
            return False
        reply = self._bus.interface().isServiceRegistered(sender)
        return reply.isValid() and reply.value()

    def _replyAuthorization(self, allowed: bool) -> None:
        message = self._pending
        self._pending = None
        process = self._authorization
        self._authorization = None

        if process is not None and process.poll() is None:
            process.kill()
            process.wait()

        if message is None:
            return

        sender = message.service()
        if allowed and self._callerExists(sender):
            # Refresh once for each new session, including after a long idle period.
            try:
                self._control.refreshDevices()
                self._owner = sender
                logger.info("Authorised control session for %s", sender)
            except Exception:
                logger.exception("Initial device refresh failed")
                allowed = False
                self._releaseSession()
        else:
            allowed = False
            logger.info("Authorisation denied or cancelled for %s", sender)

        reply = message.createReply()
        reply.setArguments([allowed])
        if not self._bus.send(reply) and allowed:
            self._releaseSession()

    def _releaseSession(self) -> None:
        self._owner = None
        self._cancelCountdown()
        try:
            if not self._control.unmuteAll():
                raise GrabReleaseError("Could not release all grabs")
            logger.info("Control session released")
        except Exception:
            # Process exit releases kernel descriptors even if cleanup fails.
            logger.exception("Session cleanup failed; stopping service")
            QCoreApplication.quit()

    def _checkSession(self) -> None:
        if not self._bus.isConnected():
            self.close()
            QCoreApplication.quit()
            return

        if self._pending is not None:
            sender = self._pending.service()
            if not self._callerExists(sender) or time.monotonic() >= self._deadline:
                self._replyAuthorization(False)
            else:
                status = self._authorization.poll()
                if status is not None:
                    self._replyAuthorization(status == 0)

        if self._owner is not None and not self._callerExists(self._owner):
            self._releaseSession()
            # The system-managed service remains available for another client.

        self._expireCountdown()

    def _armCountdown(self) -> bool:
        """Require an active recovery timer before the final grab."""
        if self._countdown.isActive():
            return self._recoveryTimer.isActive() and self._countdown.getRemainingTime() > 0
        try:
            self._countdown.start()
            self._recoveryTimer.start(self._countdown.getRemainingTime() * 1000)
            if self._recoveryTimer.isActive() and self._countdown.getRemainingTime() > 0:
                logger.info("Final mute recovery countdown armed")
                return True
        except Exception:
            logger.exception("Failed to arm recovery countdown")
        self._cancelCountdown()
        return False

    def _cancelCountdown(self) -> None:
        self._recoveryTimer.stop()
        self._countdown.cancel()

    def _recoverInput(self) -> None:
        if not self._countdown.isActive():
            return
        # Release all grabs; process exit is the fallback if release fails.
        self._cancelCountdown()
        logger.warning("Mute countdown expired; restoring input")
        try:
            if not self._control.unmuteAll():
                QCoreApplication.quit()
        except Exception:
            logger.exception("Recovery failed; stopping service")
            QCoreApplication.quit()

    def _expireCountdown(self) -> None:
        if self._countdown.isActive() and self._countdown.getRemainingTime() == 0:
            self._recoverInput()

    def _requireOwner(self, message: QDBusMessage) -> bool:
        if self._owner is not None and message.service() == self._owner:
            return True

        message.setDelayedReply(True)
        self._bus.send(message.createErrorReply(
            "org.freedesktop.DBus.Error.AccessDenied",
            "An authorised InputGate control session is required."
        ))
        return False

    @Slot(QDBusMessage, result=str)
    def Ping(self, message: QDBusMessage) -> str:
        logger.info("Received Ping from %s", message.service())
        return "Pong"

    @Slot(QDBusMessage, result=int)
    def GetProtocolVersion(self, message: QDBusMessage) -> int:
        return PROTOCOL_VERSION

    @Slot(QDBusMessage, result=str)
    def GetDevices(self, message: QDBusMessage) -> str:
        if not self._requireOwner(message):
            return ""
        # Return shared device models, not privileged file handles or node paths.
        devices = []
        for device in self._discovery.getDevices():
            devices.append({
                "id": device.id,
                "name": device.name,
                "types": sorted(kind.value for kind in device.types)
            })
        return json.dumps(devices)

    @Slot(QDBusMessage, result=bool)
    def RefreshDevices(self, message: QDBusMessage) -> bool:
        if not self._requireOwner(message):
            return False
        try:
            self._control.refreshDevices()
            return True
        except GrabReleaseError:
            logger.exception("Stale grab cleanup failed; stopping service")
            self._releaseSession()
            QCoreApplication.quit()
            return False
        except (OSError, ValueError) as error:
            logger.error("Device refresh failed: %s", error)
            return False

    @Slot(QDBusMessage, result=bool)
    def OpenSession(self, message: QDBusMessage) -> bool:
        sender = message.service()
        message.setDelayedReply(True)

        if self._owner == sender:
            reply = message.createReply()
            reply.setArguments([True])
            self._bus.send(reply)
            return False

        if self._owner is not None or self._pending is not None or not self._callerExists(sender):
            reply = message.createReply()
            reply.setArguments([False])
            self._bus.send(reply)
            return False

        try:
            self._authorization = requestAuthorization(sender)
        except (OSError, ValueError) as error:
            logger.error("Cannot request Polkit authorization: %s", error)
            reply = message.createReply()
            reply.setArguments([False])
            self._bus.send(reply)
            return False

        self._pending = QDBusMessage(message)
        self._deadline = time.monotonic() + 90
        return False

    @Slot(QDBusMessage, result=bool)
    def CloseSession(self, message: QDBusMessage) -> bool:
        if not self._requireOwner(message):
            return False
        self._releaseSession()
        return True

    @Slot(str, QDBusMessage, result=bool)
    def MuteDevice(self, device_id: str, message: QDBusMessage) -> bool:
        if not self._requireOwner(message):
            return False
        armed_here = False
        try:
            # Check expiry and validate the requested device before changing any grabs.
            self._expireCountdown()
            self._control.validateMute(device_id)
            if self._control.isMuted(device_id):
                return True

            # Predict the final state and arm recovery BEFORE muting.
            if self._control.willAllDevicesBeMuted(device_id):
                was_active = self._countdown.isActive()
                if not self._armCountdown():
                    raise RuntimeError("Unable to arm recovery; final mute rejected")
                armed_here = not was_active

            succeeded = self._control.muteDevice(device_id)
            # Roll back a newly armed timer only when no partial grab remains.
            if not succeeded and armed_here and not self._control.isMuted(device_id):
                self._cancelCountdown()
            self._expireCountdown()
            return succeeded
        except Exception as error:
            logger.exception("Mute request failed")
            if isinstance(error, GrabReleaseError):
                self._releaseSession()
                QCoreApplication.quit()
            if armed_here and not self._control.isMuted(device_id):
                self._cancelCountdown()
            message.setDelayedReply(True)
            self._bus.send(message.createErrorReply(
                "org.freedesktop.DBus.Error.Failed", str(error)
            ))
            return False

    @Slot(str, QDBusMessage, result=bool)
    def UnmuteDevice(self, device_id: str, message: QDBusMessage) -> bool:
        if not self._requireOwner(message):
            return False
        if self._control.unmuteDevice(device_id):
            return True
        # A failed release must not leave the session holding input indefinitely.
        logger.error("Unmute failed; stopping service")
        self._releaseSession()
        QCoreApplication.quit()
        return False

    @Slot(str, QDBusMessage, result=bool)
    def IsMuted(self, device_id: str, message: QDBusMessage) -> bool:
        if not self._requireOwner(message):
            return False
        return self._control.isMuted(device_id)

    @Slot(QDBusMessage, result=str)
    def GetMutedDevices(self, message: QDBusMessage) -> str:
        if not self._requireOwner(message):
            return ""
        # Read all mute states in one service event-loop operation.
        self._expireCountdown()
        muted = []
        for device in self._discovery.getDevices():
            if self._control.isMuted(device.id):
                muted.append(device.id)
        return json.dumps(muted)

    @Slot(QDBusMessage, result=int)
    def GetCountdown(self, message: QDBusMessage) -> int:
        if not self._requireOwner(message):
            return 0
        self._expireCountdown()
        return self._countdown.getRemainingTime()

    @Slot(QDBusMessage, result=bool)
    def CancelCountdown(self, message: QDBusMessage) -> bool:
        if not self._requireOwner(message):
            return False
        self._expireCountdown()
        if not self._countdown.isActive():
            return False
        self._cancelCountdown()
        logger.info("Recovery countdown cancelled by authorised client")
        return True

    def close(self) -> None:
        """Cancel any pending prompt and release all grabs before exit."""
        self._timer.stop()
        self._replyAuthorization(False)
        self._releaseSession()


def main() -> int:
    """Run the privileged device control service on the system bus."""

    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")

    parser = argparse.ArgumentParser(description="InputGate D-Bus proof of concept")
    parser.add_argument("--system", action="store_true", help="Use the system bus (required)")
    args = parser.parse_args()

    if not args.system or os.geteuid() != 0:
        logger.error("Run the privileged service with --system as root.")
        return 1

    app = QCoreApplication([])
    bus = QDBusConnection.systemBus()

    if not bus.isConnected():
        logger.error("Unable to connect to D-Bus: %s", bus.lastError().message())
        return 1

    service = InputGateService(bus)

    if not bus.registerObject(
        OBJECT_PATH,
        INTERFACE_NAME,
        service,
        QDBusConnection.RegisterOption.ExportAllSlots
    ):
        logger.error("Unable to register D-Bus object: %s", bus.lastError().message())
        return 1

    if not bus.registerService(SERVICE_NAME):
        logger.error("Unable to register D-Bus service: %s", bus.lastError().message())
        bus.unregisterObject(OBJECT_PATH)
        return 1

    service_registered = True
    object_registered = True
    received_signal = None
    cleaned_up = False

    def cleanup() -> None:
        """Release the D-Bus name and object exactly once."""
        nonlocal service_registered, object_registered, cleaned_up

        if cleaned_up:
            return

        cleaned_up = True

        if received_signal is not None:
            logger.info("Received %s; shutting down", received_signal.name)

        service.close()

        if service_registered:
            bus.unregisterService(SERVICE_NAME)
            service_registered = False

        if object_registered:
            bus.unregisterObject(OBJECT_PATH)
            object_registered = False

        logger.info("D-Bus service stopped")

    def handleShutdown(signum, frame) -> None:
        """Ask Qt's event loop to stop after SIGINT or SIGTERM."""
        nonlocal received_signal
        received_signal = signal.Signals(signum)
        app.quit()

    # Run a small Python callback periodically so pending Python signals
    # are handled while Qt is running its native event loop.
    signal_timer = QTimer()
    signal_timer.setInterval(100)
    signal_timer.timeout.connect(lambda: None)
    signal_timer.start()

    previous_sigint = signal.getsignal(signal.SIGINT)
    previous_sigterm = signal.getsignal(signal.SIGTERM)

    app.aboutToQuit.connect(cleanup)

    signal.signal(signal.SIGINT, handleShutdown)
    signal.signal(signal.SIGTERM, handleShutdown)

    logger.info("D-Bus control service ready: %s", SERVICE_NAME)
    logger.info("Using %s bus (effective UID: %d)", "system" if args.system else "session", os.geteuid())

    try:
        return app.exec()
    finally:
        signal_timer.stop()
        cleanup()
        signal.signal(signal.SIGINT, previous_sigint)
        signal.signal(signal.SIGTERM, previous_sigterm)


if __name__ == "__main__":
    raise SystemExit(main())
