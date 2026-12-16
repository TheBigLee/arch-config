"""UniFi OS Server (Ubiquiti's self-hosted UniFi console, Network app included).

Ubiquiti ships it as a self-contained installer binary that sets up a
`uosserver` system user, a rootless podman container and the systemd units
uosserver.service and uosserver-updater.service. This deploy only does the
first install: once /usr/local/bin/uosserver exists, the updater service keeps
it up to date and the pinned version below is not reinstalled.

Web UI: https://<host>:11443. Back up from the UI (Settings, Control Plane,
Backups); the data lives in the container under /home/uosserver.

Installer URLs and checksums come from Ubiquiti's firmware API:
https://fw-update.ui.com/api/firmware?filter=eq~~product~~unifi-os-server&filter=eq~~platform~~linux-x64&sort=-version
"""

import shlex

from pyinfra.operations import files, pacman, systemd

from lib.ops import command_unless_exists

UOS_VERSION = "6.0.24"
UOS_SHA256 = "521b5ba4c627ad8a67e847a7bc935927db98892c2f93188a8f88f803df1cbcd4"
UOS_URL = (
    "https://fw-download.ubnt.com/data/unifi-os-server/"
    "e092-linux-x64-6.0.24-505c8a4f-4ea0-58f5-8d6b-51c934151388.24-x64"
)

root = {"_sudo": True}
cache = "/var/cache/unifi-os-server"
installer = f"{cache}/uosserver-installer-{UOS_VERSION}"

pacman.packages(name="Install podman", packages=["podman"], **root)

files.directory(name=f"Ensure {cache} exists", path=cache, mode="0755", **root)
files.download(
    name=f"Download the UniFi OS Server {UOS_VERSION} installer",
    src=UOS_URL,
    dest=installer,
    mode="0755",
    sha256sum=UOS_SHA256,
    **root,
)
command_unless_exists(
    name=f"Install UniFi OS Server {UOS_VERSION}",
    path="/usr/local/bin/uosserver",
    command=f"{shlex.quote(installer)} --non-interactive --network-mode pasta",
    **root,
)
systemd.service(
    name="Enable and start UniFi OS Server",
    service="uosserver.service",
    running=True,
    enabled=True,
    **root,
)
