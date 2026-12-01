#!/usr/bin/env bash
# Bootstrap script for reproducible Arch Linux setup
# Run on a fresh Arch install after base system configuration (locale, timezone, users, etc.)
set -euo pipefail

CONFIG_REPO="${CONFIG_REPO:-https://github.com/TheBigLee/arch-config}"
CONFIG_DIR="${CONFIG_DIR:-$HOME/arch-config}"

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

info()    { echo -e "${GREEN}[INFO]${NC} $*"; }
warn()    { echo -e "${YELLOW}[WARN]${NC} $*"; }
error()   { echo -e "${RED}[ERROR]${NC} $*" >&2; exit 1; }

require_non_root() {
    [[ $EUID -ne 0 ]] || error "Do not run this script as root. It will use sudo where needed."
}

install_base_deps() {
    info "Installing base dependencies..."
    sudo pacman -Syu --needed --noconfirm git base-devel ansible
}

install_paru() {
    if command -v paru &>/dev/null; then
        info "paru already installed, skipping."
        return
    fi
    info "Installing paru (AUR helper)..."
    local tmp
    tmp=$(mktemp -d)
    git clone https://aur.archlinux.org/paru.git "$tmp/paru"
    (cd "$tmp/paru" && makepkg -si --noconfirm)
    rm -rf "$tmp"
}

install_chezmoi() {
    if command -v chezmoi &>/dev/null; then
        info "chezmoi already installed, skipping."
        return
    fi
    info "Installing chezmoi..."
    paru -S --needed --noconfirm chezmoi
}

clone_config() {
    if [[ -d "$CONFIG_DIR/.git" && "${CONFIG_PULL:-1}" == 0 ]]; then
        info "Config repo already present at $CONFIG_DIR, not pulling (CONFIG_PULL=0)."
    elif [[ -d "$CONFIG_DIR/.git" ]]; then
        info "Config repo already present at $CONFIG_DIR, pulling latest..."
        git -C "$CONFIG_DIR" pull
    else
        info "Cloning config repo from $CONFIG_REPO..."
        git clone "$CONFIG_REPO" "$CONFIG_DIR"
    fi
}

run_ansible() {
    info "Running Ansible playbook for host: $(cat /etc/hostname)..."
    cd "$CONFIG_DIR/ansible"
    local become_args=()
    # Skip the sudo password prompt only when sudo needs no password (NOPASSWD).
    # -k ignores credentials cached by the sudo calls above: they belong to
    # this terminal, and Ansible's workers run without it.
    sudo -kn true 2>/dev/null || become_args=(--ask-become-pass)
    ansible-playbook -i inventory setup.yml --limit "$(cat /etc/hostname)" "${become_args[@]}"
}

# pyinfra port of the same setup (pyinfra/), pinned with uv. Experimental:
# CI uses it; PROVISIONER=ansible (the default) stays the tool for real hosts.
run_pyinfra() {
    info "Running pyinfra deploy for host: $(cat /etc/hostname)..."
    sudo pacman -S --needed --noconfirm uv
    cd "$CONFIG_DIR/pyinfra"
    local sudo_args=()
    # Same check as run_ansible: ask for the sudo password unless sudo needs none.
    sudo -kn true 2>/dev/null || sudo_args=(--use-sudo-password)
    uv run pyinfra -y inventory.py run.py "${sudo_args[@]}"
}

main() {
    require_non_root
    local provisioner="${PROVISIONER:-ansible}"
    case "$provisioner" in
        ansible | pyinfra) ;;
        *) error "Unknown PROVISIONER: $provisioner (use ansible or pyinfra)" ;;
    esac

    info "=== Arch Linux reproducible setup bootstrap ==="
    info "Config repo:  $CONFIG_REPO"
    echo

    install_base_deps
    install_paru
    install_chezmoi
    clone_config
    # Both include chezmoi (init --apply).
    if [[ "$provisioner" == pyinfra ]]; then run_pyinfra; else run_ansible; fi

    echo
    info "=== Bootstrap complete! ==="
    info "Reboot to enter Hyprland via SDDM."
}

# Run only when executed, so tests can source the functions.
if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
    main "$@"
fi
