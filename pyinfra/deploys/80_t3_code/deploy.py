"""T3 Code server, reachable only inside the tailnet.

The server listens on 127.0.0.1:3773 only. Caddy serves it over HTTPS on port
3773 of the tailnet IPs, as https://<host>.<tailnet_domain>:3773 (e.g.
https://thor.vpn.bigli.io:3773), with a Let's Encrypt certificate that lego
gets by DNS-01 at deSEC (Headscale cannot issue certificates). See
lib/t3_https.py. Never Funnel, never T3 Connect (t3's cloud relay). Pair
devices with `t3 pair` and open the pairing URL on the device.
"""

import shlex

from pyinfra import host
from pyinfra.facts.server import Home, User
from pyinfra.operations import files, pacman, server, systemd
from pyinfra.operations.util import any_changed

from lib import t3_https as tls
from lib.ops import _run, command_unless_exists, tailscale_serve_off, validated_file
from lib.tailnet import tailnet_ips, warn_skip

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
Description=T3 Code server (127.0.0.1 only; tailnet access via Caddy)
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

https = d.get("t3_code_https", True)
# Caddy binds the tailnet IPs: skip HTTPS until the host joins the tailnet.
ips = tailnet_ips() if https else []
if https and not ips:
    warn_skip("T3 Code HTTPS (Caddy on the tailnet IPs)")
elif https:
    root = {"_sudo": True}
    domain = f"{d.hostname.lower()}.{d.tailnet_domain}"

    pacman.packages(name="Install Caddy and lego", packages=["caddy", "lego"], **root)

    # deSEC token for DNS-01, from 1Password. Read as the user (op runs in the
    # user's session), then moved into a root-only file. Only when missing:
    # delete the file to rotate the token.
    files.directory(name="Create /etc/lego", path="/etc/lego", mode="0755", **root)
    files.directory(name=f"Create {tls.LEGO_PATH}", path=tls.LEGO_PATH, mode="0700", **root)
    if not _run(f"test -e {tls.TOKEN_FILE} && echo y || true"):
        staged = f"/run/user/{_run('id -u')}/desec-token"
        ref = shlex.quote(d.t3_code_desec_token_op_ref)
        server.shell(
            name="Read the deSEC token from 1Password",
            commands=[f"umask 077; op read --no-newline {ref} > {staged}"],
        )
        server.shell(
            name=f"Install {tls.TOKEN_FILE}",
            commands=[
                f"install -m 0600 -o root -g root {staged} {tls.TOKEN_FILE} && rm -f {staged}"
            ],
            **root,
        )

    files.directory(
        name="Create /usr/local/lib/arch-config",
        path="/usr/local/lib/arch-config",
        mode="0755",
        **root,
    )
    hook = validated_file(
        name="Install certificate deploy hook",
        path=tls.DEPLOY_HOOK,
        content=tls.cert_deploy_script(domain),
        mode="0755",
        **root,
    )
    cert_units = [
        validated_file(
            name=f"Install {tls.CERT_UNIT}.service",
            path=f"/etc/systemd/system/{tls.CERT_UNIT}.service",
            content=tls.cert_service(domain),
            mode="0644",
            **root,
        ),
        validated_file(
            name=f"Install {tls.CERT_UNIT}.timer",
            path=f"/etc/systemd/system/{tls.CERT_UNIT}.timer",
            content=tls.cert_timer(),
            mode="0644",
            **root,
        ),
    ]
    files.directory(
        name="Create caddy.service.d",
        path="/etc/systemd/system/caddy.service.d",
        mode="0755",
        **root,
    )
    dropin = validated_file(
        name="Start Caddy after tailscaled",
        path="/etc/systemd/system/caddy.service.d/tailnet.conf",
        content=tls.caddy_dropin(),
        mode="0644",
        **root,
    )
    systemd.daemon_reload(
        name="Reload systemd after a unit change", _if=any_changed(*cert_units, dropin), **root
    )
    # First certificate. Afterwards the timer renews it when due (lego 5's
    # `run` obtains or renews) and the hook copies it to Caddy.
    command_unless_exists(
        name=f"Obtain the certificate for {domain}",
        path=f"{tls.TLS_DIR}/{domain}.crt",
        command=f"systemctl start {tls.CERT_UNIT}.service && {tls.DEPLOY_HOOK}",
        **root,
    )
    systemd.service(
        name=f"Enable {tls.CERT_UNIT}.timer",
        service=f"{tls.CERT_UNIT}.timer",
        running=True,
        enabled=True,
        **root,
    )

    # The earlier `tailscale serve` on the port would hold it on the tailnet IPs.
    tailscale_serve_off(name=f"Remove tailscale serve on :{PORT}", port=PORT, **root)

    caddy_config = [
        validated_file(
            name="Configure Caddy (no default site)",
            path="/etc/caddy/Caddyfile",
            content=tls.caddyfile_main(),
            mode="0644",
            **root,
        ),
        validated_file(
            name="Configure Caddy site for T3 Code",
            path="/etc/caddy/conf.d/t3-code.caddy",
            content=tls.caddy_site(domain, ips, PORT, f"127.0.0.1:{PORT}"),
            mode="0644",
            validate="caddy validate --adapter caddyfile --config %s",
            **root,
        ),
    ]
    systemd.service(
        name="Enable and start Caddy", service="caddy", running=True, enabled=True, **root
    )
    systemd.service(
        name="Reload Caddy after a change",
        service="caddy",
        reloaded=True,
        _if=any_changed(*caddy_config, hook),
        **root,
    )
