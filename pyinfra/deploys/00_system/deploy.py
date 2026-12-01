"""System prep, before any package is installed (setup.yml pre_tasks)."""

from lib.ops import edit_file, enable_multilib, multilib_enabled, system_upgrade

# Must run before any feature installs multilib packages (steam, lib32-*).
edit_file(
    name="Enable multilib repository",
    path="/etc/pacman.conf",
    transform=enable_multilib,
    validate="pacman-conf --config %s --repo-list >/dev/null",
    _sudo=True,
)

multilib_enabled(name="Check multilib")

# Sync and upgrade together: syncing alone (pacman -Sy) and then installing
# packages is a partial upgrade and breaks shared libraries.
system_upgrade(name="Upgrade system", _sudo=True)
