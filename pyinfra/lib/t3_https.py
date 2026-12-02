"""HTTPS for T3 Code on the tailnet: Caddy with a lego certificate (DNS-01 at deSEC).

Headscale cannot issue certificates (`tailscale serve --https` fails with
501), so lego gets one for <host>.<tailnet domain> from Let's Encrypt. The
DNS-01 TXT record goes in the public bigli.io zone at deSEC; the host's A/AAAA
records stay in MagicDNS. Caddy terminates TLS on the tailnet IPs only and
proxies to T3 on 127.0.0.1.
"""

import json
import shlex

LEGO_PATH = "/var/lib/lego"
TOKEN_FILE = "/etc/lego/desec-token"
TLS_DIR = "/etc/caddy/tls"
DEPLOY_HOOK = "/usr/local/lib/arch-config/t3-code-cert-deploy"
CERT_UNIT = "t3-code-cert"
# lego finds the zone (bigli.io) with these. The system resolver is MagicDNS
# (100.100.100.100), which answers the whole tailnet domain itself and
# returns NXDOMAIN for public records there, so ask deSEC directly.
DNS_RESOLVERS = ("ns1.desec.io:53", "ns2.desec.org:53")
# Fixed wait instead of lego's propagation check: deSEC's nameservers are
# anycast and get a new record at different times (ns2 lagged ns1 by ~90 s).
# lego only sees the nodes near this host; Let's Encrypt validates from
# several places and got NXDOMAIN right after lego's check passed.
PROPAGATION_WAIT = "3m"


def caddyfile_main() -> str:
    """/etc/caddy/Caddyfile. Replaces the package default, which serves a
    file server on :80 of every interface."""
    return (
        "# Managed by pyinfra (t3_code).\n"
        "{\n"
        "\t# Admin API only on a unix socket (caddy:caddy), as in the package default.\n"
        '\tadmin "unix//run/caddy/admin.socket"\n'
        "\t# Certificates come from lego (DNS-01); no ACME here and no :80 redirects.\n"
        "\tauto_https disable_redirects\n"
        "}\n"
        "\n"
        "import /etc/caddy/conf.d/*\n"
    )


def caddy_site(domain: str, ips: list[str], port: int, upstream: str) -> str:
    """Site block: TLS on ``port`` of the tailnet ``ips`` only, proxied to
    ``upstream``. T3 itself listens on 127.0.0.1:``port``, so binding the
    tailnet IPs (not 0.0.0.0) is what lets both share the port number."""
    if not ips:
        raise ValueError("no tailnet IPs: is tailscale up?")
    return (
        "# Managed by pyinfra (t3_code): T3 Code over HTTPS, tailnet only.\n"
        f"https://{domain}:{int(port)} {{\n"
        f"\tbind {' '.join(ips)}\n"
        f"\ttls {TLS_DIR}/{domain}.crt {TLS_DIR}/{domain}.key\n"
        f"\treverse_proxy {upstream}\n"
        "}\n"
    )


def cert_deploy_script(domain: str) -> str:
    """lego's --deploy-hook, also run by pyinfra when Caddy's copy is missing.
    Copies the certificate where the caddy user can read the key, then
    reloads Caddy (--force in the unit's reload re-reads the files)."""
    src = shlex.quote(f"{LEGO_PATH}/certificates/{domain}")
    dst = shlex.quote(f"{TLS_DIR}/{domain}")
    return (
        "#!/bin/sh\n"
        "# Managed by pyinfra (t3_code).\n"
        "set -eu\n"
        f"install -d -m 0755 -o root -g root {TLS_DIR}\n"
        f"install -m 0644 -o root -g root {src}.crt {dst}.crt\n"
        f"install -m 0640 -o root -g caddy {src}.key {dst}.key\n"
        "if systemctl is-active --quiet caddy; then systemctl reload caddy; fi\n"
    )


def cert_service(domain: str) -> str:
    """Oneshot that obtains or renews (lego 5: `run` does both)."""
    return (
        "# Managed by pyinfra (t3_code).\n"
        "[Unit]\n"
        f"Description=TLS certificate for {domain} (lego, DNS-01 at deSEC)\n"
        "Wants=network-online.target\n"
        "After=network-online.target\n"
        "\n"
        "[Service]\n"
        "Type=oneshot\n"
        f"Environment=DESEC_TOKEN_FILE={TOKEN_FILE}\n"
        f"ExecStart=/usr/bin/lego run --accept-tos --dns desec --domains {domain}"
        + "".join(f" --dns.resolvers {r}" for r in DNS_RESOLVERS)
        + f" --dns.propagation.wait {PROPAGATION_WAIT}"
        + f" --path {LEGO_PATH} --deploy-hook {DEPLOY_HOOK}\n"
    )


def cert_timer() -> str:
    return (
        "# Managed by pyinfra (t3_code).\n"
        "[Unit]\n"
        "Description=Renew the T3 Code TLS certificate when due\n"
        "\n"
        "[Timer]\n"
        "OnCalendar=daily\n"
        "RandomizedDelaySec=1h\n"
        "Persistent=true\n"
        "\n"
        "[Install]\n"
        "WantedBy=timers.target\n"
    )


def caddy_dropin() -> str:
    """Caddy binds the tailnet IPs, which exist only once tailscaled is up:
    start after it, and retry when it was not ready yet (at boot)."""
    return (
        "# Managed by pyinfra (t3_code).\n"
        "[Unit]\n"
        "Wants=tailscaled.service\n"
        "After=tailscaled.service\n"
        "StartLimitIntervalSec=0\n"
        "\n"
        "[Service]\n"
        "Restart=on-failure\n"
        "RestartSec=5\n"
    )


def tailscale_serve_off_commands(status_json: str, port: int) -> list[str]:
    """Commands that remove any `tailscale serve` config on ``port`` (the
    earlier HTTP proxy or TCP forward); it would hold the port on the
    tailnet IPs that Caddy binds."""
    status = json.loads(status_json) if status_json.strip() else {}
    commands = []
    if any(k.endswith(f":{port}") for k in status.get("Web") or {}):
        commands.append(f"tailscale serve --http={int(port)} off")
    tcp = (status.get("TCP") or {}).get(str(port)) or {}
    if tcp.get("TCPForward") or tcp.get("TerminateTLS"):
        commands.append(f"tailscale serve --tcp={int(port)} off")
    return commands
