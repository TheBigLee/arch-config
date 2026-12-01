"""Core packages and fundamental system settings (Ansible role: base)."""

from pyinfra import host
from pyinfra.facts.server import Home, User
from pyinfra.operations import files, pacman, server

from lib.ops import VISUDO, comment_out_nopasswd, edit_file, locale_generated, validated_file

d = host.data
user = host.get_fact(User)
home = host.get_fact(Home)
root = {"_sudo": True}

pacman.packages(
    name="Install pacman packages",
    packages=d.pacman_packages + (d.get("extra_pacman_packages") or []),
    **root,
)
server.hostname(name="Set hostname", hostname=d.hostname, **root)
files.line(
    name="Set /etc/hosts entry for hostname",
    path="/etc/hosts",
    line=r"^127\.0\.1\.1",
    replace=f"127.0.1.1\t{d.hostname}",
    **root,
)
files.link(
    name="Set timezone",
    path="/etc/localtime",
    target=f"/usr/share/zoneinfo/{d.timezone}",
    **root,
)
validated_file(
    name="Set locale in /etc/locale.conf",
    path="/etc/locale.conf",
    content=f"LANG={d.locale}\n",
    mode="0644",
    **root,
)
files.line(
    name="Enable locale in /etc/locale.gen",
    path="/etc/locale.gen",
    line=f"^#?{d.locale.replace('.', r'\.')}",
    replace=f"{d.locale} UTF-8",
    extended_regex=True,
    **root,
)
locale_generated(name="Generate locales", locale=d.locale, **root)

# Password-protected sudo for wheel. Ordering matters: the sudoers.d rule
# must exist before the NOPASSWD line from older pre-install.sh is disabled.
validated_file(
    name="Allow wheel group to use sudo (with password)",
    path="/etc/sudoers.d/10-wheel",
    content="%wheel ALL=(ALL:ALL) ALL\n",
    mode="0440",
    validate=VISUDO,
    **root,
)
edit_file(
    name="Disable passwordless sudo for wheel group",
    path="/etc/sudoers",
    transform=comment_out_nopasswd,
    validate=VISUDO,
    **root,
)
files.file(
    name="Remove legacy pkglist pacman hook",
    path="/etc/pacman.d/hooks/pkglist.hook",
    present=False,
    **root,
)
# makepkg sources /etc/makepkg.conf.d/*.conf after makepkg.conf; the last
# matching OPTIONS entry wins, so appending !debug overrides the default.
validated_file(
    name="Disable makepkg debug packages (*-debug) for AUR builds",
    path="/etc/makepkg.conf.d/no-debug.conf",
    content="#!/hint/bash\n# Managed by pyinfra (base)\nOPTIONS+=(!debug)\n",
    mode="0644",
    **root,
)
server.user(name="Set default shell to zsh", user=user, shell="/usr/bin/zsh", **root)
server.user(name="Add user to docker group", user=user, groups=["docker"], append=True, **root)
files.directory(name="Ensure /etc/docker exists", path="/etc/docker", mode="0755", **root)
validated_file(
    name="Configure Docker daemon",
    path="/etc/docker/daemon.json",
    content='{\n  "iptables": true\n}\n',
    mode="0644",
    **root,
)
files.directory(name="Ensure /etc/sddm.conf.d exists", path="/etc/sddm.conf.d", mode="0755", **root)
files.directory(
    name="Ensure zellij plugins directory exists",
    path=f"{home}/.config/zellij/plugins",
    mode="0755",
)
files.download(
    name="Download zellij-autolock plugin",
    src=(
        "https://github.com/fresh2dev/zellij-autolock/releases/download/"
        f"{d.zellij_autolock_version}/zellij-autolock.wasm"
    ),
    dest=f"{home}/.config/zellij/plugins/zellij-autolock.wasm",
    mode="0644",
)
validated_file(
    name="Configure SDDM autologin and keyboard layout",
    path="/etc/sddm.conf.d/autologin.conf",
    content=(
        f"[Autologin]\nUser={user}\nSession=hyprland\n\n[X11]\nKeyboardLayout={d.keyboard_layout}\n"
    ),
    mode="0644",
    **root,
)
