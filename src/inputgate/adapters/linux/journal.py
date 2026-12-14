"""Collect InputGate system service messages into the client session log."""

import json
import logging
import subprocess
import threading
import time


logger = logging.getLogger(__name__)
service_logger = logging.getLogger("inputgate.service")


class ServiceJournal:
    """Read only new entries from the InputGate systemd unit as the normal user."""

    def __init__(self):
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._cursor: str | None = None
        self._since = 0
        self._started = 0.0

    def start(self) -> None:
        """Start before D-Bus activation so startup failures are also captured."""
        if self._thread is not None:
            return

        self._stop.clear()
        self._cursor = None
        self._started = time.time()
        self._since = int(self._started)
        self._thread = threading.Thread(
            target=self._collect, name="inputgate-journal", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        """Collect remaining entries after CloseSession and stop the worker."""
        if self._thread is None:
            return

        self._stop.set()
        # Logging is optional; never hold up application exit indefinitely.
        self._thread.join(timeout=2)
        if self._thread.is_alive():
            logger.warning("Service journal worker still finishing during shutdown")
        else:
            self._thread = None

    def _collect(self) -> None:
        """Poll the journal without keeping an external follower process alive."""
        try:
            while not self._stop.is_set():
                # A slow journal query is transient; keep collecting with the same cursor.
                try:
                    self._read()
                except subprocess.TimeoutExpired:
                    logger.warning("Service journal query timed out; retrying")
                self._stop.wait(1)

            # CloseSession has completed before stop() is called.
            self._read()
        except Exception:
            logger.exception("Service log collection stopped unexpectedly")

    def _read(self) -> None:
        command = [
            "journalctl", "--system", "--boot", "--unit=inputgate.service",
            "--no-pager", "--output=json"
        ]

        if self._cursor is None:
            command.append(f"--since=@{self._since}")
        else:
            command.append(f"--after-cursor={self._cursor}")

        result = subprocess.run(
            command, capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=10, check=False
        )

        # journalctl can report restricted access even when its exit status is zero.
        if result.stderr.strip():
            logger.warning("Service journal: %s", result.stderr.strip())
            # Avoid repeating the same access warning every second.
            if "permission" in result.stderr.lower() or "not seeing messages" in result.stderr.lower():
                raise ValueError("System journal access is restricted")
        if result.returncode != 0:
            raise ValueError(f"journalctl exited with status {result.returncode}")

        for line in result.stdout.splitlines():
            if not line.strip():
                continue

            entry = json.loads(line)
            cursor = entry.get("__CURSOR")
            realtime_timestamp = entry.get("__REALTIME_TIMESTAMP")
            if cursor is None or realtime_timestamp is None:
                raise ValueError("Journal JSON omitted its cursor or timestamp")

            self._cursor = cursor
            timestamp = int(realtime_timestamp) / 1_000_000
            if timestamp < self._started:
                continue
            self._logEntry(entry, timestamp)

    def _logEntry(self, entry: dict, timestamp: float) -> None:
        """Forward the original journal timestamp and severity to Python logging."""
        message = entry.get("MESSAGE")
        if not isinstance(message, str):
            return

        priority = int(entry.get("PRIORITY", 6))
        level = logging.INFO
        if priority <= 2:
            level = logging.CRITICAL
        elif priority == 3:
            level = logging.ERROR
        elif priority == 4:
            level = logging.WARNING
        elif priority == 7:
            level = logging.DEBUG

        # The service currently writes Python severity prefixes to stderr.
        # Prefer those over journald's stream-level default priority.
        for name in ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"):
            prefix = name + ": "
            if message.startswith(prefix):
                level = getattr(logging, name)
                message = message[len(prefix):]
                break

        if not service_logger.isEnabledFor(level):
            return

        record = service_logger.makeRecord(
            service_logger.name, level, "", 0, "[SERVICE] " + message,
            (), None
        )
        record.created = timestamp
        record.msecs = (timestamp % 1) * 1000
        service_logger.handle(record)
