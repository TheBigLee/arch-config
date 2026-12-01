"""systemd service state (Ansible role: services)."""

from pyinfra import host
from pyinfra.operations import systemd

d = host.data

for service in d.systemd_services_enable + (d.get("extra_services_enable") or []):
    systemd.service(
        name=f"Enable and start {service}",
        service=service,
        running=True,
        enabled=True,
        _sudo=True,
    )

for service in d.get("systemd_services_disable") or []:
    systemd.service(
        name=f"Disable and stop {service}",
        service=service,
        running=False,
        enabled=False,
        _sudo=True,
    )

for service in d.get("systemd_user_services_enable") or []:
    systemd.service(
        name=f"Enable and start user service {service}",
        service=service,
        running=True,
        enabled=True,
        user_mode=True,
    )
