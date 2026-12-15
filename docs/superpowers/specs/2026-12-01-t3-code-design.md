# t3-code on Freya and Thor, tailnet only — short design (approved 2026-12-01)

Intent: run the T3 Code server on Freya and Thor, reachable only through
Tailscale. pyinfra only (branch pyinfra-port, PR #3); server only, no desktop app.

Approaches: (1) t3's own `t3 up`/`t3 service install` + T3 Connect — rejected,
T3 Connect relays through t3's cloud (not tailnet-only) and self-updates;
(2) `t3 serve --lan` + nftables guard — rejected, plain HTTP and app.t3.codes
needs HTTPS; (3) chosen: localhost-only server published with `tailscale serve`.

Design: feature deploys/80_t3_code (default off; `t3_code_enabled: true` in
host_vars Freya, Thor, ci). Pinned tarball (0.1.13, sha256 64e0f844…) unpacked
to ~/.local/share/t3-code/<version>/, ~/.local/bin/t3 links to it. User unit
t3-code.service runs `t3 serve` with T3CODE_HOST=127.0.0.1, T3CODE_PORT=3773;
restart only on unit/version change. Lingering enabled. `tailscale serve --bg
--https=443 http://127.0.0.1:3773` as root when not configured
(`t3_code_tailscale_serve`, default true; false for ci: VM not on a tailnet).
Never funnel, never T3 Connect. CI checks 3773 listens on 127.0.0.1 only.

User steps: MagicDNS + HTTPS certs in the tailnet admin console; agent login;
`t3 pair --tailscale` per server.

Change 2026-12-01 (found on Freya): the tailnet runs on Headscale
(headscale.bigli.io), which issues no HTTPS certificates (`tailscale serve
--https` fails with 501, CertDomains empty). Now `tailscale serve --bg
--http=3773 http://127.0.0.1:3773`: tailnet only, plain HTTP inside WireGuard,
at http://<host>.vpn.bigli.io:3773. Verified by the user on Freya.
