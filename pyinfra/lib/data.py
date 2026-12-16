"""Host data for pyinfra, read from the YAML in ``data/``."""

from pathlib import Path
from typing import Any

import yaml


def _load(path: Path) -> dict[str, Any]:
    return yaml.safe_load(path.read_text()) or {}


def load_host_data(hostname: str, data_dir: Path) -> dict[str, Any]:
    """Merge ``data_dir/packages.yml`` (shared by all machines) with
    ``data_dir/hosts/<hostname>.yml``; the host file wins. Top-level keys
    replace; no deep merge."""
    host_file = data_dir / "hosts" / f"{hostname}.yml"
    if not host_file.is_file():
        known = sorted(p.stem for p in (data_dir / "hosts").glob("*.yml"))
        raise ValueError(
            f"no host file for host {hostname!r} in {data_dir / 'hosts'}; "
            f"known hosts: {', '.join(known)}"
        )
    data = _load(data_dir / "packages.yml")
    data.update(_load(host_file))
    data["hostname_key"] = hostname
    return data
