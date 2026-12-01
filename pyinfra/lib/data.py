"""Host data for pyinfra, read from the Ansible YAML (the single source of truth)."""

from pathlib import Path
from typing import Any

import yaml


def _load(path: Path) -> dict[str, Any]:
    return yaml.safe_load(path.read_text()) or {}


def load_host_data(hostname: str, ansible_dir: Path) -> dict[str, Any]:
    """Merge the YAML files the playbook uses for ``hostname``, with Ansible's
    precedence (lowest first): role defaults, host_vars, then the play's
    vars_files (vars/packages.yml). Top-level keys replace; no deep merge."""
    host_file = ansible_dir / "host_vars" / f"{hostname}.yml"
    if not host_file.is_file():
        known = sorted(p.stem for p in (ansible_dir / "host_vars").glob("*.yml"))
        raise ValueError(
            f"no host_vars for host {hostname!r} in {ansible_dir / 'host_vars'}; "
            f"known hosts: {', '.join(known)}"
        )
    data: dict[str, Any] = {}
    for defaults in sorted(ansible_dir.glob("roles/*/defaults/main.yml")):
        data.update(_load(defaults))
    data.update(_load(host_file))
    data.update(_load(ansible_dir / "vars" / "packages.yml"))
    data["hostname_key"] = hostname
    return data
