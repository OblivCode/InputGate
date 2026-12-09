"""InputGate system service using QtDBus."""

import argparse
import logging
import os
import signal

from PySide6.QtCore import QCoreApplication, QObject, QTimer, Slot
from PySide6.QtDBus import QDBusConnection, QDBusMessage

from . import SERVICE_NAME, OBJECT_PATH, INTERFACE_NAME


logger = logging.getLogger(__name__)


class InputGateService(QObject):
    """Expose harmless methods for testing D-Bus communication."""

    @Slot(QDBusMessage, result=str)
    def Ping(self, message: QDBusMessage) -> str:
        """Read the caller identity from the bus-provided message."""
        sender = message.service()
        logger.info("Received Ping from %s", sender)
        return "Pong"


def main() -> int:
    """Run the harmless service on the selected D-Bus bus."""

    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")

    parser = argparse.ArgumentParser(description="InputGate D-Bus proof of concept")
    parser.add_argument("--system", action="store_true", help="Use the system bus")
    args = parser.parse_args()

    if args.system and os.geteuid() != 0:
        logger.error("The system service must run as root via systemd.")
        return 1

    app = QCoreApplication([])
    if args.system:
        bus = QDBusConnection.systemBus()
    else:
        bus = QDBusConnection.sessionBus()

    if not bus.isConnected():
        logger.error("Unable to connect to D-Bus: %s", bus.lastError().message())
        return 1

    service = InputGateService()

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

    logger.info("D-Bus test service ready: %s", SERVICE_NAME)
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
