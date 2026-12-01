"""AUR packages via paru, and packages built from a PKGBUILD repo (Ansible role: aur).

paru must already be installed (install.sh does that). paru and makepkg run as
the user and call sudo pacman themselves; with no terminal to answer, a
temporary NOPASSWD rule for pacman exists only while they run (lib.ops).
"""

from pyinfra import host
from pyinfra.facts.server import Home, User
from pyinfra.operations import files, git

from lib.ops import AUR_RULE, aur_packages, command_available, pkgbuild_package

d = host.data
user = host.get_fact(User)
home = host.get_fact(Home)

command_available(name="Ensure paru is available", command="paru", hint="install.sh installs it")

# A run killed mid-install (SIGKILL skips the trap) can leave the temporary
# rule behind. Remove it first; "changed" here means a leftover was found.
files.file(
    name="Remove leftover temporary pacman sudo rule", path=AUR_RULE, present=False, _sudo=True
)

packages = d.aur_packages + (d.get("extra_aur_packages") or [])
if packages:
    aur_packages(name="Install AUR packages via paru", user=user, packages=packages, _sudo=True)

for pkg in d.get("pkgbuild_packages") or []:
    build_dir = f"{home}/.cache/arch-config/pkgbuilds/{pkg['name']}"
    git.repo(
        name=f"Clone PKGBUILD repo {pkg['name']}",
        src=pkg["repo"],
        dest=build_dir,
        branch=pkg.get("version"),
    )
    pkgbuild_package(
        name=f"Build and install {pkg['name']}",
        user=user,
        package=pkg["name"],
        build_dir=build_dir,
        _sudo=True,
    )
