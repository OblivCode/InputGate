"""Polkit authorization for the bus-provided caller identity."""

import subprocess

ACTION_ID = "io.github.oblivcode.inputgate.control"


def requestAuthorization(sender: str) -> subprocess.Popen:
    """Start Polkit's asynchronous authorization check for a unique bus name."""
    if not sender.startswith(":"):
        raise ValueError("Expected a unique D-Bus connection name")

    return subprocess.Popen(
        [
            "/usr/bin/pkcheck",
            "--action-id", ACTION_ID,
            "--system-bus-name", sender,
            "--allow-user-interaction"
        ],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL
    )
