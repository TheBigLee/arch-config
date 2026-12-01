"""System-level parts of the Hyprland desktop (Ansible role: desktop).

Dotfiles come from chezmoi; theme, icon, cursor and Kvantum packages are in
ansible/vars/packages.yml.
"""

from pyinfra import host
from pyinfra.facts.server import User
from pyinfra.operations import files, server

from lib.ops import (
    absent_if,
    git_pinned,
    gsetting,
    is_installer_sddm_conf,
    owned_by_root_recursive,
    validated_file,
)

d = host.data
user = host.get_fact(User)
root = {"_sudo": True}
theme_dir = "/usr/share/sddm/themes/simple_sddm_2"

server.user(name="Add user to input group", user=user, groups=["input"], append=True, **root)
git_pinned(
    name="Install SDDM theme simple_sddm_2",
    src=d.sddm_theme_repo,
    dest=theme_dir,
    commit=d.sddm_theme_version,
    **root,
)
# The greeter runs this QML at the login screen: it must not be user-writable.
owned_by_root_recursive(name="Make SDDM theme root-owned", path=theme_dir, **root)
# No package owns /etc/sddm.conf.d: create it, or the write fails on a fresh install.
files.directory(name="Create /etc/sddm.conf.d", path="/etc/sddm.conf.d", mode="0755", **root)
validated_file(
    name="Configure SDDM theme",
    path="/etc/sddm.conf.d/10-theme.conf",
    content="[Theme]\nCurrent=simple_sddm_2\n\n[General]\nInputMethod=qtvirtualkeyboard\n",
    mode="0644",
    **root,
)
# The Arch-Hyprland installer wrote these keys to /etc/sddm.conf. Remove the
# file only if it holds nothing else, so hand-made settings are never lost.
absent_if(
    name="Remove installer-written /etc/sddm.conf",
    path="/etc/sddm.conf",
    predicate=is_installer_sddm_conf,
    **root,
)
# NVIDIA DRM kernel modesetting and framebuffer for Wayland. No package owns
# this file (the old installer wrote it); hosts set nvidia_drm_options.
if d.get("nvidia_drm_options"):
    validated_file(
        name="Configure nvidia_drm module options",
        path="/etc/modprobe.d/nvidia.conf",
        content=f"options nvidia_drm {d.nvidia_drm_options}\n",
        mode="0644",
        **root,
    )
for key, value in d.desktop_gsettings.items():
    gsetting(
        name=f"Set org.gnome.desktop.interface {key}",
        schema="org.gnome.desktop.interface",
        key=key,
        value=value,
    )
