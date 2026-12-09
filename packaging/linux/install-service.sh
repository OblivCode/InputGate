#!/bin/sh
# Install only the system-bus policy; no privileged activation entry.
set -eu
cd "$(dirname "$0")/../.."
sudo install -d -o root -g root -m 0755 /etc/dbus-1/system.d
sudo install -o root -g root -m 0644 packaging/linux/io.github.oblivcode.InputGate1.conf /etc/dbus-1/system.d/
sudo busctl --system call org.freedesktop.DBus /org/freedesktop/DBus org.freedesktop.DBus ReloadConfig
echo "InputGate development bus policy installed."
