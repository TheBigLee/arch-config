"""T3 Code server, reachable only inside the tailnet (pyinfra only, no Ansible role).

The server listens on 127.0.0.1 only; `tailscale serve --tcp` forwards tailnet
port 3773 to it, so it answers on every tailnet address:
http://<host>.<magicdns-domain>:3773 (e.g. http://freya.vpn.bigli.io:3773) and
the tailnet IPs. T3 linked environments need the IPv6 one
(http://[fd7a:115c:a1e0::N]:3773): they accept plain http only for addresses
they recognise as Tailscale.
Plain HTTP because the Headscale control server issues no HTTPS certificates;
WireGuard encrypts the traffic. Never Funnel, never T3 Connect (t3's cloud
relay). Pair devices with `t3 pair` and open the pairing URL on the device.
"""

import shlex

from pyinfra import host
from pyinfra.facts.server import Home, User
from pyinfra.operations import files, systemd
from pyinfra.operations.util import any_changed

from lib.ops import command_unless_exists, tailscale_serve, validated_file

# renovate: datasource=github-releases depName=pingdotgg/t3code
T3_VERSION = "0.1.13"
T3_SHA256 = "64e0f8446d3f618b157d4e5a0a6808ab3c8bf1a1b3e44eab3100e554be05e5d7"
PORT = 3773

d = host.data
user = host.get_fact(User)
home = host.get_fact(Home)
share = f"{home}/.local/share/t3-code"
release = f"t3-{T3_VERSION}-linux-x64"
tarball = f"{home}/.cache/t3-code/{release}.tar.gz"
binary = f"{share}/{release}/t3"
mine = {"owner": user, "group": user}

for path in (
    f"{home}/.cache/t3-code",
    share,
    f"{home}/.local/bin",
    f"{home}/.config/systemd/user",
):
    files.directory(name=f"Ensure {path} exists", path=path, mode="0755")

files.download(
    name=f"Download t3 {T3_VERSION}",
    src=(f"https://github.com/pingdotgg/t3code/releases/download/v{T3_VERSION}/{release}.tar.gz"),
    dest=tarball,
    mode="0644",
    sha256sum=T3_SHA256,
)
# The client/ folder must stay next to the binary, so keep the release as unpacked.
command_unless_exists(
    name=f"Unpack t3 {T3_VERSION}",
    path=binary,
    command=f"tar -xzf {shlex.quote(tarball)} -C {shlex.quote(share)}",
)
version_link = files.link(
    name="Point ~/.local/bin/t3 at this version", path=f"{home}/.local/bin/t3", target=binary
)

unit = validated_file(
    name="Install t3-code user service",
    path=f"{home}/.config/systemd/user/t3-code.service",
    content=f"""[Unit]
Description=T3 Code server (127.0.0.1 only; tailnet access via tailscale serve)
After=network-online.target

[Service]
Environment=T3CODE_HOST=127.0.0.1
Environment=T3CODE_PORT={PORT}
Environment=PATH=%h/.local/bin:/usr/local/bin:/usr/bin
ExecStart=%h/.local/bin/t3 serve
Restart=on-failure
RestartSec=5

[Install]
WantedBy=default.target
""",
    mode="0644",
    **mine,
)
# Start at boot and keep running after logout.
command_unless_exists(
    name="Enable lingering for the user",
    path=f"/var/lib/systemd/linger/{user}",
    command=f"loginctl enable-linger {user}",
    _sudo=True,
)
systemd.daemon_reload(name="Reload user units", user_mode=True, _if=unit.did_change)
systemd.service(
    name="Enable and start t3-code",
    service="t3-code",
    running=True,
    enabled=True,
    user_mode=True,
)
systemd.service(
    name="Restart t3-code after an update",
    service="t3-code",
    restarted=True,
    user_mode=True,
    _if=any_changed(unit, version_link),
)

if d.get("t3_code_tailscale_serve", True):
    tailscale_serve(
        name="Publish t3-code on the tailnet (tailnet only)",
        port=PORT,
        target=f"127.0.0.1:{PORT}",
        _sudo=True,
    )
