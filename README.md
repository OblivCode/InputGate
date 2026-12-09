# InputGate

InputGate is a Linux desktop utility for discovering and muting input peripherals.
It groups event nodes by physical port and lets you mute each device from a React
interface hosted by pywebview and PySide6.

## Requirements

- Linux with `/proc/bus/input/devices` and `/dev/input/event*`.
- Python 3.10+ and [uv](https://docs.astral.sh/uv/).
- Node.js and npm to build the frontend or run the development server.
- Read access to the input event nodes. This is commonly granted through the
  `input` group, depending on the system configuration.

## Installation

```bash
git clone https://github.com/OblivCode/InputGate.git
cd InputGate
uv sync
uv run dev
```

## Usage

Start the desktop application with the built frontend (build it first):

```bash
npm --prefix src/frontend ci
npm --prefix src/frontend run build
uv run inputgate
```

Mute or unmute a peripheral using its device card. Each action applies to all
of that peripheral's grouped event nodes.

## Behaviour

Discovery reads `/proc/bus/input/devices`, groups nodes by physical port, and
filters peripherals by name. Vendor and name matches also receive a group ID.

Muting uses Linux `EVIOCGRAB` to exclusively grab a device's event nodes.
Unmuting releases those grabs. Closing the process releases its open handles.

Device IDs represent physical ports. Scan ordering does not change them, but
moving a device to another port does. Discovery runs when the UI requests devices;
there is no background hotplug watcher.

## Verification and limitations

Check that the expected peripherals appear and that mute and unmute affect the
intended device. Actual grabbing requires input-device access. Automated tests
are deferred.

Discovery currently depends on physical-port data and peripheral names. Matching
vendor and name groups does not apply automatic priority rules. Muting is manual;
there is no recovery timer or cleaning lock yet.

See [architecture](docs/architecture.md) for module responsibilities and design
constraints.

## Development

Run with the Vite development server:

```bash
uv run dev
```

Development mode installs frontend dependencies automatically on the first run
and when the npm manifests change, starts Vite, and stops it when the window
closes. Node.js and npm must be installed. The old `uv run inputgate --dev`
command also works.

Normal launch loads `src/inputgate/web/index.html` without Vite. Rebuild the
frontend after changes when using the normal launch command. The generated
assets are placed inside the Python package in preparation for distribution;
package builds and publishing have not yet been validated.

Frontend checks are available in `src/frontend`:

```bash
npm run lint
npm run build
```

Functions use `fooBar()`, variables use `foo_bar`, and classes use `FooBar`.
Internal helpers use a leading underscore. Keep comments concise and explain
meaning, assumptions, or non-obvious behaviour.

### Experimental Linux D-Bus service

The proof of concept uses PySide6 QtDBus on both sides of the connection.
It runs on the desktop session bus, without root, Polkit or access to input
event files. The desktop application continues to use its existing native
control adapter.

Start the test service in one terminal:

```bash
uv run python -m inputgate.adapters.linux.service.main
```

Once the service reports that it is ready, run the client in another terminal
in the same desktop session:

```bash
uv run python -m inputgate.adapters.linux.control
```

The client should print `Pong` and exit successfully. The service logs each
request and remains running for further calls. Stop it with Ctrl+C. The client
should exit with an error if the service is unavailable.

This is not a privileged service yet; do not run it with sudo. System-bus
activation, Polkit authorization, session ownership and device control will
be added after validating the communication layer.

## Roadmap

- Keyboard shortcuts for device toggles.
- Dual-connection detection and priority handling.
- Laptop keyboard muting when an external keyboard is connected.
- A timed cleaning lock.

## License

[MIT](LICENSE) © OblivCode.
