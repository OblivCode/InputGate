"""Linux input device control using exclusive event grabs."""

import fcntl
from io import BufferedReader

from .discovery import LinuxDiscovery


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
            return False

        handles: list[BufferedReader] = []

        try:
            for node in device.nodes:
                # e.g. event5 -> /dev/input/event5
                handle = open(f"/dev/input/{node.event_name}", "rb")

                try:
                    fcntl.ioctl(handle.fileno(), EVIOCGRAB, 1)
                except OSError:
                    handle.close()
                    raise

                handles.append(handle)

            self._active_grabs[device_id] = handles
            return True

        except OSError as error:
            print(f"Failed to mute {device.name}: {error}")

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
                handle.close()
            except OSError as error:
                print(f"Failed to release {handle.name}: {error}")

            if handle.closed:
                handles.remove(handle)

        if handles:
            return False

        del self._active_grabs[device_id]
        return True

    def isMuted(self, device_id: str) -> bool:
        """Return whether any acquired event handles remain for this device."""

        return device_id in self._active_grabs
