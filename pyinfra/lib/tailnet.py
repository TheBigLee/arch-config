"""Tailnet membership, for deploys that bind or filter on tailnet IPs.

A fresh host is not on the tailnet: joining Headscale needs an interactive
login, and pyinfra reads the tailnet IPs while it plans the run, before any
operation (even the tailscale install) has run. Deploys that need the tailnet
skip themselves with a warning instead of failing the whole run; the run after
`tailscale up` sets them up.
"""

from pyinfra import logger

from lib.ops import _run

LOGIN_SERVER = "https://headscale.bigli.io"


def tailnet_ips() -> list[str]:
    """This host's tailnet IPv4 and IPv6 ([] when tailscale is missing or down)."""
    return [ip for flag in ("-4", "-6") if (ip := _run(f"tailscale ip {flag} 2>/dev/null || true"))]


def skip_message(what: str) -> str:
    return (
        f"{what} skipped: this host is not on the tailnet yet. Join it with "
        f"`sudo tailscale up --login-server={LOGIN_SERVER}`, then run the deploy again."
    )


def warn_skip(what: str) -> None:
    logger.warning(skip_message(what))
