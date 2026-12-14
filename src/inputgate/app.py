import argparse
import hashlib
import logging
import os
import platform
import signal
import socket
import subprocess
import time
from pathlib import Path
from collections.abc import Iterator
from contextlib import contextmanager

import webview

from .api import Api
from .manager import DeviceManager


logger = logging.getLogger(__name__)

_FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"
_WEB_DIR = Path(__file__).resolve().parent / "web"


def _configureLogging(dev: bool) -> None:
    """Write application logs to the terminal and a live session log."""

    level = logging.DEBUG if dev else logging.WARNING
    handlers = [logging.StreamHandler()]

    # Keep terminal logging available even when the current directory is read-only.
    try:
        handlers.append(logging.FileHandler(
            "inputgate.log",
            mode="w",
            encoding="utf-8"
        ))
    except OSError as error:
        logging.getLogger(__name__).warning("Unable to open inputgate.log: %s", error)

    logging.basicConfig(
        level=logging.WARNING,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%H:%M:%S",
        handlers=handlers,
        force=True
    )

    logging.getLogger("inputgate").setLevel(level)


@contextmanager
def _createManager() -> Iterator[DeviceManager]:
    """Initialise and clean up the backend for the current operating system."""

    system = platform.system()
    logger.info("Selecting backend for %s", system)

    if system == "Linux":
        from .adapters.linux.control import LinuxControl
        from .adapters.linux.transport import LinuxService
        from .adapters.linux.remote_discovery import RemoteDiscovery

        # Share the authorised service connection between both adapters.
        service = LinuxService()
        service.connect()
        try:
            yield DeviceManager(RemoteDiscovery(service), LinuxControl(service))
        finally:
            service.disconnect()
        return

    raise RuntimeError(f"Unsupported operating system: {system}")


def _openWindow(url: str, api: Api):
    """Open the desktop frontend with the provided API."""

    logger.info("Opening desktop window: %s", url)
    webview.create_window(
        title="InputGate",
        url=url,
        js_api=api,
        width=1000,
        height=700,
        min_size=(600, 500),
    )

    gui = "qt" if platform.system() == "Linux" else None
    webview.start(http_server=True, gui=gui)


def _ensureFrontendDependencies():
    """Install frontend dependencies when missing or when manifests change."""

    manifest = _FRONTEND_DIR / "package.json"
    lockfile = _FRONTEND_DIR / "package-lock.json"

    if not manifest.is_file() or not lockfile.is_file():
        raise RuntimeError("Development mode requires a source checkout.")

    # Store a fingerprint in node_modules so unchanged installs can be reused.
    fingerprint = hashlib.sha256(manifest.read_bytes() + lockfile.read_bytes()).hexdigest()
    modules = _FRONTEND_DIR / "node_modules"
    stamp = modules / ".inputgate-dependencies"
    vite = modules / ".bin" / "vite"

    if vite.is_file() and stamp.is_file() and stamp.read_text() == fingerprint:
        logger.debug("Frontend dependencies are up to date")
        return

    logger.info("Installing frontend dependencies")
    subprocess.run(["npm", "ci"], cwd=_FRONTEND_DIR, check=True)
    stamp.write_text(fingerprint)


def _isPortOpen(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.5):
            return True
    except OSError:
        return False


def _terminateProcess(process: subprocess.Popen):
    """Stop Vite and its child processes."""

    # Linux process group includes npm and the Vite process it starts.
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        pass

    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait()


def _startDev(api: Api, port: int = 5173):
    """Run Vite with hot updates until the desktop window closes."""

    _ensureFrontendDependencies()

    while _isPortOpen(port):
        port += 1

    logger.info("Starting Vite on port %d", port)
    process = subprocess.Popen(
        ["npm", "run", "dev", "--", "--host", "127.0.0.1",
         "--port", str(port), "--strictPort"],
        cwd=_FRONTEND_DIR,
        start_new_session=True,
        stdin=subprocess.DEVNULL,
    )

    try:
        deadline = time.monotonic() + 10

        while not _isPortOpen(port):
            if process.poll() is not None:
                raise RuntimeError("Vite exited before startup.")

            if time.monotonic() >= deadline:
                raise RuntimeError(f"Vite did not open port {port}.")

            time.sleep(0.1)

        if process.poll() is not None:
            raise RuntimeError("Vite exited before opening the window.")

        _openWindow(f"http://127.0.0.1:{port}", api)
    finally:
        logger.info("Stopping Vite")
        _terminateProcess(process)


def _startProduction(api: Api):
    """Launch the application using the built frontend."""

    index_path = _WEB_DIR / "index.html"

    if not index_path.is_file():
        raise RuntimeError("Frontend build missing. Run npm run build in src/frontend.")

    _openWindow(str(index_path), api)


def main(dev: bool = False):
    """Initialise and launch InputGate."""

    parser = argparse.ArgumentParser(description="Manage input devices.")
    parser.add_argument(
        "--dev",
        action="store_true",
        default=dev,
        help="Launch with the Vite development server."
    )
    args = parser.parse_args()

    # Configure logging before the initial device scan.
    _configureLogging(args.dev)
    logger.info("Starting InputGate in %s mode", "development" if args.dev else "production")

    # QtDBus needs a Qt application before the Linux backend connects.
    # pywebview reuses this QApplication when opening the Qt window.
    qt_app = None
    if platform.system() == "Linux":
        os.environ["QT_API"] = "pyside6"
        from PySide6 import QtWebEngineWidgets  # Initialise WebEngine before QApplication.
        from PySide6.QtWidgets import QApplication

        qt_app = QApplication.instance() or QApplication([])

    # The selected adapter manages its own platform-specific resources.
    with _createManager() as manager:
        api = Api(manager)

        if args.dev:
            _startDev(api)
        else:
            _startProduction(api)


def dev():
    """Launch InputGate in development mode."""
    main(dev=True)


if __name__ == "__main__":
    main()
