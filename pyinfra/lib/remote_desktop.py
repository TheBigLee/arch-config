"""Pure helpers for deploys/85_remote_desktop: wayvnc on the tailnet, one peer only.

wayvnc shares the running Hyprland session. It binds to the host's tailnet
IPv4 and asks for the user's login password (PAM) over RSA-AES. An nftables
table of its own drops the port unless the source is an allowed peer's tailnet
address. The deploy resolves peers with `tailscale ip <name>`.
"""

PORT = 5900
NFT_FILE = "/etc/nftables-remote-desktop.nft"
GUARD_UNIT = "remote-desktop-guard"
TABLE = "remote_desktop"


def wayvnc_config(address: str, rsa_key: str, xkb_layout: str | None = None) -> str:
    lines = [
        f"address={address}",
        f"port={PORT}",
        "enable_auth=true",
        "enable_pam=true",
        f"rsa_private_key_file={rsa_key}",
    ]
    if xkb_layout:
        lines.append(f"xkb_layout={xkb_layout}")
    return "\n".join(lines) + "\n"


def wayvnc_unit() -> str:
    # Starts with the Hyprland session (uwsm activates graphical-session.target)
    # and retries until tailscaled has put the tailnet IP on the interface.
    return """[Unit]
Description=wayvnc (tailnet only, see arch-config 85_remote_desktop)
PartOf=graphical-session.target
After=graphical-session.target

[Service]
ExecStart=/usr/bin/wayvnc
Restart=always
RestartSec=5

[Install]
WantedBy=graphical-session.target
"""


def split_ips(ips: list[str]) -> tuple[list[str], list[str]]:
    v4 = [ip for ip in ips if ":" not in ip]
    v6 = [ip for ip in ips if ":" in ip]
    return v4, v6


def nft_ruleset(ips: list[str]) -> str:
    """Accept PORT only from ``ips`` (peer tailnet addresses), drop the rest."""
    if not ips:
        raise ValueError("remote desktop: no allowed peer addresses")
    v4, v6 = split_ips(ips)
    rules = []
    if v4:
        rules.append(f"    tcp dport {PORT} ip saddr {{ {', '.join(v4)} }} accept")
    if v6:
        rules.append(f"    tcp dport {PORT} ip6 saddr {{ {', '.join(v6)} }} accept")
    rules.append(f"    tcp dport {PORT} drop")
    return (
        "#!/usr/bin/nft -f\n"
        "# Managed by pyinfra (85_remote_desktop).\n"
        "# Separate table so it never touches Docker's or Tailscale's rules.\n"
        "# The leading create/delete pair makes reloading idempotent.\n"
        f"table inet {TABLE}\n"
        f"delete table inet {TABLE}\n"
        f"table inet {TABLE} {{\n"
        "  chain input {\n"
        "    type filter hook input priority filter; policy accept;\n"
        + "\n".join(rules)
        + "\n  }\n}\n"
    )


def guard_unit() -> str:
    return f"""[Unit]
Description=Restrict wayvnc (port {PORT}) to the allowed tailnet peers
Before=network-pre.target
Wants=network-pre.target

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/bin/nft -f {NFT_FILE}
ExecStop=/usr/bin/nft delete table inet {TABLE}

[Install]
WantedBy=multi-user.target
"""
