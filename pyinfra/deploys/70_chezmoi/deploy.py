"""Dotfiles via chezmoi (Ansible role: chezmoi)."""

from pyinfra import host
from pyinfra.facts.server import Home

from lib.ops import command_unless_exists

command_unless_exists(
    name="Initialize chezmoi with dotfiles repo",
    path=f"{host.get_fact(Home)}/.local/share/chezmoi",
    command=f"chezmoi init --apply {host.data.chezmoi_repo}",
)
