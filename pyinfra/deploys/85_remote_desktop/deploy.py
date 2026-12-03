"""Remote desktop with wayvnc, reachable only from chosen tailnet peers (pyinfra only).

wayvnc shares the running Hyprland session (not a second desktop) on the
host's tailnet IPv4, port lib.remote_desktop.PORT. Login: the user's password
via PAM, encrypted with RSA-AES (TigerVNC's vncviewer supports it; accept the
server key on first connect). An nftables table drops the port unless the
source is one of remote_desktop_allowed_peers (tailnet node names).

From an allowed peer:
    vncviewer <host>:5900
"""

import shlex

from pyinfra import host
from pyinfra.api.exceptions import DeployError
from pyinfra.facts.server import Home, User
from pyinfra.operations import files, pacman, systemd
from pyinfra.operations.util import any_changed

from lib import remote_desktop as rd
from lib.ops import _run, command_unless_exists, validated_file

d = host.data
root = {"_sudo": True}
user = host.get_fact(User)
home = host.get_fact(Home)
mine = {"owner": user, "group": user}
config_dir = f"{home}/.config/wayvnc"
rsa_key = f"{config_dir}/rsa_key.pem"

address = _run("tailscale ip -4 2>/dev/null || true")
if not address:
    raise DeployError("remote desktop: this host has no tailnet IPv4 (is tailscale up?)")
peer_ips = []
for peer in d.remote_desktop_allowed_peers:
    ips = _run(f"tailscale ip {shlex.quote(peer)} 2>/dev/null || true").split()
    if not ips:
        raise DeployError(f"remote desktop: tailnet peer {peer!r} not found")
    peer_ips += ips

pacman.packages(name="Install wayvnc and nftables", packages=["wayvnc", "nftables"], **root)

# ------------------------------------------------------------ firewall guard

guard_files = [
    validated_file(
        name="Install remote desktop nftables ruleset",
        path=rd.NFT_FILE,
        content=rd.nft_ruleset(peer_ips),
        mode="0644",
        validate="/usr/bin/nft -c -f %s",
        **root,
    ),
    validated_file(
        name=f"Install {rd.GUARD_UNIT}.service",
        path=f"/etc/systemd/system/{rd.GUARD_UNIT}.service",
        content=rd.guard_unit(),
        mode="0644",
        **root,
    ),
]
systemd.daemon_reload(
    name="Reload systemd after a unit change", _if=guard_files[1].did_change, **root
)
systemd.service(
    name=f"Enable and start {rd.GUARD_UNIT}",
    service=f"{rd.GUARD_UNIT}.service",
    running=True,
    enabled=True,
    **root,
)
systemd.service(
    name="Reload the ruleset after a change",
    service=f"{rd.GUARD_UNIT}.service",
    restarted=True,
    _if=guard_files[0].did_change,
    **root,
)

# ------------------------------------------------------------------- wayvnc

files.directory(name=f"Ensure {config_dir} exists", path=config_dir, mode="0700")
files.directory(
    name="Ensure ~/.config/systemd/user exists", path=f"{home}/.config/systemd/user", mode="0755"
)
command_unless_exists(
    name="Generate the wayvnc RSA-AES key",
    path=rsa_key,
    command=(
        f"ssh-keygen -q -m pem -t rsa -b 4096 -N '' -f {shlex.quote(rsa_key)}"
        f" && rm -f {shlex.quote(rsa_key + '.pub')}"
    ),
)
wayvnc_files = [
    validated_file(
        name="Configure wayvnc",
        path=f"{config_dir}/config",
        content=rd.wayvnc_config(address, rsa_key, d.get("remote_desktop_xkb_layout")),
        mode="0600",
        **mine,
    ),
    validated_file(
        name="Install wayvnc user service",
        path=f"{home}/.config/systemd/user/wayvnc.service",
        content=rd.wayvnc_unit(),
        mode="0644",
        **mine,
    ),
]
systemd.daemon_reload(name="Reload user units", user_mode=True, _if=wayvnc_files[1].did_change)
systemd.service(
    name="Enable and start wayvnc",
    service="wayvnc",
    running=True,
    enabled=True,
    user_mode=True,
)
systemd.service(
    name="Restart wayvnc after a change",
    service="wayvnc",
    restarted=True,
    user_mode=True,
    _if=any_changed(*wayvnc_files),
)
