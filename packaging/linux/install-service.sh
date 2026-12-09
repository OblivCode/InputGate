#!/bin/sh
# Build from the current checkout as the developer; install a protected snapshot.
set -eu
cd "$(dirname "$0")/../.."
stage="$(mktemp -d)"
trap 'rm -rf "$stage"' EXIT HUP INT TERM

# Export the existing lock, without creating a separate dependency manifest.
uv export --locked --no-dev --no-emit-project --format requirements-txt --output-file "$stage/requirements.txt"
uv build --wheel --out-dir "$stage"
# A relocatable venv is not required: create the environment at its final path.
sudo install -d -o root -g root -m 0755 /opt/inputgate
sudo install -o root -g root -m 0644 "$stage/requirements.txt" /opt/inputgate/requirements.txt
for wheel in "$stage"/*.whl; do
    sudo install -o root -g root -m 0644 "$wheel" /opt/inputgate/
done
# Install a trusted copy of uv, rather than referencing the developer's executable.
sudo install -o root -g root -m 0755 "$(command -v uv)" /opt/inputgate/uv
sudo systemctl stop inputgate.service 2>/dev/null || true
sudo env UV_PYTHON_INSTALL_DIR=/opt/inputgate/python UV_CACHE_DIR=/opt/inputgate/cache /opt/inputgate/uv venv --python 3.10 --managed-python --clear /opt/inputgate/.venv
sudo env UV_PYTHON_INSTALL_DIR=/opt/inputgate/python UV_CACHE_DIR=/opt/inputgate/cache /opt/inputgate/uv pip sync --python /opt/inputgate/.venv/bin/python /opt/inputgate/requirements.txt
for wheel in "$stage"/*.whl; do
    sudo env UV_CACHE_DIR=/opt/inputgate/cache /opt/inputgate/uv pip install --python /opt/inputgate/.venv/bin/python --no-deps "/opt/inputgate/$(basename "$wheel")"
done
sudo install -d -o root -g root -m 0755 /etc/dbus-1/system.d /usr/share/dbus-1/system-services /usr/share/polkit-1/actions /etc/systemd/system
sudo install -o root -g root -m 0644 packaging/linux/io.github.oblivcode.InputGate1.conf /etc/dbus-1/system.d/
sudo install -o root -g root -m 0644 packaging/linux/io.github.oblivcode.InputGate1.service /usr/share/dbus-1/system-services/
sudo install -o root -g root -m 0644 packaging/linux/io.github.oblivcode.inputgate.policy /usr/share/polkit-1/actions/
sudo install -o root -g root -m 0644 packaging/linux/inputgate.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo busctl --system call org.freedesktop.DBus /org/freedesktop/DBus org.freedesktop.DBus ReloadConfig
echo "InputGate service installed. Run uv run dev as your normal user."
