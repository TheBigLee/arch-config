"""Local LLM stack: Ollama (CUDA) + paperless-ai container (Ansible role: paperless_ai).

Runs only with paperless_ai_enabled: true. Not run in CI (no GPU in the VM).

Network exposure: both services listen on all interfaces, but the local-guard
nftables table drops their ports unless traffic arrives on loopback or
tailscale0. paperless-ai uses host networking so the guard applies
(Docker-published ports would bypass the INPUT hook via DNAT).
"""

from pyinfra import host
from pyinfra.operations import files, pacman, systemd
from pyinfra.operations.util import any_changed

from lib.ops import nft_ruleset, validated_file

d = host.data
root = {"_sudo": True}
image = d.paperless_ai_image

pacman.packages(
    name="Install Ollama with CUDA backend and nftables",
    packages=["ollama", "ollama-cuda", "nftables"],
    **root,
)
guard_rules = validated_file(
    name="Install local-guard nftables ruleset",
    path="/etc/nftables-local-guard.nft",
    content=nft_ruleset(d.paperless_ai_guarded_ports),
    mode="0644",
    validate="/usr/bin/nft -c -f %s",
    **root,
)
guard_unit = validated_file(
    name="Install local-guard systemd unit",
    path="/etc/systemd/system/local-guard.service",
    content="""[Unit]
Description=Restrict Ollama/paperless-ai ports to loopback and Tailscale
Before=network-pre.target ollama.service paperless-ai.service
Wants=network-pre.target

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/bin/nft -f /etc/nftables-local-guard.nft
ExecStop=/usr/bin/nft delete table inet local_guard

[Install]
WantedBy=multi-user.target
""",
    mode="0644",
    **root,
)
files.directory(
    name="Ensure ollama.service drop-in directory exists",
    path="/etc/systemd/system/ollama.service.d",
    mode="0755",
    **root,
)
ollama_override = validated_file(
    name="Configure Ollama listen address (guarded by local-guard)",
    path="/etc/systemd/system/ollama.service.d/override.conf",
    content="""[Unit]
Wants=local-guard.service
After=local-guard.service

[Service]
Environment="OLLAMA_HOST=0.0.0.0:11434"
""",
    mode="0644",
    **root,
)
paperless_ai_unit = validated_file(
    name="Install paperless-ai systemd unit",
    path="/etc/systemd/system/paperless-ai.service",
    content=f"""[Unit]
Description=Paperless-AI extension
After=docker.service ollama.service local-guard.service
Requires=docker.service
Wants=local-guard.service

[Service]
Type=exec
ExecStartPre=-/usr/bin/docker rm -f paperless-ai
ExecStartPre=-/usr/bin/docker pull {image}
ExecStart=/usr/bin/docker run --rm --name paperless-ai \\
  --network host \\
  -v paperless-ai_data:/app/data \\
  {image}
ExecStop=/usr/bin/docker stop paperless-ai
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
""",
    mode="0644",
    **root,
)
# Write every unit first, then reload once, and only after a unit changed:
# systemd.service(daemon_reload=True) reloads on every run, so the feature
# would never report "no change".
systemd.daemon_reload(
    name="Reload systemd after a unit change",
    _if=any_changed(guard_unit, ollama_override, paperless_ai_unit),
    **root,
)
systemd.service(
    name="Enable and start local-guard",
    service="local-guard",
    running=True,
    enabled=True,
    **root,
)
systemd.service(
    name="Restart local-guard after a change",
    service="local-guard",
    restarted=True,
    _if=any_changed(guard_rules, guard_unit),
    **root,
)

for service, changed in [("ollama", ollama_override), ("paperless-ai", paperless_ai_unit)]:
    systemd.service(
        name=f"Enable and start {service}",
        service=service,
        running=True,
        enabled=True,
        **root,
    )
    systemd.service(
        name=f"Restart {service} after a change",
        service=service,
        restarted=True,
        _if=changed.did_change,
        **root,
    )
