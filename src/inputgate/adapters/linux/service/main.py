"""Unprivileged D-Bus proof of concept using Qt."""

import logging

from PySide6.QtCore import QCoreApplication, QObject, Slot
from PySide6.QtDBus import QDBusConnection

from . import SERVICE_NAME, OBJECT_PATH, INTERFACE_NAME


logger = logging.getLogger(__name__)


class InputGateService(QObject):
    """Expose harmless methods for testing D-Bus communication."""

    @Slot(result=str)
    def Ping(self) -> str:
        logger.info("Received Ping")
        return "Pong"


def main() -> int:
    """Run the experimental service on the user's session bus."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")

    app = QCoreApplication([])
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

    logger.info("D-Bus test service ready: %s", SERVICE_NAME)

    try:
        return app.exec()
    finally:
        bus.unregisterService(SERVICE_NAME)
        bus.unregisterObject(OBJECT_PATH)


if __name__ == "__main__":
    raise SystemExit(main())
