"""Which deploys run, and in which order."""

import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

# Features that are off unless the host data switches them on.
DEFAULTS = {
    "paperless_ai": False,
    "remote_desktop": False,
    "remote_unlock": False,
    "t3_code": False,
    "unifi_os": False,
}

# Features that bind or filter on tailnet IPs throughout. run.py skips them,
# with a warning, while the host is not on the tailnet (see lib/tailnet.py).
NEEDS_TAILNET = {"remote_desktop"}


def needs_tailnet(deploy: Path) -> bool:
    """True for the deploy.py of a feature in NEEDS_TAILNET."""
    return deploy.parent.name.split("_", 1)[1] in NEEDS_TAILNET


def enabled_features(deploys_dir: Path, data: Mapping[str, Any]) -> list[Path]:
    """deploy.py of every NN_<name> directory, in name order, kept when
    ``<name>_enabled`` (default: DEFAULTS, else True) is true. The env var
    PYINFRA_FEATURES (comma-separated directory names) narrows it further."""
    dirs = sorted(p for p in deploys_dir.iterdir() if (p / "deploy.py").is_file())
    only = [n for n in os.environ.get("PYINFRA_FEATURES", "").split(",") if n]
    unknown = set(only) - {d.name for d in dirs}
    if unknown:
        raise ValueError(f"unknown features in PYINFRA_FEATURES: {', '.join(sorted(unknown))}")
    result = []
    for d in dirs:
        name = d.name.split("_", 1)[1]
        if not data.get(f"{name}_enabled", DEFAULTS.get(name, True)):
            continue
        if only and d.name not in only:
            continue
        result.append(d / "deploy.py")
    return result
