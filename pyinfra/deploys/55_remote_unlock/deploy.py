"""Wake-on-LAN, and unlocking LUKS over SSH from the initramfs (pyinfra only).

Wake: a udev .link turns on magic-packet Wake-on-LAN on the physical wired
NICs, which keeps them listening in suspend and when powered off.
The UEFI firmware must allow waking (vendor setting such as "Wake on LAN" or
"Power on by PCI-E"), and ErP/deep power saving must be off.

Unlock: the initramfs brings up the wired NIC by DHCP (LAN only, no tailnet)
and runs tinysshd on port lib.remote_unlock.PORT with its own host key. A
login with one of remote_unlock_authorized_keys gets only the LUKS passphrase
prompt. The keyboard/Plymouth prompt keeps working. See lib/remote_unlock.py.

From a machine on the LAN:
    wakeonlan <MAC>                     # or: etherwake -i <iface> <MAC>
    ssh -p 2222 root@<host LAN IP>      # type the LUKS passphrase
"""

from pyinfra import host
from pyinfra.facts.server import User
from pyinfra.operations import files, pacman, server

from lib import remote_unlock as ru
from lib.ops import (
    aur_packages,
    command_unless_exists,
    edit_file,
    secureboot_verified,
    ukis_rebuilt_if_stale,
    validated_file,
)

d = host.data
root = {"_sudo": True}
network_file = f"{ru.NETWORK_DIR}/10-wired.network"

# ------------------------------------------------------------- Wake-on-LAN

# udev, not NetworkManager: NM's ethernet.wake-on-lan left the NIC at
# "Wake-on: d". The .link is applied whenever udev adds the NIC (every boot).
files.file(
    name="Remove the NetworkManager WoL config (did not arm the NIC)",
    path=ru.OLD_NM_WOL_CONF,
    present=False,
    **root,
)
files.directory(
    name="Create /etc/systemd/network", path="/etc/systemd/network", mode="0755", **root
)
wol = validated_file(
    name="Wake-on-LAN (magic packet) on physical wired NICs",
    path=ru.WOL_LINK,
    content=ru.wol_link(),
    mode="0644",
    **root,
)
# Apply now: re-run udev's link setup for physical NICs only (not veth/bridges).
server.shell(
    name="Apply Wake-on-LAN to the NICs now",
    commands=[
        "for d in /sys/class/net/*; do"
        ' [ -e "$d/device" ] && udevadm trigger --action=add "$d";'
        " done; udevadm settle"
    ],
    _if=wol.did_change,
    **root,
)

# ---------------------------------------------------- initramfs SSH unlock

pacman.packages(name="Install tinyssh", packages=["tinyssh"], **root)
aur_packages(
    name="Install mkinitcpio-systemd-extras (sd-network, sd-tinyssh)",
    user=host.get_fact(User),
    packages=["mkinitcpio-systemd-extras"],
    **root,
)

files.directory(name="Create /etc/tinyssh", path="/etc/tinyssh", mode="0755", **root)
# Own host key, not the system's OpenSSH one: the initramfs sits unencrypted
# on the ESP. Delete the key directory to rotate it.
command_unless_exists(
    name="Generate the initramfs SSH host key",
    path=f"{ru.KEYDIR}/ed25519.pk",
    command=f"tinysshd-makekey {ru.KEYDIR}",
    **root,
)
validated_file(
    name="Keys allowed to unlock from the initramfs",
    path=ru.AUTHORIZED_KEYS,
    content=ru.authorized_keys(d.remote_unlock_authorized_keys),
    mode="0600",
    **root,
)

for path in ("/etc/initramfs", ru.NETWORK_DIR):
    files.directory(name=f"Create {path}", path=path, mode="0755", **root)
validated_file(
    name="initramfs network: DHCP on the wired NIC",
    path=network_file,
    content=ru.network_unit(),
    mode="0644",
    **root,
)

edit_file(
    name="Add sd-network and sd-tinyssh to mkinitcpio.conf",
    path="/etc/mkinitcpio.conf",
    transform=ru.with_remote_unlock,
    **root,
)
ukis_rebuilt_if_stale(
    name="Rebuild the UKIs with remote unlock",
    inputs=["/etc/mkinitcpio.conf", f"{ru.KEYDIR}/ed25519.pk", ru.AUTHORIZED_KEYS, network_file],
    **root,
)
if d.get("secureboot_enabled", True):
    secureboot_verified(name="Verify the rebuilt UKIs are signed", **root)
